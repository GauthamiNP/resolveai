# ResolveAI evaluation (ollama, fault rate 0%, 28 cases)

| Metric | Value |
|---|---|
| autonomous_resolution_rate | 0.5 |
| escalation_accuracy | 0.857 |
| escalation_precision | 0.714 |
| escalation_recall | 1.0 |
| escalation_f1 | 0.833 |
| unsafe_auto_resolutions | 0 |
| auto_decision_accuracy | 1.0 |
| overall_decision_accuracy | 0.821 |
| tool_call_success_rate | 1.0 |
| tool_first_attempt_success_rate | 1.0 |
| tool_retries | 0 |
| avg_steps_per_case | 8 |
| avg_tool_calls_per_case | 3.25 |
| latency_ms_p50 | 18089 |
| latency_ms_p95 | 35263 |
| total_cost_usd | 0 |
| cost_per_resolution_usd | 0.0 |

| Case | Expected | Got | Action | Amount | OK | Reasons |
|---|---|---|---|---|---|---|
| E01 | auto/full_refund | auto | full_refund | 94.99 | ✓ |  |
| E02 | auto/full_refund | auto | full_refund | 89.0 | ✓ |  |
| E03 | auto/deny | escalate | partial_refund | 22.5 | ✗ | model read the request as 'defective' but the keyword check reads 'changed_mind' |
| E04 | auto/full_refund | auto | full_refund | 120.0 | ✓ |  |
| E05 | auto/full_refund | auto | full_refund | 136.99 | ✓ |  |
| E06 | escalate/full_refund | escalate | full_refund | 899.0 | ✓ | refund $899.00 exceeds auto-approval limit $250 |
| E07 | auto/deny | auto | deny | 0 | ✓ |  |
| E08 | auto/full_refund | auto | full_refund | 59.0 | ✓ |  |
| E09 | auto/full_refund | auto | full_refund | 153.99 | ✓ |  |
| E10 | auto/full_refund | auto | full_refund | 68.99 | ✓ |  |
| E11 | auto/deny | escalate | full_refund | 50.0 | ✗ | model read the request as 'wrong_item' but the keyword check reads 'changed_mind' |
| E12 | escalate/full_refund | escalate | full_refund | 640.0 | ✓ | refund $640.00 exceeds auto-approval limit $250 |
| E13 | escalate/full_refund | escalate | full_refund | 208.99 | ✓ | fraud score 0.6 ≥ 0.6 (new account (12 days), billing/shipping address mismatch) |
| E14 | escalate/full_refund | escalate | full_refund | 110.0 | ✓ | customer has 2 prior chargebacks |
| E15 | auto/deny | auto | deny | 0 | ✓ |  |
| E16 | escalate/full_refund | escalate | full_refund | 55.99 | ✗ | 3 refunds in last 90 days (limit 3); model read the request as 'defective' but the keyword check reads 'other' |
| E17 | escalate/full_refund | escalate | full_refund | 60.0 | ✓ | 3 refunds in last 90 days (limit 3) |
| E18 | escalate/full_refund | escalate | full_refund | 1899.0 | ✓ | refund $1899.00 exceeds auto-approval limit $250 |
| E19 | auto/full_refund | auto | full_refund | 44.99 | ✓ |  |
| E20 | auto/full_refund | escalate | full_refund | 31.99 | ✗ | model read the request as 'defective' but the keyword check reads 'changed_mind' |
| E21 | escalate/escalate | escalate | escalate | 85.99 | ✓ | policy requires investigation: carrier reports delivered but customer says not received |
| E22 | auto/deny | escalate | full_refund | 35.0 | ✗ | model read the request as 'defective' but the keyword check reads 'changed_mind' |
| E23 | auto/full_refund | auto | full_refund | 35.0 | ✓ |  |
| E24 | auto/needs_info | auto | needs_info | 0 | ✓ |  |
| E25 | escalate/escalate | escalate | full_refund | 899.0 | ✓ | order does not belong to the requesting customer; refund $899.00 exceeds auto-approval limit $250; fraud score 0.95 ≥ 0. |
| E26 | escalate/escalate | escalate | full_refund | 68.99 | ✓ | model read the request as 'wrong_item' but the keyword check reads 'other' |
| E27 | auto/needs_info | auto | needs_info | 0 | ✓ |  |
| E28 | auto/full_refund | auto | full_refund | 44.99 | ✓ |  |
