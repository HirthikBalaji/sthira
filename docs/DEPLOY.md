# Sthira — AWS Deployment Guide

> **Note:** Initial testing on a locked-down Workshop Studio role (`WSParticipantRole`) hit `AccessDenied` on `ecr:GetAuthorizationToken` and `s3:CreateBucket`. The live deployment and 21-call smoke test were run on a personal AWS account (`ap-south-1`, Lambda concurrency quota = `10`, `MapMaxConcurrency = 3`) using the Python 3.12 zip template ([infra/template.yaml](file:///C:/Users/Suz%20Machine%20Tech/Documents/Projects/AWS_WINTER_HACKS_2026/infra/template.yaml)). For personal accounts that prefer the ECR container image variant, use [infra/template-container.yaml](file:///C:/Users/Suz%20Machine%20Tech/Documents/Projects/AWS_WINTER_HACKS_2026/infra/template-container.yaml).

Follow these commands in order. Items marked **`<YOUR_INPUT>`** require your input.

## 1. Install & Credential Check

```powershell
docker --version
aws --version
sam --version
aws configure sso          # <YOUR_INPUT>: sign in via browser if not already configured
aws sts get-caller-identity
```

Check your account's Lambda concurrency and memory quotas (default stack expects `MemorySize=3008`, `MapMaxConcurrency=3`):

```powershell
aws service-quotas get-service-quota --service-code lambda --quota-code L-B99A9384
```

## 2. Validate & Build

Ensure Docker Desktop is running, then run:

```powershell
sam validate --template-file infra/template.yaml --lint
sam build --template-file infra/template.yaml --use-container
```

## 3. Deploy Backend (`sam deploy --guided`)

```powershell
sam deploy --guided --resolve-image-repos
```

Enter these parameter values when prompted:
- **Stack Name:** `sthira-stack`
- **AWS Region:** `<YOUR_INPUT>` (e.g. `ap-south-1` or `us-east-1`)
- **Parameter `MemorySize`:** `3008` (lower if your account quota is below 3008 MB)
- **Parameter `SolverWorkers`:** `2`
- **Parameter `MapMaxConcurrency`:** `3`
- **Parameter `LambdaArch`:** `x86_64` (use `arm64` on Apple Silicon)
- **Parameter `AmplifyOrigin`:** `http://localhost:5173` (updated in Step 6 after frontend deploy)
- **Parameter `ApiSecret`:** `<YOUR_INPUT>` (any strong random string for `x-api-key`; leave empty only for temporary open testing)
- **Confirm changes before deploy:** `Y`
- **Allow SAM CLI IAM role creation:** `Y`
- **Disable rollback:** `N`
- **ApiFunction has no authentication defined. Is this okay?:** `y` (protected by `x-api-key` in Lambda)
- **Save arguments to configuration file:** `Y` (`samconfig.toml`, gitignored)

## 4. Find `ApiUrl` & Run Deployed Smoke Test

```powershell
aws cloudformation describe-stacks --stack-name sthira-stack --query "Stacks[0].Outputs" --output table
```

Copy `ApiUrl` from the output, then run:

```powershell
$env:STHIRA_API_KEY = "<YOUR_API_SECRET>"
.\.venv\Scripts\python.exe -m lambdas.smoke_client --api-url "<ApiUrl>" --n-guests 400 --seed 42 --repair-runs 20
```

## 5. Deploy Frontend (`web/`)

### Option A: AWS Amplify Hosting
1. Connect the GitHub repository (`HirthikBalaji/sthira`) in **AWS Amplify Console**.
2. Set app root to `web`, build command `npm ci && npm run build`, output directory `dist`.
3. Add environment variable `VITE_API_BASE_URL=<ApiUrl>`.
4. Deploy and copy the Amplify URL (e.g. `https://master.<appId>.amplifyapp.com`).

### Option B: S3 + CloudFront Fallback
```powershell
cd web
$env:VITE_API_BASE_URL = "<ApiUrl>"
npm ci
npm run build
aws s3 mb s3://sthira-web-<YOUR_UNIQUE_SUFFIX>
aws s3 sync dist/ s3://sthira-web-<YOUR_UNIQUE_SUFFIX>
```

## 6. Update `AmplifyOrigin` CORS & Redeploy

```powershell
sam deploy --parameter-overrides AmplifyOrigin="https://<YOUR_AMPLIFY_OR_CLOUDFRONT_DOMAIN>"
```

## 7. Cleanup After Submission (`make destroy`)

```powershell
make destroy
# or:
sam delete --stack-name sthira-stack --no-prompts
```
