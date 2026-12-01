# ---- Daily maintenance jobs: EventBridge Scheduler → SQS → worker ----
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "sqs:SendMessage", Resource = aws_sqs_queue.jobs.arn },
      { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = aws_kms_key.main.arn },
    ]
  })
}

resource "aws_scheduler_schedule" "jobs" {
  for_each = {
    "retention-sweep" = { kind = "retention.sweep", cron = "cron(30 21 * * ? *)" } # 03:00 IST
    "billing-renew"   = { kind = "billing.renew", cron = "cron(0 22 * * ? *)" }    # 03:30 IST
    "connectors-sync" = { kind = "connectors.sync", cron = "cron(0 20 * * ? *)" }  # 01:30 IST
  }
  name = "${local.name}-${each.key}"
  flexible_time_window {
    mode = "OFF"
  }
  schedule_expression = each.value.cron
  target {
    arn      = aws_sqs_queue.jobs.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ kind = each.value.kind, payload = {} })
  }
}

# ---- Alerts ----
resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = aws_kms_key.main.id
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  alarms = {
    "alb-5xx" = {
      namespace = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", stat = "Sum", threshold = 20, lower = false
      dims      = tomap({ LoadBalancer = aws_lb.main.arn_suffix })
    }
    "api-p95-latency" = {
      namespace = "AWS/ApplicationELB", metric = "TargetResponseTime", stat = "p95", threshold = 10, lower = false
      dims      = tomap({ LoadBalancer = aws_lb.main.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix })
    }
    "jobs-queue-age" = {
      namespace = "AWS/SQS", metric = "ApproximateAgeOfOldestMessage", stat = "Maximum", threshold = 900, lower = false
      dims      = tomap({ QueueName = aws_sqs_queue.jobs.name })
    }
    "jobs-dlq" = {
      namespace = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible", stat = "Maximum", threshold = 0, lower = false
      dims      = tomap({ QueueName = aws_sqs_queue.jobs_dlq.name })
    }
    "db-cpu" = {
      namespace = "AWS/RDS", metric = "CPUUtilization", stat = "Average", threshold = 80, lower = false
      dims      = tomap({ DBInstanceIdentifier = aws_db_instance.main.identifier })
    }
    # Application metrics (CloudWatch Embedded Metric Format, namespace SYNQRA)
    "api-5xx-app" = {
      namespace = "SYNQRA", metric = "ServerErrors", stat = "Sum", threshold = 10, lower = false
      dims      = tomap({ Service = "api" })
    }
    "provider-errors" = {
      namespace = "SYNQRA", metric = "ProviderErrors", stat = "Sum", threshold = 25, lower = false
      dims      = tomap({ Service = "api" })
    }
    "provider-circuit-open" = {
      namespace = "SYNQRA", metric = "CircuitOpened", stat = "Sum", threshold = 0, lower = false
      dims      = tomap({ Service = "api" })
    }
    "job-failures" = {
      namespace = "SYNQRA", metric = "JobFailures", stat = "Sum", threshold = 5, lower = false
      dims      = tomap({ Service = "worker" })
    }
    "db-free-storage" = {
      namespace = "AWS/RDS", metric = "FreeStorageSpace", stat = "Minimum", threshold = 10737418240, lower = true
      dims      = tomap({ DBInstanceIdentifier = aws_db_instance.main.identifier })
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "main" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  statistic           = each.value.stat == "p95" ? null : each.value.stat
  extended_statistic  = each.value.stat == "p95" ? "p95" : null
  period              = 300
  evaluation_periods  = 2
  threshold           = each.value.threshold
  comparison_operator = each.value.lower ? "LessThanThreshold" : "GreaterThanThreshold"
  dimensions          = each.value.dims
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  cost_filter {
    name   = "TagKeyValue"
    values = [format("user:Environment$%s", var.environment)]
  }
  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.value == 100 ? "FORECASTED" : "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

# ---- GitHub Actions deploy role (OIDC, no long-lived keys) ----
resource "aws_iam_openid_connect_provider" "github" {
  count           = var.create_github_oidc_provider ? 1 : 0
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  github_oidc_arn = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
}

data "aws_iam_policy_document" "deploy_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repository}:environment:${var.environment}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name               = "${local.name}-github-deploy"
  assume_role_policy = data.aws_iam_policy_document.deploy_assume.json
}

data "aws_iam_policy_document" "deploy" {
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    actions = ["ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
    "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [for r in aws_ecr_repository.app : r.arn]
  }
  statement {
    actions   = ["ecs:DescribeTaskDefinition", "ecs:RegisterTaskDefinition", "ecs:DescribeServices", "ecs:DescribeTasks"]
    resources = ["*"]
  }
  statement {
    actions   = ["ecs:UpdateService", "ecs:RunTask"]
    resources = ["*"]
    condition {
      test     = "ArnEquals"
      variable = "ecs:cluster"
      values   = [aws_ecs_cluster.main.arn]
    }
  }
  statement {
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.execution.arn, aws_iam_role.task.arn]
  }
  statement {
    actions   = ["kms:GenerateDataKey", "kms:Decrypt", "kms:Encrypt"]
    resources = [aws_kms_key.main.arn]
  }
}

resource "aws_iam_role_policy" "deploy" {
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}

locals {
  dashboard_widgets = [
    { title = "API latency p95 (ms)", metrics = [["SYNQRA", "RequestLatency", "Service", "api", { stat = "p95" }]] },
    { title = "Errors", metrics = [["SYNQRA", "ServerErrors", "Service", "api"], ["SYNQRA", "ProviderErrors", "Service", "api"], ["SYNQRA", "JobFailures", "Service", "worker"]] },
    { title = "Model latency p95 (ms)", metrics = [["SYNQRA", "ProviderLatency", "Service", "api", { stat = "p95" }], ["SYNQRA", "ProviderLatency", "Service", "worker", { stat = "p95" }]] },
    { title = "Jobs", metrics = [["SYNQRA", "JobDuration", "Service", "worker", { stat = "p95" }], ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", aws_sqs_queue.jobs.name, { stat = "Maximum" }]] },
    { title = "Load balancer", metrics = [["AWS/ApplicationELB", "RequestCount", "LoadBalancer", aws_lb.main.arn_suffix], ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", aws_lb.main.arn_suffix]] },
    { title = "Database", metrics = [["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", aws_db_instance.main.identifier], ["AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier", aws_db_instance.main.identifier]] },
  ]
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.name
  dashboard_body = jsonencode({
    widgets = [for i, w in local.dashboard_widgets : {
      type       = "metric"
      x          = (i % 2) * 12
      y          = floor(i / 2) * 6
      width      = 12
      height     = 6
      properties = { title = w.title, region = var.region, period = 300, stat = "Sum", view = "timeSeries", metrics = w.metrics }
    }]
  })
}
