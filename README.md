# SYNQRA

**Every AI. One Intelligence.** A multi-tenant, provider-neutral AI workspace: unified chat across models, intelligent routing, research, file intelligence, supervised agents, workspaces and credit-based billing.

> Working brand name, subject to trademark and domain clearance.

## Status

| Sprint | Scope | State |
|---|---|---|
| 0 | Architecture, ADRs, threat model, repo scaffold, CI | Done |
| 1–3 (first slice) | Sign-up → chat → provider adapter → router → SSE streaming → usage event → credit ledger → cost display | Done (mock providers by default) |
| 4+ | Files, research, RAG, agents, billing provider, mobile, AWS | Planned — see `docs/PRD.md` |

No cloud infrastructure is created by this repository yet. AWS provisioning (Terraform) waits for explicit approval.

## Repository layout

```
apps/api      Python FastAPI modular monolith (Pydantic, SQLAlchemy 2 async, Alembic)
apps/web      Next.js + TypeScript web client
docs          PRD, architecture, threat model, API contracts, data model, ADRs
infra         Infrastructure-as-code (placeholder until approved)
.github       CI: lint, type-check, tests, web build
```

## Quick start (local)

Requirements: Python 3.12+, Node 20+, Docker (optional, for PostgreSQL/Redis).

```bash
# 1. Infrastructure (PostgreSQL + pgvector, Redis)
docker compose up -d db redis

# 2. API
cd apps/api
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp ../../.env.example .env          # edit as needed
alembic upgrade head
uvicorn synqra_api.main:app --reload --port 8000

# 3. Web
cd ../web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

Open http://localhost:3000, sign up, and chat. With no provider keys set, the **mock provider** answers so the whole flow (routing, streaming, usage, credits) works offline.

To use real models, set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and/or `GEMINI_API_KEY` and enable the matching entries in `apps/api/config/models.yaml`. Verify current model IDs, pricing and data-processing terms with each provider first.

## Tests

```bash
cd apps/api && pytest          # unit + API tests (SQLite, mock providers)
ruff check . && mypy synqra_api
cd ../web && npm run typecheck && npm run build
```

## Engineering rules

See `docs/ARCHITECTURE.md` §Engineering rules. Highlights: tenant context is always server-derived; model IDs and prices live in config; secrets never in source; money and credits are computed with deterministic code; consequential agent actions require human approval.
