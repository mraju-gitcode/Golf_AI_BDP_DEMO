"""Category 1: Order status agent (guided workflow; the model only words the reply).

The workflow, not the model, decides whether the sender may see an order: order data is released
only to verified contacts of the account that placed it. Orders come from the ERP connector
(golfpm/connectors/orders.py), read-only.

Questions it answers from the data:
  - one or more orders by Rain Bird order number (SO-...) or customer PO
  - "what are our open orders?" (optionally for one ship-to site), with line-level status
  - shipped and delivered orders with carrier and tracking; partial shipments line by line
It hands to a person when there is no ship date in the data (backordered, on hold, not yet scheduled):
the agent never estimates dates.
"""
from __future__ import annotations

import re

from ..config import get_config
from ..connectors.orders import source
from ..erp import OPEN_STATUSES
from .. import llm
from .common import SO_RE, ack_text, decision, reply, summarize, wrap_reply

INVENTORY_RE = re.compile(r"\b(in stock|quick ship|stock check|availability|available)\b", re.I)
PO_REF_RE = re.compile(r"\bP\.?O\.?\s*(?:#|number|no\.?)?\s*:?\s*([A-Z]{2}-\d{3,5}|\d{4,6})\b", re.I)
OPEN_RE = re.compile(r"\b(open orders?|all (of )?(our|my) (open |current |outstanding )?orders|outstanding orders?|"
                     r"orders? (we have )?(open|outstanding|pending|on order)|what (do we have|is) on order|"
                     r"status of (all )?(our|my) orders|pending orders?|any orders? (still )?(open|outstanding))\b", re.I)


def lookup(text: str) -> list[tuple[str, dict | None]]:
    src = source()
    refs = [m.group(0).upper() for m in SO_RE.finditer(text)] + [m.group(1).upper() for m in PO_REF_RE.finditer(text)]
    seen, out = set(), []
    for r in refs:
        if r not in seen:
            seen.add(r)
            out.append((r, src.get(r)))
    return out


def _qty(l: dict) -> str:
    return f"{l['qty']} x {l['item']} ({l['description'].split(',')[0].lower()})"


def _ship(l: dict) -> str:
    text = f"shipped {l['ship_date']}"
    if l.get("carrier"):
        text += f" via {l['carrier']}"
    if l.get("tracking"):
        text += f", tracking {l['tracking']}"
    return text


def _line_status(l: dict) -> str:
    s = l["line_status"]
    if s == "Cancelled":
        return "cancelled"
    if s == "Delivered":
        return f"delivered {l['delivered_date']} ({_ship(l)})"
    if s == "Shipped":
        return _ship(l)
    if s == "Partially shipped":
        rest = l["qty"] - l["qty_shipped"]
        return f"{l['qty_shipped']} {_ship(l)}; remaining {rest} scheduled to ship {l['promised_date']}"
    if s == "Scheduled":
        return f"scheduled to ship {l['promised_date']}"
    if s == "Backordered":
        return "backordered, no ship date yet"
    if s == "On hold":
        return "on hold, under review"
    return "entered, ship date not yet scheduled"


def describe(o: dict) -> str:
    """Customer-safe status of one order. Never includes internal notes or hold reasons."""
    head = f"- {o['order_no']} (PO {o['customer_po']}), shipping to {o['ship_to']}"
    status = o["status"]
    if status == "Closed":
        when = max((l["delivered_date"] for l in o["lines"] if l["delivered_date"]), default="")
        return head + f": delivered{' ' + when if when else ''} and invoiced; this order is closed."
    if status == "Cancelled":
        return head + ": this order was cancelled."
    if len(o["lines"]) == 1:
        l = o["lines"][0]
        return head + f": {_qty(l)}, {_line_status(l)}."
    out = [head + f": {status.lower()}."]
    out += [f"    - {_qty(l)}: {_line_status(l)}" for l in o["lines"]]
    return "\n".join(out)


def _needs_person(o: dict) -> bool:
    """No ship date in the data for something the customer is waiting on."""
    if o["status"] in ("On hold", "Booked"):
        return True
    return any(l["line_status"] in ("Backordered", "On hold", "Booked") for l in o["lines"])


def handle(email: dict, intake: dict, triage: dict, case: dict) -> dict:
    text = intake["model_text"]
    sender = intake["sender"]
    owner = get_config()["categories"]["1"]["owner"]
    src = source()
    as_of = src.as_of()

    if sender["status"] in ("unknown", "lookalike"):
        body = ("For the security of our customers, order details can only be shared with the registered contacts "
                "on the account. Please write to us from the email address registered with your account, or ask the "
                "account's contact to get in touch, and include the order or PO number.")
        return decision("ask", f"Sender is {sender['status']}; no order data released",
                        customer_reply=reply("verification", wrap_reply(email, body)),
                        case_status="awaiting_customer", checks={"no_order_data": True})

    refs = lookup(text)
    if not refs:
        if INVENTORY_RE.search(text):
            return decision("route", "Inventory question; no on-hand inventory feed available to the agent (O-Q11)",
                            customer_reply=reply("ack", wrap_reply(email, ack_text("our Customer Service team"))),
                            forward={"to": owner, "summary": "Inventory availability request. " + summarize(email, text)},
                            teams={"to": owner, "text": f"Inventory check from {sender['account_name']}"},
                            case_status="routed")
        if OPEN_RE.search(text) and sender.get("account_id"):
            return _open_orders(email, text, sender, src, as_of)
        body = ("Thank you for your email. So we can look up the right order, please reply with the Rain Bird order "
                "number (for example SO-123456) or your purchase order (PO) number.")
        return decision("ask", "No order or PO number in the email", customer_reply=reply("ask", wrap_reply(email, body)),
                        case_status="awaiting_customer")

    allowed, blocked, missing = [], [], []
    for ref, order in refs:
        if order is None:
            missing.append(ref)
        elif order["customer_id"] != sender["account_id"]:
            blocked.append(ref)
        elif order["order_no"] not in [o["order_no"] for _, o in allowed]:
            allowed.append((ref, order))

    if blocked or missing or not allowed:
        why = []
        if blocked:
            why.append(f"{', '.join(blocked)} not linked to {sender['account_name']}")
        if missing:
            why.append(f"{', '.join(missing)} not found in the order system")
        return decision("route", "; ".join(why) or "No authorized order",
                        customer_reply=reply("ack", wrap_reply(email, ack_text("our Customer Service team"))),
                        forward={"to": owner, "summary": "Order status request needs a person: " + "; ".join(why)},
                        teams={"to": owner, "text": f"Order status handoff: {'; '.join(why)}"},
                        case_status="routed", checks={"no_order_data": True})

    no_date = [o for _, o in allowed if _needs_person(o)]
    if no_date:
        names = ", ".join(o["order_no"] for o in no_date)
        o = no_date[0]
        state = "on hold" if o["status"] == "On hold" else ("not yet scheduled" if o["status"] == "Booked" else "backordered")
        return decision("route", f"No ship date in the data for {names} ({state}); agent does not estimate dates (O-Q7)",
                        customer_reply=reply("ack", wrap_reply(email, ack_text(
                            "our Customer Service team", "We aim to respond within one business day."))),
                        forward={"to": owner, "summary": f"{names}: status {o['status']}, no ship date in the order system. Customer asks for an update."},
                        teams={"to": owner, "text": f"ETA needed for {names} ({sender['account_name']})"},
                        case_status="routed", checks={"no_order_data": True})

    orders = [o for _, o in allowed]
    extra = ""
    if triage.get("secondary_category") == 2:
        extra = "\n\nYour warranty request has been opened as a separate case and passed to our returns team, who will contact you."
    child = None
    if triage.get("secondary_category") == 2:
        child = {"category": 2, "summary": "Warranty request raised inside an order status email. " + summarize(email, text)}
    return _answer(email, orders, as_of, src, "Here is the latest status we have:", extra,
                   f"Status found for {', '.join(o['order_no'] for o in orders)}", child)


def _open_orders(email, text, sender, src, as_of) -> dict:
    site = next((s for s in src.sites(sender["account_id"]) if s.lower() in text.lower()), None)
    # open orders plus anything shipped but not yet delivered
    orders = [o for o in src.for_account(sender["account_id"], site=site) if o["status"] in (*OPEN_STATUSES, "Shipped")]
    where = f" for {site}" if site else ""
    if not orders:
        body = (f"Thank you for your email. Our order system shows no open orders{where} for {sender['account_name']} "
                f"as of {as_of}. If you are expecting an order, please reply with its order or PO number.")
        return decision("reply", f"No open orders for {sender['account_name']}{where}",
                        customer_reply=reply("answer", wrap_reply(email, body)),
                        checks={"needs_as_of": True, "allowed_orders": []}, case_status="answered",
                        sources=[{"title": src.source_name(), "as_of": as_of}])
    return _answer(email, orders[:12], as_of, src, f"Here are the open orders{where} for {sender['account_name']}:", "",
                   f"Open orders listed for {sender['account_name']}{where} ({len(orders)})", None)


def _answer(email, orders, as_of, src, lead, extra, reason, child) -> dict:
    lines = [describe(o) for o in orders]
    base = (lead + "\n\n" + "\n".join(lines) + f"\n\nThis information is from our order system as of {as_of}." + extra)
    drafted = None
    try:
        drafted = llm.write("Write a short order status reply. Keep every order line exactly as given, including order "
                            "numbers, dates, carriers and tracking numbers, and include the as-of statement verbatim.", base)
    except Exception:
        drafted = None
    keep = drafted and as_of in drafted and all(o["order_no"] in drafted for o in orders) and all(
        (l["tracking"] in drafted) for o in orders for l in o["lines"] if l.get("tracking") and l["qty_shipped"])
    body = drafted if keep else base
    return decision("reply", reason, customer_reply=reply("answer", wrap_reply(email, body)),
                    checks={"needs_as_of": True, "allowed_orders": [o["order_no"] for o in orders]},
                    case_status="answered", child_case=child,
                    sources=[{"title": src.source_name(), "as_of": as_of}])
