# SYNQRA — Threat Model (STRIDE, v0.1)

Scope: web client, API, database, object storage, provider egress, agent tools. Review every sprint; owners assigned before beta.

## Assets
Customer prompts, files and outputs · workspace knowledge bases · credentials and provider API keys · credit balances and billing records · audit logs · admin console.

## Trust boundaries
1. Browser/mobile ↔ API (internet). 2. API ↔ database/storage (private subnets). 3. API ↔ model/search providers (third-party egress). 4. Agent ↔ external tools (OAuth-scoped). 5. Retrieved content (web pages, uploaded files) ↔ model context — **untrusted input**.

## Threats and controls
| STRIDE | Threat | Control | Status |
|---|---|---|---|
| Spoofing | Stolen/forged session token | Short-lived JWT, HTTPS only, OIDC/Cognito + MFA for admins in prod | Dev JWT done; OIDC planned |
| Spoofing | Client claims another workspace | Workspace resolved from header **and verified against membership** on every request | Done + tested |
| Tampering | Client sends its own cost/credits/approval flags | Costs computed server-side from config; approval tokens server-issued | Done (costs); approvals with agents |
| Tampering | Ledger race / double spend | Single transaction per charge; `balance_after` recomputed; idempotency keys on payments/tasks | Transaction done; idempotency planned |
| Repudiation | Admin or agent denies an action | Append-only `audit_logs` with actor, action, resource | Table + auth events done |
| Info disclosure | Cross-tenant data leak (DB, S3, vectors) | `workspace_id` scoping in every query, PostgreSQL RLS (defence in depth), per-tenant S3 prefixes, ACL filter before vector ranking | Done: query scoping + cross-tenant tests; RLS forced on all tenant tables, pinned per transaction from the verified workspace; CI runs the suite on PostgreSQL as a non-superuser |
| Info disclosure | Prompt injection exfiltrates data via tools | Treat retrieved content as untrusted; tool allowlists; human approval before side effects; output checks | Design; with agents (Sprint 7) |
| Info disclosure | Provider keys leaked | Secrets Manager, never in source/logs; secret scanning in CI | Env-only in dev; gitleaks in CI |
| Info disclosure | Training on customer data | Off by default; explicit opt-in; provider terms checked | Policy |
| DoS | Prompt floods / cost spikes | Per-user/tenant/provider rate limits (Redis), per-task budget caps, timeouts, circuit breakers | Credit check + timeouts done; RL planned |
| DoS | Malicious uploads | Size/type limits, malware scanning, sandboxed extraction | Sprint 4 |
| Elevation | Member performs admin action | Role checks server-side; admin routes require `owner`/`admin` | Role model done |

## Release blockers
Automated cross-tenant tests; secret scan; dependency scan; admin MFA; prompt-injection tests for RAG/agents; DPDP Act legal review before real customer data.

## Phase 2 additions
| Threat | Mitigation |
|---|---|
| Integration token theft (DB dump, logs) | Slack/Google tokens encrypted with Fernet (`INTEGRATIONS_ENCRYPTION_KEY` in Secrets Manager); never returned by the API or logged; disconnect revokes at the provider |
| OAuth CSRF / callback replay into another workspace | `state` is a 10-minute signed token bound to provider, workspace and user; membership and owner/admin role re-checked at callback |
| Agent sends email or posts without consent | Actions run only after a person approves (params re-validated server-side, edits allowed); least scopes (`chat:write`, `gmail.send`); without a connection the message stays in the task output |
| Prompt injection steering a send | Recipient/channel are shown and editable at approval; the model never holds tokens; the action executor is fixed code |
| Spreadsheet formula injection in audit export | Cells starting with `= + - @` are prefixed with `'` |
| Duplicate task charges on client retry | Optional `Idempotency-Key` on task creation, unique per workspace |

## Phase 3 additions
| Threat | Mitigation |
|---|---|
| Over-broad access to a customer's Drive/OneDrive/Notion | Delegated read-only scopes; only items a member explicitly imports are copied; Notion limited to pages the user shares at consent |
| Path/URL injection via connector item IDs | Graph IDs must be `driveId!itemId` without `/`; Drive query strings escaped; IDs length-limited |
| Oversized or malicious imported files | Same pipeline as uploads: size cap enforced while streaming, type/content validation, malware scan |
| Connector token used across tenants | Tokens looked up by the server-verified workspace; sources are RLS tenant rows; cross-tenant tests |
| Analytics leaking customer content | Event names and properties allow-listed; no text, file names or emails; events are tenant rows |
| Log injection / spoofed trace IDs | Incoming `X-Request-Id` accepted only if it matches `[A-Za-z0-9._-]{8,64}` |
| Feedback containing secrets | UI warns users; feedback visible only to platform admins |
