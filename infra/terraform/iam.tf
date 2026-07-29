# ============================================================
# Inventra AI — IAM role + policy for SageMaker + S3
# ============================================================
# Least-privilege (demo-friendly):
#   - AssumeRole only for sagemaker.amazonaws.com
#   - Read/write ONLY our raw + curated buckets
#   - CloudWatch logs so training jobs can write logs
#
# After apply, copy the role ARN into your project .env:
#   SAGEMAKER_ROLE_ARN=arn:aws:iam::........:role/InventraSageMakerRole
# ============================================================

# Trust policy: who is allowed to "put on" this role?
data "aws_iam_policy_document" "sagemaker_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sagemaker" {
  name               = var.sagemaker_role_name
  assume_role_policy = data.aws_iam_policy_document.sagemaker_assume_role.json

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Purpose     = "sagemaker-training"
  }
}

# Permissions this role gets after it is assumed
data "aws_iam_policy_document" "sagemaker_permissions" {
  # S3: list + read/write objects in OUR two buckets only
  statement {
    sid    = "ListInventraBuckets"
    effect = "Allow"
    actions = [
      "s3:ListBucket",
      "s3:GetBucketLocation",
    ]
    resources = [
      aws_s3_bucket.raw.arn,
      aws_s3_bucket.curated.arn,
    ]
  }

  statement {
    sid    = "ReadWriteInventraObjects"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = [
      "${aws_s3_bucket.raw.arn}/*",
      "${aws_s3_bucket.curated.arn}/*",
    ]
  }

  # CloudWatch Logs — needed so SageMaker can write training logs
  statement {
    sid    = "CloudWatchLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams",
    ]
    resources = ["arn:aws:logs:*:*:log-group:/aws/sagemaker/*"]
  }

  # ECR pull — built-in SageMaker algorithm images live in ECR
  statement {
    sid    = "ECRPullSageMakerImages"
    effect = "Allow"
    actions = [
      "ecr:GetAuthorizationToken",
      "ecr:BatchCheckLayerAvailability",
      "ecr:GetDownloadUrlForLayer",
      "ecr:BatchGetImage",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "sagemaker" {
  name   = "${var.project_name}-${var.environment}-sagemaker-s3"
  policy = data.aws_iam_policy_document.sagemaker_permissions.json
}

resource "aws_iam_role_policy_attachment" "sagemaker_custom" {
  role       = aws_iam_role.sagemaker.name
  policy_arn = aws_iam_policy.sagemaker.arn
}

# AWS managed policy: common SageMaker permissions (demo-friendly)
resource "aws_iam_role_policy_attachment" "sagemaker_full_access" {
  role       = aws_iam_role.sagemaker.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSageMakerFullAccess"
}
