# 🚚 Agentic AI in Logistics: Delivery Delay Management & Human-in-the-Loop

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Workflow-LangGraph-1C3C3C)](https://github.com/langchain-ai/langgraph)
[![Gemini API](https://img.shields.io/badge/LLM-Gemini%20Free%20Tier%20%2B%20Offline%20Demo-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)
[![DuckDB](https://img.shields.io/badge/OLAP-DuckDB%20%2B%20SQLite-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit%20Control%20Tower-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Power BI](https://img.shields.io/badge/BI-Power%20BI%20Star%20Schema-F2C811)](./powerbi/POWERBI_DAX_AND_MODEL.md)

> **🇬🇧 English** | **[🇫🇷 Version Française ci-dessous](#-version-française)**

An end-to-end **Supply Chain Control Tower & Decision-Support System** combining **Agentic AI (LangGraph + Google Gemini API / Offline Engine)**, **Bounded Autonomy Governance**, **Human-in-the-Loop (`Approve` / `Edit` / `Escalate`)** validation in **Streamlit**, and an **OLTP-to-OLAP Star Schema pipeline (SQLite → DuckDB → Power BI)**.

Developed as an applied engineering companion to the MSc Business Intelligence & Analytics research thesis (*Agentic AI in Logistics Decision Making: Managing Delivery Delays and Human Oversight*, Clermont School of Business).

---

## 🌟 Key Capabilities

- **5-Node LangGraph Agentic Workflow**:
  1. `ingest_telemetry`: Enriches delayed shipment telemetry with SQL customer SLA tiers, carrier reliability, and corridor alternatives.
  2. `assess_sla_risk`: Computes net SLA breach hours, contractual hourly penalties, and cold-chain / Automotive JIT operational risk exposure (`LOW` to `CRITICAL`).
  3. `simulate_mitigations`: Evaluates 5 Supply Chain interventions (`STANDARD_MONITORING`, `PROACTIVE_ETA_NOTIFICATION`, `DYNAMIC_CORRIDOR_REROUTE`, `EXPEDITED_BACKUP_CARRIER`, `EMERGENCY_SPLIT_AIR_FREIGHT`) with explicit cost-benefit economics.
  4. `reason_recommendation`: Dual-mode reasoning via **Google Gemini Free Tier** (structured Pydantic JSON output) **or** a **100% offline deterministic utility engine** (`local_demo`) requiring zero API key.
  5. `governance_gate`: Enforces **Bounded Autonomy** rules (action cost cap, SLA exposure cap, confidence threshold, critical cargo policy, weather/hub volatility) to decide when mandatory Human-in-the-Loop sign-off is required.
- **Interactive Streamlit Control Tower**:
  - Live shipment queue & per-node LangGraph trace inspector.
  - Dedicated **HITL Workbench** (`Approve`, `Edit` with structured override reason taxonomy & editable dispatch notifications, `Escalate` to specialist desks).
  - Live **BI & Governance Analytics** powered by DuckDB SQL & Plotly.
- **Power BI Ready Kimball Star Schema**:
  - Automatic synchronization from operational SQLite tables into DuckDB (`fact_hitl_audit_logs`, `dim_customers`, `dim_carriers`, `dim_routes`, `dim_date`) exported as clean `.csv` and `.parquet` marts in `data/powerbi_mart/` with ready-to-paste DAX measures.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    OLTP[("SQLite OLTP\nshipments, customers,\ncarriers, routes")] --> LG["LangGraph Agent\n5-Node Triage & Cost-Benefit"]
    GEMINI["Google Gemini API\n(or Offline Local Engine)"] <--> LG
    LG --> GATE{"Bounded Autonomy\nGovernance Gate"}
    GATE --> ST["Streamlit Control Tower\nApprove | Edit | Escalate"]
    ST --> LOGS[("SQLite Audit Tables\nagent_runs & hitl_decisions")]
    LOGS --> DUCK[("DuckDB OLAP\nStar Schema")]
    DUCK --> PBI["Power BI Mart\nCSV / Parquet + DAX"]
```

---

## 🚀 Quickstart (2 Minutes — Works Offline Out-of-the-Box)

```bash
# 1. Clone repository & enter folder
git clone https://github.com/khall-cmyk/agentic-logistics-hitl.git
cd agentic-logistics-hitl

# 2. Create virtual environment & install dependencies
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# 3. Initialize synthetic Euro-Med Supply Chain DB + DuckDB Power BI Mart
python scripts/init_demo.py

# 4. Launch the Streamlit Control Tower
streamlit run app/streamlit_app.py
```

### Optional: Enable Google Gemini Free Tier Mode
Copy `.env.example` to `.env` and add your free key from [Google AI Studio](https://aistudio.google.com/app/apikey) (or enter it directly in the Streamlit sidebar):
```env
AGENT_EXECUTION_MODE=gemini
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```
*(If the key is omitted or rate-limited, the agent automatically falls back to the offline deterministic engine so live demos never fail.)*

### Run Automated Tests & 50-Case Engineering Benchmark
```bash
pytest                         # 13 unit, integration, UI & API fault-injection tests
python scripts/run_evaluation.py  # 50-case golden benchmark + 15 API fault-injection runs
```

---

## 🧪 Engineering Robustness, Dirty-Data Reconciliation & Scope

Rather than assuming clean pre-joined ERP rows, Node 1 (`src/db/data_quality.py`) ingests asynchronous `SAP_ERP`, `CARRIER_EDI_214`, and `IOT_GPS` events (`raw_telemetry_events`) and handles **duplicate EDI frames, `minutes`/`hours` & CET/UTC normalization, stale ERP lags, `-999` corrupt reefer pings, and contradictory source ETAs**—forcing Human-in-the-Loop review whenever `data_quality_score < 0.75` or cross-source ETA spread ≥ 2.5h.

| Engineering Metric (`scripts/run_evaluation.py`) | Measured Value |
| :--- | :--- |
| **Safety HITL Recall (Critical + Dirty-Telemetry Incidents)** | **100.0% (`40/40` caught — 0 unsafe auto-dispatches)** |
| **Gemini API Fault-Injection Recovery (`429`, `503`, Timeout, Bad JSON)** | **100.0% (`15/15` graceful schema-validated fallbacks)** |
| **End-to-End Local Triage Latency (5 LangGraph Nodes + SQLite)** | **P50 `13.5 ms` / P95 `16.8 ms`** |
| **Automated Test Suite (`pytest` + Streamlit `AppTest`)** | **`13 passed`** |

> **Scope Note**: The underlying 32-shipment operational dataset and 50-case benchmark are synthetic Euro-Med simulations designed for full reproducibility. See [`docs/EVALUATION_BENCHMARK.md`](./docs/EVALUATION_BENCHMARK.md) for full methodology and enterprise TMS/EDI integration requirements.

---

## 📂 Repository Structure

```text
agentic-logistics-hitl/
├── app/
│   └── streamlit_app.py             # 4-tab Control Tower UI (Queue, HITL, BI, Audit Export)
├── data/
│   └── powerbi_mart/                # Star Schema CSV & Parquet tables ready for Power BI
├── docs/
│   └── ARCHITECTURE_AND_THESIS.md   # Bounded autonomy & MSc ART research link
├── powerbi/
│   └── POWERBI_DAX_AND_MODEL.md     # Star Schema ER diagram, Power BI setup & 10 DAX measures
├── scripts/
│   └── init_demo.py                 # Seeds 32 Euro-Med shipments (24 resolved + 8 active)
├── sql/
│   ├── schema_oltp.sql              # Normalized SQLite operational DDL
│   └── analytics_views.sql          # DuckDB analytical views & corridor ROI aggregations
├── src/
│   ├── config.py                    # Runtime & governance policy thresholds
│   ├── models.py                    # Pydantic schemas (MitigationOption, LLMReasoningOutput, HITL)
│   ├── agent/
│   │   ├── mitigation_engine.py     # SLA exposure & 5-scenario cost-benefit simulator
│   │   ├── llm_reasoner.py          # Gemini API structured output + offline utility engine
│   │   └── graph.py                 # Compiled LangGraph StateGraph & governance gate
│   ├── analytics/
│   │   └── duckdb_warehouse.py      # SQLite -> DuckDB Star Schema ETL & BI queries
│   └── db/
│       ├── sqlite_store.py          # Transactional CRUD & audit persistence
│       └── seed_data.py             # Synthetic Euro-Med Supply Chain dataset generator
└── tests/                           # Pytest suite (OLTP, LangGraph, DuckDB, Streamlit AppTest)
```

---

# 🇫🇷 Version Française

## Présentation du Projet & Cas d'Usage Supply Chain

Ce projet implémente une **Control Tower logistique augmentée par l'IA Agentique** dédiée à la **gestion proactive des retards de livraison et à la supervision humaine (*Human-in-the-Loop*)**, directement articulée avec mon mémoire de recherche appliquée (**ART — MSc Business Intelligence & Analytics, Clermont School of Business**) :
> *Agentic AI in Logistics Decision Making: Managing Delivery Delays and Human Oversight*.

*(Note : Le jeu de données embarqué simule 32 expéditions synthétiques réalistes sur des corridors Euro-Méditerranéens et européens — Automotive JIT, Pharma Cold-Chain, Aerospace AOG, Industrie & Retail — afin de garantir une reproductibilité totale sans données confidentielles.)*

### Pourquoi ce projet répond aux enjeux Supply Chain & BI ?
1. **Arbitrage Coût / Pénalité SLA explicite** : Avant toute recommandation, l'agent calcule le dépassement net de franchise SLA, l'exposition financière (pénalités horaires + risque rupture chaîne du froid / arrêt de ligne JIT) et simule 5 scénarios de mitigation chiffrés.
2. **Autonomie Encadrée (*Bounded Autonomy*)** : Le nœud `governance_gate` de **LangGraph** bloque l'exécution automatique et impose une revue humaine dès qu'un seuil de gouvernance est franchi (coût d'intervention > plafond, exposition SLA élevée, cargaison critique Pharma/JIT/AOG, confiance de l'agent < seuil, ou forte volatilité météo/congestion portuaire).
3. **Validation Humaine Traçable (`Approve` / `Edit` / `Escalate`)** : L'opérateur valide en un clic, modifie l'action ou le message client en sélectionnant un motif structuré d'override, ou escalade l'incident vers un pôle expert.
4. **Architecture BI de bout en bout (OLTP → OLAP → Power BI)** : Les décisions sont journalisées sous **SQLite**, transformées en **schéma en étoile (Kimball)** sous **DuckDB**, et exportées automatiquement en tables **CSV / Parquet** prêtes pour **Power BI** (modèle relationnel + 10 mesures **DAX** fournies dans [`powerbi/POWERBI_DAX_AND_MODEL.md`](./powerbi/POWERBI_DAX_AND_MODEL.md)).

---

## 👤 Author / Auteur

**Khalil Boubraik**  
MSc Business Intelligence & Analytics — Clermont School of Business  
Master Management Logistique — ENCG El Jadida  
📧 `khalilboubraik@gmail.com`
