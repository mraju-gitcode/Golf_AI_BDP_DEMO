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
- `https://<app address>/api/health` returns `{"status": "ok", "mode": "LLM (Azure OpenAI, gpt-5-mini)", ...}`,
  plus `mailbox.connected` (true once the mailbox login works) and `warmup.done` / `warmup.model` (the knowledge
  and order databases are built and the model answered, about 10 seconds after start).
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

## CI/CD with GitHub Actions

Two workflows in `.github/workflows`:

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | Every pull request and every push to a branch other than main | Unit tests, the 44-case evaluation (offline, no keys), container build |
| `deploy-azure.yml` | Every push to main (code changes, not docs) and on demand | Runs CI, builds the image in ACR tagged with the commit, moves the container app to it, checks `/api/health` |

The deploy workflow only changes the image: secrets and settings stay on the container app from Step 2. It
signs in to Azure with OpenID Connect, so no Azure password or key is stored in GitHub. Until the variables
below exist it skips the deploy and only runs CI.

One-time setup, after Step 2 has created the resource group, registry and app:

```bash
RG=golfpm-assist-rg; APP=golfpm-assist; REPO=mraju-gitcode/Golf_AI_BDP_DEMO
ACR=$(az acr list -g $RG --query "[0].name" -o tsv)
SUB=$(az account show --query id -o tsv); TENANT=$(az account show --query tenantId -o tsv)
CLIENT=$(az ad app create --display-name golfpm-assist-github --query appId -o tsv)
az ad sp create --id $CLIENT -o none
az role assignment create --assignee $CLIENT --role Contributor --scope /subscriptions/$SUB/resourceGroups/$RG -o none
az role assignment create --assignee $CLIENT --role AcrPush --scope $(az acr show -n $ACR --query id -o tsv) -o none
az ad app federated-credential create --id $CLIENT --parameters '{"name":"github-production","issuer":"https://token.actions.githubusercontent.com","subject":"repo:'$REPO':environment:production","audiences":["api://AzureADTokenExchange"]}'
echo "AZURE_CLIENT_ID=$CLIENT AZURE_TENANT_ID=$TENANT AZURE_SUBSCRIPTION_ID=$SUB AZURE_RESOURCE_GROUP=$RG AZURE_ACR_NAME=$ACR AZURE_CONTAINERAPP_NAME=$APP"
```

Then in GitHub, **Settings, Environments**, create an environment named `production` (optionally with a
required reviewer, so each deploy waits for approval), and under **Settings, Secrets and variables, Actions,
Variables** add the six values printed above. The next push to main deploys; **Actions, Deploy to Azure, Run
workflow** deploys on demand.

**Before a live demo:** do not push to main in the hour before. A deploy starts a new revision, and for a
few seconds the old and the new revision both watch the mailbox, so an email arriving in that window can be
answered twice; the new revision also starts with an empty case history.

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
