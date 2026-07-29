# ============================================================
# Inventra AI — input variables (no hardcoded secrets here)
# ============================================================
# Every configurable value lives in this file.
# Real values go in terraform.tfvars (DO NOT COMMIT that file).
# Use terraform.tfvars.example as a safe template.
# ============================================================

variable "aws_region" {
  description = "AWS region for all Inventra resources (example: ap-south-1)"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Short project prefix used in resource names"
  type        = string
  default     = "inventra-ai"
}

variable "environment" {
  description = "Environment label (demo, dev, prod)"
  type        = string
  default     = "demo"
}

variable "raw_bucket_name" {
  description = "Globally unique S3 bucket name for RAW CSVs (Step 1)"
  type        = string
}

variable "curated_bucket_name" {
  description = "Globally unique S3 bucket name for curated Parquet / models"
  type        = string
}

variable "sagemaker_role_name" {
  description = "IAM role name SageMaker training jobs will assume"
  type        = string
  default     = "InventraSageMakerRole"
}

variable "create_sagemaker_notebook" {
  description = "If true, create a small SageMaker notebook (costs money). Keep false for demos."
  type        = bool
  default     = false
}

variable "sagemaker_notebook_name" {
  description = "Notebook instance name (only used when create_sagemaker_notebook=true)"
  type        = string
  default     = "inventra-ai-notebook"
}

variable "sagemaker_notebook_instance_type" {
  description = "Notebook instance size (only used when create_sagemaker_notebook=true)"
  type        = string
  default     = "ml.t3.medium"
}
