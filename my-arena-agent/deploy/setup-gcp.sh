#!/bin/bash
# setup-gcp.sh — Automate GCP APIs enablement and Cloud Build trigger.

set -e

if [ -z "$1" ]; then
    echo "Usage: ./deploy/setup-gcp.sh <GCP_PROJECT_ID>"
    exit 1
fi

PROJECT_ID=$1

echo "Setting active gcloud project to $PROJECT_ID..."
gcloud config set project "$PROJECT_ID"

echo "Enabling required Google Cloud APIs (Cloud Run, Cloud Build, Artifact Registry)..."
gcloud services enable run.googleapis.com \
                       cloudbuild.googleapis.com \
                       artifactregistry.googleapis.com

echo "Submitting build request to Cloud Build..."
gcloud builds submit --config cloudbuild.yaml .

echo "============================================================"
echo " Deployment Complete! "
echo " You can execute the Cloud Run Job via:"
echo "   gcloud run jobs execute agent-arena-bot --region=asia-southeast1"
echo "============================================================"
