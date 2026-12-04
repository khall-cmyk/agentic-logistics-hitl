"""Asynchronous ERP / EDI 214 / IoT GPS telemetry reconciliation and data-quality scoring.

Addresses real-world Control Tower data challenges:
- Duplicate EDI 214 messages (idempotent deduplication by message_id)
- Out-of-order / stale timestamps across SAP ERP, Carrier EDI, and IoT GPS feeds
- Unit & timezone inconsistencies (delay in minutes vs hours, +01:00 offset vs UTC)
- Missing SLA or weather attributes (imputed conservatively with quality penalty)
- Contradictory delay estimates across sources & corrupt sensor outliers (e.g. -999, >100% load)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class RawTelemetryEvent(BaseModel):
    """Raw, potentially noisy event arriving from SAP_ERP, CARRIER_EDI_214, or IOT_GPS."""

    event_id: str
    shipment_id: str
    source_system: str  # 'SAP_ERP' | 'CARRIER_EDI_214' | 'IOT_GPS'
    event_timestamp: str
    reported_delay_value: float | None = None
    delay_unit: str = "hours"  # 'hours' | 'minutes'
    weather_severity_idx: float | None = None
    hub_congestion_pct: float | None = None
    reefer_temp_c: float | None = None


class ReconciliationReport(BaseModel):
    """Structured output of multi-source ERP/EDI/IoT reconciliation for a single shipment."""

    shipment_id: str
    raw_events_count: int
    deduplicated_events_count: int
    duplicates_dropped: int
    anomalies_detected: list[str] = Field(default_factory=list)
    source_spread_hours: float = 0.0
    data_quality_score: float = Field(ge=0.0, le=1.0)
    reconciled_delay_hours: float = Field(ge=0.0)
    reconciled_weather_idx: float = Field(ge=0.0, le=1.0)
    reconciled_congestion_pct: float = Field(ge=0.0, le=100.0)
    requires_data_steward_flag: bool = False


SOURCE_TRUST_WEIGHTS = {
    "IOT_GPS": 0.50,
    "CARRIER_EDI_214": 0.35,
    "SAP_ERP": 0.15,
}


def _parse_iso_to_utc(ts_str: str) -> datetime | None:
    """Parse ISO-8601 timestamps with Z or timezone offsets into UTC datetime."""
    cleaned = (ts_str or "").strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def reconcile_telemetry_events(
    shipment_id: str,
    raw_events: list[dict[str, Any] | RawTelemetryEvent],
    fallback_shipment: dict[str, Any] | None = None,
) -> ReconciliationReport:
    """Deduplicate, normalize units/timezones, filter corrupt sensor values, and score data quality."""
    anomalies: list[str] = []
    parsed_events: list[tuple[RawTelemetryEvent, datetime]] = []
    seen_ids: set[str] = set()
    duplicates = 0

    for item in raw_events:
        ev = item if isinstance(item, RawTelemetryEvent) else RawTelemetryEvent(**item)
        if ev.event_id in seen_ids:
            duplicates += 1
            continue
        seen_ids.add(ev.event_id)

        dt_utc = _parse_iso_to_utc(ev.event_timestamp)
        if dt_utc is None:
            anomalies.append(f"UNPARSEABLE_TIMESTAMP ({ev.source_system}:{ev.event_id})")
            continue
        parsed_events.append((ev, dt_utc))

    if duplicates > 0:
        anomalies.append(f"DUPLICATE_EDI_DROPPED ({duplicates})")

    if not parsed_events:
        fb = fallback_shipment or {}
        anomalies.append("NO_VALID_TELEMETRY_EVENTS_FALLBACK_USED")
        return ReconciliationReport(
            shipment_id=shipment_id,
            raw_events_count=len(raw_events),
            deduplicated_events_count=0,
            duplicates_dropped=duplicates,
            anomalies_detected=anomalies,
            source_spread_hours=0.0,
            data_quality_score=0.45,
            reconciled_delay_hours=max(0.0, float(fb.get("predicted_delay_hours", 0.0))),
            reconciled_weather_idx=min(1.0, max(0.0, float(fb.get("weather_severity_idx", 0.3)))),
            reconciled_congestion_pct=min(
                100.0, max(0.0, float(fb.get("hub_congestion_pct", 50.0)))
            ),
            requires_data_steward_flag=True,
        )

    # Keep latest event per source_system, detecting stale feeds (> 4 hours older than newest ping)
    newest_ts = max(dt for _, dt in parsed_events)
    latest_by_source: dict[str, tuple[RawTelemetryEvent, datetime]] = {}
    for ev, dt in sorted(parsed_events, key=lambda x: x[1]):
        latest_by_source[ev.source_system] = (ev, dt)

    normalized_delays: list[tuple[float, float, str]] = []  # (hours, weight, source)
    valid_weather: list[float] = []
    valid_congestion: list[float] = []

    for src, (ev, dt) in latest_by_source.items():
        lag_hours = (newest_ts - dt).total_seconds() / 3600.0
        freshness_factor = 1.0
        if lag_hours > 4.0:
            anomalies.append(f"STALE_FEED_{src} ({lag_hours:.1f}h_lag)")
            freshness_factor = 0.45

        if ev.reported_delay_value is None:
            anomalies.append(f"MISSING_DELAY_{src}")
        elif ev.reported_delay_value < 0 or ev.reported_delay_value > 1200:
            # e.g., -999 sensor error or corrupt outlier (unless minutes <= 1440)
            if ev.delay_unit == "minutes" and 0 <= ev.reported_delay_value <= 2880:
                delay_h = ev.reported_delay_value / 60.0
                anomalies.append(f"UNIT_CONVERTED_MIN_TO_HR ({src})")
                w = SOURCE_TRUST_WEIGHTS.get(src, 0.2) * freshness_factor
                normalized_delays.append((delay_h, w, src))
            else:
                anomalies.append(f"OUTLIER_DELAY_REJECTED ({src}:{ev.reported_delay_value})")
        else:
            if ev.delay_unit == "minutes":
                delay_h = ev.reported_delay_value / 60.0
                anomalies.append(f"UNIT_CONVERTED_MIN_TO_HR ({src})")
            else:
                delay_h = ev.reported_delay_value
            w = SOURCE_TRUST_WEIGHTS.get(src, 0.2) * freshness_factor
            normalized_delays.append((delay_h, w, src))

        if ev.weather_severity_idx is not None:
            if 0.0 <= ev.weather_severity_idx <= 1.0:
                valid_weather.append(ev.weather_severity_idx)
            else:
                anomalies.append(f"INVALID_WEATHER_IDX ({src}:{ev.weather_severity_idx})")

        if ev.hub_congestion_pct is not None:
            if 0.0 <= ev.hub_congestion_pct <= 100.0:
                valid_congestion.append(ev.hub_congestion_pct)
            else:
                anomalies.append(f"INVALID_CONGESTION_PCT ({src}:{ev.hub_congestion_pct})")

        if ev.reefer_temp_c is not None and (ev.reefer_temp_c < -40.0 or ev.reefer_temp_c > 50.0):
            anomalies.append(f"CORRUPT_REEFER_SENSOR ({src}:{ev.reefer_temp_c}C)")

    fb = fallback_shipment or {}
    if normalized_delays:
        total_w = sum(w for _, w, _ in normalized_delays)
        rec_delay = round(sum(d * w for d, w, _ in normalized_delays) / total_w, 2)
        delay_vals = [d for d, _, _ in normalized_delays]
        spread = round(max(delay_vals) - min(delay_vals), 2)
        if spread >= 2.5:
            anomalies.append(f"CONFLICTING_SOURCE_ETAS (spread={spread:.1f}h)")
    else:
        rec_delay = max(0.0, float(fb.get("predicted_delay_hours", 0.0)))
        spread = 0.0
        anomalies.append("ALL_DELAY_FEEDS_MISSING_OR_CORRUPT")

    if valid_weather:
        rec_weather = round(sum(valid_weather) / len(valid_weather), 2)
    else:
        rec_weather = round(float(fb.get("weather_severity_idx", 0.35)), 2)
        anomalies.append("IMPUTED_MISSING_WEATHER")

    if valid_congestion:
        rec_cong = round(sum(valid_congestion) / len(valid_congestion), 1)
    else:
        rec_cong = round(float(fb.get("hub_congestion_pct", 55.0)), 1)
        anomalies.append("IMPUTED_MISSING_CONGESTION")

    # Compute deterministic Data Quality Score [0.0, 1.0]
    penalty = 0.0
    for a in anomalies:
        if a.startswith("CONFLICTING_SOURCE_ETAS"):
            penalty += 0.18
        elif a.startswith(("OUTLIER_DELAY_REJECTED", "CORRUPT_REEFER_SENSOR", "UNPARSEABLE")):
            penalty += 0.14
        elif a.startswith("STALE_FEED"):
            penalty += 0.10
        elif a.startswith(("MISSING_", "IMPUTED_")):
            penalty += 0.08
        elif a.startswith(("DUPLICATE_", "UNIT_CONVERTED")):
            penalty += 0.03

    dq_score = round(max(0.35, min(1.0, 1.0 - penalty)), 2)
    steward_flag = dq_score < 0.75 or spread >= 3.0

    return ReconciliationReport(
        shipment_id=shipment_id,
        raw_events_count=len(raw_events),
        deduplicated_events_count=len(parsed_events),
        duplicates_dropped=duplicates,
        anomalies_detected=anomalies,
        source_spread_hours=spread,
        data_quality_score=dq_score,
        reconciled_delay_hours=rec_delay,
        reconciled_weather_idx=rec_weather,
        reconciled_congestion_pct=rec_cong,
        requires_data_steward_flag=steward_flag,
    )
