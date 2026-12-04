"""LangGraph workflow orchestrating telemetry ingestion, SLA simulation, reasoning, and HITL governance."""

from __future__ import annotations

import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from src.agent.llm_reasoner import generate_recommendation
from src.agent.mitigation_engine import compute_sla_and_risk, simulate_mitigation_options
from src.config import AgentRuntimeConfig, GovernanceConfig
from src.db.data_quality import reconcile_telemetry_events
from src.db.sqlite_store import SQLiteLogisticsStore


class LogisticsGraphState(TypedDict, total=False):
    """Typed state flowing across the LangGraph Supply Chain Control Tower nodes."""

    shipment_id: str
    execution_mode: str
    gemini_api_key: str
    gemini_model: str
    governance_config: dict[str, Any]

    shipment_context: dict[str, Any]
    reconciliation_report: dict[str, Any]
    risk_metrics: dict[str, Any]
    options_evaluated: list[dict[str, Any]]

    recommended_action: str
    recommended_action_cost_eur: float
    expected_residual_penalty_eur: float
    expected_net_saving_eur: float
    confidence_score: float
    rationale: str
    risk_factors: list[str]
    drafted_message: str
    effective_mode: str
    model_name: str

    requires_human_review: bool
    governance_triggers: list[str]
    resulting_workflow_status: str
    run_id: str
    graph_trace: list[dict[str, Any]]


def build_logistics_agent_graph(store: SQLiteLogisticsStore):
    """Build and compile the 5-node LangGraph workflow for delivery delay management."""

    def ingest_telemetry_node(state: LogisticsGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        shipment = store.get_shipment_enriched(state["shipment_id"])
        if not shipment:
            raise ValueError(f"Shipment '{state['shipment_id']}' not found in operational store.")

        raw_events = store.get_raw_telemetry_events(state["shipment_id"])
        if raw_events:
            dq_report = reconcile_telemetry_events(
                shipment_id=state["shipment_id"],
                raw_events=raw_events,
                fallback_shipment=shipment,
            )
            shipment["predicted_delay_hours"] = dq_report.reconciled_delay_hours
            shipment["weather_severity_idx"] = dq_report.reconciled_weather_idx
            shipment["hub_congestion_pct"] = dq_report.reconciled_congestion_pct
            dq_dict = dq_report.model_dump()
            dq_note = (
                f"Reconciled {dq_report.raw_events_count} ERP/EDI/IoT events "
                f"(DQ={dq_report.data_quality_score:.2f}, anomalies={len(dq_report.anomalies_detected)})"
            )
        else:
            dq_dict = {
                "data_quality_score": 1.0,
                "anomalies_detected": [],
                "requires_data_steward_flag": False,
                "source_spread_hours": 0.0,
            }
            dq_note = "Direct master telemetry (no raw event stream)"

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        trace = list(state.get("graph_trace", []))
        trace.append(
            {
                "node": "1_ingest_and_reconcile_erp_edi",
                "summary": (
                    f"{shipment['shipment_id']} | Delay: +{shipment['predicted_delay_hours']}h | {dq_note}"
                ),
                "duration_ms": elapsed_ms,
            }
        )
        return {
            "shipment_context": shipment,
            "reconciliation_report": dq_dict,
            "graph_trace": trace,
        }

    def assess_sla_risk_node(state: LogisticsGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        metrics = compute_sla_and_risk(state["shipment_context"])
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        trace = list(state.get("graph_trace", []))
        trace.append(
            {
                "node": "2_assess_sla_risk",
                "summary": (
                    f"Risk: {metrics['risk_level']} | Net Breach: {metrics['sla_breach_hours']}h | "
                    f"Exposure: €{metrics['financial_exposure_eur']:,.2f}"
                ),
                "duration_ms": elapsed_ms,
            }
        )
        return {"risk_metrics": metrics, "graph_trace": trace}

    def simulate_mitigations_node(state: LogisticsGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        options = simulate_mitigation_options(state["shipment_context"], state["risk_metrics"])
        serialized = [opt.model_dump() for opt in options]
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        best_net = max(opt.net_expected_saving_eur for opt in options)
        trace = list(state.get("graph_trace", []))
        trace.append(
            {
                "node": "3_simulate_mitigations",
                "summary": f"Simulated {len(options)} Supply Chain scenarios (max potential net saving: €{best_net:,.2f})",
                "duration_ms": elapsed_ms,
            }
        )
        return {"options_evaluated": serialized, "graph_trace": trace}

    def reason_recommendation_node(state: LogisticsGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        from src.models import MitigationOption

        option_objs = [MitigationOption(**d) for d in state["options_evaluated"]]
        llm_out, eff_mode, model_label = generate_recommendation(
            shipment=state["shipment_context"],
            risk_metrics=state["risk_metrics"],
            options=option_objs,
            execution_mode=state.get("execution_mode", "local_demo"),
            gemini_api_key=state.get("gemini_api_key", ""),
            gemini_model=state.get("gemini_model", "gemini-2.5-flash"),
        )

        chosen_opt = next(
            (o for o in option_objs if o.action_code == llm_out.recommended_action),
            option_objs[0],
        )
        dq_score = float((state.get("reconciliation_report") or {}).get("data_quality_score", 1.0))
        adjusted_conf = round(max(0.45, min(0.96, llm_out.confidence_score * (0.75 + 0.25 * dq_score))), 2)

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        trace = list(state.get("graph_trace", []))
        trace.append(
            {
                "node": "4_reason_recommendation",
                "summary": (
                    f"Engine [{model_label}] -> {llm_out.recommended_action} "
                    f"(Confidence: {adjusted_conf:.0%}, Action Cost: €{chosen_opt.action_cost_eur:,.0f})"
                ),
                "duration_ms": elapsed_ms,
            }
        )
        return {
            "recommended_action": llm_out.recommended_action,
            "recommended_action_cost_eur": chosen_opt.action_cost_eur,
            "expected_residual_penalty_eur": chosen_opt.residual_sla_penalty_eur,
            "expected_net_saving_eur": chosen_opt.net_expected_saving_eur,
            "confidence_score": adjusted_conf,
            "rationale": llm_out.executive_rationale,
            "risk_factors": llm_out.risk_factors_highlighted,
            "drafted_message": llm_out.drafted_stakeholder_message,
            "effective_mode": eff_mode,
            "model_name": model_label,
            "graph_trace": trace,
        }

    def governance_gate_and_persist_node(state: LogisticsGraphState) -> dict[str, Any]:
        """Bounded-autonomy gate determining Human-in-the-Loop requirement and saving audit state."""
        t0 = time.perf_counter()
        gov_dict = state.get("governance_config") or {}
        gov = GovernanceConfig(
            max_autonomous_action_cost_eur=float(
                gov_dict.get(
                    "max_autonomous_action_cost_eur",
                    GovernanceConfig.max_autonomous_action_cost_eur,
                )
            ),
            max_autonomous_exposure_eur=float(
                gov_dict.get(
                    "max_autonomous_exposure_eur",
                    GovernanceConfig.max_autonomous_exposure_eur,
                )
            ),
            min_autonomous_confidence=float(
                gov_dict.get(
                    "min_autonomous_confidence",
                    GovernanceConfig.min_autonomous_confidence,
                )
            ),
        )

        shipment = state["shipment_context"]
        risk = state["risk_metrics"]
        triggers: list[str] = []

        if (
            shipment["cargo_type"] in gov.critical_cargo_types
            and float(risk["sla_breach_hours"]) > 0
        ):
            triggers.append(f"CRITICAL_CARGO_POLICY ({shipment['cargo_type']})")
        if state["recommended_action_cost_eur"] > gov.max_autonomous_action_cost_eur:
            triggers.append(
                f"ACTION_COST_ABOVE_CAP (€{state['recommended_action_cost_eur']:,.0f} > €{gov.max_autonomous_action_cost_eur:,.0f})"
            )
        if float(risk["financial_exposure_eur"]) > gov.max_autonomous_exposure_eur:
            triggers.append(
                f"EXPOSURE_ABOVE_CAP (€{risk['financial_exposure_eur']:,.0f} > €{gov.max_autonomous_exposure_eur:,.0f})"
            )
        if state["confidence_score"] < gov.min_autonomous_confidence:
            triggers.append(
                f"CONFIDENCE_BELOW_THRESHOLD ({state['confidence_score']:.2f} < {gov.min_autonomous_confidence:.2f})"
            )
        if (
            float(shipment["weather_severity_idx"]) >= 0.75
            or float(shipment["hub_congestion_pct"]) >= 82.0
        ):
            triggers.append("HIGH_DISRUPTION_VOLATILITY")

        dq_rep = state.get("reconciliation_report") or {}
        if dq_rep.get("requires_data_steward_flag"):
            triggers.append(
                f"CONFLICTING_OR_DIRTY_ERP_EDI (DQ={dq_rep.get('data_quality_score', 1.0):.2f})"
            )

        requires_hitl = len(triggers) > 0
        workflow_status = "AWAITING_HITL" if requires_hitl else "AUTO_APPROVED"

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        trace = list(state.get("graph_trace", []))
        gate_label = (
            f"HITL REQUIRED ({len(triggers)} rule(s): {', '.join(triggers)})"
            if requires_hitl
            else "BOUNDED AUTONOMY PASSED (Eligible for Fast-Track / Optional Review)"
        )
        trace.append(
            {
                "node": "5_governance_gate",
                "summary": gate_label,
                "duration_ms": elapsed_ms,
            }
        )

        run_id = store.save_agent_run(
            record={
                "shipment_id": state["shipment_id"],
                "execution_mode": state["effective_mode"],
                "model_name": state["model_name"],
                "risk_level": risk["risk_level"],
                "sla_breach_hours": risk["sla_breach_hours"],
                "financial_exposure_eur": risk["financial_exposure_eur"],
                "recommended_action": state["recommended_action"],
                "recommended_action_cost_eur": state["recommended_action_cost_eur"],
                "expected_residual_penalty_eur": state["expected_residual_penalty_eur"],
                "expected_net_saving_eur": state["expected_net_saving_eur"],
                "confidence_score": state["confidence_score"],
                "requires_human_review": requires_hitl,
                "governance_triggers": triggers,
                "options_evaluated": state["options_evaluated"],
                "rationale": state["rationale"],
                "drafted_message": state["drafted_message"],
                "graph_trace": trace,
            },
            new_shipment_status=workflow_status,
        )

        return {
            "requires_human_review": requires_hitl,
            "governance_triggers": triggers,
            "resulting_workflow_status": workflow_status,
            "run_id": run_id,
            "graph_trace": trace,
        }

    workflow = StateGraph(LogisticsGraphState)
    workflow.add_node("ingest_telemetry", ingest_telemetry_node)
    workflow.add_node("assess_sla_risk", assess_sla_risk_node)
    workflow.add_node("simulate_mitigations", simulate_mitigations_node)
    workflow.add_node("reason_recommendation", reason_recommendation_node)
    workflow.add_node("governance_gate", governance_gate_and_persist_node)

    workflow.add_edge(START, "ingest_telemetry")
    workflow.add_edge("ingest_telemetry", "assess_sla_risk")
    workflow.add_edge("assess_sla_risk", "simulate_mitigations")
    workflow.add_edge("simulate_mitigations", "reason_recommendation")
    workflow.add_edge("reason_recommendation", "governance_gate")
    workflow.add_edge("governance_gate", END)

    return workflow.compile()


def run_shipment_triage(
    store: SQLiteLogisticsStore,
    shipment_id: str,
    runtime_cfg: AgentRuntimeConfig | None = None,
    governance_cfg: GovernanceConfig | None = None,
) -> LogisticsGraphState:
    """Convenience runner executing the compiled LangGraph workflow on a single shipment."""
    rcfg = runtime_cfg or AgentRuntimeConfig()
    gcfg = governance_cfg or GovernanceConfig()
    graph = build_logistics_agent_graph(store)
    return graph.invoke(
        {
            "shipment_id": shipment_id,
            "execution_mode": rcfg.execution_mode,
            "gemini_api_key": rcfg.gemini_api_key,
            "gemini_model": rcfg.gemini_model,
            "governance_config": {
                "max_autonomous_action_cost_eur": gcfg.max_autonomous_action_cost_eur,
                "max_autonomous_exposure_eur": gcfg.max_autonomous_exposure_eur,
                "min_autonomous_confidence": gcfg.min_autonomous_confidence,
            },
            "graph_trace": [],
        }
    )
