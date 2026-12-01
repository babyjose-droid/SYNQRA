# ADR 0009 — Integrations, transactional email and row-level security

**Status:** accepted (phase 2)

## Context
Agents could draft emails and Slack posts but never deliver them; invites relied on copy-paste links; tenant
isolation depended solely on application filters.

## Decision
- **Email**: one `send_email()` path. Every message is recorded in `email_outbox`; `EMAIL_BACKEND=ses` sends via
  SES v2 (domain identity + DKIM in Terraform). In dev the outbox is the inbox. Failure never breaks the request.
- **Integrations**: workspace-level OAuth for Slack (bot `chat:write`) and Google (`gmail.send` only). Tokens are
  Fernet-encrypted; state is a signed, short-lived token. Approved `post_message` / `send_email` actions deliver
  through the connection (Gmail attaches the task's deliverables, ≤20 MB); with no connection they fall back to the
  task output. Provider HTTP goes through one client with an injectable transport so tests never hit real APIs.
- **RLS**: forced policies keyed on a transaction-local setting, set from the server-verified workspace. Unbound
  sessions stay unrestricted so auth, webhooks and workers keep working; the policy is defence in depth, not the
  primary control.

## Consequences
- Rotating `INTEGRATIONS_ENCRYPTION_KEY` requires reconnecting integrations (MultiFernet can be added later).
- Gmail's restricted scope needs Google verification before external customers can connect.
- The app's DB role must not be a superuser or have BYPASSRLS; CI enforces this by running as `synqra_app`.
