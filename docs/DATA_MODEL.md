# SYNQRA — Data Model

UUID primary keys, UTC `timestamptz`, foreign keys, indexes on `workspace_id` and `created_at`. Every tenant-owned row carries `workspace_id`, derived from authenticated membership.

## Implemented (migration `0001_initial`)
| Table | Key fields |
|---|---|
| `users` | id, email (unique, lower-cased), password_hash, display_name, status, created_at |
| `workspaces` | id, name, type (`personal`/`team`/`enterprise`), owner_user_id, plan_id, status, created_at |
| `workspace_members` | workspace_id, user_id (PK pair), role (`owner`/`admin`/`member`/`viewer`), joined_at |
| `tenant_settings` | workspace_id (PK), data_region, retention_days, allowed_providers (JSON), policy (JSON) |
| `conversations` | id, workspace_id, created_by, title, mode, created_at |
| `messages` | id, conversation_id, workspace_id, role, content, provider, model_id, input_tokens, output_tokens, created_at |
| `usage_events` | id, workspace_id, user_id, conversation_id, provider, model_id, intent, input_tokens, output_tokens, credits, latency_ms, outcome, created_at |
| `credit_ledger` | id, workspace_id, event_type (`grant`/`debit`/`topup`/`refund`), credits_delta, balance_after, reference_id, created_at |
| `audit_logs` | id, workspace_id, actor_id, action, resource_type, resource_id, metadata (JSON), created_at |

The **model registry** (providers, models, capabilities, prices) is configuration (`apps/api/config/models.yaml`) in this slice; it moves to `providers`/`models` tables when the admin console edits it.

## Added in migration `0002_files`
| Table | Key fields |
|---|---|
| `knowledge_bases` | id, workspace_id, name, visibility (`workspace`/`private`), created_by, embedding_model, status |
| `files` | id, workspace_id, knowledge_base_id, uploaded_by, filename, mime_type, size_bytes, checksum (sha256), storage_key, status, scan_status, error, page_count, chunk_count |
| `document_chunks` | id, workspace_id, knowledge_base_id, file_id, seq, location (page/sheet/slide), chunk_text, embedding (pgvector) |

## Added in migrations `0003_tasks` and `0004_billing`
| Table | Key fields |
|---|---|
| `tasks` | id, workspace_id, created_by, task_type, template, title, status, input_json, output_json, budget_cap, credits_used, error |
| `task_steps` | id, task_id, seq, agent_type, title, status, input_json, output_json, started_at, ended_at |
| `approvals` | id, task_id, step_id, action_type, payload_json, payload_hash, requested_by, decision, decided_by, decided_at |
| `research_sources` | id, task_id, n, title, url, snippet, retrieved_at |
| `feedback` | id, workspace_id, user_id, message_id, task_id, model_id, rating, reason |
| `assets` | id, workspace_id, created_by, kind, name, mime_type, storage_key, prompt, provider, size_bytes |
| `subscriptions` | id, workspace_id, plan_id, status, billing_provider, period_start, period_end |
| `payments` | id, workspace_id, kind, item_id, credits, amount (paise), currency, provider, provider_order_id (unique), provider_payment_id (unique), status, idempotency_key (unique per workspace) |
| `invites` | id, workspace_id, email, role, token_hash (sha256), invited_by, expires_at, accepted_at |
| `users.is_platform_admin`, `workspace_members.monthly_credit_cap` | new columns |

## Planned
`projects`, `tasks`, `task_steps`, `files`, `knowledge_bases`, `document_chunks (embedding vector)`, `subscriptions`, `approvals`, `feedback`.

## Isolation
- Application: every query filters by the server-verified `workspace_id`.
- Database: PostgreSQL RLS (`FORCE`) on every table with `workspace_id`. The API sets `app.workspace_id` with `set_config(..., true)` (transaction-local, so pooled connections can't leak it) once the workspace is verified, and re-applies it on every new transaction. Unbound work (auth, webhooks, workers before loading a task, platform admin) is unrestricted at the DB layer and relies on explicit filters. `tests/test_rls.py` fails if a new tenant table has no policy.
- New tables (0005): `email_outbox` (every email sent or stored), `integrations` (encrypted OAuth tokens per workspace/provider); `tasks.idempotency_key`.
- Storage: S3 prefix `env/tenant/<workspace_id>/…`; vector search filters by workspace and ACL before ranking.
- High-volume `usage_events` and `audit_logs` to be partitioned by month when needed.
