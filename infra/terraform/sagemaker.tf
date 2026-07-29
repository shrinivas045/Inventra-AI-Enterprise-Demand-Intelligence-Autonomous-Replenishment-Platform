# ============================================================
# Inventra AI — SageMaker resources
# ============================================================
# The execution ROLE itself is created in iam.tf.
# This file adds optional notebook resources.
#
# COST WARNING:
#   A SageMaker notebook instance costs money while it is InService.
#   create_sagemaker_notebook defaults to FALSE so demos stay cheap.
#   Training jobs are launched from Python (Step 6), not from Terraform.
# ============================================================

resource "aws_sagemaker_notebook_instance" "main" {
  # count = 0 means "do not create" when the flag is false
  count = var.create_sagemaker_notebook ? 1 : 0

  name          = var.sagemaker_notebook_name
  instance_type = var.sagemaker_notebook_instance_type
  role_arn      = aws_iam_role.sagemaker.arn

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Purpose     = "optional-dev-notebook"
  }
}
