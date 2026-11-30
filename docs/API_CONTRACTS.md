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

## Endpoints (planned, from blueprint)
`POST /v1/tasks`, `GET /v1/tasks/{id}`, `POST /v1/tasks/{id}/approve`, `POST /v1/files/presign`, `POST /v1/knowledge-bases`, `POST /v1/knowledge-bases/{id}/query`, `POST /v1/billing/checkout`, `GET /v1/admin/providers`. Payment, task creation and tool execution will require `Idempotency-Key`.
