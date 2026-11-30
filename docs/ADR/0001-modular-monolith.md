# ADR 0001 — Modular monolith first
**Status:** Accepted · 2026-11-30

**Context.** Small team, MVP in ~14 weeks, uncertain load profile.
**Decision.** One FastAPI service with clear internal packages (auth, tenancy, chat, routing, billing, providers, admin) plus separate async worker processes for long-running jobs (files, research, agents).
**Consequences.** Simple deploys and transactions; boundaries kept clean so routing, file extraction or agent execution can become separate ECS services when measured load or team ownership justifies it.
