-- ============================================================================
-- Analytical OLAP Star Schema & Governance KPI Views (DuckDB)
-- Synced from SQLite OLTP -> DuckDB Star Schema -> Power BI Data Mart
-- ============================================================================

CREATE OR REPLACE VIEW vw_executive_governance_kpis AS
SELECT
    COUNT(*) AS total_reviewed_incidents,
    ROUND(SUM(financial_exposure_eur), 2) AS total_baseline_exposure_eur,
    ROUND(SUM(final_action_cost_eur), 2) AS total_mitigation_spend_eur,
    ROUND(SUM(realized_net_saving_eur), 2) AS total_realized_net_savings_eur,
    ROUND(100.0 * AVG(CASE WHEN decision_type = 'APPROVE' THEN 1.0 ELSE 0.0 END), 1) AS approval_rate_pct,
    ROUND(100.0 * AVG(CASE WHEN decision_type = 'EDIT' THEN 1.0 ELSE 0.0 END), 1) AS human_override_rate_pct,
    ROUND(100.0 * AVG(CASE WHEN decision_type = 'ESCALATE' THEN 1.0 ELSE 0.0 END), 1) AS escalation_rate_pct,
    ROUND(100.0 * AVG(confidence_score), 1) AS avg_agent_confidence_pct,
    ROUND(AVG(review_latency_seconds), 1) AS avg_review_latency_sec
FROM fact_hitl_audit_logs;

CREATE OR REPLACE VIEW vw_corridor_roi_summary AS
SELECT
    r.corridor_name,
    r.origin_hub,
    r.destination_city,
    COUNT(f.decision_id) AS incidents_count,
    ROUND(AVG(f.predicted_delay_hours), 2) AS avg_delay_hours,
    ROUND(SUM(f.financial_exposure_eur), 2) AS baseline_exposure_eur,
    ROUND(SUM(f.final_action_cost_eur), 2) AS mitigation_cost_eur,
    ROUND(SUM(f.realized_net_saving_eur), 2) AS net_savings_eur
FROM fact_hitl_audit_logs f
JOIN dim_routes r ON f.route_id = r.route_id
GROUP BY 1, 2, 3
ORDER BY net_savings_eur DESC;
