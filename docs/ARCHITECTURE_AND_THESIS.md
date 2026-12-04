# Technical Architecture & MSc Research Thesis Link

## 1. Research Framing (ART Master's Thesis — Clermont School of Business)

This engineering repository operationalizes the analytical framework studied in the **MSc Business Intelligence & Analytics Applied Research Thesis (ART, 2026–2027)**:

> *Agentic AI in Logistics Decision Making: Managing Delivery Delays and Human Oversight*

### Core Governance Question
When transit disruptions occur across multi-tier Supply Chain corridors (port congestion, reefer alerts, customs backlogs, weather volatility), **where should autonomous AI execution stop and mandatory human oversight begin?**

Rather than treating AI as either a passive dashboard or an unconstrained black-box autopilot, this system implements **Bounded Autonomy** through five explicit mechanisms:

| Governance Pillar | Technical Implementation in Repo | Operational Purpose |
| :--- | :--- | :--- |
| **1. Quantitative Grounding** | `src/agent/mitigation_engine.py` | Computes exact SLA grace windows, contractual hourly penalties, cold-chain / JIT operational risk premiums, and 5-option cost-benefit matrices before LLM reasoning. |
| **2. Explainable Dual Reasoning** | `src/agent/llm_reasoner.py` | Produces structured Pydantic outputs (`LLMReasoningOutput`) via **Google Gemini Free Tier** or the **Local Deterministic Utility Engine**, exposing confidence scores and risk drivers. |
| **3. Bounded Autonomy Gate** | `src/agent/graph.py` (`governance_gate`) | Enforces explicit policy thresholds (`MAX_AUTONOMOUS_ACTION_COST_EUR`, `MAX_AUTONOMOUS_EXPOSURE_EUR`, `MIN_AUTONOMOUS_CONFIDENCE`, critical cargo classes, weather/hub volatility). |
| **4. Structured Human-in-the-Loop** | `app/streamlit_app.py` (Tab 2) | Operators execute `APPROVE`, `EDIT` (with a standardized override reason taxonomy & editable dispatch message), or `ESCALATE` to specialist desks. |
| **5. OLAP Auditability & BI Feedback** | `src/analytics/duckdb_warehouse.py` | Syncs operational SQLite logs into a **Kimball Star Schema** in DuckDB + CSV/Parquet marts for Power BI to monitor override rates, confidence calibration, and realized net SLA savings. |

---

## 2. End-to-End System Flow

```mermaid
flowchart LR
    subgraph OLTP["Operational Layer (SQLite)"]
        S[("shipments\ncustomers\ncarriers\nroutes")]
        AR[("agent_runs")]
        HD[("hitl_decisions")]
    end

    subgraph LG["LangGraph 5-Node Workflow"]
        N1["1. ingest_telemetry"] --> N2["2. assess_sla_risk"]
        N2 --> N3["3. simulate_mitigations\n(5 Cost-Benefit Scenarios)"]
        N3 --> N4["4. reason_recommendation\n(Gemini API or Local Engine)"]
        N4 --> N5{"5. governance_gate\n(Bounded Autonomy)"}
    end

    subgraph UI["Streamlit Control Tower"]
        Q["Queue & Trace Inspector"]
        HITL["HITL Workbench\nApprove | Edit | Escalate"]
    end

    subgraph OLAP["BI & Analytics Layer (DuckDB + Power BI)"]
        DW[("DuckDB Star Schema\nfact_hitl_audit_logs\ndim_customers / carriers / routes / date")]
        PBI["Power BI Desktop\nDAX Governance & ROI KPIs"]
    end

    S --> N1
    N5 -->|Persist Triage| AR
    AR --> Q
    AR --> HITL
    HITL -->|Operator Sign-Off| HD
    S --> DW
    AR --> DW
    HD --> DW
    DW -->|CSV & Parquet Mart| PBI
```

---

## 3. Supply Chain Mitigation Scenarios Modeled

1. **`STANDARD_MONITORING` (€0)**: Keep current dispatch plan when predicted delay falls inside the customer's contractual SLA grace window.
2. **`PROACTIVE_ETA_NOTIFICATION` (€55)**: Automated EDI/portal receiving dock re-slotting to prevent detention charges and negotiate minor SLA goodwill adjustments.
3. **`DYNAMIC_CORRIDOR_REROUTE` (Corridor-dependent)**: Bypass congested ports/terminals via registered alternate highway/intermodal corridors, discounted dynamically by weather severity.
4. **`EXPEDITED_BACKUP_CARRIER` (Carrier-dependent)**: Deploy contracted dual-driver relay or express recovery capacity at the next cross-dock (~68% delay recovery).
5. **`EMERGENCY_SPLIT_AIR_FREIGHT` (Value-scaled)**: High-cost priority air/charter split reserved for `CRITICAL` Automotive JIT line-stoppage or Pharma Cold-Chain preservation (~86% delay recovery).
