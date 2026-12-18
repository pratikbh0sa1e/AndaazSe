# Switching Andaaz Se from Local Mode to AWS

Use this checklist when you are ready to enable live AWS services (`ap-south-1` default).

## 1. Enable Amazon Bedrock Model Access
1. Open the AWS Console in `ap-south-1` (Mumbai) -> **Amazon Bedrock** -> **Model access**.
2. Request/confirm access to Anthropic Claude (e.g., Claude 3.5 Sonnet / Claude 3.7 Sonnet).
3. Verify the exact inference profile ID in your account:
   - `aws bedrock list-inference-profiles --region ap-south-1`
4. Copy the invokable ID into `.env` as `BEDROCK_LLM_MODEL_ID` and `BEDROCK_VISION_MODEL_ID`.

## 2. Create the S3 Bucket (Same Region)
1. Create a private S3 bucket in `ap-south-1` (e.g., `andaaz-se-demo-<suffix>`).
2. Keep **Block all public access** enabled.
3. Set `ANDAAZ_BUCKET=<your-bucket>` in `.env`.

## 3. Configure Credentials in `.env`
Copy `.env.example` to `.env` and fill in:
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_DEFAULT_REGION=ap-south-1`
- `AWS_REGION=ap-south-1`

(Never commit `.env`; it is listed in `.gitignore`.)

## 4. Run Preflight Checks
```powershell
uv run andaaz-preflight --i-want-aws
```
Confirm all four checks (`STS`, `Bedrock`, `S3`, `Transcribe`) print `[PASS]`.

## 5. Flip Providers One at a Time
1. **Vision + Strands Agent first** (keeps local audio/storage):
   - `VISION_PROVIDER=aws`, `LLM_PROVIDER=bedrock`, `AGENT_PROVIDER=strands`
2. **Speech-to-Text next**:
   - `STT_PROVIDER=aws` (requires `STORAGE_PROVIDER=s3` for Transcribe input/output)
3. **Storage**:
   - `STORAGE_PROVIDER=s3`
4. Run `uv run andaaz-demo-aws` and inspect `logs/andaaz.log` with `uv run andaaz-tail-logs`.
