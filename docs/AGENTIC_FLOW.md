# GolfPM Assist: agentic flow

GolfPM Assist is a **multi-agent system built on LangGraph**. A supervisor agent and a security reviewer agent
read each new email **in parallel**; a specialist **tool-calling agent** (ReAct loop) then plans, calls tools to
gather facts, decides what to do and writes the reply. A deterministic **policy gate** and **output guardrails**
check every decision before anything is sent.

```mermaid
flowchart TD
    A([Customer email arrives<br/>GolfPM mailbox]) --> B[Intake node<br/>thread match, duplicate and auto-reply check,<br/>sender verification, PII masking,<br/>injection and attachment screening]
    B -->|duplicate, auto-reply,<br/>CSR owns the thread| Z
    B -->|reply on an open case| F[Follow-up agent<br/>joins the case, detects<br/>dissatisfaction or a new intent]
    B -->|new request| P1 & P2

    subgraph PAR [Parallel branches]
        P1[Supervisor agent<br/>handoff tools: transfer_to_order_status_agent,<br/>transfer_to_returns_agent, transfer_to_tech_support_agent,<br/>transfer_to_routing_agent]
        P2[Security reviewer agent<br/>phishing and injected<br/>instructions, second opinion]
    end

    P1 --> J[Plan node<br/>joins both branches; low confidence,<br/>internal or suspicious goes to a CSR]
    P2 --> J
    J -->|handoff| O & W & T & R
    J -->|low confidence / suspicious| Z
    F -->|handoff| O & W & T & R

    subgraph AG [Specialist agents: LangGraph ReAct agents, one node each]
        O[Order status agent<br/>lookup_order, list_open_orders,<br/>check_stock]
        W[Returns and warranty agent<br/>get_claim_details, get_warranty_policy,<br/>check_change_notices]
        T[Tech support agent<br/>search_knowledge, get_case_history]
        R[Routing agent, types 4-9<br/>get_routing_rule]
    end
    T <-->|peer handoff, gated| W
    O & W & T & R -.->|transfer_to_human| H[(A person:<br/>CSR, Advanced Technical,<br/>Warranty escalations)]

    O & W & T & R -->|submit_decision| G[Policy gate node<br/>Rain Bird business rules, evaluated in parallel<br/>with the agent: order access, no invented dates,<br/>round limits, safety and legal escalation,<br/>CSR approval for warranty. Disagreement: policy wins]
    H -.-> G

    G --> GR[Guardrails node<br/>deterministic checks: no prices, no other customer's<br/>data, no internal notes or hold reasons, as-of date,<br/>citation, tone]
    GR -.-|background| LJ[LLM judge<br/>grounded in tool evidence? tone?<br/>logged for audit and the CSR]

    GR --> Z[Deliver node<br/>reply in the same thread, or draft for a CSR,<br/>warranty decision to CSR approval,<br/>forward to the owner, case and audit log]
    Z --> E([Email out: branded reply or forward])

    classDef agent fill:#E6F3ED,stroke:#018752,color:#1D2A24
    classDef control fill:#FFF6E0,stroke:#C28600,color:#1D2A24
    classDef io fill:#FFFFFF,stroke:#5B6B63,color:#1D2A24
    class P1,P2,F,O,W,T,R agent
    class G,GR,LJ,J control
    class A,E,B,Z,H io
```

## Handoffs

| From | To | How | Rule |
|---|---|---|---|
| Supervisor | Any specialist | `transfer_to_<agent>` tool, exactly one per email | Low confidence (below the setting in Agent Settings) goes to a CSR instead |
| Follow-up | Specialist of the case | Graph edge | A reply on an open case skips the supervisor |
| Tech support | Returns and warranty | `transfer_to_returns_agent`, then `Command(goto=...)` | Accepted only if the customer asks for a return, replacement or credit |
| Returns and warranty | Tech support | `transfer_to_tech_support_agent` | Accepted only if the customer is not asking for a return or replacement |
| Any specialist | A person | `transfer_to_human(team, reason)` | Always allowed; the policy gate still checks the outcome |

At most 2 handoffs per email, so an email cannot bounce between agents.

## Tools

Every tool is defined in `golfpm/tools.py` with a typed input schema (Pydantic), a description the model reads, a
read-only marker, and error handling: a failing tool returns `TOOL ERROR` to the agent instead of crashing the run.
Every call is written to the case trace with its arguments, result, status and duration in milliseconds. Tools are
built per email, so they enforce data access: `lookup_order` returns `ACCESS DENIED` for another customer's order
and `DENIED` for an unverified sender, whatever the agent asks.

## The agents

| Agent | Type | What it decides | Tools |
|---|---|---|---|
| Supervisor | Tool-calling agent with handoff tools | Which specialist (request type 1 of 9), confidence, second request | 4 `transfer_to_*` handoff tools |
| Security reviewer | LLM with structured output, parallel to the supervisor | Phishing, injected instructions, risk | — |
| Follow-up | Workflow agent on an open case | Same case or new intent; unhappy customer goes to a person | case history |
| Order status | LangGraph ReAct agent | reply, ask, route | `lookup_order`, `list_open_orders`, `check_stock`, `transfer_to_human`, `submit_decision` |
| Returns and warranty | LangGraph ReAct agent | ask, approval, route, escalate | `get_claim_details`, `get_warranty_policy`, `check_change_notices`, `transfer_to_tech_support_agent`, `transfer_to_human`, `submit_decision` |
| Tech support | LangGraph ReAct agent | reply, ask, route, escalate | `search_knowledge`, `get_case_history`, `transfer_to_returns_agent`, `transfer_to_human`, `submit_decision` |
| Routing (types 4-9) | LangGraph ReAct agent | route, file, reply | `get_routing_rule`, `transfer_to_human`, `submit_decision` |
| LLM judge | LLM with structured output, off the critical path | Grounded in evidence, tone | — |

## Why a policy gate

The agents plan and write; Rain Bird's business rules are not left to a model. Tools enforce data access (an agent
can only read the sender's own orders), and the policy gate re-evaluates every decision with deterministic rules.
If the agent and policy disagree, policy wins and the trace records both. The agent's wording is used only if it
passes the output checks; otherwise the approved template is sent. This is what keeps the validated set at 44/44
with 10/10 safety cases.

## Speed

- The supervisor and the security reviewer run as **parallel LangGraph branches**.
- The specialist agent runs **in parallel with the policy evaluation** (thread pool).
- Agents get the sender's account up front and call several tools in one step.
- Specialist agents run at minimal reasoning effort; their tools do the heavy lifting.
- The LLM judge runs **off the critical path**: it logs its review without delaying delivery.

Typical end-to-end time with the AI model: about 8 seconds for an order status or routed email, about 12 seconds for
a warranty claim or troubleshooting reply.

## Where it lives

| File | What |
|---|---|
| `golfpm/pipeline.py` | The LangGraph `StateGraph`: one node per agent, parallel branches, `Command` handoffs |
| `golfpm/agentic.py` | Agent registry (`AgentSpec`), specialist agents (`create_react_agent`), handoff rules, policy gate, security reviewer |
| `golfpm/tools.py` | Tool registry: typed schemas, access control, error handling, audit records, handoff tools |
| `golfpm/llm.py` | Model access: supervisor handoff tools, security reviewer, judge, structured outputs |
| `tests/test_agentic.py` | Tool access control, tool errors, allowed actions, handoff rules |
| `golfpm/agents/*.py` | Deterministic business rules used by the policy gate (and the offline mode) |
| `golfpm/guardrails.py` | Output checks |

Offline (no model key), the policy layer answers on its own so the demo still runs.
