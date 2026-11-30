# ADR 0007 — Background jobs, object storage and vector search
**Status:** Accepted · 2026-11-30

**Jobs.** `synqra_api.jobs` registers handlers by kind. `JOB_MODE=inline` runs immediately (tests), `local` uses in-process asyncio tasks (dev), `sqs` sends to Amazon SQS and the `synqra_api.worker` ECS service long-polls and runs them (DLQ configured in infra). Handlers are idempotent and record their own failure state.

**Storage.** `storage.Storage` with `LocalStorage` (dev) and `S3Storage` (private bucket, SSE-KMS). Keys are prefixed `ws/<workspace_id>/<file_id>/`.

**Vectors.** `document_chunks.embedding` is a pgvector `vector` column on PostgreSQL (a JSON column under SQLite for tests). Retrieval filters by workspace, knowledge base and visibility *before* ranking by cosine distance. Each knowledge base records its embedding model; queries embed with that model. Add an HNSW index per embedding dimension once a tenant exceeds ~100k chunks.

**Scanning.** ClamAV (`clamd`) in AWS; a built-in signature check (EICAR, executables) is a fallback only.
