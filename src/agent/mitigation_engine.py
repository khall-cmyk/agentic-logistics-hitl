"""Quantitative Supply Chain SLA breach & mitigation scenario simulator."""

from __future__ import annotations

from typing import Any

from src.models import MitigationOption, RiskLevel


def compute_sla_and_risk(shipment: dict[str, Any]) -> dict[str, Any]:
    """Calculate SLA breach hours, contractual + operational exposure, and risk tier."""
    predicted_delay = float(shipment["predicted_delay_hours"])
    grace_hours = float(shipment["sla_grace_hours"])
    penalty_rate = float(shipment["penalty_per_hour_eur"])
    cargo_value = float(shipment["shipment_value_eur"])
    temp_sensitive = int(shipment["temperature_sensitive"]) == 1
    cargo_type = str(shipment["cargo_type"])

    sla_breach_hours = round(max(0.0, predicted_delay - grace_hours), 2)
    contractual_penalty = sla_breach_hours * penalty_rate

    # Operational risk premium (cold-chain thermal excursion or JIT line-stoppage risk)
    operational_risk_eur = 0.0
    if temp_sensitive and predicted_delay >= 5.5:
        operational_risk_eur += 0.04 * cargo_value
    elif cargo_type == "Automotive JIT" and sla_breach_hours >= 4.0:
        operational_risk_eur += 0.025 * cargo_value
    elif cargo_type == "Aerospace AOG" and sla_breach_hours >= 2.5:
        operational_risk_eur += 0.03 * cargo_value

    total_exposure = round(contractual_penalty + operational_risk_eur, 2)

    if (
        total_exposure >= 4500.0
        or (temp_sensitive and predicted_delay >= 6.5)
        or sla_breach_hours >= 8.0
    ):
        risk_level: RiskLevel = "CRITICAL"
    elif total_exposure >= 2000.0 or sla_breach_hours >= 4.5:
        risk_level = "HIGH"
    elif total_exposure >= 450.0 or sla_breach_hours > 0.5:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    return {
        "sla_breach_hours": sla_breach_hours,
        "contractual_penalty_eur": round(contractual_penalty, 2),
        "operational_risk_eur": round(operational_risk_eur, 2),
        "financial_exposure_eur": total_exposure,
        "risk_level": risk_level,
    }


def _residual_exposure(
    residual_delay: float,
    grace_hours: float,
    penalty_rate: float,
    cargo_value: float,
    temp_sensitive: bool,
    cargo_type: str,
    goodwill_discount: float = 0.0,
) -> float:
    residual_breach = max(0.0, residual_delay - grace_hours)
    penalty = residual_breach * penalty_rate * (1.0 - goodwill_discount)
    op_risk = 0.0
    if temp_sensitive and residual_delay >= 5.5:
        op_risk += 0.04 * cargo_value
    elif cargo_type == "Automotive JIT" and residual_breach >= 4.0:
        op_risk += 0.025 * cargo_value
    elif cargo_type == "Aerospace AOG" and residual_breach >= 2.5:
        op_risk += 0.03 * cargo_value
    return round(penalty + op_risk, 2)


def simulate_mitigation_options(
    shipment: dict[str, Any],
    risk_metrics: dict[str, Any],
) -> list[MitigationOption]:
    """Simulate 5 standardized Supply Chain mitigation options with cost-benefit economics."""
    predicted_delay = float(shipment["predicted_delay_hours"])
    grace_hours = float(shipment["sla_grace_hours"])
    penalty_rate = float(shipment["penalty_per_hour_eur"])
    cargo_value = float(shipment["shipment_value_eur"])
    temp_sensitive = int(shipment["temperature_sensitive"]) == 1
    cargo_type = str(shipment["cargo_type"])
    weather_idx = float(shipment["weather_severity_idx"])
    congestion_pct = float(shipment["hub_congestion_pct"])
    baseline_exposure = float(risk_metrics["financial_exposure_eur"])

    options: list[MitigationOption] = []

    # 1. Standard Monitoring (No intervention cost)
    options.append(
        MitigationOption(
            action_code="STANDARD_MONITORING",
            action_label="Standard Telemetry Monitoring (No Intervention)",
            estimated_hours_saved=0.0,
            residual_delay_hours=round(predicted_delay, 2),
            action_cost_eur=0.0,
            residual_sla_penalty_eur=baseline_exposure,
            total_expected_cost_eur=baseline_exposure,
            net_expected_saving_eur=0.0,
            feasibility_score=0.99,
            operational_notes="Keep current dispatch plan; suitable when delay remains within SLA grace window.",
        )
    )

    # 2. Proactive ETA Notification & Dock Rescheduling
    eta_saved = min(predicted_delay, 0.75)
    res_delay_eta = round(max(0.0, predicted_delay - eta_saved), 2)
    goodwill = 0.15 if (predicted_delay - grace_hours) <= 3.5 else 0.05
    res_pen_eta = _residual_exposure(
        res_delay_eta, grace_hours, penalty_rate, cargo_value, temp_sensitive, cargo_type, goodwill
    )
    cost_eta = 55.0
    options.append(
        MitigationOption(
            action_code="PROACTIVE_ETA_NOTIFICATION",
            action_label="Proactive Customer ETA Alert & Dock Re-slotting",
            estimated_hours_saved=round(eta_saved, 2),
            residual_delay_hours=res_delay_eta,
            action_cost_eur=cost_eta,
            residual_sla_penalty_eur=res_pen_eta,
            total_expected_cost_eur=round(cost_eta + res_pen_eta, 2),
            net_expected_saving_eur=round(baseline_exposure - (cost_eta + res_pen_eta), 2),
            feasibility_score=0.96,
            operational_notes="Re-book receiving dock window via EDI/portal to prevent detention & reduce minor SLA penalties.",
        )
    )

    # 3. Dynamic Corridor Reroute
    alt_available = int(shipment["alt_corridor_available"]) == 1
    if alt_available:
        weather_dampener = max(0.55, 1.0 - 0.35 * weather_idx)
        hours_saved_reroute = min(
            predicted_delay,
            round(float(shipment["alt_route_hours_saved"]) * weather_dampener, 2),
        )
        cost_reroute = round(float(shipment["alt_route_extra_cost_eur"]), 2)
        feas_reroute = round(max(0.45, 0.90 - 0.25 * weather_idx), 2)
        note_reroute = f"Bypass congested hub ({congestion_pct:.0f}% load) via alternate corridor."
    else:
        hours_saved_reroute = 0.0
        cost_reroute = 9999.0
        feas_reroute = 0.10
        note_reroute = "No viable alternate corridor registered on this lane."

    res_delay_reroute = round(max(0.0, predicted_delay - hours_saved_reroute), 2)
    res_pen_reroute = _residual_exposure(
        res_delay_reroute, grace_hours, penalty_rate, cargo_value, temp_sensitive, cargo_type
    )
    options.append(
        MitigationOption(
            action_code="DYNAMIC_CORRIDOR_REROUTE",
            action_label="Dynamic Corridor Reroute (Bypass Congestion)",
            estimated_hours_saved=hours_saved_reroute,
            residual_delay_hours=res_delay_reroute,
            action_cost_eur=cost_reroute if alt_available else 0.0,
            residual_sla_penalty_eur=res_pen_reroute,
            total_expected_cost_eur=round(
                (cost_reroute if alt_available else baseline_exposure) + res_pen_reroute, 2
            ),
            net_expected_saving_eur=round(
                baseline_exposure - (cost_reroute + res_pen_reroute), 2
            )
            if alt_available
            else -999.0,
            feasibility_score=feas_reroute,
            operational_notes=note_reroute,
        )
    )

    # 4. Expedited Backup Carrier / Team-Driver Relay
    backup_ok = int(shipment["backup_available"]) == 1
    if backup_ok:
        hours_saved_exp = round(predicted_delay * 0.68, 2)
        cost_exp = round(float(shipment["expedite_surcharge_eur"]), 2)
        feas_exp = round(max(0.55, 0.88 - 0.18 * (congestion_pct / 100.0)), 2)
        note_exp = "Deploy contracted express relay / dual-driver recovery unit at next cross-dock."
    else:
        hours_saved_exp = 0.0
        cost_exp = 9999.0
        feas_exp = 0.12
        note_exp = "No contracted backup carrier capacity currently available in region."

    res_delay_exp = round(max(0.0, predicted_delay - hours_saved_exp), 2)
    res_pen_exp = _residual_exposure(
        res_delay_exp, grace_hours, penalty_rate, cargo_value, temp_sensitive, cargo_type
    )
    options.append(
        MitigationOption(
            action_code="EXPEDITED_BACKUP_CARRIER",
            action_label="Expedited Backup Carrier / Dual-Driver Relay",
            estimated_hours_saved=hours_saved_exp,
            residual_delay_hours=res_delay_exp,
            action_cost_eur=cost_exp if backup_ok else 0.0,
            residual_sla_penalty_eur=res_pen_exp,
            total_expected_cost_eur=round(
                (cost_exp if backup_ok else baseline_exposure) + res_pen_exp, 2
            ),
            net_expected_saving_eur=round(baseline_exposure - (cost_exp + res_pen_exp), 2)
            if backup_ok
            else -999.0,
            feasibility_score=feas_exp,
            operational_notes=note_exp,
        )
    )

    # 5. Emergency Split Air / Dedicated Charter Recovery
    hours_saved_air = round(predicted_delay * 0.86, 2)
    cost_air = round(max(1650.0, 0.032 * cargo_value), 2)
    res_delay_air = round(max(0.0, predicted_delay - hours_saved_air), 2)
    res_pen_air = _residual_exposure(
        res_delay_air, grace_hours, penalty_rate, cargo_value, temp_sensitive, cargo_type
    )
    feas_air = round(max(0.50, 0.84 - 0.30 * weather_idx), 2)
    options.append(
        MitigationOption(
            action_code="EMERGENCY_SPLIT_AIR_FREIGHT",
            action_label="Emergency Split Air / Dedicated Priority Charter",
            estimated_hours_saved=hours_saved_air,
            residual_delay_hours=res_delay_air,
            action_cost_eur=cost_air,
            residual_sla_penalty_eur=res_pen_air,
            total_expected_cost_eur=round(cost_air + res_pen_air, 2),
            net_expected_saving_eur=round(baseline_exposure - (cost_air + res_pen_air), 2),
            feasibility_score=feas_air,
            operational_notes="High-cost emergency air/charter split reserved for critical JIT line-stop or cold-chain preservation.",
        )
    )

    return options
