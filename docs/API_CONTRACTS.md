# SYNQRA — API Contracts (v1)

Base path `/v1`. JSON unless noted. OpenAPI is generated at `/openapi.json` (Swagger UI at `/docs` in non-production).

## Conventions
- **Auth:** `Authorization: Bearer <access_token>`.
- **Tenant:** `X-Workspace-Id: <uuid>` — verified against the caller's membership; omitted ⇒ the caller's personal workspace.
- **Errors:** `{"error": {"code": "stable_code", "message": "human text"}}`. Never raw provider errors or stack traces.
- **Streaming:** Server-Sent Events (`text/event-stream`).

| Code | HTTP | Meaning |
|---|---|---|
| `invalid_credentials` | 401 | Wrong email/password |
| `unauthorized` | 401 | Missing/invalid token |
| `forbidden_workspace` | 403 | Not a member of the workspace |
| `not_found` | 404 | Resource missing or not in this workspace |
| `email_taken` | 409 | Sign-up with an existing email |
| `insufficient_credits` | 402 | Balance below the task estimate |
| `no_eligible_model` | 422 | No enabled model meets the task's filters |
| `provider_error` | 502 | All eligible providers failed |
| `rate_limited` | 429 | Too many requests |
| `unsupported_file` | 415 | File type/content not allowed |
| `file_too_large` | 413 | Over the upload limit |
| `forbidden_role` | 403 | Role does not allow the action |

## Endpoints (implemented)
| Method & path | Purpose | Body / params |
|---|---|---|
| `GET /health` | Liveness | — |
| `POST /v1/auth/signup` | Create user + personal workspace + Free credits | `email, password, display_name` |
| `POST /v1/auth/login` | Issue access token | `email, password` |
| `GET /v1/me` | Current user + workspaces | — |
| `GET /v1/workspaces` | Workspaces the caller belongs to | — |
| `GET /v1/models` | Enabled models (no secrets) | — |
| `POST /v1/chat/completions` | Unified chat, SSE stream | `conversation_id?, message, mode (simple/expert), model_preference?, knowledge_base_ids?, file_ids?` |
| `GET /v1/conversations` | List conversations in workspace | — |
| `GET /v1/conversations/{id}/messages` | Messages of a conversation | — |
| `GET /v1/usage` | Balance + recent usage + ledger | — |
| `POST /v1/files` | Upload (multipart `file`, optional `knowledge_base_id`); validated, scanned, extracted, indexed in the background | ≤ 25 MB; PDF, DOCX, XLSX, PPTX, CSV, TXT, MD |
| `GET /v1/files`, `GET /v1/files/{id}`, `DELETE /v1/files/{id}` | List, status, delete (removes object + chunks) | — |
| `GET/POST /v1/knowledge-bases` | List (auto-creates "Workspace files") / create | `name, visibility` |
| `POST /v1/knowledge-bases/{id}/query` | Retrieval with locations and scores | `query, top_k, file_ids?` |

### SSE events for `/v1/chat/completions`
```
event: citations data: {"sources":[{"n","file_id","filename","location"}]}   (only when documents are used)
event: route   data: {"conversation_id","model_id","provider","intent","reason","estimated_credits","fallback_model_id"}
event: token   data: {"text": "..."}
event: usage   data: {"input_tokens","output_tokens","credits","balance_after","latency_ms"}
event: done    data: {"message_id"}
event: error   data: {"code","message"}
```

## Endpoints added in the platform build
| Area | Endpoints |
|---|---|
| Tasks (research, agents) | `POST /v1/tasks` (`task_type: research|agent`, `input`, `budget_cap`), `GET /v1/tasks`, `GET /v1/tasks/{id}` (steps, sources, approvals, output), `POST /v1/tasks/{id}/pause|resume|cancel`, `POST /v1/tasks/{id}/approve` (`approval_id, approved, edited_parameters?`), `GET /v1/tasks/{id}/export?format=md|docx|pdf|pptx|xlsx`, `GET /v1/tasks/{id}/artifacts/{name}` |
| Expert mode | `POST /v1/chat/compare` (`message, model_ids[2..3]`), `POST /v1/feedback` (`rating, message_id?|task_id?, reason?`) |
| Studio | `POST /v1/studio/export`, `GET /v1/studio/image-models`, `POST /v1/studio/images`, `GET /v1/studio/assets`, `GET /v1/studio/assets/{id}/content` |
| Billing | `GET /v1/billing/plans`, `GET /v1/billing/subscription`, `POST /v1/billing/checkout` (**`Idempotency-Key` required**), `POST /v1/billing/webhooks/razorpay` (HMAC-verified, idempotent), `POST /v1/billing/mock/complete/{order_id}` (dev only) |
| Teams | `POST /v1/workspaces`, `GET /v1/workspace/members`, `PATCH/DELETE /v1/workspace/members/{user_id}`, `POST /v1/workspace/invites`, `POST /v1/invites/accept` |
| Admin (workspace) | `GET /v1/admin/workspace/usage`, `GET /v1/admin/workspace/audit`, `GET/PATCH /v1/admin/workspace/settings` |
| Admin (platform) | `GET /v1/admin/platform/providers`, `GET /v1/admin/platform/tenants` (platform admins only) |
| Phase 2 | `POST /v1/tasks` accepts an optional `Idempotency-Key` (a retry returns the original task with 200); `GET /v1/admin/workspace/audit.csv?days=90`; `GET /v1/admin/platform/outbox`; integrations: `GET /v1/integrations`, `POST /v1/integrations/{slack|google}/connect` → `{authorize_url}`, `GET /v1/integrations/{provider}/callback` (browser redirect, signed state), `DELETE /v1/integrations/{provider}`; invites return `email_status` and `accept_url` only when the email was not sent |
| Phase 3 | `GET /health/ready`; every response carries `X-Request-Id`; `GET /v1/onboarding`, `POST /v1/onboarding/sample`, `POST /v1/events` (allow-listed), `POST /v1/feedback/product`; `GET /v1/admin/platform/kpis`, `GET /v1/admin/platform/feedback`; connectors: `GET /v1/connectors/{gdrive|microsoft|notion}/browse?folder=&q=`, `POST /v1/connectors/{provider}/import` (`items[≤50]`, `knowledge_base_id?`), `GET /v1/connectors/sources`, `POST /v1/connectors/sources/{id}/sync`, `DELETE /v1/connectors/sources/{id}?delete_file=true`; integrations also accept `gdrive`, `microsoft`, `notion`. **The full machine-readable contract is `docs/openapi.json`.** |
| Account (DPDP) | `GET /v1/me/export`, `POST /v1/me/delete` (`email, password, confirm: "DELETE"`) |

Additional error codes: `plan_upgrade_required` (403), `member_cap_reached` (402), `seat_limit` (402), `last_owner` (409), `invalid_signature` (400), `task_finished`/`invalid_state`/`already_decided` (409).

## Endpoints (planned)
`POST /v1/files/presign`, `POST /v1/knowledge-bases/{id}/query`.
