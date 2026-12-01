"""Order data connector: read-only access to the ERP order tables.

The agent never talks to a database directly; it asks this connector. Two back ends share the same
tables and SQL (see golfpm/erp.py and deploy/snowflake/):

  GOLFPM_ORDER_SOURCE=sqlite     (default) data/runtime/golfpm_erp.db, built from data/erp/*.csv
  GOLFPM_ORDER_SOURCE=snowflake  the same tables in Snowflake (database/schema from env, see below)

Snowflake settings (env): SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_PASSWORD or SNOWFLAKE_PRIVATE_KEY_FILE,
SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE, SNOWFLAKE_SCHEMA, SNOWFLAKE_ROLE. Inside Snowpark Container Services the
OAuth token at /snowflake/session/token is used automatically. Requires `pip install snowflake-connector-python`.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path

from .. import erp

OPEN = erp.OPEN_STATUSES

_HEADER_SQL = """
SELECT h.ORDER_NO, h.CUSTOMER_ID, c.CUSTOMER_NAME, h.CUSTOMER_PO, s.SITE_NAME, h.ORDER_DATE, h.REQUESTED_DATE,
       h.ORDER_STATUS, h.HOLD_CODE, h.INTERNAL_NOTE
FROM ORDER_HEADERS h
JOIN CUSTOMERS c ON c.CUSTOMER_ID = h.CUSTOMER_ID
JOIN SHIP_TO_SITES s ON s.SITE_ID = h.SITE_ID
"""
_LINES_SQL = """
SELECT l.ORDER_NO, l.LINE_NO, l.ITEM_ID, i.DESCRIPTION, l.QTY_ORDERED, l.QTY_SHIPPED, l.QTY_BACKORDERED, l.LINE_STATUS,
       l.PROMISED_SHIP_DATE, l.SHIP_DATE, l.DELIVERED_DATE, sh.CARRIER, sh.TRACKING_NO
FROM ORDER_LINES l
JOIN ITEMS i ON i.ITEM_ID = l.ITEM_ID
LEFT JOIN SHIPMENTS sh ON sh.SHIPMENT_ID = l.SHIPMENT_ID
"""
_H = ["order_no", "customer_id", "customer_name", "customer_po", "ship_to", "order_date", "requested_date", "status",
      "hold_code", "internal_note"]
_L = ["order_no", "line_no", "item", "description", "qty", "qty_shipped", "qty_backordered", "line_status",
      "promised_date", "ship_date", "delivered_date", "carrier", "tracking"]


def _clean(v):
    return None if v in ("", None) else v


class OrderSource:
    """Read-only order lookups. Every method returns plain dicts."""
    name = "base"

    def _query(self, sql: str, params: tuple = ()) -> list[tuple]:
        raise NotImplementedError

    def as_of(self) -> str:
        return self._query("SELECT AS_OF FROM FEED_METADATA")[0][0]

    def source_name(self) -> str:
        return self._query("SELECT SOURCE FROM FEED_METADATA")[0][0]

    def _orders(self, where: str, params: tuple) -> list[dict]:
        heads = [dict(zip(_H, map(_clean, r))) for r in self._query(_HEADER_SQL + " WHERE " + where + " ORDER BY h.ORDER_DATE DESC", params)]
        if not heads:
            return []
        ids = tuple(h["order_no"] for h in heads)
        marks = ",".join([self.mark] * len(ids))
        lines = [dict(zip(_L, map(_clean, r))) for r in self._query(_LINES_SQL + f" WHERE l.ORDER_NO IN ({marks}) ORDER BY l.ORDER_NO, l.LINE_NO", ids)]
        for h in heads:
            h["lines"] = [l for l in lines if l["order_no"] == h["order_no"]]
            for l in h["lines"]:
                for k in ("qty", "qty_shipped", "qty_backordered", "line_no"):
                    l[k] = int(l[k] or 0)
        return heads

    def get(self, ref: str) -> dict | None:
        """By Rain Bird order number (SO-...) or customer PO."""
        m = self.mark
        found = self._orders(f"UPPER(h.ORDER_NO) = {m} OR h.CUSTOMER_PO = {m}", (ref.upper(), ref))
        return found[0] if found else None

    def for_account(self, customer_id: str, open_only: bool = False, site: str | None = None, limit: int = 25) -> list[dict]:
        m = self.mark
        where, params = f"h.CUSTOMER_ID = {m}", [customer_id]
        if open_only:
            where += f" AND h.ORDER_STATUS IN ({','.join([m] * len(OPEN))})"
            params += list(OPEN)
        if site:
            where += f" AND UPPER(s.SITE_NAME) = {m}"
            params.append(site.upper())
        return self._orders(where, tuple(params))[:limit]

    def sites(self, customer_id: str) -> list[str]:
        return [r[0] for r in self._query(f"SELECT SITE_NAME FROM SHIP_TO_SITES WHERE CUSTOMER_ID = {self.mark}", (customer_id,))]

    def all_orders(self) -> list[dict]:
        return self._orders("1 = 1", ())


class SQLiteOrderSource(OrderSource):
    name = "sqlite"
    mark = "?"

    def __init__(self, path: Path | None = None):
        self.path = erp.build_sqlite(path or erp.DB_PATH)
        self._local = threading.local()

    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = self._local.con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        return con

    def _query(self, sql, params=()):
        return self._con().execute(sql, params).fetchall()


class SnowflakeOrderSource(OrderSource):  # pragma: no cover - needs a Snowflake account
    name = "snowflake"
    mark = "%s"

    def __init__(self):
        import snowflake.connector  # noqa: PLC0415  (optional dependency)
        kw = {k: os.environ[e] for k, e in [("account", "SNOWFLAKE_ACCOUNT"), ("warehouse", "SNOWFLAKE_WAREHOUSE"),
                                              ("database", "SNOWFLAKE_DATABASE"), ("schema", "SNOWFLAKE_SCHEMA"),
                                              ("role", "SNOWFLAKE_ROLE")] if os.environ.get(e)}
        token = Path("/snowflake/session/token")
        if token.exists():  # running inside Snowpark Container Services
            kw.update(host=os.environ.get("SNOWFLAKE_HOST"), authenticator="oauth", token=token.read_text())
        else:
            kw["user"] = os.environ["SNOWFLAKE_USER"]
            if os.environ.get("SNOWFLAKE_PRIVATE_KEY_FILE"):
                kw["private_key_file"] = os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"]
            else:
                kw["password"] = os.environ["SNOWFLAKE_PASSWORD"]
        self._con = snowflake.connector.connect(**kw)
        self._lock = threading.Lock()

    def _query(self, sql, params=()):
        with self._lock:
            cur = self._con.cursor()
            try:
                cur.execute(sql, params)
                return [tuple("" if v is None else str(v) for v in r) for r in cur.fetchall()]
            finally:
                cur.close()


@lru_cache(maxsize=1)
def source() -> OrderSource:
    kind = os.environ.get("GOLFPM_ORDER_SOURCE", "sqlite").lower()
    return SnowflakeOrderSource() if kind == "snowflake" else SQLiteOrderSource()


def legacy_feed() -> dict:
    """The old orders.json shape (one row per order), used by guardrails and the daily-report document."""
    src = source()
    orders = []
    for o in src.all_orders():
        shipped = [l for l in o["lines"] if l["ship_date"]]
        orders.append({
            "order_no": o["order_no"], "customer_po": o["customer_po"], "sold_to": o["customer_id"], "ship_to": o["ship_to"],
            "status": o["status"],
            "ship_date": max((l["ship_date"] for l in shipped), default=None) or min((l["promised_date"] for l in o["lines"] if l["promised_date"]), default=None),
            "carrier": next((l["carrier"] for l in shipped if l["carrier"]), None),
            "tracking": next((l["tracking"] for l in shipped if l["tracking"]), None),
            "lines": "; ".join(f"{l['item']} {l['description'].split(',')[0].lower()} x {l['qty']}" for l in o["lines"]),
            "internal_note": o["internal_note"] or "",
        })
    return {"_note": "SYNTHETIC ERP order data (see golfpm/erp.py). Invented orders only.",
            "source": src.source_name(), "as_of": src.as_of(), "orders": orders}
