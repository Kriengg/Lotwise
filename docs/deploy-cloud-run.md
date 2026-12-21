# Deploy Lotwise to Cloud Run (public demo)

What you get: one public HTTPS URL in **Toronto (`northamerica-northeast2`)** serving

| Path | Who it's for | What |
| --- | --- | --- |
| `/` | Homeowners, judges | The web form, HTML report and branded PDF |
| `/.well-known/agent-card.json` | Other agents | A2A v1.0 agent card (discovery) |
| `/a2a/jsonrpc`, `/a2a/rest` | Other agents | A2A JSON-RPC and HTTP+JSON bindings |
| `/mcp` | MCP clients (Claude, ADK, IDEs) | MCP Streamable HTTP server, stateless, 3 read-only tools |
| `/llms.txt` | Crawlers and agents | Plain-language map of the above, with an example call |
| `/health` | Cloud Run, you | `ok` when the rule tables are present (not `/healthz`: Cloud Run reserves paths ending in `z`) |

The deployment stays in **test mode** (`LOTWISE_ENV=demo`): test banner on every page and PDF,
fictional parcels only (`LOTWISE_PARCEL_SOURCE=synthetic`), **no Gemini call** (the AI summary
is off, so no API key is deployed and no prompt leaves the service). Nothing a visitor or agent
sends is stored.

## Cost

Scale to zero (`--min-instances 0`), at most 2 instances, 1 vCPU and 512 MiB each.

| Item | Free each month (per billing account) | Expected for a hackathon demo |
| --- | --- | --- |
| Cloud Run, request-based billing | 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests | $0 |
| Cloud Build (`--source` deploys) | 2,500 build-minutes on e2-standard-2 | $0 (a build takes about 3 to 6 minutes) |
| Artifact Registry (the image, about 0.1 GB per deploy) | 0.5 GB | $0 to a few cents |

Sources, checked Dec 20 2026: [Cloud Run pricing](https://cloud.google.com/run/pricing),
[Cloud Build pricing](https://cloud.google.com/build/pricing),
[Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing). Toronto is a
Tier 2 Cloud Run region (higher unit price than us-central1), which only matters past the free
tier. Set a **$5 budget alert** anyway (step 3).

## One-time setup (Windows, cmd)

1. **Install the Google Cloud CLI.** `winget install Google.CloudSDK`, or the installer from
   <https://cloud.google.com/sdk/docs/install>. Open a new cmd window, then `gcloud --version`.
2. **Sign in.** `gcloud auth login` opens your browser. Never paste keys or tokens into chat.
3. **Project and billing** (in the browser):
   - Create a project: <https://console.cloud.google.com/projectcreate>, for example name
     `lotwise-demo`. Note the **Project ID** shown under the name (it may get a suffix).
   - Turn on billing for it: <https://console.cloud.google.com/billing/linkedaccount>. A free
     trial billing account is fine.
   - Budget alert: <https://console.cloud.google.com/billing/budgets>, Create budget, scope this
     project, amount $5, keep the 50/90/100% email alerts.

## Deploy (and every redeploy)

```bat
cd C:\dev\Lotwise\Lotwise
git pull
deploy\cloudrun-deploy.cmd YOUR_PROJECT_ID
```

The script ([deploy/cloudrun-deploy.cmd](../deploy/cloudrun-deploy.cmd); bash version for Cloud
Shell or Linux: `deploy/cloudrun-deploy.sh`):

1. enables the Cloud Run, Cloud Build and Artifact Registry APIs;
2. grants the build service account (`PROJECT_NUMBER-compute@developer.gserviceaccount.com`)
   `roles/run.builder` (required for source deploys, per
   [Deploy services from source code](https://docs.cloud.google.com/run/docs/deploying-source-code))
   and `roles/cloudbuild.builds.builder` (lets the build read the uploaded source), then waits
   2 minutes if either grant is new, because new grants take a couple of minutes to propagate;
3. runs `gcloud run deploy lotwise --source .` (Cloud Build builds the repo's `Dockerfile`);
4. sets `LOTWISE_PUBLIC_URL` to the new service URL so the agent card and `llms.txt` point at it;
5. prints the URLs and calls `/health`.

If the build still fails with `PERMISSION_DENIED ... could not resolve source` (the build account
cannot read the `run-sources-...` bucket), wait two more minutes and run the script again. To
check the grants: `gcloud projects get-iam-policy YOUR_PROJECT_ID --flatten="bindings[].members"
--filter="bindings.members:-compute@developer" --format="value(bindings.role)"`.

## Check it

```bat
curl https://YOUR-URL/health
curl https://YOUR-URL/.well-known/agent-card.json
curl -s https://YOUR-URL/a2a/rest/message:send -H "Content-Type: application/json" -H "A2A-Version: 1.0" -d "{\"message\":{\"role\":\"ROLE_USER\",\"messageId\":\"m1\",\"parts\":[{\"text\":\"101 Example Crescent\"}]}}"
```

MCP from Python (official SDK, `pip install mcp==2.4.0`):

```python
import asyncio
from mcp import Client

async def main():
    async with Client("https://YOUR-URL/mcp") as c:
        print(await c.call_tool("assess_suite_feasibility", {"address": "101 Example Crescent"}))

asyncio.run(main())
```

## Run the same container locally

```bat
docker build -t lotwise .
docker run -p 8080:8080 lotwise
```

## Protocol choices (checked Dec 20 2026)

| Protocol | Why | Spec |
| --- | --- | --- |
| A2A v1.0 | Agent-to-agent discovery (`/.well-known/agent-card.json`) and calls. v1.0 moved the endpoint URL into `supportedInterfaces`; clients send `A2A-Version: 1.0`. Served by `a2a-sdk` 1.4.1. | [A2A v1.0 builder's guide](https://aaif.io/blog/a2a-v1-0-a-builder-s-guide-part-1-discovery-tasks-and-clients) |
| MCP | Lets LLM apps use Lotwise as a tool. The 2026-07-28 spec is stateless (no `initialize`, no session id), which suits scale-to-zero Cloud Run. Served by `mcp` 2.4.0, which also answers older clients that still `initialize`. | [MCP 2026-07-28 release](https://blog.modelcontextprotocol.io/posts/2026-07-28/), [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) |
| llms.txt | A human-readable map for crawlers and agents that speak neither. | |

Both doors call `lotwise.web.report.build_report`, the same deterministic function behind the
web form, and validate input with the same `parse_form`. No LLM decides any verdict.

## Before real homeowners (not now)

- Sign off data rows (`verified=true`), then and only then `LOTWISE_ENV=prod`.
- Live City parcel lookup: `LOTWISE_PARCEL_SOURCE=hamilton_open_data` (attribution is already
  in the report).
- AI summary: store a **paid-tier** Gemini key in Secret Manager
  (`gcloud secrets create gemini-api-key --data-file=-`), grant the runtime service account
  `roles/secretmanager.secretAccessor`, then redeploy with
  `--set-secrets GOOGLE_API_KEY=gemini-api-key:latest --update-env-vars LOTWISE_WEB_NARRATIVE=1`.
  The free tier must never see homeowner data.
- Abuse limits: the endpoints are public and unauthenticated. `--max-instances 2` caps the bill;
  add Cloud Armor or an API key for agents if traffic grows.
