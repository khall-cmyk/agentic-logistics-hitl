"""Dual-engine reasoning module: Google Gemini Free Tier API + Local Deterministic Engine."""

from __future__ import annotations

import json
from typing import Any

from src.models import LLMReasoningOutput, MitigationOption


def _deterministic_local_reasoner(
    shipment: dict[str, Any],
    risk_metrics: dict[str, Any],
    options: list[MitigationOption],
) -> LLMReasoningOutput:
    """Offline multi-criteria utility reasoner producing realistic, calibrated outputs with zero API key."""
    viable = [opt for opt in options if opt.feasibility_score >= 0.35]

    # Rank by risk-adjusted expected net savings (favoring feasibility and lower action cost on ties)
    def utility(opt: MitigationOption) -> float:
        score = opt.net_expected_saving_eur * (0.75 + 0.25 * opt.feasibility_score)
        if int(shipment["temperature_sensitive"]) == 1 and opt.residual_delay_hours >= 5.5:
            score -= 650.0
        return score

    ranked = sorted(viable, key=utility, reverse=True)
    best = ranked[0]
    second = ranked[1] if len(ranked) > 1 else best

    # Calibrate confidence based on option separation, weather volatility, and hub congestion
    margin = abs(utility(best) - utility(second))
    margin_factor = min(0.14, margin / 2500.0)
    zero_breach_bonus = 0.08 if float(risk_metrics["sla_breach_hours"]) == 0.0 else 0.0
    weather_penalty = 0.16 * float(shipment["weather_severity_idx"])
    congestion_penalty = 0.10 * (float(shipment["hub_congestion_pct"]) / 100.0)

    raw_conf = 0.84 + margin_factor + zero_breach_bonus - weather_penalty - congestion_penalty
    confidence = round(max(0.54, min(0.96, raw_conf)), 2)

    risk_drivers: list[str] = [
        f"Predicted delay {shipment['predicted_delay_hours']}h vs {shipment['sla_grace_hours']}h SLA grace ({shipment['sla_tier']} tier)",
        f"Root cause: {shipment['delay_root_cause']} on corridor {shipment['corridor_name']}",
    ]
    if int(shipment["temperature_sensitive"]) == 1:
        risk_drivers.append("Thermal excursion risk on temperature-controlled cargo")
    if float(shipment["hub_congestion_pct"]) >= 70.0:
        risk_drivers.append(f"Elevated hub congestion ({shipment['hub_congestion_pct']:.0f}%)")
    if float(shipment["weather_severity_idx"]) >= 0.55:
        risk_drivers.append(
            f"Adverse weather volatility index ({shipment['weather_severity_idx']:.2f})"
        )

    rationale = (
        f"Selected {best.action_code} ({best.action_label}) for {shipment['customer_name']} "
        f"({shipment['cargo_type']}). Baseline SLA exposure is €{risk_metrics['financial_exposure_eur']:,.2f} "
        f"({risk_metrics['sla_breach_hours']}h net SLA breach). This intervention costs "
        f"€{best.action_cost_eur:,.2f}, saves ~{best.estimated_hours_saved}h (residual delay "
        f"{best.residual_delay_hours}h), and yields an expected net saving of "
        f"€{best.net_expected_saving_eur:,.2f} (feasibility {best.feasibility_score:.0%})."
    )

    message = (
        f"Subject: [Control Tower Update] Shipment {shipment['shipment_id']} — {shipment['origin_hub']} to {shipment['destination_city']}\n\n"
        f"Dear {shipment['account_manager']} ({shipment['customer_name']}),\n\n"
        f"Our Control Tower detected a {shipment['predicted_delay_hours']}h transit variance on shipment "
        f"{shipment['shipment_id']} ({shipment['cargo_type']}) due to {shipment['delay_root_cause'].lower()}.\n"
        f"Proposed mitigation: {best.action_label}, recovering ~{best.estimated_hours_saved}h "
        f"(revised transit variance: +{best.residual_delay_hours}h vs planned ETA {shipment['planned_eta_utc']}).\n\n"
        f"Carrier ({shipment['carrier_name']}) dispatch instructions are staged pending Control Tower sign-off.\n"
        f"Best regards,\nLogistics AI Control Tower"
    )

    return LLMReasoningOutput(
        recommended_action=best.action_code,
        confidence_score=confidence,
        executive_rationale=rationale,
        risk_factors_highlighted=risk_drivers,
        drafted_stakeholder_message=message,
    )


def generate_recommendation(
    shipment: dict[str, Any],
    risk_metrics: dict[str, Any],
    options: list[MitigationOption],
    execution_mode: str = "local_demo",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
) -> tuple[LLMReasoningOutput, str, str]:
    """Return (LLMReasoningOutput, effective_mode, effective_model_label).

    Uses Google Gemini free-tier structured JSON output when execution_mode == 'gemini'
    and a valid API key is provided; gracefully falls back to deterministic local mode
    if offline, unconfigured, or rate-limited so live demos never crash.
    """
    clean_key = (gemini_api_key or "").strip()
    if execution_mode == "gemini" and clean_key and clean_key != "your_gemini_api_key_here":
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=clean_key)
            options_payload = [opt.model_dump() for opt in options]
            prompt = (
                "You are a Senior Supply Chain Control Tower AI Agent assisting human logistics planners.\n"
                "Analyze the delayed shipment telemetry, contractual SLA exposure, and simulated mitigation options.\n"
                "Choose the optimal `recommended_action` balancing financial net savings, cargo criticality, "
                "and operational feasibility. Calibrate `confidence_score` honestly (lower confidence when weather "
                "or hub congestion is high or options are close).\n\n"
                f"SHIPMENT CONTEXT:\n{json.dumps(shipment, indent=2)}\n\n"
                f"SLA & RISK METRICS:\n{json.dumps(risk_metrics, indent=2)}\n\n"
                f"EVALUATED MITIGATION OPTIONS:\n{json.dumps(options_payload, indent=2)}"
            )
            response = client.models.generate_content(
                model=gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LLMReasoningOutput,
                    temperature=0.2,
                ),
            )
            parsed = LLMReasoningOutput.model_validate_json(response.text)
            return parsed, "gemini", gemini_model
        except Exception as exc:
            fallback = _deterministic_local_reasoner(shipment, risk_metrics, options)
            fallback.executive_rationale += (
                f" [Note: Automatic fallback to Local Heuristic Engine — Gemini API notice: {type(exc).__name__}]"
            )
            return fallback, "local_demo", f"local-utility-v1 (fallback from {gemini_model})"

    output = _deterministic_local_reasoner(shipment, risk_metrics, options)
    return output, "local_demo", "local-utility-engine-v1"
