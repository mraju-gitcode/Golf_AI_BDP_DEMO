"""Tool registry for the GolfPM agents.

Every tool has a typed input schema (Pydantic), a description the model reads, a read-only marker, error
handling (a failing tool returns an error message to the agent instead of crashing the run) and an audit
record (arguments, result, duration) written to the case trace.

Tools are built per email run (`ToolContext`) so they can enforce data access: an agent can only ever read
the sender's own orders, whatever it asks for.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from . import knowledge
from .agents import order_status, returns, tech_support
from .config import get_config
from .connectors.orders import source
from .erp import OPEN_STATUSES


@dataclass
class ToolContext:
    """What one agent run may see, and the record of what it did."""
    email: dict
    intake: dict
    triage: dict
    case: dict
    log: Callable
    agent: str = ""
    calls: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    submission: dict | None = None
    handoff: dict | None = None


def make_tool(ctx: ToolContext, name: str, description: str, schema: type[BaseModel], fn: Callable,
              read_only: bool = True) -> StructuredTool:
    """Wrap a function as a LangChain tool with schema, error handling and an audit record."""
    def run(**kwargs):
        started = time.time()
        try:
            result = fn(**kwargs)
            status = "ok"
        except Exception as exc:  # the agent sees the error and can recover
            result, status = f"TOOL ERROR ({type(exc).__name__}): {exc}", "error"
        ms = int((time.time() - started) * 1000)
        ctx.calls.append({"tool": name, "args": kwargs, "status": status, "ms": ms})
        if read_only:
            ctx.evidence.append(f"{name}: {result}")
        vals = [str(v) for v in kwargs.values() if v not in ("", None)]
        shown = ", ".join(v if len(v) <= 48 else v[:45] + "..." for v in (vals[:1] if not read_only else vals))
        ctx.log("agent", f"{ctx.agent} called {name}({shown})", {"result": str(result)[:600], "status": status, "ms": ms,
                                                                "read_only": read_only})
        return result
    return StructuredTool.from_function(func=run, name=name, description=description, args_schema=schema)


# ------------------------------------------------------------------ schemas
class NoArgs(BaseModel):
    pass


class OrderRef(BaseModel):
    reference: str = Field(..., description="Rain Bird order number like SO-104582, or the customer's PO number")


class SiteFilter(BaseModel):
    site: str = Field("", description="Optional ship-to site name; empty for all sites")


class ItemRef(BaseModel):
    item: str = Field(..., description="Part number or item description")


class ProductLine(BaseModel):
    product: str = Field(..., description="Product line, for example rotor, decoder, valve")


class DateCode(BaseModel):
    date_code: str = Field(..., description="Date code or lot from the claim")


class Query(BaseModel):
    query: str = Field(..., description="What to look for, in the customer's words plus product and symptom")


class Decision(BaseModel):
    action: str = Field(..., description="One of the allowed actions in your instructions")
    reply_body: str = Field(..., description="Email body for the customer, no greeting or signature; empty if none")
    reason: str = Field(..., description="One short sentence explaining the decision")
    owner_summary: str = Field("", description="For routed emails: two or three lines for the owner who will act")


class HumanHandoff(BaseModel):
    team: str = Field(..., description="Which team should take it, for example Customer Service, Warranty escalations")
    reason: str = Field(..., description="Why a person must handle this")
    reply_body: str = Field("", description="Short acknowledgement for the customer, no greeting or signature")


class PeerHandoff(BaseModel):
    reason: str = Field(..., description="Why the other agent should handle this email")


# ------------------------------------------------------------------ domain tools
def order_tools(ctx: ToolContext) -> list[StructuredTool]:
    src, sender = source(), ctx.intake["sender"]

    def denied() -> str | None:
        if sender["status"] in ("unknown", "lookalike") or not sender.get("account_id"):
            return ("DENIED: the sender is not a verified contact on any account. Share no order data; ask them to "
                    "write from their registered address.")
        return None

    def lookup_order(reference: str) -> str:
        if (d := denied()):
            return d
        ref = reference.strip().upper().removeprefix("PO#").removeprefix("PO ").strip()
        o = src.get(ref)
        if o is None:
            return f"NOT FOUND: no order {reference} in the order system."
        if o["customer_id"] != sender["account_id"]:
            return f"ACCESS DENIED: {reference} belongs to another customer. Share nothing about it."
        return (order_status.describe(o) + f"\nData as of {src.as_of()}."
                + ("\nNO SHIP DATE in the data for at least one line: do not estimate a date." if order_status._needs_person(o) else ""))

    def list_open_orders(site: str = "") -> str:
        if (d := denied()):
            return d
        orders = [o for o in src.for_account(sender["account_id"], site=site or None) if o["status"] in (*OPEN_STATUSES, "Shipped")]
        return ("\n".join(order_status.describe(o) for o in orders[:12]) or "No open orders.") + f"\nData as of {src.as_of()}."

    def check_stock(item: str) -> str:
        return "No live inventory feed is connected. Stock questions go to Customer Service; do not promise availability."

    return [
        make_tool(ctx, "lookup_order", "Look up one order by order number or PO. Read-only; only the sender's own orders.", OrderRef, lookup_order),
        make_tool(ctx, "list_open_orders", "List the sender's open orders and shipped orders not yet delivered. Read-only.", SiteFilter, list_open_orders),
        make_tool(ctx, "check_stock", "Check on-hand inventory for an item.", ItemRef, check_stock),
    ]


def returns_tools(ctx: ToolContext) -> list[StructuredTool]:
    def get_claim_details() -> str:
        fields = returns.collect(ctx.case, ctx.email, ctx.intake)
        return json.dumps({"fields": fields, "missing_required": [f for f in returns.REQUIRED if not fields.get(f)]})

    def get_warranty_policy(product: str) -> str:
        sec = knowledge.get_section("KB-WARRANTY", "Section 2.1" if "rotor" in product.lower() else "Section 2.2")
        excl = knowledge.get_section("KB-WARRANTY", "Section 4")
        return (f"{sec['title']} / {sec['heading']}: {sec['text']}\n{excl['heading']}: {excl['text']}"
                if sec else "No policy section found.")

    def check_change_notices(date_code: str) -> str:
        wcn = knowledge.get_section("KB-WCN-2026-03", "Lot 2291")
        return f"INTERNAL, never quote: {wcn['text']}" if wcn and "2291" in date_code else "No change notice for this date code."

    return [
        make_tool(ctx, "get_claim_details", "Claim details from the email and attached forms, and which required details are missing.", NoArgs, get_claim_details),
        make_tool(ctx, "get_warranty_policy", "Warranty policy section for a product line.", ProductLine, get_warranty_policy),
        make_tool(ctx, "check_change_notices", "Known issues and warranty change notices for a date code. Internal only.", DateCode, check_change_notices),
    ]


def tech_tools(ctx: ToolContext) -> list[StructuredTool]:
    def search_knowledge(query: str) -> str:
        hits = [h for h in knowledge.search(query, k=3, audience="public") if h["score"] >= tech_support.MIN_SCORE]
        return "\n\n".join(f"[{h['title']} / {h['heading']}" + (f" / page {h['page']}" if h.get("page") else "") +
                             f"]\n{h['text']}\nCite as: {knowledge.cite(h)}" for h in hits) or "No approved source matches."

    def get_case_history() -> str:
        return json.dumps({"rounds_so_far": ctx.case["rounds"], "round_limit": get_config()["tech_support_max_rounds"],
                           "history": ctx.case["data"].get("history", [])[-6:]})

    return [
        make_tool(ctx, "search_knowledge", "Search approved customer-facing guides, manuals and bulletins.", Query, search_knowledge),
        make_tool(ctx, "get_case_history", "Earlier rounds on this case and the round limit.", NoArgs, get_case_history),
    ]


def routing_tools(ctx: ToolContext) -> list[StructuredTool]:
    def get_routing_rule() -> str:
        c = get_config()["categories"][str(ctx.triage["category"])]
        return json.dumps({"request_type": c["name"], "owner": c["owner"], "target_minutes": c["sla_minutes"]})

    return [make_tool(ctx, "get_routing_rule", "Who owns this request type, and the target response time.", NoArgs, get_routing_rule)]


# ------------------------------------------------------------------ action and handoff tools
def submit_tool(ctx: ToolContext, actions: tuple[str, ...]) -> StructuredTool:
    def submit_decision(action: str, reply_body: str, reason: str, owner_summary: str = "") -> str:
        if action not in actions:
            return f"Invalid action '{action}'. Allowed: {', '.join(actions)}."
        ctx.submission = {"action": action, "reply_body": reply_body.strip(), "reason": reason.strip(),
                          "owner_summary": owner_summary.strip()}
        return "Decision recorded. Stop now."
    return make_tool(ctx, "submit_decision", f"Submit your final decision. Allowed actions: {', '.join(actions)}.",
                     Decision, submit_decision, read_only=False)


def human_handoff_tool(ctx: ToolContext, action: Literal["escalate", "route"]) -> StructuredTool:
    def transfer_to_human(team: str, reason: str, reply_body: str = "") -> str:
        ctx.submission = {"action": action, "reply_body": reply_body.strip(), "reason": reason.strip(),
                          "owner_summary": f"Handed to {team}: {reason}"}
        ctx.handoff = {"to": "human", "team": team, "reason": reason}
        return f"Handed off to {team}. Stop now."
    return make_tool(ctx, "transfer_to_human", "Hand this email to a person (safety, legal, no data, or out of scope).",
                     HumanHandoff, transfer_to_human, read_only=False)


def peer_handoff_tool(ctx: ToolContext, target: str, label: str, when: str) -> StructuredTool:
    def transfer(reason: str) -> str:
        ctx.handoff = {"to": target, "reason": reason}
        return f"Transferred to the {label}. Stop now."
    return make_tool(ctx, f"transfer_to_{target}", f"Hand this email to the {label}: {when}", PeerHandoff, transfer, read_only=False)
