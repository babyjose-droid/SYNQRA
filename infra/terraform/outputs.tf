output "alb_dns_name" { value = aws_lb.main.dns_name }
output "cluster" { value = aws_ecs_cluster.main.name }
output "ecr_api" { value = aws_ecr_repository.app["api"].repository_url }
output "ecr_web" { value = aws_ecr_repository.app["web"].repository_url }
output "deploy_role_arn" { value = aws_iam_role.deploy.arn }
output "private_subnets" { value = join(",", aws_subnet.private[*].id) }
output "app_security_group" { value = aws_security_group.app.id }
output "app_secret_arn" { value = aws_secretsmanager_secret.app.arn }
output "files_bucket" { value = aws_s3_bucket.files.bucket }
output "jobs_queue_url" { value = aws_sqs_queue.jobs.url }
output "db_endpoint" { value = aws_db_instance.main.address }

output "ses_dkim_records" {
  description = "Add these CNAMEs to DNS if Route 53 is not managed here (SES DKIM verification)"
  value       = [for t in aws_sesv2_email_identity.main.dkim_signing_attributes[0].tokens : "${t}._domainkey.${var.email_domain} CNAME ${t}.dkim.amazonses.com"]
}
