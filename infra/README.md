# SYNQRA infrastructure (AWS, Terraform)

Everything here is **code only**. Nothing has been applied. You (or your DevOps lead) run it, in this order, after reviewing the plan output.

## What gets created (per environment)
| Area | Resources |
|---|---|
| Network | VPC across 2–3 AZs (ap-south-1); public subnets (ALB only), private subnets (ECS tasks, NAT egress), data subnets (no internet route); S3 gateway endpoint |
| Edge | Application Load Balancer (TLS 1.3 policy, HTTP→HTTPS redirect, 300 s idle for streaming), AWS WAF (AWS managed common + known-bad-inputs rules, 2,000 req/5 min per-IP limit), optional Route 53 records |
| Compute | ECS Fargate cluster: `api` (autoscaling on CPU), `worker` (SQS jobs + ClamAV sidecar for malware scanning), `web` (Next.js), one-off `migrate` task |
| Data | RDS PostgreSQL 16 (encrypted, forced SSL, RDS-managed password, backups; Multi-AZ in prod) with pgvector; ElastiCache Valkey (TLS, encrypted); S3 files bucket (private, SSE-KMS, versioned, TLS-only); SQS jobs queue + dead-letter queue |
| Security | One KMS key (rotation on), Secrets Manager secret for app keys, least-privilege task roles, GitHub OIDC deploy role scoped to `repo:babyjose-droid/SYNQRA:environment:<env>` |
| Operations | JSON logs with request IDs, CloudWatch dashboard (latency, errors, model latency, jobs, DB) from app metrics (Embedded Metric Format), CloudWatch logs (30 days), alarms (5xx, app errors, model-provider errors and circuit-breaker trips, job failures, p95 latency, queue age, DLQ, DB CPU/storage); API deployments roll back automatically if the 5xx alarms fire mid-deploy → SNS email, AWS Budget alerts at 50/80/100%, EventBridge Scheduler for nightly retention sweep and plan renewals |

Approximate dev cost is dominated by NAT gateway, RDS and ALB; model-provider API costs are separate and usually larger. Use the AWS Pricing Calculator with your own numbers — this README is not a quote.

## One-time setup
1. **AWS account** with admin access for the person running Terraform. Enable MFA.
2. **Terraform state bucket** (versioned, encrypted) in ap-south-1. Put its name in `terraform/envs/dev.backend.hcl`.
3. **TLS certificate** in ACM (ap-south-1) covering your app and API hostnames, e.g. `app.dev.synqra.ai` and `api.dev.synqra.ai`. Put the ARN in `envs/dev.tfvars`.
4. Edit `envs/dev.tfvars`: domains, email domain, alert email, budget.
5. **Activate the `Environment` cost-allocation tag** in Billing so the budget filter works.

## Create the dev environment
```bash
cd infra/terraform
terraform init -backend-config=envs/dev.backend.hcl
terraform plan  -var-file=envs/dev.tfvars -out=dev.plan     # review carefully
terraform apply dev.plan
terraform output
```
Confirm the SNS email subscription you receive.

## Add your keys (never in git or Terraform)
In **Secrets Manager → `synqra-dev/app`**, edit the JSON and fill in what you have:
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, and for integrations `INTEGRATIONS_ENCRYPTION_KEY` (generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and for document connectors `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET`. Leave a key as an empty string if you don't have it yet — that feature simply shows as unavailable. `JWT_SECRET` is generated for you. Then, in `apps/api/config/models.yaml`, set the current model IDs and enable the providers you added (verify IDs, prices and data-processing terms with each provider first).

## Deploy the application
1. In GitHub → Settings → Environments, create `dev` (add yourself as a required reviewer) and set these **variables** from `terraform output`:
   `AWS_DEPLOY_ROLE_ARN`, `AWS_REGION` (ap-south-1), `API_DOMAIN`, `ECR_API`, `ECR_WEB`, `ECS_CLUSTER`, `PRIVATE_SUBNETS`, `APP_SECURITY_GROUP`.
2. Point DNS for the app and API hostnames at `alb_dns_name` (or set `route53_zone_id`).
3. Actions → **Deploy** → Run workflow → `dev`. It builds both images, runs database migrations, rolls out api/worker/web and smoke-tests `/health`.
4. Make yourself a platform admin: run the `migrate` task definition once with command override `python -m synqra_api.cli make-admin you@example.com`.
5. **Email (SES)**: if `route53_zone_id` is empty, add the `ses_dkim_records` CNAMEs from `terraform output` to DNS. New SES accounts are in the sandbox (can only email verified addresses): request production access in the SES console before inviting real users. Until then invites still work via the copyable link.
6. **Slack app** (api.slack.com/apps): bot scopes `chat:write`, `chat:write.public`; redirect URL `https://<api-domain>/v1/integrations/slack/callback`.
7. **Google (Gmail)**: in Google Cloud, create an OAuth web client with redirect URI `https://<api-domain>/v1/integrations/google/callback` and scope `gmail.send`. Gmail send is a restricted scope: Google verification is needed before customers outside your organisation can connect.
8. **Google Drive** uses the same Google OAuth client: add redirect URI `https://<api-domain>/v1/integrations/gdrive/callback` and the `drive.readonly` scope. It is a restricted scope: Google requires verification (and a security assessment) before external customers can connect.
9. **Microsoft (OneDrive & SharePoint)**: register an app in Microsoft Entra ID (multi-tenant + personal accounts), redirect URI `https://<api-domain>/v1/integrations/microsoft/callback`, delegated permissions `User.Read`, `Files.Read.All`, `Sites.Read.All`, `offline_access`. Many company tenants require an admin to consent once.
10. **Notion**: create a public integration (read content only), redirect URI `https://<api-domain>/v1/integrations/notion/callback`.
11. Razorpay: add a webhook to `https://<api-domain>/v1/billing/webhooks/razorpay` for `payment.captured` with the same secret you stored.

## Environments
`envs/dev.tfvars`, `envs/staging.tfvars` (2 API tasks, mirrors prod topology at lower size) and `envs/prod.tfvars`, each with its own state file. Recommended flow: dev → staging (load test, see `loadtest/README.md`) → prod.

## Checking real providers
Actions → **Live provider smoke test** sends one tiny prompt (≤16 output tokens) to each enabled model using the environment's secrets — a few paise per run. Run it after adding or rotating keys or changing model IDs. Readiness: `GET /health/ready` (database + cache; lists providers in cool-down).

## Runbooks
| Situation | What to do |
|---|---|
| **Provider outage** | The router falls back automatically. To force it off: set `enabled: false` for that model in `models.yaml` and redeploy, or restrict providers per workspace in Admin → Policies. |
| **Cost spike** | Check the budget alert and Admin → usage by model/member. Lower plan limits or per-member caps; disable expensive models; pause the worker service (`desired count 0`) to stop agent runs. |
| **Suspected key compromise** | Rotate the key at the provider, update `synqra-<env>/app` in Secrets Manager, then force a new deployment of api and worker. Review CloudTrail and the audit log. |
| **Jobs stuck / DLQ alarm** | Inspect DLQ messages; fix the cause; redrive from the DLQ in the SQS console. Failed tasks show their error in the app. |
| **Data deletion request** | The user can delete from Settings; operators can do the same via `POST /v1/me/delete` on their behalf after identity verification. Backups expire per the RDS retention window. |
| **Tenant data exposure suspected** | Disable the affected workspace (Admin platform → suspend), preserve logs, run the cross-tenant test suite, notify per the incident response plan and DPDP Act obligations. |
| **Integration token leak suspected** | Rotate `INTEGRATIONS_ENCRYPTION_KEY` only after workspaces reconnect (old tokens become unreadable); revoke the Slack/Google app grants at the provider; review `integration.*` and `action.*` audit events. |
| **Database restore** | Restore the RDS snapshot to a new instance, point `DB_HOST` at it via the task definition, run migrations, verify, then switch traffic. Rehearse this before launch. |

## Before production
Separate prod account or at least separate state; `envs/prod.tfvars` (3 AZs, Multi-AZ RDS, NAT per AZ, deletion protection); load test at forecast peak; independent security review and cross-tenant penetration test; DPDP Act legal review; Cognito/OIDC sign-in with admin MFA (ADR 0005); SES production access. Row-level security is enforced for the application user: confirm `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user` returns `f, f` for the role the API connects as (move the API to a dedicated non-owner role before launch).
