# Switching Andaaz Se from Local Mode to AWS

Use this checklist when you are ready to enable live AWS services (`ap-south-1` default).

## 1. Enable Amazon Bedrock Model Access
1. Open the AWS Console in `ap-south-1` (Mumbai) -> **Amazon Bedrock** -> **Model access**.
2. Request/confirm access to Anthropic Claude (e.g., Claude 3.5 Sonnet / Claude 3.7 Sonnet).
3. In `ap-south-1`, newer Claude models require an inference-profile ID (e.g., `apac.anthropic.claude-...`), not the bare model ID. `andaaz-preflight --i-want-aws` lists and recommends invokable IDs via `boto3`.
4. Copy the verified IDs into `backend/.env` as `BEDROCK_LLM_MODEL_ID` and `BEDROCK_VISION_MODEL_ID`.

## 2. Create the Private S3 Bucket (Same Region)
1. Create an S3 bucket in `ap-south-1` (must match `AWS_REGION`).
2. Keep **Block all public access** enabled (`BlockPublicAcls`, `IgnorePublicAcls`, `BlockPublicPolicy`, `RestrictPublicBuckets`).
3. Set `ANDAAZ_BUCKET=<your-bucket>` in `backend/.env`.

## 3. Least-Privilege IAM Policy JSON

Attach this policy to the IAM user/role used by Andaaz Se (replace `<your-bucket>` and `<region>`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "S3JobBucketAccess",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:HeadObject",
        "s3:DeleteObject",
        "s3:ListBucket",
        "s3:GetBucketLocation",
        "s3:GetBucketPublicAccessBlock"
      ],
      "Resource": [
        "arn:aws:s3:::<your-bucket>",
        "arn:aws:s3:::<your-bucket>/*"
      ]
    },
    {
      "Sid": "TranscribeJobs",
      "Effect": "Allow",
      "Action": [
        "transcribe:StartTranscriptionJob",
        "transcribe:GetTranscriptionJob",
        "transcribe:DeleteTranscriptionJob"
      ],
      "Resource": "*"
    },
    {
      "Sid": "BedrockClaudeInvoke",
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream",
        "bedrock:ListInferenceProfiles",
        "bedrock:ListFoundationModels"
      ],
      "Resource": "*"
    }
  ]
}
```

## 4. Configure Credentials in `backend/.env`
Copy `backend/.env.example` to `backend/.env` and fill in:
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_DEFAULT_REGION=ap-south-1`
- `AWS_REGION=ap-south-1`

(Never commit `.env`; it is listed in `.gitignore`.)

## 5. Run Preflight (Cost-Controlled)
```powershell
cd backend
uv run andaaz-preflight --i-want-aws
```
Confirm all 5 checks (`STS`, `Bedrock models`, `Bedrock vision`, `S3`, `Transcribe`) print `[PASS]`.

## 6. Flip Providers One at a Time
For cost control while validating, use clips `<= 60s` and `MAX_FRAMES=10`:
1. **Stage A — Vision + Strands Agent on Bedrock** (keeps local STT/storage):
   - `VISION_PROVIDER=aws`, `LLM_PROVIDER=bedrock`, `AGENT_PROVIDER=strands`
2. **Stage B — Full AWS** (adds Amazon Transcribe + S3):
   - `STT_PROVIDER=aws`, `STORAGE_PROVIDER=s3`
3. Run `uv run andaaz-demo-aws` and generate evidence with `uv run andaaz-evidence <job_id>`.
