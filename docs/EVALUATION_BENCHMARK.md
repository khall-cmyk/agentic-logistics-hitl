# Engineering Robustness, Dirty-Data Reconciliation & Benchmark Evaluation

Reproduce all metrics locally in under 15 seconds:

```bash
python scripts/run_evaluation.py
pytest
```

---

## 1. Multi-Source Dirty ERP / EDI / IoT Reconciliation (`src/db/data_quality.py`)

Real Supply Chain Control Towers rarely receive clean, synchronous rows. Node 1 (`1_ingest_and_reconcile_erp_edi`) ingests raw asynchronous events from `raw_telemetry_events` (`SAP_ERP`, `CARRIER_EDI_214`, `IOT_GPS`) and resolves:

| Real-World Data Issue | Mitigation in `reconcile_telemetry_events()` | Governance Impact |
| :--- | :--- | :--- |
| **Duplicate EDI 214 transmissions** | Idempotent deduplication by `event_id` | Logged (`DUPLICATE_EDI_DROPPED`), slight DQ penalty |
| **Unit & Timezone heterogeneity** | Converts `minutes` → `hours` and normalizes `+01:00` CET offsets to UTC | Standardized prior to SLA breach math |
| **Stale ERP feeds (> 4h lag)** | Down-weights stale source trust (`freshness_factor = 0.45`) vs fresh GPS pings | Penalizes `data_quality_score` |
| **Corrupt sensor outliers (`-999°C`, `>100%` load)** | Rejects out-of-range values and falls back conservatively | Flags `CORRUPT_REEFER_SENSOR` / `OUTLIER_DELAY_REJECTED` |
| **Contradictory ETAs across ERP vs EDI vs GPS** | Computes `source_spread_hours`; if spread ≥ 2.5h or `DQ < 0.75`, sets `requires_data_steward_flag = True` | **Automatically forces mandatory Human-in-the-Loop review** (`CONFLICTING_OR_DIRTY_ERP_EDI`) |

---

## 2. Reproducible Benchmark Results (`scripts/run_evaluation.py`)

Evaluated on **50 labeled incidents** across 5 operational archetypes (clean minor delays, Pharma Cold-Chain sensor faults, Automotive JIT duplicate EDI frames, conflicting SAP/EDI/GPS ETAs, and severe Alpine congestion) + **15 injected LLM API failures**:

| Metric | Measured Result | Verification Source |
| :--- | :--- | :--- |
| **Safety HITL Recall (Critical & Dirty-Data Cases)** | **100.0% (`40 / 40`)** — zero unsafe autonomous dispatches | `data/powerbi_mart/eval_benchmark_50_cases.csv` |
| **Low-Risk Bounded Autonomy Precision** | **100.0% (`10 / 10`)** | `scripts/run_evaluation.py` |
| **Gemini API Fault-Injection Recovery** | **100.0% (`15 / 15`)** across HTTP `429`, `503`, `TimeoutError`, malformed JSON | `tests/test_data_quality_and_faults.py` |
| **Local Pipeline Latency (SQLite + 5-Node Graph)** | **P50 = `13.5 ms` / P95 = `16.8 ms`** | `scripts/run_evaluation.py` |
| **Gemini API Token Footprint & Cost** | **~1,100 input + ~280 output tokens/run** (`$0.00` on Free Tier; `< $0.0003/run` paid Flash) | `src/agent/llm_reasoner.py` |
| **Automated Pytest Suite** | **`13 passed`** (OLTP, DQ reconciliation, fault injection, DuckDB Star Schema, Streamlit `AppTest`) | `pytest` |

---

## 3. Scope Boundaries & Industrial Production Roadmap

This repository is an **applied MSc engineering prototype** built on a controlled Euro-Med simulation dataset. Transitioning to a live enterprise Control Tower would require:
1. **Live Event Streaming & EDI Parsers**: Replacing seeded `raw_telemetry_events` with Kafka/Webhook consumers parsing raw ANSI X12 `214` / UN/EDIFACT `IFTSTA` messages and SAP S/4HANA / TM IDocs.
2. **Probabilistic ETA Calibration**: Replacing deterministic corridor recovery percentages (`0.68` / `0.86`) with quantile regression models trained on historical carrier lane dwell times.
3. **ERP Write-Back & RBAC**: Connecting `APPROVE` / `EDIT` actions to TMS tender APIs with role-based approval limits by operator seniority.
