"""SQLite transactional store for shipments, agent runs, and Human-in-the-Loop decisions."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import DEFAULT_SQLITE_PATH, SQL_DIR
from src.models import HITLSubmission


class SQLiteLogisticsStore:
    """Manages OLTP persistence for the Logistics Control Tower."""

    def __init__(self, db_path: Path | str = DEFAULT_SQLITE_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def initialize_schema(self) -> None:
        schema_sql = (SQL_DIR / "schema_oltp.sql").read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(schema_sql)
            conn.commit()

    def is_seeded(self) -> bool:
        if not self.db_path.exists():
            return False
        try:
            with self.connect() as conn:
                row = conn.execute("SELECT COUNT(*) AS cnt FROM shipments").fetchone()
                return bool(row and row["cnt"] > 0)
        except sqlite3.OperationalError:
            return False

    def get_raw_telemetry_events(self, shipment_id: str) -> list[dict[str, Any]]:
        """Fetch raw asynchronous ERP, EDI 214, and IoT GPS events for reconciliation."""
        query = """
        SELECT event_id, shipment_id, source_system, event_timestamp,
               reported_delay_value, delay_unit, weather_severity_idx,
               hub_congestion_pct, reefer_temp_c
        FROM raw_telemetry_events
        WHERE shipment_id = ?
        ORDER BY row_pk ASC
        """
        with self.connect() as conn:
            rows = conn.execute(query, (shipment_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_shipment_enriched(self, shipment_id: str) -> dict[str, Any] | None:
        """Fetch full operational context joining shipment, customer, carrier, and route."""
        query = """
        SELECT
            s.*,
            c.customer_name,
            c.industry,
            c.sla_tier,
            c.sla_grace_hours,
            c.penalty_per_hour_eur,
            c.account_manager,
            c.contact_email,
            c.country AS customer_country,
            cr.carrier_name,
            cr.transport_mode,
            cr.on_time_rate_pct,
            cr.expedite_surcharge_eur,
            cr.backup_available,
            cr.region AS carrier_region,
            r.origin_hub,
            r.destination_city,
            r.corridor_name,
            r.distance_km,
            r.planned_transit_hours,
            r.alt_corridor_available,
            r.alt_route_hours_saved,
            r.alt_route_extra_cost_eur
        FROM shipments s
        JOIN customers c ON s.customer_id = c.customer_id
        JOIN carriers cr ON s.carrier_id = cr.carrier_id
        JOIN routes r    ON s.route_id = r.route_id
        WHERE s.shipment_id = ?
        """
        with self.connect() as conn:
            row = conn.execute(query, (shipment_id,)).fetchone()
            return dict(row) if row else None

    def list_shipments_df(self, statuses: list[str] | None = None) -> pd.DataFrame:
        """Return enriched shipments dataframe filtered optionally by workflow status."""
        base_query = """
        SELECT
            s.shipment_id,
            s.created_date,
            s.workflow_status,
            c.customer_name,
            c.sla_tier,
            c.industry,
            s.cargo_type,
            r.corridor_name,
            r.origin_hub,
            r.destination_city,
            cr.carrier_name,
            cr.transport_mode,
            cr.on_time_rate_pct,
            s.predicted_delay_hours,
            c.sla_grace_hours,
            c.penalty_per_hour_eur,
            s.shipment_value_eur,
            s.delay_root_cause,
            s.weather_severity_idx,
            s.hub_congestion_pct,
            s.temperature_sensitive,
            s.planned_eta_utc
        FROM shipments s
        JOIN customers c ON s.customer_id = c.customer_id
        JOIN carriers cr ON s.carrier_id = cr.carrier_id
        JOIN routes r    ON s.route_id = r.route_id
        """
        params: list[Any] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            base_query += f" WHERE s.workflow_status IN ({placeholders})"
            params.extend(statuses)
        base_query += " ORDER BY s.predicted_delay_hours DESC, s.created_date DESC"
        with self.connect() as conn:
            return pd.read_sql_query(base_query, conn, params=params)

    def save_agent_run(self, record: dict[str, Any], new_shipment_status: str) -> str:
        """Persist an agent triage run and update the shipment workflow status atomically."""
        run_id = record.get("run_id") or f"RUN-{uuid.uuid4().hex[:10].upper()}"
        now_iso = record.get("run_timestamp_utc") or datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, shipment_id, run_timestamp_utc, execution_mode, model_name,
                    risk_level, sla_breach_hours, financial_exposure_eur,
                    recommended_action, recommended_action_cost_eur,
                    expected_residual_penalty_eur, expected_net_saving_eur,
                    confidence_score, requires_human_review,
                    governance_triggers_json, options_evaluated_json,
                    rationale, drafted_message, graph_trace_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    record["shipment_id"],
                    now_iso,
                    record["execution_mode"],
                    record["model_name"],
                    record["risk_level"],
                    round(float(record["sla_breach_hours"]), 2),
                    round(float(record["financial_exposure_eur"]), 2),
                    record["recommended_action"],
                    round(float(record["recommended_action_cost_eur"]), 2),
                    round(float(record["expected_residual_penalty_eur"]), 2),
                    round(float(record["expected_net_saving_eur"]), 2),
                    round(float(record["confidence_score"]), 3),
                    1 if record["requires_human_review"] else 0,
                    json.dumps(record.get("governance_triggers", []), ensure_ascii=False),
                    json.dumps(record.get("options_evaluated", []), ensure_ascii=False),
                    record["rationale"],
                    record["drafted_message"],
                    json.dumps(record.get("graph_trace", []), ensure_ascii=False),
                ),
            )
            conn.execute(
                "UPDATE shipments SET workflow_status = ? WHERE shipment_id = ?",
                (new_shipment_status, record["shipment_id"]),
            )
            conn.commit()
        return run_id

    def get_latest_agent_run(self, shipment_id: str) -> dict[str, Any] | None:
        """Return the most recent agent run for a shipment, parsing JSON fields."""
        query = """
        SELECT *
        FROM agent_runs
        WHERE shipment_id = ?
        ORDER BY run_timestamp_utc DESC
        LIMIT 1
        """
        with self.connect() as conn:
            row = conn.execute(query, (shipment_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            data["governance_triggers"] = json.loads(data["governance_triggers_json"])
            data["options_evaluated"] = json.loads(data["options_evaluated_json"])
            data["graph_trace"] = json.loads(data["graph_trace_json"])
            return data

    def record_hitl_decision(
        self,
        submission: HITLSubmission,
        decided_at_utc: str | None = None,
    ) -> str:
        """Persist Human-in-the-Loop review (Approve / Edit / Escalate) and compute realized savings."""
        latest_run = self.get_latest_agent_run(submission.shipment_id)
        if not latest_run:
            raise ValueError(f"No agent run found for shipment {submission.shipment_id}")

        decision_id = f"HITL-{uuid.uuid4().hex[:10].upper()}"
        decided_ts = decided_at_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        action_changed = 1 if submission.final_action != latest_run["recommended_action"] else 0

        # Estimate residual penalty for the chosen final_action from evaluated options if present
        residual_penalty = float(latest_run["expected_residual_penalty_eur"])
        for opt in latest_run["options_evaluated"]:
            if opt["action_code"] == submission.final_action:
                residual_penalty = float(opt["residual_sla_penalty_eur"])
                break

        baseline_exposure = float(latest_run["financial_exposure_eur"])
        if submission.decision_type == "ESCALATE":
            # Escalated incidents await executive carrier negotiation; track conservative partial recovery
            realized_saving = round(
                max(0.0, baseline_exposure * 0.55 - submission.final_action_cost_eur), 2
            )
            new_status = "ESCALATED"
        elif submission.decision_type == "EDIT":
            realized_saving = round(
                baseline_exposure - (submission.final_action_cost_eur + residual_penalty), 2
            )
            new_status = "RESOLVED_EDITED"
        else:
            realized_saving = round(
                baseline_exposure - (submission.final_action_cost_eur + residual_penalty), 2
            )
            new_status = "RESOLVED_APPROVED"

        final_msg = submission.edited_message.strip() or latest_run["drafted_message"]

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO hitl_decisions (
                    decision_id, run_id, shipment_id, decided_at_utc, reviewer_name,
                    decision_type, action_changed_flag, final_action,
                    final_action_cost_eur, realized_net_saving_eur,
                    override_reason, escalation_target, final_message,
                    review_latency_seconds, comments
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id,
                    submission.run_id,
                    submission.shipment_id,
                    decided_ts,
                    submission.reviewer_name,
                    submission.decision_type,
                    action_changed,
                    submission.final_action,
                    round(float(submission.final_action_cost_eur), 2),
                    realized_saving,
                    submission.override_reason,
                    submission.escalation_target,
                    final_msg,
                    submission.review_latency_seconds,
                    submission.comments,
                ),
            )
            conn.execute(
                "UPDATE shipments SET workflow_status = ? WHERE shipment_id = ?",
                (new_status, submission.shipment_id),
            )
            conn.commit()
        return decision_id

    def list_audit_logs_df(self) -> pd.DataFrame:
        """Return joined audit log combining shipments, agent runs, and HITL decisions."""
        query = """
        SELECT
            h.decision_id,
            h.decided_at_utc,
            s.shipment_id,
            c.customer_name,
            c.sla_tier,
            s.cargo_type,
            r.corridor_name,
            cr.carrier_name,
            ar.execution_mode,
            ar.risk_level,
            ar.financial_exposure_eur,
            ar.recommended_action,
            ar.recommended_action_cost_eur,
            ar.confidence_score,
            h.reviewer_name,
            h.decision_type,
            h.action_changed_flag,
            h.final_action,
            h.final_action_cost_eur,
            h.realized_net_saving_eur,
            h.override_reason,
            h.escalation_target,
            h.review_latency_seconds,
            h.comments
        FROM hitl_decisions h
        JOIN agent_runs ar ON h.run_id = ar.run_id
        JOIN shipments s   ON h.shipment_id = s.shipment_id
        JOIN customers c   ON s.customer_id = c.customer_id
        JOIN carriers cr   ON s.carrier_id = cr.carrier_id
        JOIN routes r      ON s.route_id = r.route_id
        ORDER BY h.decided_at_utc DESC
        """
        with self.connect() as conn:
            return pd.read_sql_query(query, conn)
