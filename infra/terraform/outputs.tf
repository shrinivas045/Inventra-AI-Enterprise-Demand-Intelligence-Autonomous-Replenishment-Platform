# ============================================================
# Inventra AI — Terraform outputs
# ============================================================
# After `terraform apply`, these values print in the terminal.
# Copy them into your project .env (or CI secrets).
# ============================================================

output "aws_region" {
  description = "Region where resources were created"
  value       = var.aws_region
}

output "raw_bucket_name" {
  description = "Put this in .env as S3_RAW_BUCKET"
  value       = aws_s3_bucket.raw.bucket
}

output "raw_bucket_arn" {
  description = "ARN of the raw bucket"
  value       = aws_s3_bucket.raw.arn
}

output "curated_bucket_name" {
  description = "Put this in .env as S3_CURATED_BUCKET"
  value       = aws_s3_bucket.curated.bucket
}

output "curated_bucket_arn" {
  description = "ARN of the curated bucket"
  value       = aws_s3_bucket.curated.arn
}

output "sagemaker_role_arn" {
  description = "Put this in .env as SAGEMAKER_ROLE_ARN"
  value       = aws_iam_role.sagemaker.arn
}

output "sagemaker_notebook_name" {
  description = "Notebook name (empty string if not created)"
  value = (
    var.create_sagemaker_notebook
    ? aws_sagemaker_notebook_instance.main[0].name
    : ""
  )
}
