@echo off
:: Deploy Lotwise to Cloud Run (Toronto), public, test mode, scale to zero.
:: Usage, from the repo root in cmd:   deploy\cloudrun-deploy.cmd YOUR_PROJECT_ID
:: Needs the Google Cloud CLI (gcloud) signed in: gcloud auth login
:: Full walkthrough: docs\deploy-cloud-run.md
setlocal
if "%~1"=="" (
  echo Usage: deploy\cloudrun-deploy.cmd YOUR_PROJECT_ID
  exit /b 1
)
set PROJECT=%~1
set REGION=northamerica-northeast2
set SERVICE=lotwise

call gcloud config set project %PROJECT% || exit /b 1
call gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com || exit /b 1

:: Cloud Build runs as the Compute Engine default service account. It needs Cloud Run Builder
:: (Google's documented role) and Cloud Build Service Account (reads the uploaded source).
:: New grants take a couple of minutes to propagate, so wait once when anything was added.
for /f "delims=" %%n in ('gcloud projects describe %PROJECT% --format="value(projectNumber)"') do set PNUM=%%n
set SA=%PNUM%-compute@developer.gserviceaccount.com
set NEEDWAIT=
call :grant roles/run.builder || exit /b 1
call :grant roles/cloudbuild.builds.builder || exit /b 1
if defined NEEDWAIT (
  echo New IAM grants added. Waiting 2 minutes for them to propagate...
  timeout /t 120 /nobreak >nul
)

call gcloud run deploy %SERVICE% --source . --region %REGION% --allow-unauthenticated ^
  --min-instances 0 --max-instances 2 --cpu 1 --memory 512Mi --concurrency 40 --timeout 60 ^
  --set-env-vars LOTWISE_ENV=demo,LOTWISE_PARCEL_SOURCE=synthetic --quiet || exit /b 1

:: The A2A agent card and llms.txt need the public URL, which exists only after the first deploy.
for /f "delims=" %%u in ('gcloud run services describe %SERVICE% --region %REGION% --format="value(status.url)"') do set URL=%%u
call gcloud run services update %SERVICE% --region %REGION% --update-env-vars LOTWISE_PUBLIC_URL=%URL% --quiet || exit /b 1

echo.
echo Lotwise is live: %URL%
echo   Agent card: %URL%/.well-known/agent-card.json
echo   MCP:        %URL%/mcp
echo   llms.txt:   %URL%/llms.txt
curl -s %URL%/healthz
echo.
endlocal
exit /b 0

:grant
set FOUND=
for /f "delims=" %%x in ('gcloud projects get-iam-policy %PROJECT% --flatten="bindings[].members" --filter="bindings.role=%1 AND bindings.members=serviceAccount:%SA%" --format="value(bindings.role)"') do set FOUND=1
if defined FOUND exit /b 0
call gcloud projects add-iam-policy-binding %PROJECT% --member=serviceAccount:%SA% --role=%1 --condition=None --quiet >nul || exit /b 1
set NEEDWAIT=1
exit /b 0
