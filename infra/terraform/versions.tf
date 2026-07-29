# ============================================================
# Inventra AI — Terraform provider / backend basics
# ============================================================
# This file tells Terraform WHICH cloud we talk to (AWS)
# and which provider version to use.
#
# Beginner tip:
#   Run these from the infra/terraform/ folder:
#     terraform init
#     terraform plan
#     terraform apply
# ============================================================

terraform {
  # Require a reasonably modern Terraform version
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

# The AWS provider uses credentials from your environment
# (for example: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY)
# or from `aws configure`. Do NOT put secrets in .tf files.
provider "aws" {
  region = var.aws_region
}
