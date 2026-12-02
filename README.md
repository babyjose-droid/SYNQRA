# SYNQRA

**Every AI. One Intelligence.** A multi-tenant, provider-neutral AI workspace: unified chat across models, intelligent routing, research, file intelligence, supervised agents, workspaces and credit-based billing.

> Working brand name, subject to trademark and domain clearance.

## Status
All blueprint modules are implemented and tested with mock providers; nothing is deployed yet.

| Module | API | Web | Mobile |
|---|---|---|---|
| Auth, workspaces, tenancy | ✅ | ✅ | ✅ sign-in |
| Unified chat, routing, fallback, SSE, credits | ✅ | ✅ Simple/Expert | ✅ |
| Model comparison, feedback, offline evals | ✅ | ✅ | — |
| Files + knowledge bases (RAG with citations) | ✅ | ✅ | planned |
| Research with citations | ✅ | ✅ | ✅ |
| Agents with approvals | ✅ | ✅ | ✅ approve/reject |
| Studio (images, DOCX/PPTX/XLSX/PDF) | ✅ | ✅ | — |
| Billing (plans, top-ups, Razorpay), teams, admin | ✅ | ✅ | usage only |
| Data export / account deletion, retention | ✅ | ✅ | — |
| AWS infrastructure (Terraform) + deploy workflow | ✅ code | — | — |

**Waiting on you:** provider API keys, Razorpay keys, an AWS account and domain, then `infra/README.md`.

## Repository layout

```
apps/api      Python FastAPI modular monolith (Pydantic, SQLAlchemy 2 async, Alembic)
apps/web      Next.js + TypeScript web client
apps/mobile   Flutter Android/iOS client
docs          PRD, architecture, threat model, API contracts, data model, ADRs
infra         Terraform for AWS (not applied) + runbooks
.github       CI (API, web, mobile, Terraform, secret scan) and a manual Deploy workflow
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

### Testing with Claude (current setup)
1. Create an API key in the Anthropic Console (console.anthropic.com). Set a monthly spend limit there for testing.
2. Put it **only** in places that stay private — never in chat, issues or commits:
   - local: in `apps/api/.env` add `ANTHROPIC_API_KEY=...`, `MODEL_PROVIDERS=anthropic` and `MAX_OUTPUT_TOKENS=512`;
   - GitHub: Settings → Environments → `dev` → secret `ANTHROPIC_API_KEY`, then run **Actions → Live provider smoke test**;
   - AWS (later): the `ANTHROPIC_API_KEY` field of the app secret in Secrets Manager (`model_providers = "anthropic"` is already set for dev/staging).
3. With `MODEL_PROVIDERS=anthropic`, every request is routed across Claude Opus, Sonnet and Haiku (by task and cost), with automatic fallback between them; the mock models are hidden.
4. File search uses the built-in mock embeddings until an OpenAI or Gemini key is added (answers still cite your files; ranking improves with real embeddings).

## Tests

```bash
cd apps/api && pytest          # unit + API tests (SQLite, mock providers)
ruff check . && mypy synqra_api
cd ../web && npm run typecheck && npm run build
```

## Engineering rules

See `docs/ARCHITECTURE.md` §Engineering rules. Highlights: tenant context is always server-derived; model IDs and prices live in config; secrets never in source; money and credits are computed with deterministic code; consequential agent actions require human approval.
