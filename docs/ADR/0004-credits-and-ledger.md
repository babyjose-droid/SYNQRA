# ADR 0004 — Integer credits, append-only ledger
**Status:** Accepted · 2026-11-30

**Decision.** Credits are integers. Cost = `ceil((input_tokens × input_price + output_tokens × output_price) / 1000)` using `Decimal`, prices in credits per 1K tokens from config. Every grant/debit is an append-only `credit_ledger` row with `balance_after`, written in the same transaction as the `usage_events` row. A request is refused before any provider call if the balance cannot cover its estimate.
**Consequences.** Ledger reconciles with usage events; no floating-point drift; billing provider integration (Razorpay/Stripe) only posts `topup` rows via idempotent webhooks.
