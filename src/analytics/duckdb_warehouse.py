"""DuckDB OLAP Star Schema builder, analytical SQL runner, and Power BI Data Mart exporter."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.config import DEFAULT_DUCKDB_PATH, POWERBI_MART_DIR, SQL_DIR
from src.db.sqlite_store import SQLiteLogisticsStore


class DuckDBAnalyticsWarehouse:
    """Synchronizes SQLite OLTP logs into a Kimball Star Schema in DuckDB + Power BI CSV/Parquet files."""

    def __init__(
        self,
        sqlite_store: SQLiteLogisticsStore,
        duckdb_path: Path | str = DEFAULT_DUCKDB_PATH,
        mart_dir: Path | str = POWERBI_MART_DIR,
    ) -> None:
        self.sqlite_store = sqlite_store
        self.duckdb_path = Path(duckdb_path)
        self.mart_dir = Path(mart_dir)
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
        self.mart_dir.mkdir(parents=True, exist_ok=True)

    def sync_star_schema_and_export(self) -> dict[str, int]:
        """Build Star Schema tables in DuckDB from SQLite and export CSV + Parquet marts for Power BI."""
        with self.sqlite_store.connect() as sq_conn:
            df_customers = pd.read_sql_query("SELECT * FROM customers", sq_conn)
            df_carriers = pd.read_sql_query("SELECT * FROM carriers", sq_conn)
            df_routes = pd.read_sql_query("SELECT * FROM routes", sq_conn)
            df_shipments = pd.read_sql_query("SELECT * FROM shipments", sq_conn)

            fact_hitl_sql = """
            SELECT
                h.decision_id,
                SUBSTR(h.decided_at_utc, 1, 10) AS decision_date_key,
                h.decided_at_utc,
                s.shipment_id,
                s.created_date AS shipment_date_key,
                s.customer_id,
                s.carrier_id,
                s.route_id,
                s.cargo_type,
                s.temperature_sensitive,
                s.shipment_value_eur,
                s.predicted_delay_hours,
                s.delay_root_cause,
                s.weather_severity_idx,
                s.hub_congestion_pct,
                ar.run_id,
                ar.execution_mode,
                ar.model_name,
                ar.risk_level,
                ar.sla_breach_hours,
                ar.financial_exposure_eur,
                ar.recommended_action,
                ar.recommended_action_cost_eur,
                ar.expected_net_saving_eur,
                ar.confidence_score,
                ar.requires_human_review,
                h.reviewer_name,
                h.decision_type,
                h.action_changed_flag,
                h.final_action,
                h.final_action_cost_eur,
                h.realized_net_saving_eur,
                h.override_reason,
                h.escalation_target,
                h.review_latency_seconds
            FROM hitl_decisions h
            JOIN agent_runs ar ON h.run_id = ar.run_id
            JOIN shipments s   ON h.shipment_id = s.shipment_id
            """
            df_fact_hitl = pd.read_sql_query(fact_hitl_sql, sq_conn)

        # Build dim_date spanning all shipment & decision dates
        all_dates = pd.date_range("2026-11-01", "2026-12-31", freq="D")
        df_dim_date = pd.DataFrame(
            {
                "date_key": all_dates.strftime("%Y-%m-%d"),
                "year": all_dates.year,
                "month_num": all_dates.month,
                "month_name": all_dates.strftime("%B"),
                "iso_week": all_dates.isocalendar().week.astype(int),
                "day_of_week": all_dates.strftime("%A"),
                "is_weekend": (all_dates.day_of_week >= 5).astype(int),
            }
        )

        with duckdb.connect(str(self.duckdb_path)) as dconn:
            dconn.register("tmp_customers", df_customers)
            dconn.register("tmp_carriers", df_carriers)
            dconn.register("tmp_routes", df_routes)
            dconn.register("tmp_date", df_dim_date)
            dconn.register("tmp_shipments", df_shipments)
            dconn.register("tmp_fact_hitl", df_fact_hitl)

            dconn.execute("CREATE OR REPLACE TABLE dim_customers AS SELECT * FROM tmp_customers")
            dconn.execute("CREATE OR REPLACE TABLE dim_carriers AS SELECT * FROM tmp_carriers")
            dconn.execute("CREATE OR REPLACE TABLE dim_routes AS SELECT * FROM tmp_routes")
            dconn.execute("CREATE OR REPLACE TABLE dim_date AS SELECT * FROM tmp_date")
            dconn.execute("CREATE OR REPLACE TABLE fact_shipments AS SELECT * FROM tmp_shipments")
            dconn.execute(
                "CREATE OR REPLACE TABLE fact_hitl_audit_logs AS SELECT * FROM tmp_fact_hitl"
            )

            views_sql = (SQL_DIR / "analytics_views.sql").read_text(encoding="utf-8")
            dconn.execute(views_sql)

            tables_to_export = [
                "dim_customers",
                "dim_carriers",
                "dim_routes",
                "dim_date",
                "fact_shipments",
                "fact_hitl_audit_logs",
            ]
            row_counts: dict[str, int] = {}
            for tbl in tables_to_export:
                csv_out = (self.mart_dir / f"{tbl}.csv").as_posix()
                parquet_out = (self.mart_dir / f"{tbl}.parquet").as_posix()
                dconn.execute(f"COPY {tbl} TO '{csv_out}' (HEADER, DELIMITER ',')")
                dconn.execute(f"COPY {tbl} TO '{parquet_out}' (FORMAT PARQUET)")
                cnt = dconn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                row_counts[tbl] = int(cnt)

        return row_counts

    def query_df(self, sql: str) -> pd.DataFrame:
        """Execute an analytical read-only SQL query against the DuckDB Star Schema."""
        with duckdb.connect(str(self.duckdb_path), read_only=True) as dconn:
            return dconn.execute(sql).df()

    def get_executive_kpis(self) -> dict[str, Any]:
        df = self.query_df("SELECT * FROM vw_executive_governance_kpis")
        if df.empty or int(df.iloc[0]["total_reviewed_incidents"]) == 0:
            return {
                "total_reviewed_incidents": 0,
                "total_baseline_exposure_eur": 0.0,
                "total_mitigation_spend_eur": 0.0,
                "total_realized_net_savings_eur": 0.0,
                "approval_rate_pct": 0.0,
                "human_override_rate_pct": 0.0,
                "escalation_rate_pct": 0.0,
                "avg_agent_confidence_pct": 0.0,
                "avg_review_latency_sec": 0.0,
            }
        return df.iloc[0].to_dict()

    def get_decision_by_risk_df(self) -> pd.DataFrame:
        return self.query_df(
            """
            SELECT
                risk_level,
                decision_type,
                COUNT(*) AS incident_count,
                ROUND(SUM(realized_net_saving_eur), 2) AS net_savings_eur
            FROM fact_hitl_audit_logs
            GROUP BY 1, 2
            ORDER BY
                CASE risk_level
                    WHEN 'CRITICAL' THEN 1
                    WHEN 'HIGH' THEN 2
                    WHEN 'MEDIUM' THEN 3
                    ELSE 4
                END,
                decision_type
            """
        )

    def get_corridor_roi_df(self) -> pd.DataFrame:
        return self.query_df("SELECT * FROM vw_corridor_roi_summary")

    def get_override_reasons_df(self) -> pd.DataFrame:
        return self.query_df(
            """
            SELECT
                CASE
                    WHEN decision_type = 'EDIT' AND override_reason != '' THEN override_reason
                    WHEN decision_type = 'ESCALATE' AND escalation_target != '' THEN 'Escalated -> ' || escalation_target
                    ELSE 'Standard Operator Adjustment'
                END AS governance_reason,
                decision_type,
                COUNT(*) AS cases_count,
                ROUND(AVG(confidence_score) * 100, 1) AS avg_confidence_pct
            FROM fact_hitl_audit_logs
            WHERE decision_type IN ('EDIT', 'ESCALATE')
            GROUP BY 1, 2
            ORDER BY cases_count DESC
            """
        )

    def get_cumulative_savings_trend_df(self) -> pd.DataFrame:
        return self.query_df(
            """
            WITH daily AS (
                SELECT
                    decision_date_key AS decision_date,
                    COUNT(*) AS daily_incidents,
                    ROUND(SUM(financial_exposure_eur), 2) AS daily_exposure_eur,
                    ROUND(SUM(realized_net_saving_eur), 2) AS daily_net_saving_eur
                FROM fact_hitl_audit_logs
                GROUP BY 1
            )
            SELECT
                decision_date,
                daily_incidents,
                daily_exposure_eur,
                daily_net_saving_eur,
                ROUND(SUM(daily_net_saving_eur) OVER (ORDER BY decision_date), 2) AS cumulative_net_saving_eur
            FROM daily
            ORDER BY decision_date
            """
        )
