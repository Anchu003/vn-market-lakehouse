terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "aws_profile" {
  default = "vn-market-lakehouse"
}

variable "region" {
  default = "ap-southeast-2"
}

variable "alert_email" {}

provider "aws" {
  region  = var.region
  profile = var.aws_profile
}

data "aws_caller_identity" "me" {}

locals {
  layers = ["bronze", "silver", "gold", "athena-results"]
}

resource "aws_s3_bucket" "lake" {
  for_each = toset(local.layers)
  bucket   = "vnmarket-${each.key}-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket_public_access_block" "lake" {
  for_each                = aws_s3_bucket.lake
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_budgets_budget" "monthly" {
  name         = "monthly-cap"
  budget_type  = "COST"
  limit_amount = "10"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }
}
