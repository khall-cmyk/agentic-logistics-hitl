"""Tests for LangGraph workflow, bounded autonomy governance rules, Gemini fallback, and HITL actions."""

from __future__ import annotations

from pathlib import Path

from src.agent.graph import run_shipment_triage
from src.config import AgentRuntimeConfig, GovernanceConfig
from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore
from src.models import HITLSubmission


def test_langgraph_triage_and_governance_gates(tmp_path: Path) -> None:
    store = SQLiteLogisticsStore(db_path=tmp_path / "workflow.db")
    seed_all_data(store, force_reset=True)

    # 1. Critical Aerospace AOG shipment -> must trigger mandatory HITL gate
    state_crit = run_shipment_triage(
        store,
        "SHP-2026-205",
        AgentRuntimeConfig(execution_mode="local_demo"),
        GovernanceConfig(),
    )
    assert state_crit["requires_human_review"] is True
    assert state_crit["resulting_workflow_status"] == "AWAITING_HITL"
    assert len(state_crit["graph_trace"]) == 5
    assert len(state_crit["options_evaluated"]) == 5

    # 2. Minor delay Standard-tier retail shipment (2.2h delay vs 6.0h grace) -> Bounded Autonomy pass
    state_low = run_shipment_triage(
        store,
        "SHP-2026-204",
        AgentRuntimeConfig(execution_mode="local_demo"),
        GovernanceConfig(),
    )
    assert state_low["requires_human_review"] is False
    assert state_low["resulting_workflow_status"] == "AUTO_APPROVED"
    assert state_low["recommended_action"] == "STANDARD_MONITORING"


def test_gemini_mode_graceful_fallback_without_key(tmp_path: Path) -> None:
    store = SQLiteLogisticsStore(db_path=tmp_path / "fallback.db")
    seed_all_data(store, force_reset=True)

    state = run_shipment_triage(
        store,
        "SHP-2026-207",
        AgentRuntimeConfig(execution_mode="gemini", gemini_api_key=""),
        GovernanceConfig(),
    )
    assert state["effective_mode"] == "local_demo"
    assert state["recommended_action"] in {
        "STANDARD_MONITORING",
        "PROACTIVE_ETA_NOTIFICATION",
        "DYNAMIC_CORRIDOR_REROUTE",
        "EXPEDITED_BACKUP_CARRIER",
        "EMERGENCY_SPLIT_AIR_FREIGHT",
    }


def test_hitl_approve_edit_escalate_transitions(tmp_path: Path) -> None:
    store = SQLiteLogisticsStore(db_path=tmp_path / "hitl.db")
    seed_all_data(store, force_reset=True)

    # EDIT (human override) on SHP-2026-201
    run_201 = store.get_latest_agent_run("SHP-2026-201")
    assert run_201 is not None
    dec_edit = store.record_hitl_decision(
        HITLSubmission(
            run_id=run_201["run_id"],
            shipment_id="SHP-2026-201",
            reviewer_name="Khalil Boubraik",
            decision_type="EDIT",
            final_action="EMERGENCY_SPLIT_AIR_FREIGHT",
            final_action_cost_eur=7520.0,
            override_reason="Cold-Chain Zero-Tolerance Client Policy",
            comments="Upgraded to priority charter to protect vaccine batch",
        )
    )
    assert dec_edit.startswith("HITL-")
    assert store.get_shipment_enriched("SHP-2026-201")["workflow_status"] == "RESOLVED_EDITED"

    # ESCALATE on SHP-2026-202
    run_202 = store.get_latest_agent_run("SHP-2026-202")
    assert run_202 is not None
    store.record_hitl_decision(
        HITLSubmission(
            run_id=run_202["run_id"],
            shipment_id="SHP-2026-202",
            reviewer_name="Khalil Boubraik",
            decision_type="ESCALATE",
            final_action=run_202["recommended_action"],
            final_action_cost_eur=float(run_202["recommended_action_cost_eur"]),
            escalation_target="Executive Control Tower Lead",
        )
    )
    assert store.get_shipment_enriched("SHP-2026-202")["workflow_status"] == "ESCALATED"

    # APPROVE on SHP-2026-203
    run_203 = store.get_latest_agent_run("SHP-2026-203")
    assert run_203 is not None
    store.record_hitl_decision(
        HITLSubmission(
            run_id=run_203["run_id"],
            shipment_id="SHP-2026-203",
            reviewer_name="Khalil Boubraik",
            decision_type="APPROVE",
            final_action=run_203["recommended_action"],
            final_action_cost_eur=float(run_203["recommended_action_cost_eur"]),
        )
    )
    assert store.get_shipment_enriched("SHP-2026-203")["workflow_status"] == "RESOLVED_APPROVED"
