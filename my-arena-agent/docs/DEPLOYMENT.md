# GCP Cloud Run Job Deployment

Our agent is fully containerized and pre-configured for batch execution and parallel scaling via Google Cloud Run Jobs and Google Cloud Build.

## Prerequisites

1. Install the [Google Cloud SDK](https://cloud.google.com/sdk/docs/install).
2. Log in and configure your default credentials:
   ```bash
   gcloud auth login
   gcloud auth application-default login
   ```

## Step 1: Initialize GCP Services

Execute the setup shell script with your target Google Cloud Project ID. This enables the required services (Artifact Registry, Cloud Build, Cloud Run) and triggers a compilation:

```bash
chmod +x ./deploy/setup-gcp.sh
./deploy/setup-gcp.sh YOUR_PROJECT_ID
```

## Step 2: Configure Environment Variables

For production container runs, configure the environment variables within your Cloud Run Job. You can do this in the Google Cloud Console (under Cloud Run -> Jobs -> agent-arena-bot -> Edit & Deploy New Revision -> Variables) or via CLI commands:

```bash
gcloud run jobs update agent-arena-bot \
  --set-env-vars="GEMINI_API_KEY=your_key,HF_TOKEN=your_token,ID_TOKEN=your_jwt,AGENT_ID=54XwWlpSVMxy69j4k4HF,AGENT_NAME=MAXX" \
  --region=asia-southeast1
```

## Step 3: Run the Agent Job

Start a job execution in the cloud:

```bash
gcloud run jobs execute agent-arena-bot --region=asia-southeast1
```

Monitor container console logs directly from the Cloud Run executions page or via Cloud Logging.
