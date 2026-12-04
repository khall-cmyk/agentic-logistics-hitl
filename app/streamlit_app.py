"""Streamlit Control Tower UI: Delivery Delay Management, Bounded Autonomy & Human-in-the-Loop."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent.graph import run_shipment_triage
from src.analytics.duckdb_warehouse import DuckDBAnalyticsWarehouse
from src.config import AgentRuntimeConfig, GovernanceConfig, POWERBI_MART_DIR
from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore
from src.models import HITLSubmission

st.set_page_config(
    page_title="Logistics AI Control Tower — HITL & Delay Management",
    page_icon="🚚",
    layout="wide",
    initial_sidebar_state="expanded",
)

ACTION_LABELS = {
    "STANDARD_MONITORING": "Standard Telemetry Monitoring (€0)",
    "PROACTIVE_ETA_NOTIFICATION": "Proactive Customer ETA Alert & Dock Re-slotting",
    "DYNAMIC_CORRIDOR_REROUTE": "Dynamic Corridor Reroute (Bypass Congestion)",
    "EXPEDITED_BACKUP_CARRIER": "Expedited Backup Carrier / Dual-Driver Relay",
    "EMERGENCY_SPLIT_AIR_FREIGHT": "Emergency Split Air / Priority Charter",
}

OVERRIDE_REASONS = [
    "Cold-Chain Zero-Tolerance Client Policy",
    "Prevent Assembly Line Stoppage Penalty",
    "Alternate Corridor Saturated Locally",
    "Backup Carrier Unavailable in Region",
    "Weather Reduces Reroute Speed Gain",
    "Cost Cap Optimization Agreed with Client",
    "Commercial Relationship / Key Account Priority",
]

ESCALATION_TARGETS = [
    "Executive Control Tower Lead",
    "Cold-Chain QA & Charter Ops",
    "Aerospace / Automotive Key Account Desk",
    "Carrier Procurement & Network Director",
]


def get_services() -> tuple[SQLiteLogisticsStore, DuckDBAnalyticsWarehouse]:
    store = SQLiteLogisticsStore()
    warehouse = DuckDBAnalyticsWarehouse(store)
    if not store.is_seeded():
        seed_all_data(store, force_reset=False)
        warehouse.sync_star_schema_and_export()
    elif not warehouse.duckdb_path.exists():
        warehouse.sync_star_schema_and_export()
    return store, warehouse


store, warehouse = get_services()

# ---------------------------------------------------------------------------
# Custom CSS styling for clean Control Tower executive cards
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    .ct-badge {
        display: inline-block; padding: 0.22rem 0.65rem; border-radius: 999px;
        font-size: 0.78rem; font-weight: 600; margin-right: 0.4rem;
    }
    .risk-CRITICAL { background: #fde8e8; color: #9b1c1c; border: 1px solid #f8b4b4; }
    .risk-HIGH { background: #feecdc; color: #9c4221; border: 1px solid #fbd38d; }
    .risk-MEDIUM { background: #fefcbf; color: #975a16; border: 1px solid #f6e05e; }
    .risk-LOW { background: #def7ec; color: #03543f; border: 1px solid #84e1bc; }
    .gate-hitl { background: #fff5f5; border-left: 4px solid #e53e3e; padding: 0.75rem 1rem; border-radius: 6px; }
    .gate-auto { background: #f0fff4; border-left: 4px solid #38a169; padding: 0.75rem 1rem; border-radius: 6px; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Sidebar: Engine Mode, Governance Rules & Data Sync
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## ⚙️ Control Tower Settings")

    mode_choice = st.radio(
        "Reasoning Engine Mode",
        options=["local_demo", "gemini"],
        format_func=lambda m: (
            "🖥️ Local Demo (Offline / Deterministic)"
            if m == "local_demo"
            else "✨ Google Gemini API (Free Tier)"
        ),
        index=0 if os.getenv("AGENT_EXECUTION_MODE", "local_demo") == "local_demo" else 1,
    )

    env_key = os.getenv("GEMINI_API_KEY", "")
    if env_key == "your_gemini_api_key_here":
        env_key = ""

    gemini_key = env_key
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    if mode_choice == "gemini":
        gemini_key = st.text_input(
            "Gemini API Key",
            value=env_key,
            type="password",
            help="Free tier key from Google AI Studio. Automatically falls back to Local Engine if empty or rate-limited.",
        )
        gemini_model = st.selectbox(
            "Gemini Model",
            options=["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
            index=0,
        )

    st.divider()
    st.markdown("### 🛡️ Bounded Autonomy Policy")
    st.caption(
        "Thresholds governing when LangGraph pauses at the mandatory Human-in-the-Loop gate."
    )
    max_cost_cap = st.slider(
        "Max Autonomous Action Cost (€)",
        min_value=0,
        max_value=2500,
        value=800,
        step=50,
    )
    max_exposure_cap = st.slider(
        "Max Autonomous SLA Exposure (€)",
        min_value=500,
        max_value=8000,
        value=2500,
        step=250,
    )
    min_conf_cap = st.slider(
        "Min Autonomous Confidence",
        min_value=0.50,
        max_value=0.95,
        value=0.80,
        step=0.02,
    )

    st.divider()
    reviewer_name = st.text_input("Active Operator / Reviewer", value="Khalil Boubraik")

    col_sb1, col_sb2 = st.columns(2)
    with col_sb1:
        if st.button("🔄 Sync BI Mart", width="stretch"):
            counts = warehouse.sync_star_schema_and_export()
            st.toast(f"Power BI Star Schema synced ({counts['fact_hitl_audit_logs']} audit rows).")
    with col_sb2:
        if st.button("♻️ Reset Demo", width="stretch"):
            seed_all_data(store, force_reset=True)
            warehouse.sync_star_schema_and_export()
            st.toast("Demo database reset to 32 Euro-Med shipments.")
            st.rerun()

runtime_cfg = AgentRuntimeConfig(
    execution_mode=mode_choice,
    gemini_api_key=gemini_key,
    gemini_model=gemini_model,
)
governance_cfg = GovernanceConfig(
    max_autonomous_action_cost_eur=float(max_cost_cap),
    max_autonomous_exposure_eur=float(max_exposure_cap),
    min_autonomous_confidence=float(min_conf_cap),
)

# ---------------------------------------------------------------------------
# Main Header & Top Executive Summary Strip
# ---------------------------------------------------------------------------
st.title("🚚 Agentic AI in Logistics: Delivery Delay & Human-in-the-Loop")
st.caption(
    "LangGraph Multi-Step Triage • Bounded Autonomy Governance • SQLite OLTP → DuckDB Star Schema → Power BI Analytics"
)

kpis = warehouse.get_executive_kpis()
df_active_queue = store.list_shipments_df(
    statuses=["PENDING_TRIAGE", "AWAITING_HITL", "AUTO_APPROVED"]
)

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Active Control Tower Queue", f"{len(df_active_queue)} shipments")
m2.metric("HITL Audited Decisions", f"{int(kpis['total_reviewed_incidents'])}")
m3.metric("Realized Net SLA Savings", f"€{kpis['total_realized_net_savings_eur']:,.0f}")
m4.metric(
    "Human Override Rate (Edit)",
    f"{kpis['human_override_rate_pct']:.1f}%",
    help="Share of agent recommendations modified by a human operator.",
)
m5.metric(
    "Escalation Rate",
    f"{kpis['escalation_rate_pct']:.1f}%",
    help="Share of high-severity disruptions escalated to specialist desks.",
)

tab_triage, tab_hitl, tab_bi, tab_logs = st.tabs(
    [
        "🧭 1. Shipment Queue & LangGraph Triage",
        "🧑‍✈️ 2. Human-in-the-Loop Workbench (Approve / Edit / Escalate)",
        "📊 3. BI & Governance Analytics (DuckDB)",
        "🗄️ 4. Audit Logs & Power BI Mart",
    ]
)

# ===========================================================================
# TAB 1: SHIPMENT QUEUE & LANGGRAPH TRIAGE
# ===========================================================================
with tab_triage:
    col_filter, col_batch = st.columns([3, 1])
    with col_filter:
        queue_scope = st.segmented_control(
            "Shipment Filter",
            options=["Active Queue", "All Shipments (32)"],
            default="Active Queue",
        )
    with col_batch:
        pending_df = store.list_shipments_df(statuses=["PENDING_TRIAGE"])
        if st.button(
            f"⚡ Triage All Pending ({len(pending_df)})",
            disabled=pending_df.empty,
            width="stretch",
            type="secondary",
        ):
            for shp_id in pending_df["shipment_id"].tolist():
                run_shipment_triage(store, shp_id, runtime_cfg, governance_cfg)
            warehouse.sync_star_schema_and_export()
            st.toast(f"Executed LangGraph triage on {len(pending_df)} pending shipments.")
            st.rerun()

    df_view = (
        df_active_queue
        if queue_scope == "Active Queue"
        else store.list_shipments_df()
    )

    st.dataframe(
        df_view[
            [
                "shipment_id",
                "workflow_status",
                "customer_name",
                "sla_tier",
                "cargo_type",
                "corridor_name",
                "carrier_name",
                "predicted_delay_hours",
                "sla_grace_hours",
                "penalty_per_hour_eur",
                "delay_root_cause",
            ]
        ],
        width="stretch",
        hide_index=True,
    )

    st.markdown("### 🤖 Run & Inspect LangGraph Agent Triage")
    selectable_ids = df_view["shipment_id"].tolist()
    if selectable_ids:
        col_sel, col_btn = st.columns([3, 1])
        with col_sel:
            selected_shp_id = st.selectbox(
                "Select Shipment to Analyze / Re-Analyze",
                options=selectable_ids,
                format_func=lambda sid: (
                    f"{sid} — "
                    f"{df_view.loc[df_view['shipment_id'] == sid, 'customer_name'].values[0]} | "
                    f"{df_view.loc[df_view['shipment_id'] == sid, 'cargo_type'].values[0]} | "
                    f"+{df_view.loc[df_view['shipment_id'] == sid, 'predicted_delay_hours'].values[0]}h delay "
                    f"[{df_view.loc[df_view['shipment_id'] == sid, 'workflow_status'].values[0]}]"
                ),
            )
        with col_btn:
            st.write("")
            run_clicked = st.button(
                "▶️ Run LangGraph Agent",
                type="primary",
                width="stretch",
            )

        if run_clicked:
            with st.spinner(f"Running 5-node LangGraph workflow for {selected_shp_id}..."):
                run_shipment_triage(store, selected_shp_id, runtime_cfg, governance_cfg)
                warehouse.sync_star_schema_and_export()
            st.success(f"LangGraph triage completed for {selected_shp_id}.")

        latest_run = store.get_latest_agent_run(selected_shp_id)
        if latest_run:
            risk_lvl = latest_run["risk_level"]
            req_hitl = int(latest_run["requires_human_review"]) == 1
            triggers = latest_run["governance_triggers"]

            gate_class = "gate-hitl" if req_hitl else "gate-auto"
            gate_title = (
                "🛑 MANDATORY HUMAN-IN-THE-LOOP GATE TRIGGERED"
                if req_hitl
                else "✅ WITHIN BOUNDED AUTONOMY THRESHOLDS (Fast-Track Eligible)"
            )
            trigger_text = (
                " • ".join(triggers)
                if triggers
                else "No policy caps breached; operator may one-click approve."
            )

            st.markdown(
                f"""
                <div class="{gate_class}">
                    <span class="ct-badge risk-{risk_lvl}">RISK: {risk_lvl}</span>
                    <strong>{gate_title}</strong><br/>
                    <small>Governance Triggers: {trigger_text}</small>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.write("")

            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Baseline SLA Exposure", f"€{latest_run['financial_exposure_eur']:,.2f}")
            k2.metric(
                "Recommended Action",
                latest_run["recommended_action"].replace("_", " ").title(),
            )
            k3.metric(
                "Expected Net Saving",
                f"€{latest_run['expected_net_saving_eur']:,.2f}",
                delta=f"Action Cost: €{latest_run['recommended_action_cost_eur']:,.0f}",
                delta_color="off",
            )
            k4.metric(
                "Agent Confidence",
                f"{latest_run['confidence_score'] * 100:.0f}%",
                delta=latest_run["model_name"],
                delta_color="off",
            )

            col_rationale, col_trace = st.columns([3, 2])
            with col_rationale:
                st.markdown("#### 📋 Executive Rationale")
                st.info(latest_run["rationale"])
                with st.expander("✉️ View Drafted Stakeholder Notification", expanded=False):
                    st.code(latest_run["drafted_message"], language="text")

            with col_trace:
                st.markdown("#### 🔗 LangGraph Node Execution Trace")
                trace_df = pd.DataFrame(latest_run["graph_trace"])
                st.dataframe(trace_df, width="stretch", hide_index=True)

            st.markdown("#### ⚖️ Quantitative Mitigation Cost-Benefit Matrix (All 5 Scenarios)")
            opts_df = pd.DataFrame(latest_run["options_evaluated"])
            st.dataframe(
                opts_df[
                    [
                        "action_code",
                        "action_label",
                        "estimated_hours_saved",
                        "residual_delay_hours",
                        "action_cost_eur",
                        "residual_sla_penalty_eur",
                        "net_expected_saving_eur",
                        "feasibility_score",
                    ]
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.warning(
                "This shipment is currently `PENDING_TRIAGE`. Click **Run LangGraph Agent** above to compute SLA risk and mitigation options."
            )

# ===========================================================================
# TAB 2: HUMAN-IN-THE-LOOP WORKBENCH (APPROVE / EDIT / ESCALATE)
# ===========================================================================
with tab_hitl:
    st.markdown("### 🧑‍✈️ Human-in-the-Loop Validation Queue")
    hitl_candidates_df = store.list_shipments_df(statuses=["AWAITING_HITL", "AUTO_APPROVED"])

    if hitl_candidates_df.empty:
        st.success(
            "All triaged shipments have been reviewed! Run the agent on `PENDING_TRIAGE` shipments in Tab 1 or click **Reset Demo** in the sidebar."
        )
    else:
        hitl_ids = hitl_candidates_df["shipment_id"].tolist()
        chosen_hitl_id = st.selectbox(
            "Select Triaged Shipment Awaiting Sign-Off",
            options=hitl_ids,
            format_func=lambda sid: (
                f"{sid} — "
                f"{hitl_candidates_df.loc[hitl_candidates_df['shipment_id'] == sid, 'customer_name'].values[0]} "
                f"({hitl_candidates_df.loc[hitl_candidates_df['shipment_id'] == sid, 'cargo_type'].values[0]}) | "
                f"Status: {hitl_candidates_df.loc[hitl_candidates_df['shipment_id'] == sid, 'workflow_status'].values[0]}"
            ),
        )

        shp_detail = store.get_shipment_enriched(chosen_hitl_id)
        run_detail = store.get_latest_agent_run(chosen_hitl_id)

        if shp_detail and run_detail:
            left_col, right_col = st.columns([1.15, 1.35])

            with left_col:
                st.markdown("#### 📦 Incident & Agent Brief")
                st.markdown(
                    f"""
                    - **Customer & Tier:** `{shp_detail['customer_name']}` (**{shp_detail['sla_tier']}** — €{shp_detail['penalty_per_hour_eur']:,.0f}/h penalty after {shp_detail['sla_grace_hours']}h grace)
                    - **Cargo & Value:** `{shp_detail['cargo_type']}` (€{shp_detail['shipment_value_eur']:,.0f})
                    - **Corridor & Carrier:** `{shp_detail['corridor_name']}` via `{shp_detail['carrier_name']}`
                    - **Disruption:** **+{shp_detail['predicted_delay_hours']}h** ({shp_detail['delay_root_cause']})
                    - **Weather / Hub Load:** Weather `{shp_detail['weather_severity_idx']:.2f}` | Hub Congestion `{shp_detail['hub_congestion_pct']:.0f}%`
                    - **Baseline Financial Exposure:** **€{run_detail['financial_exposure_eur']:,.2f}** (`{run_detail['risk_level']}`)
                    - **Agent Recommendation:** `{run_detail['recommended_action']}` (Confidence **{run_detail['confidence_score']*100:.0f}%**)
                    - **Expected Cost / Net Saving:** €{run_detail['recommended_action_cost_eur']:,.2f} cost → **€{run_detail['expected_net_saving_eur']:,.2f}** net saving
                    """
                )
                if run_detail["governance_triggers"]:
                    st.warning(
                        "**Triggered Governance Rules:**\n- "
                        + "\n- ".join(run_detail["governance_triggers"])
                    )

            with right_col:
                st.markdown("#### ✍️ Operator Decision (`Approve` / `Edit` / `Escalate`)")
                decision_choice = st.radio(
                    "Decision Type",
                    options=["APPROVE", "EDIT", "ESCALATE"],
                    horizontal=True,
                    format_func=lambda d: {
                        "APPROVE": "✅ Approve Recommendation",
                        "EDIT": "✏️ Edit / Override Action",
                        "ESCALATE": "🚨 Escalate Incident",
                    }[d],
                )

                options_map = {
                    opt["action_code"]: opt for opt in run_detail["options_evaluated"]
                }
                action_codes = list(ACTION_LABELS.keys())
                default_idx = (
                    action_codes.index(run_detail["recommended_action"])
                    if run_detail["recommended_action"] in action_codes
                    else 0
                )

                if decision_choice == "APPROVE":
                    final_action = run_detail["recommended_action"]
                    final_cost = float(run_detail["recommended_action_cost_eur"])
                    override_reason = ""
                    escalation_target = ""
                    st.caption(
                        f"Approving `{ACTION_LABELS.get(final_action, final_action)}` at estimated cost **€{final_cost:,.2f}**."
                    )
                elif decision_choice == "EDIT":
                    final_action = st.selectbox(
                        "Override Mitigation Action",
                        options=action_codes,
                        index=default_idx,
                        format_func=lambda ac: (
                            f"{ACTION_LABELS[ac]} (Sim Cost: €{options_map[ac]['action_cost_eur']:,.0f} | "
                            f"Net Save: €{options_map[ac]['net_expected_saving_eur']:,.0f})"
                        ),
                    )
                    suggested_cost = float(options_map[final_action]["action_cost_eur"])
                    final_cost = st.number_input(
                        "Validated Action Cost (€)",
                        min_value=0.0,
                        max_value=25000.0,
                        value=suggested_cost,
                        step=25.0,
                    )
                    override_reason = st.selectbox(
                        "Structured Override Taxonomy (Logged for BI Governance)",
                        options=OVERRIDE_REASONS,
                    )
                    escalation_target = ""
                else:
                    final_action = run_detail["recommended_action"]
                    final_cost = float(run_detail["recommended_action_cost_eur"])
                    override_reason = ""
                    escalation_target = st.selectbox(
                        "Escalation Specialist Desk",
                        options=ESCALATION_TARGETS,
                    )

                edited_msg = st.text_area(
                    "Stakeholder Notification (Editable before dispatch)",
                    value=run_detail["drafted_message"],
                    height=155,
                )
                operator_comment = st.text_input(
                    "Audit Log Comment",
                    placeholder="Optional operational note for compliance & post-mortem analytics...",
                )

                if st.button("💾 Commit Human-in-the-Loop Decision", type="primary", width="stretch"):
                    sub = HITLSubmission(
                        run_id=run_detail["run_id"],
                        shipment_id=chosen_hitl_id,
                        reviewer_name=reviewer_name.strip() or "Control Tower Operator",
                        decision_type=decision_choice,
                        final_action=final_action,
                        final_action_cost_eur=float(final_cost),
                        override_reason=override_reason,
                        escalation_target=escalation_target,
                        edited_message=edited_msg,
                        review_latency_seconds=42,
                        comments=operator_comment,
                    )
                    dec_id = store.record_hitl_decision(sub)
                    warehouse.sync_star_schema_and_export()
                    st.success(
                        f"Recorded decision `{dec_id}` ({decision_choice}) for {chosen_hitl_id} and synced DuckDB + Power BI Star Schema!"
                    )
                    st.rerun()

# ===========================================================================
# TAB 3: BI & GOVERNANCE ANALYTICS (DUCKDB + PLOTLY)
# ===========================================================================
with tab_bi:
    st.markdown("### 📊 Executive BI & AI Oversight Dashboard (Live DuckDB Star Schema)")

    b1, b2, b3, b4, b5, b6 = st.columns(6)
    b1.metric("Audited Incidents", f"{int(kpis['total_reviewed_incidents'])}")
    b2.metric("Baseline Exposure", f"€{kpis['total_baseline_exposure_eur']:,.0f}")
    b3.metric("Mitigation Spend", f"€{kpis['total_mitigation_spend_eur']:,.0f}")
    b4.metric("Net SLA Savings", f"€{kpis['total_realized_net_savings_eur']:,.0f}")
    b5.metric("AI Approval Rate", f"{kpis['approval_rate_pct']:.1f}%")
    b6.metric("Avg Confidence", f"{kpis['avg_agent_confidence_pct']:.1f}%")

    row1_left, row1_right = st.columns(2)

    with row1_left:
        trend_df = warehouse.get_cumulative_savings_trend_df()
        if not trend_df.empty:
            fig_trend = go.Figure()
            fig_trend.add_trace(
                go.Bar(
                    x=trend_df["decision_date"],
                    y=trend_df["daily_net_saving_eur"],
                    name="Daily Net Saving (€)",
                    marker_color="#2b6cb0",
                )
            )
            fig_trend.add_trace(
                go.Scatter(
                    x=trend_df["decision_date"],
                    y=trend_df["cumulative_net_saving_eur"],
                    name="Cumulative Net Savings (€)",
                    yaxis="y2",
                    mode="lines+markers",
                    line={"color": "#2f855a", "width": 3},
                )
            )
            fig_trend.update_layout(
                title="Daily & Cumulative Net SLA Savings (€)",
                yaxis={"title": "Daily Net Saving (€)"},
                yaxis2={"title": "Cumulative (€)", "overlaying": "y", "side": "right"},
                legend={"orientation": "h", "y": 1.12},
                height=370,
                margin={"l": 20, "r": 20, "t": 55, "b": 20},
            )
            st.plotly_chart(fig_trend, width="stretch")

    with row1_right:
        risk_dec_df = warehouse.get_decision_by_risk_df()
        if not risk_dec_df.empty:
            fig_risk = px.bar(
                risk_dec_df,
                x="risk_level",
                y="incident_count",
                color="decision_type",
                barmode="group",
                color_discrete_map={
                    "APPROVE": "#38a169",
                    "EDIT": "#dd6b20",
                    "ESCALATE": "#e53e3e",
                },
                title="Human-in-the-Loop Decision Mix by SLA Risk Tier",
                labels={
                    "risk_level": "Incident Risk Tier",
                    "incident_count": "Reviewed Shipments",
                    "decision_type": "HITL Decision",
                },
            )
            fig_risk.update_layout(height=370, margin={"l": 20, "r": 20, "t": 55, "b": 20})
            st.plotly_chart(fig_risk, width="stretch")

    row2_left, row2_right = st.columns(2)

    with row2_left:
        corr_df = warehouse.get_corridor_roi_df()
        if not corr_df.empty:
            fig_corr = go.Figure()
            fig_corr.add_trace(
                go.Bar(
                    name="Baseline Exposure (€)",
                    x=corr_df["corridor_name"],
                    y=corr_df["baseline_exposure_eur"],
                    marker_color="#fc8181",
                )
            )
            fig_corr.add_trace(
                go.Bar(
                    name="Mitigation Cost (€)",
                    x=corr_df["corridor_name"],
                    y=corr_df["mitigation_cost_eur"],
                    marker_color="#f6ad55",
                )
            )
            fig_corr.add_trace(
                go.Bar(
                    name="Realized Net Saving (€)",
                    x=corr_df["corridor_name"],
                    y=corr_df["net_savings_eur"],
                    marker_color="#48bb78",
                )
            )
            fig_corr.update_layout(
                barmode="group",
                title="Supply Chain Corridor Financial Impact (€)",
                height=380,
                legend={"orientation": "h", "y": 1.12},
                margin={"l": 20, "r": 20, "t": 55, "b": 20},
            )
            st.plotly_chart(fig_corr, width="stretch")

    with row2_right:
        reasons_df = warehouse.get_override_reasons_df()
        if not reasons_df.empty:
            fig_reasons = px.bar(
                reasons_df,
                x="cases_count",
                y="governance_reason",
                color="decision_type",
                orientation="h",
                color_discrete_map={"EDIT": "#dd6b20", "ESCALATE": "#e53e3e"},
                title="Human Overrides & Escalations — Root Governance Drivers",
                labels={
                    "cases_count": "Incidents",
                    "governance_reason": "Override / Escalation Reason",
                },
            )
            fig_reasons.update_layout(
                height=380,
                yaxis={"categoryorder": "total ascending"},
                margin={"l": 20, "r": 20, "t": 55, "b": 20},
            )
            st.plotly_chart(fig_reasons, width="stretch")

# ===========================================================================
# TAB 4: AUDIT LOGS & POWER BI STAR SCHEMA HUB
# ===========================================================================
with tab_logs:
    st.markdown("### 🗄️ Power BI Ready Star Schema & Audit Logs")
    st.markdown(
        f"Every HITL action automatically updates the **DuckDB Star Schema** and exports clean CSV & Parquet tables to `{POWERBI_MART_DIR}` for direct ingestion in **Power BI Desktop**."
    )

    audit_df = warehouse.query_df(
        "SELECT * FROM fact_hitl_audit_logs ORDER BY decided_at_utc DESC"
    )
    st.dataframe(audit_df, width="stretch", hide_index=True)

    dl1, dl2, dl3 = st.columns(3)
    with dl1:
        st.download_button(
            "⬇️ Download fact_hitl_audit_logs.csv",
            data=audit_df.to_csv(index=False).encode("utf-8"),
            file_name="fact_hitl_audit_logs.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl2:
        dim_cust_df = warehouse.query_df("SELECT * FROM dim_customers")
        st.download_button(
            "⬇️ Download dim_customers.csv",
            data=dim_cust_df.to_csv(index=False).encode("utf-8"),
            file_name="dim_customers.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl3:
        dim_routes_df = warehouse.query_df("SELECT * FROM dim_routes")
        st.download_button(
            "⬇️ Download dim_routes.csv",
            data=dim_routes_df.to_csv(index=False).encode("utf-8"),
            file_name="dim_routes.csv",
            mime="text/csv",
            width="stretch",
        )

    with st.expander("🔎 Custom DuckDB SQL Playground (Query Star Schema Live)"):
        default_sql = (
            "SELECT r.corridor_name, f.decision_type, COUNT(*) AS decisions, "
            "ROUND(SUM(f.realized_net_saving_eur), 2) AS net_savings_eur\n"
            "FROM fact_hitl_audit_logs f\n"
            "JOIN dim_routes r ON f.route_id = r.route_id\n"
            "GROUP BY 1, 2\n"
            "ORDER BY net_savings_eur DESC;"
        )
        user_sql = st.text_area("Analytical SQL Query (DuckDB)", value=default_sql, height=130)
        if st.button("Run DuckDB Query"):
            try:
                res_df = warehouse.query_df(user_sql)
                st.dataframe(res_df, width="stretch", hide_index=True)
            except Exception as exc:
                st.error(f"SQL Error: {exc}")
