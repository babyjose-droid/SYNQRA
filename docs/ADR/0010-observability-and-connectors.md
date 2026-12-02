# ADR 0010 — Observability, pilot analytics and document connectors

**Status:** accepted (phase 3)

## Observability
- JSON logs to stdout with `request_id` and `workspace_id`; CloudWatch Logs Insights is the query tool.
- Metrics via CloudWatch **Embedded Metric Format** (log lines CloudWatch converts to metrics): no agent, no API
  calls, no extra cost per call. Dimensions are low-cardinality only (route template, provider, model, job).
- A per-process **circuit breaker** removes a provider from routing for 30 s after 5 retryable failures within
  60 s; the router already falls back, the breaker stops users waiting on a dead provider. Shared state (Redis) was
  rejected for now: per-task learning is fast enough and has no extra failure mode.
- `/health` stays dependency-free (ALB liveness); `/health/ready` checks DB and cache for deploys and alarms.
- ECS deployments roll back on the deployment circuit breaker **and** on 5xx alarms during rollout.

## Pilot analytics
- Server-side `product_events` are the source of truth (client events allow-listed, properties allow-listed, no
  content). KPIs are computed on read from these events; at pilot scale this is cheap and avoids an analytics
  vendor receiving customer data. Revisit (warehouse/export) beyond ~1M events/month.

## Document connectors
- One OAuth framework for all apps; tokens encrypted at rest; delegated **read-only** scopes.
- Imported documents become ordinary workspace files (same validation, malware scan, extraction, RLS, retention).
  Re-sync replaces content **in place** so file IDs, attachments and citations stay valid.
- Nightly `connectors.sync` checks each source's modified time (one metadata call) and re-imports only changes.
- Google Docs/Sheets/Slides export to Office formats; Notion pages convert to Markdown; Microsoft item IDs encode
  `driveId!itemId` and are validated before use in Graph URLs.
- Limits: 50 items per import, 500 synced sources per workspace (config), upload size cap enforced while streaming.
