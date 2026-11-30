# ADR 0006 — Server-Sent Events for streaming
**Status:** Accepted · 2026-11-30
**Decision.** Chat streams over SSE with typed events (`route`, `token`, `usage`, `done`, `error`). WebSockets only if bidirectional real-time interaction is needed.
**Consequences.** Works through CloudFront/ALB, simple clients on web and Flutter.
