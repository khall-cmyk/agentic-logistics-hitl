"""Tests for DuckDB Star Schema synchronization, Power BI exports, and Streamlit AppTest."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.analytics.duckdb_warehouse import DuckDBAnalyticsWarehouse
from src.config import PROJECT_ROOT
from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore


def test_duckdb_star_schema_and_powerbi_exports(tmp_path: Path) -> None:
    store = SQLiteLogisticsStore(db_path=tmp_path / "ops.db")
    seed_all_data(store, force_reset=True)

    mart_dir = tmp_path / "powerbi_mart"
    warehouse = DuckDBAnalyticsWarehouse(
        sqlite_store=store,
        duckdb_path=tmp_path / "analytics.duckdb",
        mart_dir=mart_dir,
    )
    counts = warehouse.sync_star_schema_and_export()

    assert counts["dim_customers"] == 6
    assert counts["dim_carriers"] == 5
    assert counts["dim_routes"] == 6
    assert counts["fact_shipments"] == 32
    assert counts["fact_hitl_audit_logs"] == 24

    for table_name in counts:
        assert (mart_dir / f"{table_name}.csv").exists()
        assert (mart_dir / f"{table_name}.parquet").exists()

    kpis = warehouse.get_executive_kpis()
    assert int(kpis["total_reviewed_incidents"]) == 24
    assert kpis["total_realized_net_savings_eur"] > 0
    total_pct = (
        kpis["approval_rate_pct"]
        + kpis["human_override_rate_pct"]
        + kpis["escalation_rate_pct"]
    )
    assert abs(total_pct - 100.0) < 0.5


def test_streamlit_control_tower_renders_cleanly() -> None:
    app_file = PROJECT_ROOT / "app" / "streamlit_app.py"
    at = AppTest.from_file(str(app_file), default_timeout=20)
    at.run()
    assert len(at.exception) == 0
    assert len(at.tabs) == 4
    assert len(at.metric) >= 5
