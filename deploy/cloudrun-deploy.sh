#!/usr/bin/env bash
# Deploy Lotwise to Cloud Run (Toronto), public, test mode, scale to zero.
# Usage, from the repo root:  deploy/cloudrun-deploy.sh YOUR_PROJECT_ID   (or in Cloud Shell)
set -euo pipefail
PROJECT="${1:?Usage: deploy/cloudrun-deploy.sh YOUR_PROJECT_ID}"
REGION=northamerica-northeast2
SERVICE=lotwise

gcloud config set project "$PROJECT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
PNUM=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
SA="${PNUM}-compute@developer.gserviceaccount.com"
# Cloud Build runs as the Compute Engine default service account: Cloud Run Builder (documented)
# plus Cloud Build Service Account (reads the uploaded source). Wait once if anything was added.
NEEDWAIT=""
for ROLE in roles/run.builder roles/cloudbuild.builds.builder; do
  if [ -z "$(gcloud projects get-iam-policy "$PROJECT" --flatten='bindings[].members' \
        --filter="bindings.role=$ROLE AND bindings.members=serviceAccount:$SA" \
        --format='value(bindings.role)')" ]; then
    gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" \
      --role="$ROLE" --condition=None --quiet >/dev/null
    NEEDWAIT=1
  fi
done
if [ -n "$NEEDWAIT" ]; then echo "New IAM grants added. Waiting 2 minutes..."; sleep 120; fi

gcloud run deploy "$SERVICE" --source . --region "$REGION" --allow-unauthenticated \
  --min-instances 0 --max-instances 2 --cpu 1 --memory 512Mi --concurrency 40 --timeout 60 \
  --set-env-vars LOTWISE_ENV=demo,LOTWISE_PARCEL_SOURCE=synthetic --quiet

URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')
gcloud run services update "$SERVICE" --region "$REGION" \
  --update-env-vars "LOTWISE_PUBLIC_URL=$URL" --quiet

echo "Lotwise is live: $URL"
echo "  Agent card: $URL/.well-known/agent-card.json"
echo "  MCP:        $URL/mcp"
echo "  llms.txt:   $URL/llms.txt"
curl -s "$URL/healthz"; echo
