"""Paths, static data loading and the admin-editable runtime config."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUNTIME = DATA / "runtime"
KB_DIR = DATA / "kb"

_lock = threading.Lock()


def _load_env_file() -> None:
    """Minimal .env loader so the demo needs no extra dependency."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():  # utf-8-sig: Windows Notepad may add a BOM
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value and not os.environ.get(key.strip()):
            os.environ[key.strip()] = value


_load_env_file()

# Accept OPENAI_KEY as an alias for the standard variable name.
if not os.environ.get("OPENAI_API_KEY") and os.environ.get("OPENAI_KEY"):
    os.environ["OPENAI_API_KEY"] = os.environ["OPENAI_KEY"]


def load_json(name: str):
    return json.loads((DATA / name).read_text())


CONTACTS = load_json("contacts.json")


def _merge_erp_contacts() -> None:
    """Accounts that exist only in the ERP customer master (data/erp) become known senders too."""
    import csv
    erp_dir = DATA / "erp"
    if not (erp_dir / "customers.csv").exists():
        return
    known = {a["id"] for a in CONTACTS["accounts"]}
    with open(erp_dir / "customers.csv", newline="") as fh:
        customers = list(csv.DictReader(fh))
    with open(erp_dir / "customer_contacts.csv", newline="") as fh:
        contacts = list(csv.DictReader(fh))
    for c in customers:
        if c["CUSTOMER_ID"] in known:
            continue
        emails = [x["EMAIL"].lower() for x in contacts if x["CUSTOMER_ID"] == c["CUSTOMER_ID"]]
        CONTACTS["accounts"].append({"id": c["CUSTOMER_ID"], "name": c["CUSTOMER_NAME"], "type": c["CUSTOMER_TYPE"].lower(),
                                     "domains": sorted({e.split("@")[1] for e in emails}), "contacts": emails})


_merge_erp_contacts()


def _load_demo() -> dict:
    """Real addresses for the live demo: GOLFPM_DEMO_CONFIG_JSON (the file's content, for cloud deployments where it
    is stored as a secret), else demo_config.json at the repo root (not committed)."""
    raw = os.environ.get("GOLFPM_DEMO_CONFIG_JSON", "").strip()
    path = ROOT / "demo_config.json"
    if not raw:
        if not path.exists():
            return {}
        raw = path.read_text(encoding="utf-8-sig")
    demo = json.loads(raw)
    accounts = {a["id"]: a for a in CONTACTS["accounts"]}
    for addr, acc_id in demo.get("contacts", {}).items():
        if acc_id in accounts and addr.lower() not in accounts[acc_id]["contacts"]:
            accounts[acc_id]["contacts"].append(addr.lower())
    return demo


DEMO = _load_demo()


def _load_orders() -> dict:
    """Order feed from the ERP connector (SQLite, built from data/erp/*.csv)."""
    try:
        from .connectors.orders import legacy_feed
        return legacy_feed()
    except Exception:  # connector unavailable: fall back to the small static file
        return load_json("orders.json")


ORDERS = _load_orders()
_DEFAULT_CONFIG = load_json("config.json")


def _config_path() -> Path:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    return RUNTIME / "config.json"


def get_config() -> dict:
    with _lock:
        path = _config_path()
        if path.exists():
            return json.loads(path.read_text())
        return copy.deepcopy(_DEFAULT_CONFIG)


def save_config(cfg: dict) -> dict:
    with _lock:
        _config_path().write_text(json.dumps(cfg, indent=2))
    return cfg


def update_config(patch: dict) -> dict:
    """Shallow-merge top-level keys; merge category settings per category."""
    cfg = get_config()
    for key, value in patch.items():
        if key == "categories" and isinstance(value, dict):
            for cat, settings in value.items():
                cfg["categories"].setdefault(cat, {}).update(settings)
        elif key == "ai_disclosure" and isinstance(value, dict):
            cfg["ai_disclosure"].update(value)
        else:
            cfg[key] = value
    return save_config(cfg)


def reset_config() -> dict:
    return save_config(copy.deepcopy(_DEFAULT_CONFIG))


def category_name(cat) -> str:
    if cat is None:
        return "None (ignored)"
    return get_config()["categories"][str(cat)]["name"]


def llm_enabled() -> bool:
    mode = os.environ.get("GOLFPM_MODE", "").lower()
    if mode == "offline":
        return False
    return bool(os.environ.get("OPENAI_API_KEY")) or azure_openai()


def azure_openai() -> bool:
    """Azure OpenAI is used when its endpoint and key are set (they take precedence over OPENAI_API_KEY)."""
    return bool(os.environ.get("AZURE_OPENAI_ENDPOINT") and os.environ.get("AZURE_OPENAI_API_KEY"))
