# Replace the domains, certificate ARN and alert email with your own.
environment          = "staging"
region               = "ap-south-1"
az_count             = 2
single_nat_gateway   = true
app_domain           = "app.staging.synqra.ai"
email_domain         = "staging.synqra.ai"
api_domain           = "api.staging.synqra.ai"
certificate_arn      = "arn:aws:acm:ap-south-1:ACCOUNT_ID:certificate/REPLACE"
db_instance_class    = "db.t4g.medium"
db_multi_az          = false
api_desired_count    = 2
web_desired_count    = 1
worker_desired_count = 1
monthly_budget_usd   = 300
alert_email          = "you@example.com"

# Testing with Claude only until other provider keys are added.
model_providers = "anthropic"
