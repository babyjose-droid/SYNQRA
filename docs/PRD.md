# SYNQRA — Product Requirements (v1.0)

Source: *Unified AI Platform Product Blueprint* (30 Nov 2026) and *SYNQRA Brand Identity Guidelines*.

## 1. Problem
People and businesses use several disconnected AI tools. Each has its own context, limits and billing; choosing a model is hard; teams cannot govern spend, data or AI actions.

## 2. Product thesis
- One account and workspace for multiple authorised AI providers and tools.
- **Simple** mode (automatic routing), **Expert** mode (choose/compare models), **Agent** mode (bounded multi-step work with approvals).
- Usage-based economics with transparent credits and per-task cost visibility.
- Shared multi-tenant foundation with business modules and tenant knowledge.

The defensible value is the orchestration layer — routing, context, agents, evaluation and spend control — not model access.

## 3. Users
| Segment | Jobs to be done |
|---|---|
| Individuals / students | Ask, summarise, learn, create |
| Professionals / creators | Research, writing, analysis, content |
| SMEs | Marketing, proposals, support drafts, internal knowledge |
| Enterprises | Knowledge search, document workflows, team agents, integrations |
| Industry workspaces (later) | NBFC, clinic, professional-services templates |

## 4. MVP scope
| Module | MVP | Post-MVP |
|---|---|---|
| AI Chat | Streaming chat, model selector, history, regenerate, feedback | Voice, shared chats |
| Auto Router | Task classification, capability/cost/latency selection, fallback | Evaluation-driven dynamic routing |
| Research | Search connector, sources, synthesis, citations | Multi-step plans, scheduled research |
| File Intelligence | PDF/DOCX/XLSX/CSV/TXT upload, extraction, Q&A | OCR, audio/video |
| Creation Studio | Image generation where available; document/slide export | Video, voice, brand kits |
| Agent Workflows | Bounded templates, tool permissions, approval pauses | Marketplace, visual builder |
| Knowledge Base | Collections, embeddings, retrieval with citations | SharePoint/Drive/Confluence connectors |
| Workspace & Admin | Personal/team workspaces, roles, quotas, usage dashboard | SAML/SCIM, policy engine |
| Billing & Credits | Plans, ledger, top-ups, payment integration | Annual contracts, resellers |

**Non-goals for MVP:** training a foundation model; unrestricted autonomous computer use; every provider at launch; unlimited usage; regulated credit decisions; full CRM/ERP/LOS replacement.

## 5. Delivery slices
| Sprint | Deliverable | Status |
|---|---|---|
| 0 | Architecture, ADRs, threat model, scaffold, CI | ✅ |
| 1 | Auth, users, workspaces, roles, migrations | ✅ (dev auth; Cognito/OIDC in Sprint 8 hardening) |
| 2 | Provider interface, 3 adapters + mock, unified SSE chat, history | ✅ |
| 3 | Usage events, cost estimation, credit ledger, limits | ✅ (admin provider config: next) |
| 4 | S3 uploads, scanning, extraction, file Q&A | ⏳ |
| 5 | Research connector, citations, export | ⏳ |
| 6 | Router evaluation harness, model comparison, fallback hardening | ⏳ (basic router + fallback done) |
| 7 | LangGraph agents, checkpoints, approvals, audit | ⏳ |
| 8 | Subscriptions, team UI, mobile core journeys | ⏳ |
| 9 | AWS staging, load/security tests, runbooks, beta | ⏳ — requires approval |

## 6. Plans (indicative, INR)
Free ₹0 · Starter ₹299 · Pro ₹799 · Power ₹1,499 · Team ₹4,999+ · Enterprise custom. Validate with cohort usage; initial gross-margin target 60–70% before fixed overhead.

## 7. KPIs
Activation (first successful task), engagement (WAU, tasks/user, retention), quality (success rate, rating, citation correctness, regeneration), performance (TTFT, p95), economics (AI cost/task, margin by plan), trust (incidents, isolation tests, deletion SLA).

## 8. Acceptance criteria (slice)
- A new user can sign up, receives a personal workspace with Free credits, and can chat.
- Each assistant reply streams via SSE, names the provider/model and routing reason, and reports tokens and credits used.
- The credit ledger reconciles with usage events; a request that cannot be afforded is refused with `insufficient_credits` before any provider call.
- A user cannot read or write another workspace's data (tested).
- Model IDs, prices and capabilities come from config, not code.
