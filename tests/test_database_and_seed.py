"""Tests for SQLite OLTP store, Supply Chain seed data, and enriched queries."""

from __future__ import annotations

from pathlib import Path

from src.db.seed_data import seed_all_data
from src.db.sqlite_store import SQLiteLogisticsStore


def test_seed_and_enriched_shipment_queries(tmp_path: Path) -> None:
    db_file = tmp_path / "test_ops.db"
    store = SQLiteLogisticsStore(db_path=db_file)

    counts = seed_all_data(store, force_reset=True)
    assert counts["shipments"] == 32
    assert counts["hitl_decisions"] == 24
    assert store.is_seeded() is True

    all_df = store.list_shipments_df()
    assert len(all_df) == 32

    pending_df = store.list_shipments_df(statuses=["PENDING_TRIAGE"])
    assert len(pending_df) == 4

    enriched = store.get_shipment_enriched("SHP-2026-201")
    assert enriched is not None
    assert enriched["cargo_type"] == "Pharma Cold-Chain"
    assert enriched["sla_tier"] == "Platinum"
    assert enriched["temperature_sensitive"] == 1

    audit_df = store.list_audit_logs_df()
    assert len(audit_df) == 24
    assert set(audit_df["decision_type"].unique()) == {"APPROVE", "EDIT", "ESCALATE"}
