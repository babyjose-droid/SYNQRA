variable "environment" {
  description = "dev | staging | prod"
  type        = string
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "az_count" {
  description = "Availability zones (2 for dev, 3 for prod)"
  type        = number
  default     = 2
}

variable "single_nat_gateway" {
  description = "One NAT gateway (cheaper, dev) instead of one per AZ (prod)"
  type        = bool
  default     = true
}

variable "app_domain" {
  description = "Web app hostname, e.g. app.synqra.ai"
  type        = string
}

variable "api_domain" {
  description = "API hostname, e.g. api.synqra.ai"
  type        = string
}

variable "model_providers" {
  description = "Limit routing to these providers, comma-separated (e.g. \"anthropic\" while testing with Claude only). Empty = all with keys."
  type        = string
  default     = ""
}

variable "email_domain" {
  description = "Domain verified in SES for transactional email (no-reply@<domain>), e.g. synqra.ai"
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate in this region covering app_domain and api_domain"
  type        = string
}

variable "route53_zone_id" {
  description = "Optional hosted zone for DNS records (leave empty to manage DNS elsewhere)"
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Initial container image tag; deployments update services through CI"
  type        = string
  default     = "latest"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage" {
  type    = number
  default = 100
}

variable "db_multi_az" {
  type    = bool
  default = false
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "api_desired_count" {
  type    = number
  default = 2
}

variable "api_cpu" {
  type    = number
  default = 1024
}

variable "api_memory" {
  type    = number
  default = 2048
}

variable "worker_desired_count" {
  type    = number
  default = 1
}

variable "web_desired_count" {
  type    = number
  default = 2
}

variable "monthly_budget_usd" {
  description = "AWS budget for this environment; alerts at 50/80/100%"
  type        = number
  default     = 300
}

variable "alert_email" {
  description = "Email for alarms and budget alerts"
  type        = string
}

variable "github_repository" {
  description = "owner/repo allowed to deploy via GitHub OIDC"
  type        = string
  default     = "babyjose-droid/SYNQRA"
}

variable "create_github_oidc_provider" {
  description = "Create the GitHub OIDC provider (only once per AWS account)"
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 30
}
