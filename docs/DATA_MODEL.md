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

## Planned (from blueprint §10)
`projects`, `tasks`, `task_steps`, `files`, `knowledge_bases`, `document_chunks (embedding vector)`, `subscriptions`, `approvals`, `feedback`.

## Isolation
- Application: every query filters by the server-verified `workspace_id`.
- Database (planned): PostgreSQL RLS using `SET LOCAL app.workspace_id`, with pool-reset tests.
- Storage: S3 prefix `env/tenant/<workspace_id>/…`; vector search filters by workspace and ACL before ranking.
- High-volume `usage_events` and `audit_logs` to be partitioned by month when needed.
