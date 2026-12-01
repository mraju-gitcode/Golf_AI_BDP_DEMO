# GolfPM Assist on Snowflake: deployment guide

For: Chris Schultz (architecture) · From: Mani Raju · Branch: `live-email-demo` · December 2026

**Recommendation.** Run the existing app (agent, API and web console) as one container in **Snowpark Container
Services (SPCS)**, read order data from Snowflake tables, and connect the GitHub repo to Snowflake so code and data
come straight from the branch. No rewrite is needed. A **Streamlit in Snowflake** console is an optional second step:
a new front end, deployed from the same repo, that reads Snowflake data and calls the agent service.

The same Docker image also runs on **AWS** and **Azure**, so the three cloud options differ only in where the container,
the data and the model live (section 3).

Everything referenced below is in the repo:

| Path | What it is |
|---|---|
| `Dockerfile` | One image for the agent, API and React console (port 8000). `--platform linux/amd64` for Snowflake |
| `deploy/snowflake/01_setup.sql` | Role, warehouse, database `GOLFPM`, schemas `ERP` and `APP` |
| `deploy/snowflake/02_erp_tables.sql` | ERP order tables and the `RBMG_ORDERS_BY_DATE` view |
| `deploy/snowflake/03_load_data.sql` | Loads the synthetic order data from the Git repo (or a stage) |
| `deploy/snowflake/04_git_integration.sql` | GitHub connection: secret, API integration, Git repository, FETCH |
| `deploy/snowflake/05_external_access.sql` | Network rules, secrets and the external access integration |
| `deploy/snowflake/06_spcs_service.sql` | Compute pool, image repository, the service and its public endpoint |
| `deploy/snowflake/07_streamlit.sql` | Optional Streamlit in Snowflake app from the Git repo |
| `golfpm/connectors/orders.py` | Order connector: SQLite locally, Snowflake with `GOLFPM_ORDER_SOURCE=snowflake` |
| `golfpm/erp.py`, `data/erp/*.csv` | Synthetic ERP data (21 customers, 182 orders, 431 lines) and its generator |

## 1. How it fits together on Snowflake

```
Customer email ──> GolfPM mailbox ──(egress: Graph in production, Gmail IMAP/SMTP in the demo)──┐
                                                                                                  v
┌──────────────────────────── Snowflake account (Rain Bird) ─────────────────────────────────────────────┐
│  SPCS service GOLFPM_ASSIST (compute pool GOLFPM_POOL)                                                   │
│    container: agent pipeline + API + web console  ── public endpoint (Snowflake sign-in) ──> CSRs, admins │
│        │ reads (read-only)                     │ calls the model                                          │
│        v                                       v                                                          │
│  GOLFPM.ERP tables / RBMG_ORDERS_BY_DATE    OpenAI or Azure OpenAI (egress)  or  Snowflake Cortex (in account) │
│  GOLFPM.APP: Git repository clone, image repository, secrets, external access integration, Streamlit (optional) │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
GitHub (mraju-gitcode/Golf_AI_BDP_DEMO) ──(API integration + FETCH)──> GOLFPM.APP.GOLFPM_REPO
```

## 2. Two ways to put the UI on Snowflake

| | Route 1: existing app in SPCS (recommended now) | Route 2: Streamlit in Snowflake + agent in SPCS |
|---|---|---|
| UI | Current React console, served by the container | New Streamlit app (`streamlit/streamlit_app.py`, not written yet) |
| Agent and mailbox | Same container | SPCS service (Route 1's container without the UI) |
| Code from GitHub | Image built from the repo and pushed to the Snowflake image repository | `CREATE STREAMLIT ... FROM @repo/branches/...` |
| Data access | Order connector with the service's Snowflake token | `st.connection("snowflake")` in the app |
| Work | Build and push one image | Build the Streamlit UI, plus Route 1's service |
| Sign-in | Snowflake sign-in on the public endpoint | Snowsight, Snowflake roles |

Route 1 gets the demo running in Snowflake in about a day. Route 2 is the better long-term fit if Rain Bird wants
admins to live in Snowsight.

## 3. The three cloud options side by side

| Component | AWS | Azure | Snowflake |
|---|---|---|---|
| Run the container | ECS Fargate or App Runner | Azure Container Apps | Snowpark Container Services |
| Image registry | Amazon ECR | Azure Container Registry | Snowflake image repository (`CREATE IMAGE REPOSITORY`) |
| UI | Same container (or Amplify) | Same container | Same container, or Streamlit in Snowflake |
| Order data | Aurora/RDS or S3 + Athena (from PeopleSoft extract) | Azure SQL / Fabric | Snowflake tables (PeopleSoft feed already lands here, T-1) |
| Model | Amazon Bedrock (Claude) or OpenAI | Azure OpenAI | Cortex `AI_COMPLETE` (Claude and OpenAI models in Snowflake) or external via egress |
| Mailbox | Microsoft Graph (egress) | Microsoft Graph | Microsoft Graph via external access integration |
| Secrets | Secrets Manager | Key Vault | Snowflake secrets |
| Code from GitHub | CodePipeline / GitHub Actions | GitHub Actions | Git repository integration + GitHub Actions for the image |
| Case store and logs | DynamoDB / RDS, CloudWatch | Cosmos DB / PostgreSQL, App Insights | Snowflake tables, event table (service logs) |

Rajeev noted the PeopleSoft data feed (T-1) already reaches Snowflake, which makes Snowflake the shortest path
to real order data.

## 4. Before you start

- **Snowflake account** with Snowpark Container Services enabled (not every account or trial includes it; check with
  `SHOW COMPUTE POOL INSTANCE FAMILIES;`) and a role that can create integrations and compute pools (ACCOUNTADMIN).
- **Docker** (to build the image) and the **Snowflake CLI** (`snow`) for `snow spcs image-registry login`.
- **GitHub access** (section 5).
- An **OpenAI API key**, unless you use Cortex (section 8).

## 5. GitHub access

1. **Chris to the repo:** Mani adds Chris as a collaborator: GitHub, repo `mraju-gitcode/Golf_AI_BDP_DEMO`,
   Settings, Collaborators, Add people (Chris's GitHub username). Work on branch `live-email-demo`.
2. **Snowflake to the repo:** the repo is private, so Snowflake needs a credential:
   - **Fine-grained personal access token** (GitHub, Settings, Developer settings): only this repository,
     permission *Contents: Read-only*, short expiry. Goes into `GITHUB_PAT` in `04_git_integration.sql`.
   - or the **Snowflake GitHub App** (option 2 in that script), which avoids a token to rotate.
3. Snowflake keeps a **read-only clone**. After each push, refresh it with `ALTER GIT REPOSITORY GOLFPM.APP.GOLFPM_REPO FETCH;`
   Files are addressed as `@GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/<path>`.

## 6. Step by step (Route 1)

Run the scripts in order from a Snowsight worksheet (or `snow sql -f <file>`), replacing the `<...>` placeholders.

1. `01_setup.sql`: role `GOLFPM_APP_ROLE`, warehouse `GOLFPM_WH` (XSMALL, auto-suspend 60 s), database `GOLFPM`.
2. `02_erp_tables.sql`: the ERP tables and the `RBMG_ORDERS_BY_DATE` view.
3. `04_git_integration.sql`: connect GitHub, then `FETCH` and `LS` to see the files.
4. `03_load_data.sql`: load `data/erp/*.csv` straight from the repo clone. Expect 182 orders.
5. `05_external_access.sql`: allow the model endpoint, the mailbox and PyPI; store the OpenAI key and mailbox
   login as Snowflake secrets.
6. Build and push the image (from the repo folder):
   ```
   docker build --platform linux/amd64 -t <repository_url>/golfpm-assist:latest .
   snow spcs image-registry login
   docker push <repository_url>/golfpm-assist:latest
   ```
   `<repository_url>` comes from `SHOW IMAGE REPOSITORIES;` in `06_spcs_service.sql`.
7. `06_spcs_service.sql`: compute pool, service and public endpoint. `SHOW ENDPOINTS IN SERVICE GOLFPM_ASSIST;`
   gives the URL (`ingress_url`); users sign in with Snowflake.
8. Smoke test: open the URL, Dashboard loads; send an order-status email to the demo mailbox and see the reply.

Updating: push to GitHub, rebuild and push the image, then `ALTER SERVICE GOLFPM_ASSIST FROM SPECIFICATION $$ ... $$;`
(same spec) or suspend and resume the service. A GitHub Actions workflow can do the build and push on every merge.

## 7. Order data

- Tables mirror what PeopleSoft and the daily RBMG_ORDERS_BY_DATE report hold: `CUSTOMERS`, `SHIP_TO_SITES`,
  `CUSTOMER_CONTACTS`, `ITEMS`, `ORDER_HEADERS`, `ORDER_LINES`, `SHIPMENTS`, `INVOICES`, `FEED_METADATA` (as-of time).
- Order statuses: Booked, Scheduled to ship, Partially shipped, Shipped, Delivered, Closed (invoiced),
  Backordered, On hold, Cancelled. Line-level status, promised dates, carriers and tracking numbers.
- The app only reads. The connector (`golfpm/connectors/orders.py`) runs the same SQL on SQLite and Snowflake.
  In SPCS it signs in with the service token at `/snowflake/session/token`; outside Snowflake it uses
  `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` and a password or key file.
- For real data: replace the tables with views over Rain Bird's PeopleSoft extract, keeping the column names, and
  grant the app role `SELECT` only. Nothing else changes.
- The data is synthetic (invented customers, orders and tracking numbers). Regenerate with `python -m golfpm.erp`.

## 8. Model options on Snowflake

| Option | How | Data leaves Snowflake? | Code change |
|---|---|---|---|
| A. OpenAI (current demo) | Egress to `api.openai.com`, key in a Snowflake secret | Yes, to OpenAI | None |
| B. Azure OpenAI | Egress to `<resource>.openai.azure.com` | Yes, to Rain Bird's Azure tenant | Endpoint settings |
| C. Snowflake Cortex | `AI_COMPLETE` with a Claude or OpenAI model hosted in Snowflake | No (cross-region inference may apply) | Swap the model call in `golfpm/llm.py` |

Option C keeps email content inside the Snowflake account, which helps the Tech Intake review. Model availability
depends on region; accounts outside the main regions set `CORTEX_ENABLED_CROSS_REGION`. Check the current model list
before committing.

## 9. Cost knobs

- Warehouse `GOLFPM_WH`: XSMALL with 60-second auto-suspend; it only runs for order queries.
- Compute pool `GOLFPM_POOL`: one `CPU_X64_XS` node. The service with a public endpoint runs continuously while it
  is up; suspend it between demos with `ALTER SERVICE GOLFPM_ASSIST SUSPEND;` (and `ALTER COMPUTE POOL ... SUSPEND`).
- Cortex (option C) is billed per token in Snowflake credits.

## 10. Open points to confirm

1. SPCS and Cortex availability in Rain Bird's Snowflake account and region.
2. Whether the PeopleSoft feed in Snowflake has line-level ship dates and tracking (key question 5).
3. Mailbox access from Snowflake: Microsoft Graph egress needs Rain Bird IT approval (key question 9).
4. Who signs in to the console (Snowflake users vs Entra ID single sign-on).
5. Case store and audit log: keep in the container (SQLite, demo) or move to Snowflake tables (production).
6. Some steps above were checked against Snowflake's documentation but not yet run in a Snowflake account;
   the first run will confirm the exact grants needed.

## Sources (Snowflake documentation)

- [Setting up Snowflake to use Git](https://docs.snowflake.com/en/developer-guide/git/git-setting-up) ·
  [Git overview](https://docs.snowflake.com/en/developer-guide/git/git-overview) ·
  [ALTER GIT REPOSITORY](https://docs.snowflake.com/en/sql-reference/sql/alter-git-repository)
- [CREATE STREAMLIT](https://docs.snowflake.com/en/sql-reference/sql/create-streamlit) ·
  [Create your Streamlit app](https://docs.snowflake.com/en/developer-guide/streamlit/app-development/creating-your-app) ·
  [Secrets and configuration](https://docs.snowflake.com/en/developer-guide/streamlit/app-development/secrets-and-configuration) ·
  [Container runtime default (BCR-2342)](https://docs.snowflake.com/en/release-notes/bcr-bundles/2026_06/bcr-2342)
- [External network access](https://docs.snowflake.com/en/developer-guide/external-network-access/creating-using-external-network-access)
- [SPCS tutorial 1](https://docs.snowflake.com/en/developer-guide/snowpark-container-services/tutorials/tutorial-1) ·
  [Working with services](https://docs.snowflake.com/en/developer-guide/snowpark-container-services/working-with-services) ·
  [CREATE COMPUTE POOL](https://docs.snowflake.com/en/sql-reference/sql/create-compute-pool)
- [Cortex AI models and regional availability](https://docs.snowflake.com/en/user-guide/snowflake-cortex/aisql-regional-availability)
