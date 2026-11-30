# ADR 0008 — Own bounded agent engine instead of LangGraph (for now)
**Status:** Accepted · 2026-11-30

**Context.** The blueprint suggests LangGraph for stateful, checkpointed agents. Our MVP workflows are linear templates with typed steps, budget caps and approval gates.

**Decision.** A small engine (`synqra_api/agents/runner.py`) persists every step in `task_steps`, approvals in `approvals`, and resumes from the last completed step after pause, approval or restart. Templates live in `config/agents.yaml`. Tools are allow-listed; anything with external side effects is an `action` step that always waits for a human decision, and approved parameters are re-validated server-side. Arithmetic is done by a safe AST calculator, never by the model. Retrieved content is wrapped as untrusted data.

**Consequences.** Fewer dependencies and full control over audit and billing. Revisit LangGraph when we need branching graphs, parallel sub-agents or a visual workflow builder.
