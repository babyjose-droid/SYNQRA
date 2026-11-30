# ADR 0003 — Deterministic routing: hard filters, then weighted score
**Status:** Accepted · 2026-11-30

**Decision.** Router steps: classify intent (heuristic v0; small-model classifier later) → hard filters (enabled, key configured, tenant allowlist, minimum quality for the intent, context size, max cost) → `score = wq·quality + wf·fit + wr·reliability − wc·cost − wl·latency` → choose best, keep next as fallback → log rationale. Weights live in config and change only after offline evaluation.
**Consequences.** Cheaper eligible models win routine tasks, protecting margin; decisions are explainable to users and auditable.
