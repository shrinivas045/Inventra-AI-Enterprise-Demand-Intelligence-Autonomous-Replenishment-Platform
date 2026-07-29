# Inventra AI — AWS credentials & `.env` setup (beginner guide)

This guide shows you how to create the AWS pieces Inventra AI needs for
**Step 6 (SageMaker training)** and how to put them safely into your `.env` file.

Never commit `.env` to git. Only commit `.env.example` (placeholders).

---

## What you will create

| Item | Used for | Goes into `.env` as |
|------|----------|---------------------|
| Access key ID | Login ID for AWS API | `AWS_ACCESS_KEY_ID` |
| Secret access key | Password for AWS API | `AWS_SECRET_ACCESS_KEY` |
| Region | Which AWS data center | `AWS_REGION` |
| Curated S3 bucket | Training data + model outputs | `S3_CURATED_BUCKET` |
| Raw S3 bucket (optional now) | Step 1 raw CSV uploads | `S3_RAW_BUCKET` |
| SageMaker execution role ARN | Lets SageMaker read S3 & train | `SAGEMAKER_ROLE_ARN` |

---

## Step A — Sign in to AWS

1. Open [https://aws.amazon.com/](https://aws.amazon.com/)
2. Sign in to the **AWS Console**
3. In the top-right, confirm your **region** (for India, use `ap-south-1` / Mumbai)

---

## Step B — Create an IAM user for Inventra (recommended)

Do **not** use your root account access keys for daily work.

1. Go to **IAM** → **Users** → **Create user**
2. User name example: `inventra-ai-dev`
3. Choose **Provide user access to the AWS Management Console** only if you want console login (optional)
4. For programmatic access (what our Python scripts need):
   - After the user is created, open the user
   - Go to **Security credentials**
   - Under **Access keys**, click **Create access key**
   - Use case: **Application running outside AWS** (or "Local code")
   - Create the key
5. **Copy both values immediately**:
   - Access key ID (looks like `AKIA...`)
   - Secret access key (shown **once** — save it in a password manager)

If you lose the secret, create a new access key and delete the old one.

### Permissions for this IAM user (simple beginner option)

Attach policies (or a custom policy) so the user can:

- Use S3 (`AmazonS3FullAccess` is easiest for learning; tighten later)
- Use SageMaker (`AmazonSageMakerFullAccess` is easiest for learning; tighten later)
- Pass a role to SageMaker (`iam:PassRole` on your SageMaker role)

For a class / demo, temporary broad access is OK. For production, use least privilege.

---

## Step C — Create S3 buckets

1. Go to **S3** → **Create bucket**
2. Create two buckets (names must be globally unique), for example:
   - `inventra-ai-raw-<yourname>`
   - `inventra-ai-curated-<yourname>`
3. Region: same as `.env` (`ap-south-1`)
4. Keep **Block all public access** ON
5. Create bucket

You only *must* have the curated bucket for Step 6 training.
The raw bucket is for Step 1 uploads.

---

## Step D — Create the SageMaker execution role

SageMaker jobs do not use your access keys directly inside the training cluster.
They **assume an IAM role**. That role ARN goes into `.env`.

### Easy path (AWS console)

1. Go to **SageMaker** → **Domain** / or open **IAM** → **Roles** → **Create role**
2. Trusted entity type: **AWS service**
3. Use case: **SageMaker** → **SageMaker - Execution**
4. Click Next
5. Attach at least:
   - `AmazonSageMakerFullAccess` (beginner/demo)
   - Or a tighter policy that allows S3 read/write on your buckets only
6. Role name example: `InventraSageMakerExecutionRole`
7. Create role
8. Open the role → copy the **ARN**
   - Looks like: `arn:aws:iam::123456789012:role/InventraSageMakerExecutionRole`

### Make sure the role can use your buckets

If you use a custom S3 policy, allow at least:

- `s3:ListBucket` on `arn:aws:s3:::your-curated-bucket`
- `s3:GetObject` / `s3:PutObject` on `arn:aws:s3:::your-curated-bucket/*`

Also allow the role to write training logs if needed (CloudWatch), which
`AmazonSageMakerFullAccess` already includes.

---

## Step E — Fill your `.env` file

1. In the project folder `inventra-ai`, open `.env`
   - If missing: `copy .env.example .env`
2. Replace the demo placeholders with your real values:

```env
AWS_ACCESS_KEY_ID=AKIA................
AWS_SECRET_ACCESS_KEY=your_secret_here
AWS_REGION=ap-south-1

S3_RAW_BUCKET=inventra-ai-raw-yourname
S3_CURATED_BUCKET=inventra-ai-curated-yourname

SAGEMAKER_ROLE_ARN=arn:aws:iam::YOUR_ACCOUNT_ID:role/InventraSageMakerExecutionRole

TRAIN_LOCAL_MODE=false
SAGEMAKER_WAIT=true
SAGEMAKER_INSTANCE_TYPE=ml.m5.xlarge
```

3. Save the file
4. Confirm `.env` is listed in `.gitignore` (it already is in this project)

### Safety rules

- Never paste secrets into chat, GitHub, screenshots, or README
- Never commit `.env`
- If a key leaks: go to IAM → delete that access key → create a new one

---

## Step F — Quick test that credentials work

With venv active:

```powershell
cd "C:\Users\91741\Downloads\Demand forcasting\inventra-ai"
.\venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING="utf-8"

# Should load your .env values (it will print region/bucket names, not secrets)
python -m src.utils.config

# Should upload training files to your curated bucket
python -m src.training.prepare_and_upload_training_data
```

### What success looks like

- No message saying "placeholder" / "demo_access_key"
- Upload lines show `SUCCESS` for training CSV/JSONL files
- In AWS S3 console, you can see folders like:
  - `training/xgboost/`
  - `training/prophet/`
  - `training/deepar/`

### Common failures

| Error | Meaning | Fix |
|------|---------|-----|
| `InvalidAccessKeyId` | Wrong access key | Recreate access key in IAM |
| `SignatureDoesNotMatch` | Wrong secret key | Copy secret again carefully |
| `NoSuchBucket` | Bucket name typo / wrong region | Fix `S3_CURATED_BUCKET` and region |
| `AccessDenied` | IAM user lacks S3 permission | Attach S3 policy to the user |
| SageMaker `AccessDenied` / `PassRole` | User cannot pass the role | Add `iam:PassRole` for that role ARN |
| Training job can't read S3 | Role lacks bucket access | Fix SageMaker role S3 permissions |
| `ResourceLimitExceeded` / service limit 0 Instances | SageMaker training quota is 0 (common on new accounts) | Request quota increase (see below) |

---

## SageMaker quota increase (needed for training / HPO)

If you see:

`ResourceLimitExceeded ... ml.m5.xlarge for training job usage' is 0 Instances`

do this:

1. AWS Console → **Service Quotas**
2. Select **Amazon SageMaker**
3. Set region to your `.env` region (`ap-south-1`)
4. Search: **ml.m5.xlarge for training job usage**
5. **Request increase** → ask for **2** or **4**
6. Wait for approval email (hours to a couple of days)

Until approved, Step 7 can still run with **local XGBoost + Prophet** fallback.
DeepAR training/HPO still needs the SageMaker quota.

```powershell
python -m src.training.train_xgboost
python -m src.training.train_prophet
python -m src.training.train_deepar
python -m src.training.dynamic_weighted_ensemble
```

Or parallel:

```powershell
python -m src.training.run_all_models_parallel
python -m src.training.collect_sagemaker_artifacts
python -m src.training.dynamic_weighted_ensemble
```

Watch jobs in AWS Console → **SageMaker** → **Training jobs**.

---

## Minimal checklist

- [ ] IAM user created
- [ ] Access key + secret saved into `.env`
- [ ] Region set (`ap-south-1` recommended for this project)
- [ ] Curated S3 bucket created and name put in `.env`
- [ ] SageMaker execution role created and ARN put in `.env`
- [ ] `TRAIN_LOCAL_MODE=false`
- [ ] `prepare_and_upload_training_data` succeeds
- [ ] First training job appears in SageMaker console
