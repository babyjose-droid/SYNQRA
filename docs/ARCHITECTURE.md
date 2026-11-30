# SYNQRA — Architecture

## Overview
A **modular monolith** (Python FastAPI) with independently scalable async workers, behind CloudFront/WAF and an ALB on AWS Mumbai (ap-south-1). Web is Next.js; mobile is Flutter later, both on the same versioned API.

```
WEB (Next.js)                 MOBILE (Flutter, later)
      └──────────── HTTPS ───────────┘
                 CloudFront + WAF
                       │
                 ALB (public subnets)
                       │
      ECS Fargate — synqra_api (private subnets)
      ┌──────────────────────────────────────────┐
      │ auth · tenancy · chat · routing · billing│
      │ providers (adapters) · admin · audit     │
      └──────────────────────────────────────────┘
        │            │           │           │
   RDS Postgres   ElastiCache    S3      SQS/EventBridge
   + pgvector     (cache, RL)  (files)   (async jobs; workers)
                       │
        Controlled egress → OpenAI · Anthropic · Google · Search · Image · Speech
```

## Code layout (`apps/api/synqra_api`)
| Package | Responsibility |
|---|---|
| `config.py` | Settings from environment (12-factor). Secrets via env in dev, AWS Secrets Manager refs in prod. |
| `db.py`, `models.py` | SQLAlchemy 2 async engine/session; ORM models (UUID PKs, UTC timestamps, `workspace_id` on tenant rows). |
| `security.py`, `deps.py` | Password hashing, JWT issue/verify (dev auth), `CurrentContext` = user + server-verified workspace membership. |
| `providers/` | `ModelProvider` protocol, adapters (mock, Anthropic, OpenAI, Gemini), registry loaded from `config/models.yaml`. |
| `routing/` | Intent classification, hard filters, scoring, rationale. Deterministic and unit-tested. |
| `billing/` | Credit pricing (Decimal), ledger posting, affordability checks. |
| `routes/` | HTTP routers: `auth`, `workspaces`, `chat`, `usage`, `models`, `health`. |

Boundaries are enforced by import direction: `routes → services (routing, billing, providers) → models/db`. Providers never import routes or billing.

## Request flow — chat (`POST /v1/chat/completions`, SSE)
1. Authenticate (Bearer JWT) and resolve workspace from `X-Workspace-Id`, **verified against membership** (never trusted alone).
2. Load or create the conversation in that workspace; append the user message.
3. Router: classify intent → filter registry (enabled, provider key present, tenant allowlist, min quality, context size) → score → choose primary + fallback; record rationale.
4. Estimate credits; refuse with `402 insufficient_credits` if the balance cannot cover the estimate.
5. Stream tokens from the provider adapter as SSE events: `route`, `token`*, `usage`, `done` (or `error`). On a retryable provider error **before the first token**, fall back to the next eligible model.
6. Persist the assistant message, a `usage_events` row (provider, model, tokens, credits, latency) and a `credit_ledger` debit with `balance_after`, in one transaction.

## Data
PostgreSQL 16 + pgvector (RDS). SQLite is used only for automated tests. See `DATA_MODEL.md`. Redis is cache/rate-limit only — never a source of truth.

## Environments
Local (Docker Compose, mock providers) → Dev → Staging (synthetic data) → Production (Multi-AZ). See blueprint §13 for sizing. **No infrastructure is provisioned until approved.**

## Engineering rules
1. Small vertical slices; each with tests and updated docs.
2. Migrations via Alembic; never silent schema changes.
3. Mock providers in automated tests; live API tests are opt-in and budget-capped.
4. Model IDs, prices, quotas and capabilities live in config.
5. No API keys or provider prices hard-coded; secrets in Secrets Manager.
6. Never trust tenant IDs, roles, costs or approval flags sent by the client.
7. No chain-of-thought exposure; store concise execution summaries.
8. Deterministic code for calculations and billing (`Decimal`, integer credits).
9. Feature flags for unfinished or risky capabilities.
10. No production deploys or destructive commands without explicit approval.
11. Extract services only with measured justification.
