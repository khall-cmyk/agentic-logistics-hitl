"""CLI entrypoint to initialize the SQLite OLTP store, run seed triage, and build the DuckDB + Power BI Star Schema."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.analytics.duckdb_warehouse import DuckDBAnalyticsWarehouse
from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore


def main() -> None:
    store = SQLiteLogisticsStore()
    counts = seed_all_data(store, force_reset=True)
    warehouse = DuckDBAnalyticsWarehouse(store)
    mart_counts = warehouse.sync_star_schema_and_export()
    kpis = warehouse.get_executive_kpis()

    print("=== Agentic Logistics HITL Demo Initialized ===")
    print(f"SQLite OLTP seeded: {counts}")
    print(f"DuckDB & Power BI Star Schema tables exported: {mart_counts}")
    print(
        f"Executive KPIs -> Reviewed: {kpis['total_reviewed_incidents']} | "
        f"Net SLA Savings: EUR {kpis['total_realized_net_savings_eur']:,.2f} | "
        f"Approve: {kpis['approval_rate_pct']}% | Edit: {kpis['human_override_rate_pct']}% | "
        f"Escalate: {kpis['escalation_rate_pct']}%"
    )


if __name__ == "__main__":
    main()
