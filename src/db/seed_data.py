"""Synthetic Euro-Med Supply Chain dataset generator (customers, carriers, corridors, shipments & HITL history)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.agent.graph import run_shipment_triage
from src.config import AgentRuntimeConfig, GovernanceConfig
from src.db.sqlite_store import SQLiteLogisticsStore
from src.models import HITLSubmission


CUSTOMERS = [
    (
        "CUST-001",
        "AutoMotion Lyon Assembly",
        "Automotive",
        "Platinum",
        1.5,
        850.0,
        "Claire Moreau",
        "c.moreau@automotion-lyon.example",
        "France",
    ),
    (
        "CUST-002",
        "BioVax Pharma Europe",
        "Pharmaceuticals",
        "Platinum",
        1.0,
        1100.0,
        "Dr. Marc Lefebvre",
        "m.lefebvre@biovax-eu.example",
        "France",
    ),
    (
        "CUST-003",
        "AeroWing Toulouse Systems",
        "Aerospace",
        "Platinum",
        2.0,
        920.0,
        "Julien Garnier",
        "j.garnier@aerowing.example",
        "France",
    ),
    (
        "CUST-004",
        "Auvergne Precision Mfg",
        "Industrial Manufacturing",
        "Gold",
        3.0,
        420.0,
        "Sophie Laurent",
        "s.laurent@auvergne-mfg.example",
        "France",
    ),
    (
        "CUST-005",
        "RheinMain Tech Retail",
        "Electronics & Retail",
        "Gold",
        4.0,
        310.0,
        "Lukas Weber",
        "l.weber@rheinmain-retail.example",
        "Germany",
    ),
    (
        "CUST-006",
        "Hexagone OmniDistri",
        "FMCG & Retail",
        "Standard",
        6.0,
        160.0,
        "Nadia Benali",
        "n.benali@hexagone-distri.example",
        "France",
    ),
]

CARRIERS = [
    ("CAR-01", "EuroMed Ro-Ro & Road Express", "Multimodal Ro-Ro/Road", 88.5, 690.0, 1, "Euro-Med"),
    ("CAR-02", "CryoChain Logistics Europe", "Reefer Temperature-Controlled", 94.2, 880.0, 1, "Western Europe"),
    ("CAR-03", "Continental Freight FTL", "Road FTL", 85.0, 540.0, 1, "Central Europe"),
    ("CAR-04", "Iberia-Gaul Corridor Lines", "Road FTL", 82.4, 490.0, 0, "South-West Europe"),
    ("CAR-05", "Rhine-Alpine Intermodal", "Rail-Road Intermodal", 90.1, 610.0, 1, "DACH-Benelux"),
]

ROUTES = [
    ("RTE-01", "Tanger Med Hub", "Lyon", "Euro-Med Automotive Corridor", 1820, 36.0, 1, 5.5, 480.0),
    ("RTE-02", "Rotterdam Port", "Paris", "Benelux-Ile-de-France Pharma Lane", 450, 7.5, 1, 2.8, 320.0),
    ("RTE-03", "Antwerp Hub", "Clermont-Ferrand", "North-Central Industrial Axis", 740, 11.5, 1, 3.4, 360.0),
    ("RTE-04", "Milan Logistics Park", "Frankfurt", "Trans-Alpine Freight Corridor", 670, 11.0, 1, 4.2, 440.0),
    ("RTE-05", "Barcelona Zona Franca", "Toulouse", "Pyrenees Aerospace Shuttle", 395, 6.5, 1, 2.5, 290.0),
    ("RTE-06", "Hamburg Port", "Munich", "North-South DACH Trunkline", 780, 10.5, 0, 0.0, 0.0),
]

# 24 Historical resolved shipments + 4 Awaiting HITL + 4 Pending Triage = 32 shipments
HISTORICAL_SPEC = [
    # (id_num, days_ago, cust, carr, route, cargo, val, delay_h, cause, weather, cong, temp, hitl_decision, override_action, override_reason, esc_target, reviewer)
    (101, 28, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 145000, 7.5, "Port customs scanner backlog at Algeciras", 0.35, 84, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (102, 27, "CUST-002", "CAR-02", "RTE-02", "Pharma Cold-Chain", 220000, 5.8, "A1 highway accident & reefergenset alert", 0.42, 68, 1, "EDIT", "EMERGENCY_SPLIT_AIR_FREIGHT", "Cold-Chain Zero-Tolerance Client Policy", "", "M. Bernard"),
    (103, 26, "CUST-006", "CAR-03", "RTE-03", "Retail Seasonal Goods", 38000, 4.2, "Cross-dock sorting delay", 0.20, 52, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (104, 25, "CUST-004", "CAR-03", "RTE-03", "Industrial Tooling", 64000, 6.4, "Driver HOS rest mandatory stop", 0.30, 61, 0, "APPROVE", None, "", "", "S. Mercier"),
    (105, 24, "CUST-003", "CAR-04", "RTE-05", "Aerospace AOG", 185000, 6.0, "AP-7 border traffic congestion", 0.25, 79, 0, "ESCALATE", None, "", "Aerospace Key Account Desk", "K. Boubraik"),
    (106, 22, "CUST-005", "CAR-05", "RTE-04", "Consumer Electronics", 92000, 8.2, "Gotthard rail-road terminal bottleneck", 0.68, 86, 0, "APPROVE", None, "", "", "M. Bernard"),
    (107, 21, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 132000, 4.8, "Ro-Ro vessel berthing delay due to swell", 0.62, 74, 0, "EDIT", "EXPEDITED_BACKUP_CARRIER", "Alternate Corridor Saturated Locally", "", "K. Boubraik"),
    (108, 20, "CUST-006", "CAR-04", "RTE-05", "FMCG Dry Pallets", 29000, 5.0, "Loading bay congestion at origin", 0.15, 48, 0, "APPROVE", None, "", "", "S. Mercier"),
    (109, 19, "CUST-002", "CAR-02", "RTE-02", "Pharma Cold-Chain", 195000, 7.2, "Severe freezing rain in Benelux", 0.82, 77, 1, "ESCALATE", None, "", "Cold-Chain QA & Charter Ops", "M. Bernard"),
    (110, 18, "CUST-004", "CAR-05", "RTE-06", "CNC Spare Parts", 58000, 6.8, "Elbe tunnel closure & detour", 0.45, 81, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (111, 16, "CUST-005", "CAR-03", "RTE-04", "Smart Home Inventory", 76000, 3.6, "Minor customs manifest mismatch", 0.18, 44, 0, "APPROVE", None, "", "", "S. Mercier"),
    (112, 15, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 160000, 9.4, "Mediterranean storm delaying ferry crossing", 0.85, 88, 0, "EDIT", "EMERGENCY_SPLIT_AIR_FREIGHT", "Prevent Assembly Line Stoppage Penalty", "", "K. Boubraik"),
    (113, 14, "CUST-003", "CAR-04", "RTE-05", "Aerospace AOG", 142000, 4.9, "Carrier tractor mechanical fault", 0.22, 55, 0, "EDIT", "DYNAMIC_CORRIDOR_REROUTE", "Backup Carrier Unavailable in Region", "", "M. Bernard"),
    (114, 13, "CUST-004", "CAR-03", "RTE-03", "Hydraulic Assemblies", 71000, 5.5, "Antwerp ring road congestion", 0.40, 76, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (115, 11, "CUST-006", "CAR-05", "RTE-06", "Packaged Retail Stock", 34000, 7.8, "Intermodal crane maintenance delay", 0.31, 69, 0, "APPROVE", None, "", "", "S. Mercier"),
    (116, 10, "CUST-002", "CAR-02", "RTE-02", "Pharma Cold-Chain", 240000, 3.8, "Urban delivery restriction window Paris", 0.28, 72, 1, "APPROVE", None, "", "", "K. Boubraik"),
    (117, 9, "CUST-005", "CAR-05", "RTE-04", "High-Value Servers", 118000, 6.6, "Alpine snowfall chain check", 0.76, 73, 0, "EDIT", "EXPEDITED_BACKUP_CARRIER", "Weather Reduces Reroute Speed Gain", "", "M. Bernard"),
    (118, 8, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 128000, 6.2, "Transit hub queue in Valencia", 0.29, 78, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (119, 7, "CUST-004", "CAR-03", "RTE-03", "Industrial Bearings", 52000, 2.4, "Light traffic slowdown around Lille", 0.25, 42, 0, "APPROVE", None, "", "", "S. Mercier"),
    (120, 6, "CUST-003", "CAR-04", "RTE-05", "Aerospace AOG", 210000, 7.6, "Airbus supplier dock strike spillover", 0.19, 89, 0, "ESCALATE", None, "", "Executive Control Tower Lead", "K. Boubraik"),
    (121, 5, "CUST-002", "CAR-02", "RTE-02", "Pharma Cold-Chain", 178000, 4.6, "Port gate automated OCR outage", 0.34, 80, 1, "APPROVE", None, "", "", "M. Bernard"),
    (122, 4, "CUST-005", "CAR-03", "RTE-06", "Display Panels", 84000, 5.9, "Autobahn A7 construction bottleneck", 0.38, 67, 0, "EDIT", "PROACTIVE_ETA_NOTIFICATION", "Cost Cap Optimization Agreed with Client", "", "S. Mercier"),
    (123, 3, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 151000, 5.4, "Customs phytosanitary lane spillover", 0.24, 75, 0, "APPROVE", None, "", "", "K. Boubraik"),
    (124, 2, "CUST-006", "CAR-04", "RTE-05", "Home Appliances", 41000, 6.9, "Subcontractor driver shortage", 0.20, 58, 0, "APPROVE", None, "", "", "K. Boubraik"),
]

LIVE_QUEUE_SPEC = [
    # 4 pre-triaged (AWAITING_HITL / AUTO_APPROVED) + 4 raw PENDING_TRIAGE
    (201, 0, "CUST-002", "CAR-02", "RTE-02", "Pharma Cold-Chain", 235000, 6.8, "Reefer telemetry compressor warning & A1 jam", 0.64, 83, 1, True),
    (202, 0, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 158000, 7.2, "Tanger Med Ro-Ro berth congestion & gale warning", 0.71, 86, 0, True),
    (203, 0, "CUST-004", "CAR-03", "RTE-03", "Industrial Robotics Parts", 69000, 5.6, "Antwerp terminal slot overrun", 0.36, 74, 0, True),
    (204, 0, "CUST-006", "CAR-03", "RTE-03", "Retail Packaging Stock", 31000, 2.2, "Minor ring-road slowdown", 0.18, 39, 0, True),
    (205, 0, "CUST-003", "CAR-04", "RTE-05", "Aerospace AOG", 196000, 6.4, "Pyrenees cross-border inspection queue", 0.52, 81, 0, False),
    (206, 0, "CUST-005", "CAR-05", "RTE-04", "Enterprise Networking Gear", 112000, 7.4, "Alpine rail intermodal power outage", 0.78, 85, 0, False),
    (207, 0, "CUST-001", "CAR-01", "RTE-01", "Automotive JIT", 139000, 4.9, "AP-7 tollgate accident near Tarragona", 0.29, 71, 0, False),
    (208, 0, "CUST-004", "CAR-05", "RTE-06", "Precision Castings", 62000, 6.1, "Hamburg port rail shunting backlog", 0.44, 77, 0, False),
]


def seed_all_data(store: SQLiteLogisticsStore, force_reset: bool = False) -> dict[str, int]:
    """Initialize schema and populate realistic Supply Chain shipments + HITL history."""
    if force_reset and store.db_path.exists():
        store.db_path.unlink()

    store.initialize_schema()
    if store.is_seeded() and not force_reset:
        with store.connect() as conn:
            s_cnt = conn.execute("SELECT COUNT(*) FROM shipments").fetchone()[0]
            h_cnt = conn.execute("SELECT COUNT(*) FROM hitl_decisions").fetchone()[0]
        return {"shipments": s_cnt, "hitl_decisions": h_cnt}

    anchor = datetime(2026, 12, 5, 8, 0, 0, tzinfo=timezone.utc)

    with store.connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO customers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            CUSTOMERS,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO carriers VALUES (?, ?, ?, ?, ?, ?, ?)",
            CARRIERS,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO routes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ROUTES,
        )

        # Insert all 24 historical + 8 live shipments
        for spec in HISTORICAL_SPEC:
            (
                num,
                days_ago,
                cust,
                carr,
                route,
                cargo,
                val,
                delay_h,
                cause,
                weather,
                cong,
                temp,
                *_,
            ) = spec
            dt = anchor - timedelta(days=days_ago)
            eta = dt + timedelta(hours=14)
            conn.execute(
                """
                INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_TRIAGE')
                """,
                (
                    f"SHP-2026-{num}",
                    dt.strftime("%Y-%m-%d"),
                    cust,
                    carr,
                    route,
                    cargo,
                    float(val),
                    eta.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    float(delay_h),
                    cause,
                    float(weather),
                    float(cong),
                    int(temp),
                ),
            )

        for spec in LIVE_QUEUE_SPEC:
            (
                num,
                days_ago,
                cust,
                carr,
                route,
                cargo,
                val,
                delay_h,
                cause,
                weather,
                cong,
                temp,
                _pre_triage,
            ) = spec
            dt = anchor - timedelta(days=days_ago)
            eta = dt + timedelta(hours=10 + (num % 6))
            conn.execute(
                """
                INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_TRIAGE')
                """,
                (
                    f"SHP-2026-{num}",
                    dt.strftime("%Y-%m-%d"),
                    cust,
                    carr,
                    route,
                    cargo,
                    float(val),
                    eta.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    float(delay_h),
                    cause,
                    float(weather),
                    float(cong),
                    int(temp),
                ),
            )

        # Seed realistic multi-source ERP / EDI 214 / IoT GPS event streams (with real-world noise on selected shipments)
        all_specs = [(s[0], s[1], s[7], s[9], s[10], s[11]) for s in HISTORICAL_SPEC] + [
            (s[0], s[1], s[7], s[9], s[10], s[11]) for s in LIVE_QUEUE_SPEC
        ]
        for num, days_ago, delay_h, weather, cong, temp in all_specs:
            shp_id = f"SHP-2026-{num}"
            base_dt = anchor - timedelta(days=days_ago, hours=3)
            # 1) SAP ERP planned/initial feed (sometimes stale or optimistic)
            sap_ts = (
                (base_dt - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
                if num in (205, 206, 109, 112)
                else base_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            )
            sap_delay = max(0.0, round(delay_h - (3.2 if num in (205, 112) else 0.3), 2))
            conn.execute(
                "INSERT INTO raw_telemetry_events (event_id, shipment_id, source_system, event_timestamp, reported_delay_value, delay_unit, weather_severity_idx, hub_congestion_pct, reefer_temp_c) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"ERP-{num}-1", shp_id, "SAP_ERP", sap_ts, sap_delay, "hours", None, cong, None),
            )
            # 2) Carrier EDI 214 feed (minutes unit & +01:00 offset on subset + duplicate frame on 201/205)
            edi_dt_cet = (base_dt + timedelta(hours=1, minutes=20)).strftime("%Y-%m-%dT%H:%M:%S+01:00")
            if num % 3 == 0 or num in (201, 205):
                edi_val = round(delay_h * 60.0, 1)
                edi_unit = "minutes"
            else:
                edi_val = float(delay_h)
                edi_unit = "hours"
            conn.execute(
                "INSERT INTO raw_telemetry_events (event_id, shipment_id, source_system, event_timestamp, reported_delay_value, delay_unit, weather_severity_idx, hub_congestion_pct, reefer_temp_c) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"EDI214-{num}-A", shp_id, "CARRIER_EDI_214", edi_dt_cet, edi_val, edi_unit, weather, cong, 4.2 if temp else None),
            )
            if num in (201, 205, 105):
                # Intentional duplicate EDI 214 transmission
                conn.execute(
                    "INSERT INTO raw_telemetry_events (event_id, shipment_id, source_system, event_timestamp, reported_delay_value, delay_unit, weather_severity_idx, hub_congestion_pct, reefer_temp_c) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (f"EDI214-{num}-A", shp_id, "CARRIER_EDI_214", edi_dt_cet, edi_val, edi_unit, weather, cong, 4.2 if temp else None),
                )
            # 3) IoT GPS / Reefer telemetry ping (with corrupt -999.0 sensor glitch on 201)
            iot_ts = (base_dt + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
            reefer_val = -999.0 if num == 201 else (5.1 if temp else None)
            conn.execute(
                "INSERT INTO raw_telemetry_events (event_id, shipment_id, source_system, event_timestamp, reported_delay_value, delay_unit, weather_severity_idx, hub_congestion_pct, reefer_temp_c) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"IOT-{num}-9", shp_id, "IOT_GPS", iot_ts, float(delay_h), "hours", weather, cong, reefer_val),
            )
        conn.commit()

    runtime_local = AgentRuntimeConfig(execution_mode="local_demo")
    gov_default = GovernanceConfig()

    # Run real LangGraph triage + HITL resolution on all 24 historical shipments
    for spec in HISTORICAL_SPEC:
        (
            num,
            days_ago,
            _cust,
            _carr,
            _route,
            _cargo,
            _val,
            _delay_h,
            _cause,
            _weather,
            _cong,
            _temp,
            decision_type,
            override_action,
            override_reason,
            esc_target,
            reviewer,
        ) = spec
        shp_id = f"SHP-2026-{num}"
        state = run_shipment_triage(store, shp_id, runtime_local, gov_default)

        # Backdate run_timestamp_utc to match historical timeline
        run_dt = anchor - timedelta(days=days_ago, hours=2)
        dec_dt = run_dt + timedelta(minutes=3 + (num % 7))
        with store.connect() as conn:
            conn.execute(
                "UPDATE agent_runs SET run_timestamp_utc = ? WHERE run_id = ?",
                (run_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), state["run_id"]),
            )
            conn.commit()

        final_act = override_action or state["recommended_action"]
        final_cost = float(state["recommended_action_cost_eur"])
        if override_action:
            for opt in state["options_evaluated"]:
                if opt["action_code"] == override_action:
                    final_cost = float(opt["action_cost_eur"])
                    break

        submission = HITLSubmission(
            run_id=state["run_id"],
            shipment_id=shp_id,
            reviewer_name=reviewer,
            decision_type=decision_type,
            final_action=final_act,
            final_action_cost_eur=final_cost,
            override_reason=override_reason,
            escalation_target=esc_target,
            review_latency_seconds=28 + (num % 65),
            comments=(
                f"Historical Control Tower sign-off ({decision_type.lower()})"
                if not override_reason
                else f"Operator override: {override_reason}"
            ),
        )
        store.record_hitl_decision(
            submission, decided_at_utc=dec_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        )

    # Pre-triage the first 4 live shipments so Tab 2 (HITL Workbench) is immediately populated
    for spec in LIVE_QUEUE_SPEC:
        num = spec[0]
        pre_triage = spec[-1]
        if pre_triage:
            run_shipment_triage(store, f"SHP-2026-{num}", runtime_local, gov_default)

    return {"shipments": len(HISTORICAL_SPEC) + len(LIVE_QUEUE_SPEC), "hitl_decisions": len(HISTORICAL_SPEC)}
