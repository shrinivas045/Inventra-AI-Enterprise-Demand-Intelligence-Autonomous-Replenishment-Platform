# Inventra AI — Terraform (cloud infrastructure)

This folder creates the AWS pieces Inventra needs:

- **S3 raw bucket** — landing zone for CSVs (Step 1) and Agent 4 feedback  
- **S3 curated bucket** — features / model artifacts  
- **IAM role** — SageMaker can read/write those buckets  
- **Optional SageMaker notebook** — off by default (costs money)

You do **not** need Terraform to keep coding locally. Use it when you want
AWS resources created in a repeatable way.

---

## One-time setup

### 1) Install Terraform

Download from https://developer.hashicorp.com/terraform/install  
Then check:

```powershell
terraform version
```

### 2) AWS credentials on your laptop

Terraform uses the same credentials style as the AWS CLI / boto3
(`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, region).  
Do **not** put secrets inside `.tf` files.

### 3) Create your private tfvars file

```powershell
cd "C:\Users\91741\Downloads\Demand forcasting\inventra-ai\infra\terraform"
copy terraform.tfvars.example terraform.tfvars
```

Edit `terraform.tfvars`:
- change both bucket names to something **globally unique**
- keep `create_sagemaker_notebook = false` unless you want to pay for a notebook

---

## Commands (run from `infra/terraform/`)

```powershell
# Download the AWS provider plugin
terraform init

# Show what would be created (safe — no changes yet)
terraform plan

# Create the resources (asks for confirmation)
terraform apply
```

After a successful apply, Terraform prints **outputs**. Copy them into `.env`:

| Terraform output | `.env` key |
|------------------|------------|
| `raw_bucket_name` | `S3_RAW_BUCKET` |
| `curated_bucket_name` | `S3_CURATED_BUCKET` |
| `sagemaker_role_arn` | `SAGEMAKER_ROLE_ARN` |

---

## Safety rules (read these)

- Never commit `terraform.tfvars` (only commit `terraform.tfvars.example`)
- Never commit `.terraform/` or `*.tfstate` files that contain real values
- If buckets already exist (you created them earlier by hand), either:
  - use **different** names in tfvars, or
  - learn `terraform import` later (more advanced)

To tear everything down later:

```powershell
terraform destroy
```

---

## File map

| File | Job |
|------|-----|
| `versions.tf` | Terraform + AWS provider versions |
| `variables.tf` | All input knobs |
| `s3.tf` | Raw + curated buckets (versioning on) |
| `iam.tf` | SageMaker role + S3/CloudWatch policy |
| `sagemaker.tf` | Optional notebook instance |
| `outputs.tf` | Values to copy into `.env` |
| `terraform.tfvars.example` | Safe demo template |
