"""Agent tools and handoff rules (offline, no model needed)."""
import os

os.environ["GOLFPM_MODE"] = "offline"

from golfpm import agentic, tools  # noqa: E402


def _ctx(sender_status="verified", account="ACC-PINEHOLLOW", text="Status of SO-104582?"):
    intake = {"sender": {"status": sender_status, "account_id": account, "account_name": "Pine Hollow Golf Club",
                         "account_type": "course"}, "model_text": text, "attachments": []}
    case = {"rounds": 0, "data": {}}
    log = []
    return tools.ToolContext({"from": "x@y", "subject": "s", "body": text}, intake, {"category": 1}, case,
                             lambda *a, **k: log.append(a), agent="Order status agent"), log


def test_order_tool_only_reads_the_senders_own_orders():
    ctx, log = _ctx()
    lookup = {t.name: t for t in tools.order_tools(ctx)}["lookup_order"]
    assert "SO-104582" in lookup.invoke({"reference": "SO-104582"})
    assert lookup.invoke({"reference": "SO-104500"}).startswith("ACCESS DENIED")  # Riverbend's order
    assert ctx.calls[0]["tool"] == "lookup_order" and ctx.calls[0]["status"] == "ok" and log


def test_unverified_sender_gets_no_order_data():
    ctx, _ = _ctx(sender_status="unknown", account=None)
    lookup = {t.name: t for t in tools.order_tools(ctx)}["lookup_order"]
    assert lookup.invoke({"reference": "SO-104582"}).startswith("DENIED")


def test_tool_errors_are_returned_to_the_agent_not_raised():
    ctx, _ = _ctx()
    broken = tools.make_tool(ctx, "broken", "always fails", tools.NoArgs, lambda: 1 / 0)
    assert broken.invoke({}).startswith("TOOL ERROR (ZeroDivisionError)")
    assert ctx.calls[-1]["status"] == "error"


def test_submit_rejects_actions_the_agent_may_not_take():
    ctx, _ = _ctx()
    submit = tools.submit_tool(ctx, ("reply", "ask", "route"))
    assert "Invalid action" in submit.invoke({"action": "approval", "reply_body": "", "reason": "x"})
    submit.invoke({"action": "reply", "reply_body": "Hi", "reason": "found"})
    assert ctx.submission["action"] == "reply"


def test_handoff_policy():
    warranty = {"model_text": "It failed after a year, please send a warranty replacement."}
    howto = {"model_text": "The rotor is stuck, what should we check?"}
    assert agentic.handoff_allowed("tech_support_agent", "returns_agent", warranty)[0]
    assert not agentic.handoff_allowed("tech_support_agent", "returns_agent", howto)[0]
    assert agentic.handoff_allowed("returns_agent", "tech_support_agent", howto)[0]
    assert set(agentic.SPECS) == {"order_status_agent", "returns_agent", "tech_support_agent", "routing_agent"}
