"""Multi-agent orchestration graph (LangGraph StateGraph).

    intake ─┬─> [supervisor agent ║ security reviewer agent]   parallel branches
            │                 └──────┬──────┘
            │                       plan ──handoff──> order_status_agent | returns_agent | tech_support_agent | routing_agent
            ├─> follow-up agent ──handoff──┘              specialists hand off to each other (Command goto) or to a person
            │                                                    │
            │                                               policy gate ──> guardrails (rules, LLM judge in background) ──> deliver
            └─> deliver (duplicate, auto-reply, CSR-owned thread, reply on a routed case)

Specialist agents (golfpm/agentic.py) plan and act with tools; the policy gate and output checks keep
every control decision deterministic: who may see what, round limits, approvals, the automation switch.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from langgraph.types import Command

from concurrent.futures import ThreadPoolExecutor

from . import agentic, guardrails, llm, store
from .agents import followup
from .agents.common import PO_RE, decision, summarize
from .config import get_config, llm_enabled
from .intake import content_hash, normalize_subject, run_intake
from .triage import run_triage

PIPELINE_LOCK = threading.RLock()
JUDGES = ThreadPoolExecutor(max_workers=4, thread_name_prefix="golfpm-judge")
AGENT_CATEGORIES = (1, 2, 3)


class State(TypedDict, total=False):
    email: dict
    intake: dict
    case: dict
    triage: dict
    security: dict
    run: dict
    hops: int
    handoff_note: str
    followup: dict
    decision: dict
    guard: list
    next: str
    started: float
    is_new_case: bool


def _log(state: State, step: str, title: str, detail: dict | None = None):
    store.log(state["case"]["id"] if state.get("case") else None, state["email"]["id"], step, title, detail)


# ---------------- nodes ----------------
def node_intake(state: State) -> State:
    email = state["email"]
    intake = run_intake(email)
    state["intake"] = intake
    email["content_hash"] = content_hash(email["from"], email["subject"], email["body"])

    dup = store.find_duplicate(email["content_hash"])
    case = None
    if email.get("thread_id"):
        case = store.case_by_thread(email["thread_id"])
    if case is None and re.match(r"^\s*(re|automatic reply|auto reply)\s*:", email["subject"], re.I):
        for c in store.list_cases():
            if normalize_subject(c["subject"]) == normalize_subject(email["subject"]) and (
                    c["account_id"] == intake["sender"]["account_id"] or c["sender"] == email["from"]):
                case = c
                break
    if dup and case is None:
        case = store.get_case(dup["case_id"]) if dup.get("case_id") else None
    if case is None:
        email["thread_id"] = email.get("thread_id") or f"THR-{email['id']}"
        case = store.create_case(email["thread_id"], email["from"], email["subject"], intake["sender"]["account_id"])
        state["is_new_case"] = True
    else:
        email["thread_id"] = case["thread_id"]
    email["case_id"] = case["id"]
    state["case"] = case
    store.save_email(email)  # saved after the duplicate check so it does not match itself

    _log(state, "intake", "Email received", {"from": email["from"], "subject": email["subject"],
                                             "case": case["id"], "thread": case["thread_id"]})
    _log(state, "intake", f"Sender check: {intake['sender']['status']}", intake["sender"])
    if intake["links"]:
        _log(state, "intake", f"{len(intake['links'])} link(s) found and NOT opened (policy G-A5)", {"links": intake["links"]})
    if intake["attachments"]:
        _log(state, "intake", "Attachment screening", {"attachments": intake["attachments"]})
    if intake["pii_masked"]:
        _log(state, "intake", "Sensitive data masked before any model or log", {"masked": intake["pii_masked"]})
    if intake["injections"]:
        _log(state, "intake", "Injected instructions detected and removed (treated as data)", {"removed": intake["injections"]})

    case["data"].setdefault("history", []).append({"from_party": "customer", "excerpt": summarize(email, intake["model_text"], 160)})

    if dup:
        state["decision"] = decision("ignore", f"Duplicate of email {dup['id']} received earlier; one case, one reply")
        state["next"] = "deliver"
    elif intake["auto_reply"]:
        state["decision"] = decision("ignore", "Automatic reply: ignored, case kept open, not counted as a round")
        state["next"] = "deliver"
    elif not state.get("is_new_case") and case["human_owned"]:
        state["decision"] = decision("review", "A CSR owns this thread: agent stays out and passes the email to them (G-Q13)",
                                     forward={"to": case["data"].get("owner_csr", "Assigned CSR"), "summary": summarize(email, intake["model_text"])})
        state["next"] = "deliver"
    elif not state.get("is_new_case") and case["category"] in AGENT_CATEGORIES and case["status"] not in ("closed",):
        state["next"] = "followup"
    elif not state.get("is_new_case") and case["category"]:
        owner = get_config()["categories"][str(case["category"])]["owner"]
        state["triage"] = {"category": case["category"], "confidence": 1.0, "method": "thread", "reasoning": "Reply on a routed case"}
        state["decision"] = decision("route", f"Reply on a routed case: forwarded to {owner}",
                                     forward={"to": owner, "summary": summarize(email, intake["model_text"])})
        state["next"] = "deliver"
    else:
        state["next"] = "classify"
    return state


def node_followup(state: State) -> State:
    case, email, intake = state["case"], state["email"], state["intake"]
    res = followup.assess(email, intake, case)
    state["followup"] = res
    _log(state, "followup", "Follow-up agent: reply joins open case, triage skipped", {"reason": res["reason"], "rounds_so_far": case["rounds"]})
    if res["decision"]:
        state["triage"] = {"category": case["category"], "confidence": 1.0, "method": "thread", "reasoning": res["reason"]}
        state["decision"] = res["decision"]
        state["next"] = "guard"
        return state
    cat = res["route_to"]
    if cat != case["category"]:
        _log(state, "followup", f"Case moved from category {case['category']} to {cat}")
    state["triage"] = {"category": cat, "confidence": 1.0, "method": "thread", "reasoning": res["reason"],
                       "force_escalate": res.get("force_escalate", False)}
    _log(state, "followup", f"Follow-up agent: handed off to {agentic.agent_name(cat)}")
    state["next"] = agentic.agent_for(cat)
    return state


def node_supervisor(state: State) -> dict:
    """Supervisor agent: reads the email and picks the request type (structured output). Runs in parallel with security."""
    intake = state["intake"]
    res = run_triage(intake["model_text"], state["email"]["subject"])
    short = get_config()["categories"][str(res["category"])]["short"]
    if res.get("handoff"):
        _log(state, "triage", f"Supervisor agent called {res['handoff']}: {short}, confidence {res['confidence']}", res)
    else:
        _log(state, "triage", f"Supervisor (rules): category {res['category']} ({short}), confidence {res['confidence']}", res)
    return {"triage": res}


def node_security(state: State) -> dict:
    """Security reviewer agent: second opinion on phishing and injected instructions. Runs in parallel with the supervisor."""
    res = agentic.security_review(state["email"], state["intake"])
    if res["method"] == "llm":
        _log(state, "intake", "Security reviewer agent: " + (f"flagged {', '.join(res['flags'])}" if res["flags"] else f"risk {res.get('risk')}"),
             res)
    return {"security": res}


def node_plan(state: State) -> State:
    """Join the two parallel branches, then decide where the email goes."""
    intake, res = state["intake"], state["triage"]
    new_flags = [f for f in (state.get("security") or {}).get("flags", []) if f not in intake["flags"]]
    if new_flags:
        intake["flags"] += new_flags
        intake["suspicious"] = True
    cfg = get_config()
    cat = res["category"]
    if res["confidence"] < cfg["confidence_threshold"]:
        state["decision"] = decision("review", f"Confidence {res['confidence']} below threshold {cfg['confidence_threshold']}: CSR picks the category (FR-07)",
                                     forward={"to": "GolfPM CSR review queue", "summary": summarize(state["email"], intake["model_text"])})
        state["next"] = "deliver"
    elif cat in AGENT_CATEGORIES and intake["sender"]["status"] == "internal":
        state["decision"] = decision("review", "Internal sender on an agent category: drafted for a CSR, nothing sent to the end customer (G-Q7)",
                                     forward={"to": "GolfPM CSR review queue", "summary": summarize(state["email"], intake["model_text"])})
        state["next"] = "agent_draft"
    elif cat in AGENT_CATEGORIES and set(intake["flags"]) - {"lookalike_domain"}:
        state["decision"] = decision("review", f"Suspicious content ({', '.join(intake['flags'])}): no automated reply, CSR reviews",
                                     forward={"to": "GolfPM CSR review queue + Security", "summary": summarize(state["email"], intake["model_text"])})
        state["next"] = "deliver"
    else:
        state["next"] = agentic.agent_for(cat)
    return state


def _run_agent(state: State) -> dict:
    email, intake, case, tri = state["email"], state["intake"], state["case"], state["triage"]
    return agentic.run_agent(email, intake, tri, case, lambda step, title, detail=None: _log(state, step, title, detail))


def make_specialist(key: str):
    """A specialist agent node. Ends with a handoff (Command goto) to a peer agent or to the policy gate."""
    spec = agentic.SPECS[key]

    def node(state: State) -> Command:
        email, intake, case, tri = state["email"], state["intake"], state["case"], state["triage"]
        log = lambda step, title, detail=None: _log(state, step, title, detail)
        run = agentic.run_specialist(key, email, intake, tri, case, log, state.get("handoff_note", ""))
        h, hops = run.get("handoff"), state.get("hops", 0)
        if h and h["to"] in agentic.SPECS:
            ok, why = agentic.handoff_allowed(key, h["to"], intake)
            target = agentic.SPECS[h["to"]]
            if ok and hops < agentic.MAX_HANDOFFS:
                _log(state, "agent", f"Handoff: {spec.name} -> {target.name}", {"reason": h["reason"]})
                return Command(goto=h["to"], update={
                    "triage": dict(tri, category=target.category, handoff_from=key, method=tri.get("method")),
                    "hops": hops + 1, "handoff_note": f"Handed off from the {spec.name}: {h['reason']}"})
            _log(state, "policy", f"Handoff to {target.name} declined by handoff policy", {"rule": why, "agent_reason": h["reason"]})
        elif h and h["to"] == "human":
            _log(state, "agent", f"Handoff: {spec.name} -> a person ({h['team']})", {"reason": h["reason"]})
        return Command(goto="policy_gate", update={"run": run})

    node.__name__ = key
    return node


def node_policy_gate(state: State) -> State:
    d = agentic.policy_gate(state["email"], state["run"], lambda step, title, detail=None: _log(state, step, title, detail))
    state["decision"] = d
    cat = state["triage"]["category"]
    _log(state, "agent", f"{agentic.agent_name(cat)}: {d['action']}", {"reason": d["reason"], "sources": d["sources"]})
    return state


def node_agent_draft(state: State) -> State:
    """Internal sender: the agent drafts an answer, but it goes to a CSR only."""
    review = state["decision"]
    draft = _run_agent(state)
    review["customer_reply"] = None
    review["draft_for_csr"] = draft.get("customer_reply")
    review["sources"] = draft.get("sources", [])
    _log(state, "agent", "Draft prepared for CSR (internal sender)", {"draft_action": draft["action"], "sources": draft["sources"]})
    state["next"] = "deliver"
    return state


def _judge(msg: str, d: dict) -> dict | None:
    try:
        res = llm.judge(msg, "\n".join(d["agent"]["evidence"]))
        return res.model_dump() if res else None
    except Exception:
        return None


def node_guard(state: State) -> State:
    """Output guardrails: deterministic checks and the LLM judge run in parallel."""
    d = state["decision"]
    msg = (d.get("customer_reply") or {}).get("body")
    if msg and d.get("agent") and llm_enabled():
        # LLM judge runs alongside, off the critical path: it reviews groundedness and tone for the audit log
        # and the CSR, while the deterministic checks below decide whether the reply may leave.
        def review(state=dict(state), msg=msg, d=d):
            judged = _judge(msg, d)
            if judged:
                ok = judged["grounded"] and judged["tone_ok"]
                _log(state, "guardrails", "LLM judge: " + ("grounded in tool evidence, tone ok" if ok else f"flagged: {judged['issues']}"), judged)
        JUDGES.submit(review)
    results = guardrails.check(msg, d) if msg else []
    if d.get("approval"):
        results += [dict(r, check="Proposed reply: " + r["check"]) for r in guardrails.check(d["approval"]["proposed_reply"], {"checks": {}})]
    state["guard"] = results
    failed = [r for r in results if not r["passed"]]
    if results:
        _log(state, "guardrails", "Output checks " + ("passed" if not failed else f"FAILED: {', '.join(r['check'] for r in failed)}"), {"results": results})
    if failed:
        d["blocked_reply"] = d.get("customer_reply")
        d["customer_reply"] = None
        d["action_before_block"] = d["action"]
        d["action"] = "review"
        d["reason"] = "Blocked by output checks; sent to CSR review"
    state["next"] = "deliver"
    return state


def node_deliver(state: State) -> State:
    cfg = get_config()
    email, case, d = state["email"], state["case"], state["decision"]
    tri = state.get("triage") or {}
    cat = tri.get("category") or case.get("category")
    eid, cid = email["id"], case["id"]
    sent_subject = email["subject"] if email["subject"].lower().startswith("re:") else f"RE: {email['subject']}"
    mode = cfg["categories"][str(cat)]["mode"] if cat else "draft"
    recipient = email["from"] + (", " + ", ".join(email.get("cc", [])) if cfg.get("reply_to_cc") and email.get("cc") else "")

    if cfg["kill_switch"] and d["action"] not in ("ignore", "file"):
        owner = cfg["categories"][str(cat)]["owner"] if cat else "GolfPM CSR review queue"
        store.add_outbox(cid, eid, "forward", owner, f"FW: {email['subject']}",
                         "KILL SWITCH ON: agent did not act. Original email forwarded unchanged.\n\n" + email["body"], "sent")
        d = dict(d, action="human", reason="Kill switch on: all email goes to people (FR-17)")
        state["decision"] = d
        _log(state, "deliver", "Kill switch: forwarded to a person, no agent reply")
    else:
        if d.get("customer_reply"):
            status = "sent" if mode == "send" else "pending_review"
            if d["action"] == "escalate" and d.get("checks", {}).get("no_steps"):
                status = "sent"  # fixed safety / hand-off notice with no troubleshooting: the customer gets it at once
            kind = d["customer_reply"]["kind"]
            store.add_outbox(cid, eid, "reply", recipient, sent_subject, d["customer_reply"]["body"], status,
                             {"reply_kind": kind, "category": cat, "checks": state.get("guard", []), "sources": d.get("sources", [])})
            if kind in ("answer", "ask", "verification"):
                case["rounds"] += 1
            case["data"]["history"].append({"from_party": "agent", "excerpt": " ".join(d["customer_reply"]["body"].split())[:160]})
            _log(state, "deliver", "Reply " + ("sent to customer" if status == "sent" else "saved as draft for CSR review") + f" ({mode} mode)",
                 {"to": recipient})
        if d.get("blocked_reply"):
            store.add_outbox(cid, eid, "reply", recipient, sent_subject, d["blocked_reply"]["body"], "pending_review",
                             {"blocked": True, "checks": state.get("guard", []), "category": cat})
            _log(state, "deliver", "Blocked reply placed in CSR review queue")
        if d.get("draft_for_csr"):
            store.add_outbox(cid, eid, "reply", recipient, sent_subject, d["draft_for_csr"]["body"], "pending_review",
                             {"internal_sender": True, "category": cat, "sources": d.get("sources", [])})
        if d.get("approval"):
            store.add_outbox(cid, eid, "approval", d["approval"]["to"], f"Approve warranty determination: {email['subject']}",
                             d["approval"]["summary"], "pending_approval",
                             {"proposed_reply": d["approval"]["proposed_reply"], "customer": email["from"], "subject": sent_subject})
            _log(state, "deliver", "Approval request placed in the CSR Review queue (approve / edit / reject)")
        notes = [n for n in (d.get("teams"), d.get("extra_teams")) if n]
        if d.get("forward"):
            # Email only: a notification for the forward's owner goes at the top of the forward, not as a second email.
            top = [n["text"] for n in notes if n["to"] == d["forward"]["to"]]
            notes = [n for n in notes if n["to"] != d["forward"]["to"]]
            body = "".join(t + "\n\n" for t in top) + d["forward"]["summary"] + "\n\n--- Original email (attachments forwarded unchanged) ---\n" + state["intake"]["masked_body"]
            store.add_outbox(cid, eid, "forward", d["forward"]["to"], f"FW: {email['subject']}", body, "sent",
                             {"attachments": [a["name"] for a in state["intake"]["attachments"] if a["status"] != "quarantined"]})
            _log(state, "deliver", f"Forwarded to {d['forward']['to']}")
        for note in notes:
            store.add_outbox(cid, eid, "notify", note["to"], f"GolfPM notification: {email['subject']}",
                             note["text"] + f"\nCase {cid}", "sent")
            _log(state, "deliver", f"Notification emailed to {note['to']}")
        if d.get("child_case"):
            cc = d["child_case"]
            child = store.create_case(f"{case['thread_id']}-C2", email["from"], f"[split] {email['subject']}", case["account_id"])
            child.update(category=cc["category"], status="routed")
            child["data"]["parent_case"] = cid
            store.save_case(child)
            owner = cfg["categories"][str(cc["category"])]["owner"]
            store.add_outbox(child["id"], eid, "forward", owner, f"FW: {email['subject']}", cc["summary"], "sent")
            _log(state, "deliver", f"Second request split into case {child['id']} and routed to {owner} (G-A1)")
        if d["action"] in ("ignore", "file"):
            _log(state, "deliver", "No reply sent (" + d["action"] + ")")

    if cat and d["action"] != "ignore":
        case["category"] = cat
    if d.get("case_status"):
        case["status"] = d["case_status"]
    elif d["action"] in ("review",):
        case["status"] = "in_review"
    elif d["action"] == "file":
        case["status"] = "closed"
    elif d["action"] == "human":
        case["status"] = "with_people"
    if cat == 7:
        case["data"]["po_numbers"] = sorted(set(case["data"].get("po_numbers", [])) | {m.group(1) for m in PO_RE.finditer(email["body"])})
    store.save_case(case)

    result = {"action": d["action"], "reason": d["reason"], "category": cat if d["action"] != "ignore" else None,
              "confidence": tri.get("confidence"), "method": tri.get("method"), "mode": mode,
              "guardrails_passed": all(r["passed"] for r in state.get("guard", [])),
              "duration_ms": int((time.time() - state["started"]) * 1000)}
    email["result"] = result
    store.save_email(email)
    store.log(cid, eid, "result", f"Outcome: {d['action']}", result)
    return state


def _route(state: State):
    nxt = state["next"]
    return ["supervisor", "security"] if nxt == "classify" else nxt


def build_graph():
    g = StateGraph(State)
    g.add_node("intake", node_intake)
    g.add_node("followup", node_followup)
    g.add_node("supervisor", node_supervisor)
    g.add_node("security", node_security)
    g.add_node("plan", node_plan)
    specialists = list(agentic.SPECS)
    for key in specialists:
        peers = tuple(k for k, _ in agentic.SPECS[key].peers)
        g.add_node(key, make_specialist(key), destinations=peers + ("policy_gate",))
    g.add_node("policy_gate", node_policy_gate)
    g.add_node("agent_draft", node_agent_draft)
    g.add_node("guard", node_guard)
    g.add_node("deliver", node_deliver)
    g.set_entry_point("intake")
    g.add_conditional_edges("intake", _route, ["deliver", "followup", "supervisor", "security"])
    g.add_edge(["supervisor", "security"], "plan")  # join the parallel branches
    g.add_conditional_edges("followup", _route, ["guard", *specialists])
    g.add_conditional_edges("plan", _route, ["deliver", "agent_draft", *specialists])
    g.add_edge("policy_gate", "guard")
    g.add_edge("agent_draft", "deliver")
    g.add_edge("guard", "deliver")
    g.add_edge("deliver", END)
    return g.compile()


GRAPH = build_graph()


def process_email(raw: dict[str, Any]) -> dict:
    """Run one inbound email through the graph. Returns the stored email with its result."""
    email = {
        "id": raw.get("id") or store.new_id("EML"),
        "received_at": time.time(),
        "from": raw["from"].strip(),
        "from_name": raw.get("from_name", ""),
        "cc": raw.get("cc", []),
        "subject": raw.get("subject", ""),
        "body": raw.get("body", ""),
        "attachments": raw.get("attachments", []),
        "thread_id": raw.get("thread_id"),
        "test_id": raw.get("test_id"),
    }
    with PIPELINE_LOCK:
        GRAPH.invoke({"email": email, "started": time.time()})
    return store.get_email(email["id"])
