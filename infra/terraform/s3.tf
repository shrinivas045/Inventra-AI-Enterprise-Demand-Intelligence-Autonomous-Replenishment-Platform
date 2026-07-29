# ============================================================
# Inventra AI — S3 buckets (raw + curated)
# ============================================================
# Step 1 uploads CSVs into the RAW bucket.
# Steps 4+ write cleaned features / model artifacts into CURATED.
# Versioning is ON so accidental overwrites can be recovered.
# ============================================================

resource "aws_s3_bucket" "raw" {
  # Bucket names must be globally unique across all of AWS
  bucket = var.raw_bucket_name

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Purpose     = "raw-csv-landing"
  }
}

resource "aws_s3_bucket_versioning" "raw" {
  bucket = aws_s3_bucket.raw.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Block public access — beginners should never make these buckets public
resource "aws_s3_bucket_public_access_block" "raw" {
  bucket = aws_s3_bucket.raw.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket" "curated" {
  bucket = var.curated_bucket_name

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Purpose     = "curated-features-and-models"
  }
}

resource "aws_s3_bucket_versioning" "curated" {
  bucket = aws_s3_bucket.curated.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "curated" {
  bucket = aws_s3_bucket.curated.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
