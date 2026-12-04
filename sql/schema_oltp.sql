-- ============================================================================
-- Operational Transactional Schema (OLTP - SQLite)
-- Project: Agentic AI in Logistics - Delivery Delay Management & HITL
-- ============================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id          TEXT PRIMARY KEY,
    customer_name        TEXT NOT NULL,
    industry             TEXT NOT NULL,
    sla_tier             TEXT NOT NULL CHECK (sla_tier IN ('Platinum', 'Gold', 'Standard')),
    sla_grace_hours      REAL NOT NULL DEFAULT 2.0,
    penalty_per_hour_eur REAL NOT NULL CHECK (penalty_per_hour_eur >= 0),
    account_manager      TEXT NOT NULL,
    contact_email        TEXT NOT NULL,
    country              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS carriers (
    carrier_id             TEXT PRIMARY KEY,
    carrier_name           TEXT NOT NULL,
    transport_mode         TEXT NOT NULL,
    on_time_rate_pct       REAL NOT NULL CHECK (on_time_rate_pct BETWEEN 0 AND 100),
    expedite_surcharge_eur REAL NOT NULL CHECK (expedite_surcharge_eur >= 0),
    backup_available       INTEGER NOT NULL DEFAULT 1 CHECK (backup_available IN (0, 1)),
    region                 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS routes (
    route_id                 TEXT PRIMARY KEY,
    origin_hub               TEXT NOT NULL,
    destination_city         TEXT NOT NULL,
    corridor_name            TEXT NOT NULL,
    distance_km              INTEGER NOT NULL CHECK (distance_km > 0),
    planned_transit_hours    REAL NOT NULL CHECK (planned_transit_hours > 0),
    alt_corridor_available   INTEGER NOT NULL DEFAULT 1 CHECK (alt_corridor_available IN (0, 1)),
    alt_route_hours_saved    REAL NOT NULL DEFAULT 0.0,
    alt_route_extra_cost_eur REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id             TEXT PRIMARY KEY,
    created_date            TEXT NOT NULL,
    customer_id             TEXT NOT NULL REFERENCES customers(customer_id),
    carrier_id              TEXT NOT NULL REFERENCES carriers(carrier_id),
    route_id                TEXT NOT NULL REFERENCES routes(route_id),
    cargo_type              TEXT NOT NULL,
    shipment_value_eur      REAL NOT NULL CHECK (shipment_value_eur >= 0),
    planned_eta_utc         TEXT NOT NULL,
    predicted_delay_hours   REAL NOT NULL CHECK (predicted_delay_hours >= 0),
    delay_root_cause        TEXT NOT NULL,
    weather_severity_idx    REAL NOT NULL CHECK (weather_severity_idx BETWEEN 0.0 AND 1.0),
    hub_congestion_pct      REAL NOT NULL CHECK (hub_congestion_pct BETWEEN 0.0 AND 100.0),
    temperature_sensitive   INTEGER NOT NULL DEFAULT 0 CHECK (temperature_sensitive IN (0, 1)),
    workflow_status         TEXT NOT NULL DEFAULT 'PENDING_TRIAGE'
        CHECK (workflow_status IN (
            'PENDING_TRIAGE',
            'AWAITING_HITL',
            'AUTO_APPROVED',
            'RESOLVED_APPROVED',
            'RESOLVED_EDITED',
            'ESCALATED'
        ))
);

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id                        TEXT PRIMARY KEY,
    shipment_id                   TEXT NOT NULL REFERENCES shipments(shipment_id),
    run_timestamp_utc             TEXT NOT NULL,
    execution_mode                TEXT NOT NULL CHECK (execution_mode IN ('local_demo', 'gemini')),
    model_name                    TEXT NOT NULL,
    risk_level                    TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    sla_breach_hours              REAL NOT NULL,
    financial_exposure_eur        REAL NOT NULL,
    recommended_action            TEXT NOT NULL,
    recommended_action_cost_eur   REAL NOT NULL,
    expected_residual_penalty_eur REAL NOT NULL,
    expected_net_saving_eur       REAL NOT NULL,
    confidence_score              REAL NOT NULL CHECK (confidence_score BETWEEN 0.0 AND 1.0),
    requires_human_review         INTEGER NOT NULL CHECK (requires_human_review IN (0, 1)),
    governance_triggers_json      TEXT NOT NULL,
    options_evaluated_json        TEXT NOT NULL,
    rationale                     TEXT NOT NULL,
    drafted_message               TEXT NOT NULL,
    graph_trace_json              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hitl_decisions (
    decision_id             TEXT PRIMARY KEY,
    run_id                  TEXT NOT NULL REFERENCES agent_runs(run_id),
    shipment_id             TEXT NOT NULL REFERENCES shipments(shipment_id),
    decided_at_utc          TEXT NOT NULL,
    reviewer_name           TEXT NOT NULL,
    decision_type           TEXT NOT NULL CHECK (decision_type IN ('APPROVE', 'EDIT', 'ESCALATE')),
    action_changed_flag     INTEGER NOT NULL DEFAULT 0 CHECK (action_changed_flag IN (0, 1)),
    final_action            TEXT NOT NULL,
    final_action_cost_eur   REAL NOT NULL,
    realized_net_saving_eur REAL NOT NULL,
    override_reason         TEXT NOT NULL DEFAULT '',
    escalation_target       TEXT NOT NULL DEFAULT '',
    final_message           TEXT NOT NULL,
    review_latency_seconds  INTEGER NOT NULL DEFAULT 45,
    comments                TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS raw_telemetry_events (
    row_pk               INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id             TEXT NOT NULL,
    shipment_id          TEXT NOT NULL REFERENCES shipments(shipment_id),
    source_system        TEXT NOT NULL,
    event_timestamp      TEXT NOT NULL,
    reported_delay_value REAL,
    delay_unit           TEXT NOT NULL DEFAULT 'hours',
    weather_severity_idx REAL,
    hub_congestion_pct   REAL,
    reefer_temp_c        REAL
);

CREATE INDEX IF NOT EXISTS idx_shipments_status ON shipments(workflow_status);
CREATE INDEX IF NOT EXISTS idx_raw_events_shipment ON raw_telemetry_events(shipment_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_shipment ON agent_runs(shipment_id);
CREATE INDEX IF NOT EXISTS idx_hitl_shipment ON hitl_decisions(shipment_id);
