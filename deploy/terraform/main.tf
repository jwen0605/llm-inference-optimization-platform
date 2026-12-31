terraform {
  required_version = ">= 1.5, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "integration" {
  description = "Existing AWS resources. Leave null to manage nothing."
  type = object({
    gpu_role_name = string
    secret_arn    = string
    gpu_sg_id     = string
    cache_sg_id   = string
  })
  default = null
  validation {
    condition = var.integration == null ? true : (
      can(regex("^arn:aws:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[a-zA-Z0-9/_+=.@-]+$", var.integration.secret_arn)) &&
      var.integration.gpu_sg_id != var.integration.cache_sg_id
    )
    error_message = "Supply an exact secret ARN and distinct security groups."
  }
}

locals {
  integrations = var.integration == null ? {} : { lab = var.integration }
}

resource "aws_iam_role_policy" "read_cache_secret" {
  for_each    = local.integrations
  name_prefix = "inference-lab-"
  role        = each.value.gpu_role_name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = each.value.secret_arn
    }]
  })
}

resource "aws_vpc_security_group_ingress_rule" "cache_tls" {
  for_each                     = local.integrations
  security_group_id            = each.value.cache_sg_id
  referenced_security_group_id = each.value.gpu_sg_id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  description                  = "LMCache blob TCP from GPU clients"
}
