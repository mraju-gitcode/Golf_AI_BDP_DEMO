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
        P1[Supervisor agent<br/>picks 1 of 9 request types<br/>structured output + confidence]
        P2[Security reviewer agent<br/>phishing and injected<br/>instructions, second opinion]
    end

    P1 --> J[Plan node<br/>joins both branches; low confidence,<br/>internal or suspicious goes to a CSR]
    P2 --> J
    J -->|request types 1-3| S
    J -->|request types 4-9| R
    J -->|low confidence / suspicious| Z
    F --> S

    subgraph AG [Specialist agents: LangGraph tool-calling ReAct agents]
        S{{Choose specialist}}
        S --> O[Order status agent<br/>tools: lookup_order, list_open_orders,<br/>check_stock, submit_decision]
        S --> W[Returns and warranty agent<br/>tools: get_claim_details, get_warranty_policy,<br/>check_change_notices, submit_decision]
        S --> T[Tech support agent<br/>tools: search_knowledge, get_case_history,<br/>submit_decision]
        R[Routing agent<br/>tools: get_routing_rule, submit_decision<br/>writes acknowledgement + owner summary]
    end

    O & W & T & R --> G[Policy gate<br/>Rain Bird business rules, evaluated in parallel with the agent:<br/>access to orders, no invented dates, round limits,<br/>safety and legal escalation, CSR approval for warranty]
    G -->|agent decision agrees| GR
    G -->|disagrees: policy wins, logged| GR

    subgraph GRD [Output guardrails]
        GR[Deterministic checks<br/>no prices, no other customer's data,<br/>no internal notes or hold reasons,<br/>as-of date, citation, tone]
        LJ[LLM judge, in parallel<br/>grounded in tool evidence? tone?<br/>logged for audit and the CSR]
    end
    GR -.- LJ

    GR --> Z[Deliver node<br/>reply in the same thread, or draft for a CSR,<br/>warranty decision to CSR approval,<br/>forward to the owner, case and audit log]
    Z --> E([Email out: branded reply or forward])

    classDef agent fill:#E6F3ED,stroke:#018752,color:#1D2A24
    classDef control fill:#FFF6E0,stroke:#C28600,color:#1D2A24
    classDef io fill:#FFFFFF,stroke:#5B6B63,color:#1D2A24
    class P1,P2,F,O,W,T,R agent
    class G,GR,LJ,J control
    class A,E,B,Z io
```

## The agents

| Agent | Type | What it decides | Tools |
|---|---|---|---|
| Supervisor | LLM with structured output | Request type (1 of 9), confidence, second request | — |
| Security reviewer | LLM with structured output, parallel to the supervisor | Phishing, injected instructions, risk | — |
| Follow-up | Workflow agent on an open case | Same case or new intent; unhappy customer goes to a person | case history |
| Order status | LangGraph ReAct agent | reply, ask, route | `lookup_order`, `list_open_orders`, `check_stock`, `submit_decision` |
| Returns and warranty | LangGraph ReAct agent | ask, approval, route, escalate | `get_claim_details`, `get_warranty_policy`, `check_change_notices`, `submit_decision` |
| Tech support | LangGraph ReAct agent | reply, ask, route, escalate | `search_knowledge`, `get_case_history`, `submit_decision` |
| Routing (types 4-9) | LangGraph ReAct agent | route, file, reply | `get_routing_rule`, `submit_decision` |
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
| `golfpm/pipeline.py` | The LangGraph `StateGraph`: nodes, parallel branches, conditional edges |
| `golfpm/agentic.py` | Specialist agents (`create_react_agent`), their tools, the policy gate, the security reviewer |
| `golfpm/llm.py` | Model access: supervisor, security reviewer, judge, structured outputs |
| `golfpm/agents/*.py` | Deterministic business rules used by the policy gate (and the offline mode) |
| `golfpm/guardrails.py` | Output checks |

Offline (no model key), the policy layer answers on its own so the demo still runs.
