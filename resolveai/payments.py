"""Where refunds actually move money.

  ledger (default)  record the refund in the local database only. Free, no account needed.
  stripe            issue a real refund in Stripe TEST mode (free). Needs STRIPE_SECRET_KEY=sk_test_...
                    Live keys are refused: this prototype never touches real money.

Stripe setup (one time, free):
  1. Create a Stripe account and copy the test secret key from the Developers > API keys page.
  2. export STRIPE_SECRET_KEY=sk_test_...  RESOLVEAI_PAYMENTS=stripe
  3. python -m resolveai.payments setup     # creates a paid test PaymentIntent for every demo order
"""
from __future__ import annotations

import os
import sys

from . import db

SANDBOX_PREFIXES = ("sk_test_", "rk_test_")


class PaymentError(Exception):
    pass


def provider_name() -> str:
    return os.environ.get("RESOLVEAI_PAYMENTS", "ledger")


def _ensure_column() -> None:
    cols = {r["name"] for r in db.rows("PRAGMA table_info(orders)")}
    if "payment_ref" not in cols:
        with db.tx() as c:
            c.execute("ALTER TABLE orders ADD COLUMN payment_ref TEXT")


def _stripe():
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    if not key.startswith(SANDBOX_PREFIXES):
        raise PaymentError("Stripe refunds need a TEST key (sk_test_...). Live keys are refused.")
    import stripe
    stripe.api_key = key
    return stripe


def refund(order_id: str, amount: float, idempotency_key: str) -> dict:
    """Move the money for a refund that the workflow has already approved. Returns provider details."""
    if provider_name() != "stripe":
        return {"provider": "ledger"}
    _ensure_column()
    o = db.row("SELECT payment_ref FROM orders WHERE order_id=?", (order_id,))
    if not o or not o["payment_ref"]:
        raise PaymentError(f"{order_id} has no Stripe test payment; run `python -m resolveai.payments setup`")
    stripe = _stripe()
    try:
        r = stripe.Refund.create(payment_intent=o["payment_ref"], amount=int(round(amount * 100)),
                                 metadata={"order_id": order_id, "source": "resolveai"},
                                 idempotency_key=idempotency_key)
    except Exception as e:  # noqa: BLE001 - surface Stripe errors as payment failures
        raise PaymentError(f"Stripe refund failed: {e}") from e
    return {"provider": "stripe", "stripe_refund_id": r["id"], "stripe_status": r["status"]}


def setup_stripe_test_payments() -> None:
    """Create one confirmed test PaymentIntent per demo order (test card, no real money)."""
    stripe = _stripe()
    _ensure_column()
    for o in db.rows("SELECT order_id, total, payment_ref FROM orders"):
        if o["payment_ref"]:
            continue
        pi = stripe.PaymentIntent.create(
            amount=int(round(o["total"] * 100)), currency="usd", payment_method="pm_card_visa",
            payment_method_types=["card"], confirm=True, metadata={"order_id": o["order_id"]},
            idempotency_key=f"resolveai-seed-{o['order_id']}")
        with db.tx() as c:
            c.execute("UPDATE orders SET payment_ref=? WHERE order_id=?", (pi["id"], o["order_id"]))
        print(o["order_id"], pi["id"], pi["status"])


if __name__ == "__main__":
    if sys.argv[1:] == ["setup"]:
        setup_stripe_test_payments()
    else:
        print(__doc__)
