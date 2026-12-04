# Power BI Integration Guide: Star Schema & DAX Measures

Every Human-in-the-Loop action in Streamlit (or `python scripts/init_demo.py`) automatically builds and exports a clean **Kimball Star Schema** in `data/powerbi_mart/` (both `.csv` and `.parquet` formats) alongside `data/logistics_analytics.duckdb`.

---

## 1. Star Schema Data Model

```mermaid
erDiagram
    dim_customers ||--o{ fact_hitl_audit_logs : "customer_id"
    dim_carriers  ||--o{ fact_hitl_audit_logs : "carrier_id"
    dim_routes    ||--o{ fact_hitl_audit_logs : "route_id"
    dim_date      ||--o{ fact_hitl_audit_logs : "date_key = decision_date_key"

    fact_hitl_audit_logs {
        string decision_id PK
        string decision_date_key FK
        string shipment_id
        string customer_id FK
        string carrier_id FK
        string route_id FK
        string cargo_type
        string risk_level
        double predicted_delay_hours
        double sla_breach_hours
        double financial_exposure_eur
        string recommended_action
        double recommended_action_cost_eur
        double confidence_score
        int requires_human_review
        string reviewer_name
        string decision_type
        int action_changed_flag
        string final_action
        double final_action_cost_eur
        double realized_net_saving_eur
        string override_reason
        string escalation_target
        int review_latency_seconds
    }

    dim_customers {
        string customer_id PK
        string customer_name
        string industry
        string sla_tier
        double sla_grace_hours
        double penalty_per_hour_eur
        string country
    }

    dim_carriers {
        string carrier_id PK
        string carrier_name
        string transport_mode
        double on_time_rate_pct
        string region
    }

    dim_routes {
        string route_id PK
        string origin_hub
        string destination_city
        string corridor_name
        int distance_km
    }

    dim_date {
        string date_key PK
        int year
        int month_num
        string month_name
        int iso_week
        string day_of_week
    }
```

---

## 2. Connecting Power BI Desktop (2 Minutes)

### Option A — Parquet / CSV Folder (Recommended, Zero Driver Needed)
1. Open **Power BI Desktop** → **Get Data** → **Parquet** (or **Text/CSV**).
2. Load the 5 Star Schema files from `data/powerbi_mart/`:
   - `fact_hitl_audit_logs.parquet` (or `.csv`)
   - `dim_customers.parquet`
   - `dim_carriers.parquet`
   - `dim_routes.parquet`
   - `dim_date.parquet`
3. In **Model View**, verify the 1-to-many (`1:*`) single-direction relationships:
   - `dim_customers[customer_id]` → `fact_hitl_audit_logs[customer_id]`
   - `dim_carriers[carrier_id]` → `fact_hitl_audit_logs[carrier_id]`
   - `dim_routes[route_id]` → `fact_hitl_audit_logs[route_id]`
   - `dim_date[date_key]` → `fact_hitl_audit_logs[decision_date_key]`

### Option B — Direct DuckDB ODBC Connection
1. Install the official **DuckDB ODBC Driver**.
2. Point the DSN `Database` parameter to `data/logistics_analytics.duckdb` and select the Star Schema tables or views (`vw_executive_governance_kpis`, `vw_corridor_roi_summary`).

---

## 3. Ready-to-Paste DAX Measures (`_Measures` Table)

```dax
Total Audited Incidents =
COUNTROWS ( fact_hitl_audit_logs )

Baseline SLA Exposure (€) =
SUM ( fact_hitl_audit_logs[financial_exposure_eur] )

Total Mitigation Spend (€) =
SUM ( fact_hitl_audit_logs[final_action_cost_eur] )

Realized Net SLA Savings (€) =
SUM ( fact_hitl_audit_logs[realized_net_saving_eur] )

Mitigation ROI (%) =
DIVIDE (
    [Realized Net SLA Savings (€)],
    [Total Mitigation Spend (€)],
    0
)

AI Approval Rate (%) =
DIVIDE (
    CALCULATE (
        [Total Audited Incidents],
        fact_hitl_audit_logs[decision_type] = "APPROVE"
    ),
    [Total Audited Incidents],
    0
)

Human Override Rate (%) =
DIVIDE (
    CALCULATE (
        [Total Audited Incidents],
        fact_hitl_audit_logs[decision_type] = "EDIT"
    ),
    [Total Audited Incidents],
    0
)

Escalation Rate (%) =
DIVIDE (
    CALCULATE (
        [Total Audited Incidents],
        fact_hitl_audit_logs[decision_type] = "ESCALATE"
    ),
    [Total Audited Incidents],
    0
)

Average Agent Confidence (%) =
AVERAGE ( fact_hitl_audit_logs[confidence_score] )

Average HITL Review Time (sec) =
AVERAGE ( fact_hitl_audit_logs[review_latency_seconds] )
```

---

## 4. Suggested 3-Page Power BI Report Layout

1. **Page 1 — Executive SLA & Financial Impact**: KPI cards (`Baseline SLA Exposure (€)`, `Realized Net SLA Savings (€)`, `Mitigation ROI (%)`), cumulative savings line chart by `dim_date[date_key]`, and corridor breakdown (`dim_routes[corridor_name]`).
2. **Page 2 — AI Governance & Human Oversight (ART Thesis View)**: Stacked bar of `decision_type` (`APPROVE` / `EDIT` / `ESCALATE`) by `risk_level`, Pareto chart of `override_reason`, and scatter plot of `confidence_score` vs `Human Override Rate (%)` to audit confidence calibration.
3. **Page 3 — Carrier & Corridor Operational Resilience**: Matrix of `dim_carriers[carrier_name]` × `dim_routes[corridor_name]` showing average `predicted_delay_hours`, `sla_breach_hours`, and escalation frequency.
