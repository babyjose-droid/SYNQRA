# ADR 0002 — Provider-neutral adapter interface and config-driven registry
**Status:** Accepted · 2026-11-30

**Context.** Provider APIs, model names and prices change often. We must not depend on one vendor.
**Decision.** Every provider implements the `ModelProvider` protocol (`list_models`, `generate`, `stream`; `embed`/`moderate` later). Model IDs, capabilities, quality scores and prices live in `config/models.yaml`. Adapters call official HTTP APIs only. LiteLLM may be evaluated later as a transport, but registry, policy, accounting and audit stay ours.
**Consequences.** Adding a model is a config change plus evaluation. A mock provider makes the full product work offline and in CI.
