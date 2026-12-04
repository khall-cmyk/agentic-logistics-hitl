"""Unit & fault-injection tests for dirty ERP/EDI reconciliation, schema boundaries, and API resilience."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from src.agent.llm_reasoner import generate_recommendation
from src.agent.mitigation_engine import compute_sla_and_risk, simulate_mitigation_options
from src.db.data_quality import reconcile_telemetry_events
from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore
from src.models import LLMReasoningOutput


def test_duplicate_edi_and_unit_timezone_normalization() -> None:
    events = [
        {
            "event_id": "EDI-900",
            "shipment_id": "SHP-TEST-1",
            "source_system": "CARRIER_EDI_214",
            "event_timestamp": "2026-12-05T10:00:00+01:00",
            "reported_delay_value": 300.0,
            "delay_unit": "minutes",
            "weather_severity_idx": 0.4,
            "hub_congestion_pct": 65.0,
        },
        {
            "event_id": "EDI-900",  # exact duplicate
            "shipment_id": "SHP-TEST-1",
            "source_system": "CARRIER_EDI_214",
            "event_timestamp": "2026-12-05T10:00:00+01:00",
            "reported_delay_value": 300.0,
            "delay_unit": "minutes",
            "weather_severity_idx": 0.4,
            "hub_congestion_pct": 65.0,
        },
    ]
    report = reconcile_telemetry_events("SHP-TEST-1", events)
    assert report.duplicates_dropped == 1
    assert report.reconciled_delay_hours == 5.0
    assert any("DUPLICATE_EDI_DROPPED" in a for a in report.anomalies_detected)
    assert any("UNIT_CONVERTED_MIN_TO_HR" in a for a in report.anomalies_detected)


def test_conflicting_erp_edi_iot_triggers_data_steward_flag() -> None:
    events = [
        {
            "event_id": "SAP-1",
            "shipment_id": "SHP-CONFLICT",
            "source_system": "SAP_ERP",
            "event_timestamp": "2026-12-05T02:00:00Z",  # stale 6h lag
            "reported_delay_value": 0.5,
            "delay_unit": "hours",
        },
        {
            "event_id": "IOT-1",
            "shipment_id": "SHP-CONFLICT",
            "source_system": "IOT_GPS",
            "event_timestamp": "2026-12-05T08:00:00Z",
            "reported_delay_value": 7.0,
            "delay_unit": "hours",
            "weather_severity_idx": -3.0,  # invalid
            "hub_congestion_pct": 140.0,   # invalid >100%
            "reefer_temp_c": -999.0,       # corrupt sensor
        },
    ]
    report = reconcile_telemetry_events("SHP-CONFLICT", events)
    assert report.source_spread_hours == 6.5
    assert report.requires_data_steward_flag is True
    assert report.data_quality_score < 0.65
    assert any("CONFLICTING_SOURCE_ETAS" in a for a in report.anomalies_detected)
    assert any("CORRUPT_REEFER_SENSOR" in a for a in report.anomalies_detected)


def test_corrupt_negative_delay_rejected_and_falls_back() -> None:
    events = [
        {
            "event_id": "BAD-1",
            "shipment_id": "SHP-BAD",
            "source_system": "IOT_GPS",
            "event_timestamp": "not-a-timestamp",
            "reported_delay_value": -999.0,
        }
    ]
    report = reconcile_telemetry_events(
        "SHP-BAD",
        events,
        fallback_shipment={"predicted_delay_hours": 4.2, "weather_severity_idx": 0.3, "hub_congestion_pct": 50.0},
    )
    assert report.reconciled_delay_hours == 4.2
    assert report.requires_data_steward_flag is True


@pytest.mark.parametrize(
    "fault",
    [
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        ConnectionError("503 Service Unavailable"),
        TimeoutError("Request timed out"),
        ValueError("Malformed JSON output"),
    ],
)
def test_gemini_api_fault_injection_graceful_fallback(tmp_path: Path, fault: Exception) -> None:
    store = SQLiteLogisticsStore(db_path=tmp_path / "fault.db")
    seed_all_data(store, force_reset=True)
    shp = store.get_shipment_enriched("SHP-2026-201")
    risk = compute_sla_and_risk(shp)
    opts = simulate_mitigation_options(shp, risk)

    with patch("google.genai.Client", side_effect=fault):
        out, eff_mode, model_name = generate_recommendation(
            shipment=shp,
            risk_metrics=risk,
            options=opts,
            execution_mode="gemini",
            gemini_api_key="AIzaSy_dummy_test_key",
            gemini_model="gemini-2.5-flash",
        )
    assert isinstance(out, LLMReasoningOutput)
    assert eff_mode == "local_demo"
    assert "fallback" in model_name
    assert type(fault).__name__ in out.executive_rationale
