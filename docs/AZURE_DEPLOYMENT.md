# Deploying GolfPM Assist on Azure

GolfPM Assist runs on Azure as **one Azure Container App**: the AI agents, the API, the web console and the
mailbox poller in one container. The model runs on **Azure OpenAI**. One script builds and deploys it.

| Azure resource | What it does |
|---|---|
| Resource group (`golfpm-assist-rg`) | Holds everything below, so the demo can be removed in one step |
| Azure Container Registry (Basic) | Builds the image from this repo and stores it (no Docker needed on your laptop) |
| Container Apps environment | Hosts the app; creates a Log Analytics workspace for logs |
| Container App `golfpm-assist` | Runs the app on a public HTTPS address; secrets stored as Container App secrets |
| Azure OpenAI | The model (gpt-5-mini) used by the supervisor, specialist agents, security reviewer and judge |

## Before you start

- The [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), signed in: `az login`
- Python 3 (the script uses it to compact `demo_config.json`)
- A local `.env` and, for the live email demo, `demo_config.json` (see the README). Both stay on your laptop and
  are never committed.

## Step 1. Azure OpenAI

1. In the Azure portal, create an **Azure OpenAI** resource (or use an existing Azure AI Foundry resource) in a
   region that offers gpt-5-mini.
2. In Azure AI Foundry, **deploy the model** `gpt-5-mini` and name the deployment `gpt-5-mini`. The app uses
   the model setting as the deployment name, so if you name the deployment differently, set
   `GOLFPM_TRIAGE_MODEL` and `GOLFPM_REPLY_MODEL` to that name.
3. Copy the endpoint and a key (resource, **Keys and Endpoint**) into `.env`:

   ```
   AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com
   AZURE_OPENAI_API_KEY=<key>
   AZURE_OPENAI_API_VERSION=2025-04-01-preview
   ```

   When these are set the app uses Azure OpenAI; `OPENAI_API_KEY` can stay empty. Run the app locally once
   (`python -m uvicorn golfpm.api:app --port 8000`, see the README) to check the header shows **AI model connected**.

## Step 2. Deploy

From the repo root:

```bash
bash deploy/azure/deploy.sh
```

The script creates the resource group, the registry, the image build, the Container Apps environment and the
app, and prints the app's address. Change the defaults with environment variables if needed:

| Variable | Default |
|---|---|
| `GOLFPM_RG` | `golfpm-assist-rg` |
| `GOLFPM_LOCATION` | `eastus2` |
| `GOLFPM_APP` | `golfpm-assist` |
| `GOLFPM_ENV` | `golfpm-assist-env` |
| `GOLFPM_ACR` | `golfpmassist` plus 8 characters of the subscription id |

What it sends to Azure from your laptop:

| From | Becomes |
|---|---|
| `AZURE_OPENAI_API_KEY`, `OPENAI_API_KEY`, `GOLFPM_MAILBOX_PASSWORD` in `.env` | Container App secrets |
| `demo_config.json` | Container App secret `demo-config` (read through `GOLFPM_DEMO_CONFIG_JSON`) |
| Model, mailbox address and other non-secret settings in `.env` | Container App environment variables |

To ship a code change, pull or commit it and run the same command again: it builds a new image tagged with the
commit and updates the app in place.

## Step 3. Check it

- Open the printed address: the Dashboard should show **AI model connected**.
- `https://<app address>/api/health` returns `{"status": "ok", "mode": "LLM (Azure OpenAI, gpt-5-mini)", ...}`.
- With a mailbox configured, send one of the demo emails (docs/LIVE_DEMO.md) and watch Live activity.
- Logs: `az containerapp logs show -n golfpm-assist -g golfpm-assist-rg --follow`

## Step 4. Turn on sign-in (do this before sharing the address)

The console has no login of its own, so the address is public until you turn on Container Apps
authentication with Microsoft Entra ID:

1. Azure portal, Container App `golfpm-assist`, **Settings, Authentication**, **Add identity provider**.
2. Choose **Microsoft**, create a new app registration, set **Restrict access** to *Require authentication*
   and **Unauthenticated requests** to *HTTP 302 redirect*.
3. To limit it to named people: Entra ID, **Enterprise applications**, the new app, **Properties**, set
   *Assignment required* to Yes, then add Chris, Rajeev and the Rain Bird reviewers under **Users and groups**.

## How this pilot deployment behaves

- **One replica, always on** (`min = max = 1`): the mailbox poller must run continuously and only once, and
  the case store is SQLite inside the container.
- **Data resets on restart or redeploy**: cases, the audit trail and dashboard counts start fresh; the order
  data is rebuilt from `data/erp/*.csv`. Fine for a pilot and demos; the production steps below replace it.
- **Mailbox**: the Gmail or Google Workspace mailbox from the live demo works unchanged from Azure (IMAP and
  SMTP over TLS).
- **Remove everything**: `az group delete -n golfpm-assist-rg`

## From pilot to production on Azure

These follow the production architecture on slide 6. They are not built in this repo yet.

| Area | Pilot (this deployment) | Production |
|---|---|---|
| Mailbox | IMAP/SMTP polling of a demo mailbox | Microsoft Graph on the GolfPM Outlook shared mailbox: change notifications into Azure Service Bus, replies sent with Graph in the same thread |
| Agents | One container, LangGraph in process | Same agent code, workers scaled on the Service Bus queue |
| Case store and audit | SQLite in the container | Azure SQL Database or Azure Database for PostgreSQL |
| Orders | Synthetic ERP CSVs through the order connector | The connector pointed at Rain Bird's ERP or data platform (read-only) |
| Knowledge | Files in `data/kb` and `data/documents` | Azure AI Search index over approved guides and bulletins |
| Secrets and model access | Container App secrets, API key | Azure Key Vault and managed identity to Azure OpenAI (no keys) |
| Access | Entra ID sign-in on the app | Entra ID with Rain Bird groups (CSR, PM, admin), private networking |
| Monitoring | Container logs | Application Insights with alerts on errors, queue depth and time to first reply |
