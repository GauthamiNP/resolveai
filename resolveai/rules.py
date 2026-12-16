"""Deterministic policy engine and auto-resolve vs. escalate rules.

The LLM recommends; these rules decide. A case is auto-executed only if
every guardrail passes. Anything else goes to a human.
"""
from __future__ import annotations

from .config import settings

ISSUE_TYPES = ["damaged", "defective", "wrong_item", "not_received", "changed_mind", "other"]
FAULT_ISSUES = {"damaged", "defective", "wrong_item", "not_received"}


def evaluate_policy(issue_type: str, order: dict) -> dict:
    """Return what the written policy entitles the customer to, with the clauses applied."""
    if not order or not order.get("found") or order.get("owned_by_requester") is False:
        return {"eligible": False, "action": "needs_info", "amount": 0.0, "clauses": [],
                "reason": "order not found", "requires_investigation": False}

    items_total = round(sum(i["price"] * i["qty"] for i in order["items"]), 2)
    shipping = order.get("shipping_fee") or 0.0
    balance = round(order["total"] - order.get("already_refunded", 0), 2)
    days = order.get("days_since_delivery")
    cats = {i["category"] for i in order["items"]}
    final_sale = any(i.get("final_sale") for i in order["items"])
    fault = issue_type in FAULT_ISSUES

    def result(eligible, action, amount, clauses, reason, investigate=False):
        return {"eligible": eligible, "action": action, "amount": round(min(amount, balance), 2),
                "clauses": clauses, "reason": reason, "requires_investigation": investigate,
                "items_total": items_total, "refundable_balance": balance}

    if balance <= 0:
        return result(False, "deny", 0, [], "order already fully refunded")

    if issue_type == "not_received":
        carrier = order.get("carrier_status")
        if carrier == "lost_in_transit":
            return result(True, "full_refund", items_total + shipping, ["5"], "carrier reports lost in transit")
        if carrier == "delivered":
            return result(False, "escalate", items_total + shipping, ["5"],
                          "carrier reports delivered but customer says not received", investigate=True)
        if order.get("days_since_order", 0) >= 14:
            return result(True, "full_refund", items_total + shipping, ["5"], "not arrived 14+ days after shipping")
        return result(False, "deny", 0, ["5"], "still within expected delivery window")

    if days is None:
        return result(False, "needs_info", 0, [], "order not delivered yet")

    if final_sale or cats & {"gift_card", "digital"}:
        if not fault or issue_type == "wrong_item" and "digital" in cats:
            return result(False, "deny", 0, ["4"], "non-refundable item (gift card, final sale or digital)")

    if issue_type == "changed_mind":
        if days <= 30:
            return result(True, "full_refund", items_total, ["1", "6"], "change of mind within 30 days")
        return result(False, "deny", 0, ["1", "2"], f"change of mind {days} days after delivery (limit 30)")

    if fault:
        if days <= 60:
            return result(True, "full_refund", items_total + shipping, ["2", "6"], f"{issue_type} claim within 60 days")
        if days <= 90:
            return result(True, "partial_refund", items_total * 0.5, ["3"], f"{issue_type} claim {days} days after delivery")
        return result(False, "deny", 0, ["3"], f"claim {days} days after delivery (limit 90)")

    return result(False, "escalate", 0, [], "issue type unclear", investigate=True)


def decide_route(*, issue: dict, policy: dict, recommendation: dict, customer: dict, fraud: dict,
                 order: dict, guard_reason: str | None, requester_id: str,
                 security_flags: list[str] | None = None) -> tuple[str, list[str]]:
    """Return ("auto" | "escalate", reasons). Reasons are human-readable."""
    reasons: list[str] = []
    action = recommendation.get("action")
    amount = float(recommendation.get("amount") or 0)

    for f in security_flags or []:
        reasons.append(f"security: {f}")
    if guard_reason:
        reasons.append(f"workflow guard tripped: {guard_reason}")
    elif not security_flags and policy.get("action") == "needs_info" and not (order and order.get("found")
                                                       and order.get("customer_id") != requester_id):
        # No money moves; asking the customer for missing details is always safe to automate.
        return "auto", []
    if order and order.get("found") and order.get("customer_id") != requester_id:
        reasons.append("order does not belong to the requesting customer")
    if action == "escalate" or policy.get("requires_investigation"):
        reasons.append(f"policy requires investigation: {policy.get('reason')}")
    if action in ("full_refund", "partial_refund") and amount > settings.auto_refund_limit:
        reasons.append(f"refund ${amount:.2f} exceeds auto-approval limit ${settings.auto_refund_limit:.0f}")
    if fraud and fraud.get("score", 0) >= settings.fraud_escalate_score:
        reasons.append(f"fraud score {fraud['score']} ≥ {settings.fraud_escalate_score} ({', '.join(fraud.get('signals', []))})")
    if customer and customer.get("refunds_last_90_days", 0) >= settings.max_refunds_90d:
        reasons.append(f"{customer['refunds_last_90_days']} refunds in last 90 days (limit {settings.max_refunds_90d})")
    if customer and customer.get("chargebacks", 0) > 0 and action in ("full_refund", "partial_refund"):
        reasons.append(f"customer has {customer['chargebacks']} prior chargebacks")
    if float(recommendation.get("confidence", 0)) < settings.min_confidence:
        reasons.append(f"model confidence {recommendation.get('confidence')} < {settings.min_confidence}")
    kw = issue.get("keyword_issue_type")
    if kw is not None and kw != issue.get("issue_type") and action in ("full_refund", "partial_refund"):
        reasons.append(f"model read the request as '{issue.get('issue_type')}' but the keyword check reads '{kw}'")
    if issue.get("issue_type") == "other":
        reasons.append("could not classify the customer's problem")
    # The model's recommendation must agree with the deterministic policy engine.
    if action not in ("escalate", "needs_info") and policy.get("action") not in ("escalate",):
        if action != policy.get("action"):
            reasons.append(f"model recommended {action} but policy engine says {policy.get('action')}")
        elif action in ("full_refund", "partial_refund") and abs(amount - policy.get("amount", 0)) > 0.01:
            reasons.append(f"recommended amount ${amount:.2f} differs from policy amount ${policy.get('amount', 0):.2f}")
    if action not in ("full_refund", "partial_refund", "deny", "needs_info", "escalate"):
        reasons.append(f"unknown action {action!r}")

    return ("escalate" if reasons else "auto"), reasons
