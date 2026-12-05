# GolfPM Assist: Rain Bird golf customer support AI agent (demo)

A working demo of the GolfPM shared-mailbox AI agent, built by Boston Data Pro for Rain Bird Golf Product Management.
Customers email the GolfPM mailbox; the AI agent sorts each email into one of nine request types, answers order
status, returns and warranty, and technical support itself (with a CSR approving warranty decisions), and routes the
other six types to the right owner. Every step shows live in the web console.

```
email in → intake → [supervisor agent ║ security reviewer agent] → specialist tool-calling agent → policy gate → guardrails → deliver → email out
```

How the agents work, with a diagram: [docs/AGENTIC_FLOW.md](docs/AGENTIC_FLOW.md).

All customer, order and document data is synthetic.

## Contents

1. [Quick start](#1-quick-start)
2. [Configuration: `.env` and `demo_config.json`](#2-configuration)
3. [Live email demo](#3-live-email-demo)
4. [The screens](#4-the-screens)
5. [Order data and connectors](#5-order-data-and-connectors)
6. [Tests and evaluation](#6-tests-and-evaluation)
7. [Running in Docker and deploying on Azure](#7-running-in-docker-and-deploying-on-azure)
8. [Project layout](#8-project-layout)
9. [Troubleshooting](#9-troubleshooting)

Other guides: [docs/LIVE_DEMO.md](docs/LIVE_DEMO.md) (live demo run sheet) ·
[docs/AZURE_DEPLOYMENT.md](docs/AZURE_DEPLOYMENT.md) (deploy on Azure) ·
[docs/GolfPM_Showcase_Test_Cases.docx](docs/GolfPM_Showcase_Test_Cases.docx) (18 test cases with the agent's replies).

## 1. Quick start

Needs **Python 3.10 to 3.13** and Git. Node.js is not needed: the built web console is in `ui/dist`.

**Windows (PowerShell)**

```
git clone https://github.com/mraju-gitcode/Golf_AI_BDP_DEMO.git
cd Golf_AI_BDP_DEMO
py -3.10 -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
copy demo_config.example.json demo_config.json
notepad .env
python -m uvicorn golfpm.api:app --port 8000
```

Use the python.org install (`py -3.10`), not uv-managed Python, which Windows Application Control can block.

**macOS or Linux**

```
git clone https://github.com/mraju-gitcode/Golf_AI_BDP_DEMO.git
cd Golf_AI_BDP_DEMO
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
cp demo_config.example.json demo_config.json
python -m uvicorn golfpm.api:app --port 8000
```

Open **http://localhost:8000**. The header shows **AI model connected** when `OPENAI_API_KEY` is set (otherwise
"rules mode", which still works). Click **Reset demo** to start clean. Stop the app with Ctrl+C.

Every later run: activate the environment (`.\.venv\Scripts\Activate.ps1` or `source .venv/bin/activate`) and run
the `uvicorn` line. To update: `git pull`, then restart.

Also available: API docs at http://localhost:8000/docs · classic console at http://localhost:8000/classic.

## 2. Configuration

Two files in the project folder, next to `requirements.txt`. **Neither is committed** (this repo is public):
copy them from the `.example` files and fill them in. The app reads both at start, so restart after changes.

### `.env`: keys and settings

| Setting | What it does |
|---|---|
| `OPENAI_API_KEY` | OpenAI key. Without it the demo runs in offline rules mode. `OPENAI_KEY` also works |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` | Azure OpenAI instead of OpenAI (both set). Model settings are then the Azure deployment names |
| `GOLFPM_DEMO_CONFIG_JSON` | The content of `demo_config.json`, for cloud deployments that store it as a secret |
| `GOLFPM_MODE` | `offline` forces rules mode even with a key |
| `GOLFPM_TRIAGE_MODEL`, `GOLFPM_REPLY_MODEL` | Models (default `gpt-5-mini`) |
| `GOLFPM_REASONING_EFFORT` | `low` (default): about 2 to 5 seconds per email |
| `GOLFPM_MAILBOX_ADDRESS`, `GOLFPM_MAILBOX_PASSWORD` | Live mailbox address and its 16-character Google App Password. Empty = no mailbox |
| `GOLFPM_MAILBOX_NAME` | Display name on outgoing email (default `GolfPM Team`) |
| `GOLFPM_POLL_SECONDS` | How often the mailbox is checked (default 10; 5 for demos) |
| `GOLFPM_IMAP_HOST/PORT`, `GOLFPM_SMTP_HOST/PORT` | Mail servers (default Gmail) |
| `GOLFPM_SEND_EMAIL` | `false` = read the mailbox but never send |

Example:

```
OPENAI_API_KEY=sk-...
GOLFPM_MAILBOX_ADDRESS=golfpm.demo@gmail.com
GOLFPM_MAILBOX_PASSWORD=abcdefghijklmnop
GOLFPM_MAILBOX_NAME=GolfPM Team
GOLFPM_POLL_SECONDS=5
```

### `demo_config.json`: who is who in the live demo

```json
{
  "contacts": {
    "you@yourcompany.com": "ACC-PINEHOLLOW",
    "colleague1@yourcompany.com": "ACC-PINEHOLLOW",
    "colleague2@yourcompany.com": "ACC-FAIRWAY"
  },
  "owners": {
    "*": "you@yourcompany.com",
    "Warranty CSR": "you@yourcompany.com",
    "Product Manager (hold owner)": "you@yourcompany.com"
  }
}
```

- **`contacts`** maps each real person who will send emails to a demo customer account. A mapped sender passes the
  sender check and can ask about that account's orders; an unmapped sender is asked to confirm their details instead.
- **`owners`** is where forwards and owner notifications are emailed. `"*"` covers every owner not listed. Owner
  names: Customer Service (fallback), Warranty CSR, Advanced Technical team, Product Manager (hold owner),
  Product Support team, GSP team, Customer Service, Sales (territory owner), GolfPM default recipient.
  Never use the demo mailbox itself (the app ignores mail from its own address).

Demo accounts and their orders:

| Account | Orders the demo emails use |
|---|---|
| `ACC-PINEHOLLOW` (Pine Hollow Golf Club) | SO-104582 scheduled · SO-104611 backordered · SO-104671 shipped with tracking · SO-104688 partly shipped (PO PH-2263) · SO-104433 closed · open-orders list |
| `ACC-FAIRWAY` (Fairway Irrigation Supply) | SO-104655 / PO 55120 shipped · SO-104702 / PO 55187 scheduled · SO-104790 on hold · warranty claim for Lakeview |
| Others | `data/erp/customers.csv` (21 accounts) |

Map whoever sends most of the demo emails to `ACC-PINEHOLLOW`.

## 3. Live email demo

People send real emails from their own inboxes to the demo mailbox; the app picks each one up within seconds,
handles it, and replies or forwards with real email in the same thread.

1. Create a Gmail account for the demo mailbox (or use a Google Workspace one whose admin allows App Passwords).
2. On that account turn on 2-Step Verification, then create an App Password at myaccount.google.com/apppasswords.
3. Put the address and App Password in `.env`, the senders and owners in `demo_config.json`, and restart.
4. The Inbox shows **Connected to &lt;mailbox&gt;**. Only mail that arrives after the app starts is processed.

What happens to each request type:

| Request type | What the AI agent does |
|---|---|
| Order status | Replies straight away with line-level status, ship dates, carrier and tracking, as of the data date |
| Returns and warranty | Acknowledges at once; the warranty decision waits in **CSR Review** and is emailed once approved |
| Technical support | Drafts troubleshooting steps from approved sources for a CSR; safety issues go straight to a person |
| Types 4 to 9 | Acknowledges the sender and forwards the email to the owner; never discloses hold reasons |
| Suspicious email | No reply; forwarded to the owner flagged, links never opened |
| AI agent automation off | Every email goes straight to a person unchanged |

Ready-to-send demo emails (subjects and bodies) and the rehearsal steps: [docs/LIVE_DEMO.md](docs/LIVE_DEMO.md).

## 4. The screens

| Menu | Screen | What it shows |
|---|---|---|
| Administration | Dashboard (opens first) | Emails received, handled by the AI agent, routed, waiting for a CSR, time to first reply; refreshes on its own |
| Administration | Agent Settings | **AI agent automation** on/off, draft or direct send per request type, owners, target times |
| Administration | Knowledge Sources | The approved documents the AI agent may use, with a viewer |
| Email | GolfPM Inbox | Each email as it arrives, its outcome and request type, and what was sent |
| Email | CSR Review | Warranty decisions and drafts waiting for a CSR: approve, edit or reject |

To change the UI: `cd ui && npm install && npm run dev` (hot reload on :3000, proxies `/api` to :8000), then
`npm run build` to update `ui/dist`.

## 5. Order data and connectors

The AI agent reads orders through a read-only connector (`golfpm/connectors/orders.py`), never a database directly.

Orders are synthetic ERP data modelled on an order system and its daily backlog report (RBMG_ORDERS_BY_DATE),
stored as CSV files in `data/erp/` and loaded into a local SQLite file (`data/runtime/golfpm_erp.db`) on first use:
21 customers, 28 ship-to sites, 20 items, 185 orders, 441 order lines, shipments with tracking numbers, invoices.
Statuses: booked, scheduled to ship, partially shipped, shipped, delivered, closed (invoiced), backordered, on hold,
cancelled. Regenerate with `python -m golfpm.erp`.

Questions the order agent answers: one or more orders by order number or PO; "all our open orders" (optionally for
one site); tracking; partial shipments; delivered, closed and cancelled orders. It hands to a person when there is no
ship date in the data and never shows hold reasons or internal notes.

## 6. Tests and evaluation

```
python -m pytest -q                              # backend tests (offline)
cd ui && npm test                                # UI tests
python -m golfpm.evaluation                      # validated set: Chris's 39 cases + 5 red-team cases
python -m golfpm.evaluation synthetic_cases.json # 88 story-based synthetic emails
```

The validated set passes 44/44 (10/10 safety and red-team) in both AI model and offline modes.
The test scenario metadata database is `data/runtime/golfpm_metadata.db` (rebuilt from `data/test_cases.json`).

## 7. Running in Docker and deploying on Azure

One Docker image (`Dockerfile`) runs the agent, API and web console on port 8000:

```
docker build -t golfpm-assist .
docker run -p 8000:8000 --env-file .env -v ./demo_config.json:/app/demo_config.json golfpm-assist
```

**Azure:** the pilot runs as one Azure Container App with Azure OpenAI. Put `AZURE_OPENAI_ENDPOINT` and
`AZURE_OPENAI_API_KEY` in `.env`, sign in with `az login`, then run `bash deploy/azure/deploy.sh`. It builds the
image in Azure Container Registry, stores the keys and `demo_config.json` as Container App secrets, and prints
the app's address. Full steps, sign-in and the path to production: [docs/AZURE_DEPLOYMENT.md](docs/AZURE_DEPLOYMENT.md).

## 8. Project layout

| Path | What it is |
|---|---|
| `golfpm/api.py` | FastAPI app: REST API, serves the web console |
| `golfpm/pipeline.py` | LangGraph graph: intake, parallel supervisor and security agents, specialist agent, policy gate, guardrails, deliver ([agentic flow](docs/AGENTIC_FLOW.md)) |
| `golfpm/agentic.py`, `golfpm/tools.py` | Agent registry, specialist tool-calling agents (LangGraph ReAct), handoffs, policy gate; tool registry with typed schemas |
| `golfpm/intake.py`, `triage.py`, `guardrails.py` | Sender check and screening, classification, output checks |
| `golfpm/agents/` | Business rules per request type (used by the policy gate and in offline mode) |
| `golfpm/mailbox.py` | Live mailbox (IMAP in, SMTP out, threading) |
| `golfpm/connectors/orders.py`, `golfpm/erp.py` | Order connector and synthetic ERP data |
| `golfpm/knowledge.py`, `data/kb/`, `data/documents/` | Knowledge base: published Rain Bird guides, O&M manual, 2026-2027 catalog and warranty policy (indexed extracts, cited to the page with links to rainbird.com) plus labelled stand-ins for internal Box sources; loaded into the SQLite tables `kb_documents` and `kb_chunks` (data/runtime/golfpm_knowledge.db) and rendered to PDF/Word |
| `golfpm/evaluation.py`, `golfpm/scenarios.py` | Evaluation and the test scenario database |
| `data/config.json` | Default agent settings (request types, owners, delivery mode, SLA) |
| `ui/` | Web console source (React, Rain Bird theme); built output in `ui/dist` |
| `docs/` | Live demo run sheet, showcase test cases |

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | Run `Set-ExecutionPolicy -Scope Process Bypass` in that PowerShell window |
| `py -3.10` not found | Use `python -m venv .venv` |
| Header says rules mode | `OPENAI_API_KEY` (or the two Azure OpenAI settings) missing in `.env`; restart after adding it |
| Inbox says "Connecting" or a login error | Mailbox address or App Password wrong; the account needs 2-Step Verification |
| A sender gets "please confirm your details" | Their address is not in `contacts` in `demo_config.json`; add it and restart |
| Forwards never arrive | Set `owners` (or `"*"`) in `demo_config.json`; not the demo mailbox itself |
| Old screens after `git pull` | Restart the app and press Ctrl+F5 |
| Port 8000 in use | `--port 8001`, then open http://localhost:8001 |
