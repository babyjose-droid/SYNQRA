# Pilot onboarding and product KPIs

## What a new user sees
- **Get started checklist** on an empty chat: ask a question → upload a file (or load the fictional sample plan) →
  run a research task; team owners/admins also see invite a teammate → connect Slack or Gmail. Progress is computed
  from real data, so it can't drift. Users can hide it.
- **Send feedback** in the sidebar (web) and the Me tab (mobile): idea / bug / praise / other, with the page it came from.
- Platform admins see **Admin → Platform — pilot KPIs** and all feedback.

## Events (server-side unless noted)
`signup`, `chat_completed`, `file_ready`, `task_created`, `task_completed`, `invite_sent`, `invite_accepted`,
`integration_connected`, `payment_captured`, `sample_loaded`. Client events (allow-listed): `onboarding_viewed`,
`onboarding_dismissed`, `onboarding_step_clicked`, `feedback_opened`. Events store only allow-listed properties
(step, task type, provider, plan, kind, intent) — never message text, file names or emails. They are tenant rows
under row-level security and follow workspace deletion.

## KPI definitions (`GET /v1/admin/platform/kpis?days=30`)
| KPI | Definition |
|---|---|
| Sign-ups | `signup` events in the window |
| Activation | share of those sign-ups whose first `chat_completed` or `task_completed` came within 7 days of signing up |
| WAU / MAU | distinct users with a value event in the last 7 / 30 days; stickiness = WAU ÷ MAU |
| D7 retention | of users who signed up 7–14 days ago, the share with a value event on days 7–14 after sign-up |
| Paid workspaces | active workspaces on a non-free plan |
| Funnel | distinct users per milestone event in the window |

## Pilot playbook (suggested)
1. Invite 5–10 pilot teams; create their workspaces and send invites from **Team**.
2. Week 1: watch activation and the funnel; read every feedback note; fix the top blocker each week.
3. Weekly: review D7 retention, model latency/errors (CloudWatch dashboard) and credit burn per workspace.
4. Exit criteria for wider beta (to agree with the team): activation ≥ 60%, D7 retention ≥ 35%, no open P1 bugs.

## API contract
`docs/openapi.json` is generated from the code (`python -m synqra_api.cli openapi > docs/openapi.json`); a test fails
if it is out of date, so client teams can rely on it. Interactive docs are served at `/docs` outside production.
