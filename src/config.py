"""Centralized configuration and Human-in-the-Loop governance settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
POWERBI_MART_DIR = DATA_DIR / "powerbi_mart"
SQL_DIR = PROJECT_ROOT / "sql"

DEFAULT_SQLITE_PATH = DATA_DIR / "logistics_ops.db"
DEFAULT_DUCKDB_PATH = DATA_DIR / "logistics_analytics.duckdb"


@dataclass(frozen=True)
class GovernanceConfig:
    """Bounded-autonomy thresholds determining when Human-in-the-Loop review is mandatory."""

    max_autonomous_action_cost_eur: float = float(
        os.getenv("MAX_AUTONOMOUS_ACTION_COST_EUR", "800.0")
    )
    max_autonomous_exposure_eur: float = float(
        os.getenv("MAX_AUTONOMOUS_EXPOSURE_EUR", "2500.0")
    )
    min_autonomous_confidence: float = float(
        os.getenv("MIN_AUTONOMOUS_CONFIDENCE", "0.80")
    )
    critical_cargo_types: tuple[str, ...] = (
        "Pharma Cold-Chain",
        "Automotive JIT",
        "Aerospace AOG",
    )


@dataclass(frozen=True)
class AgentRuntimeConfig:
    """LLM and execution mode settings."""

    execution_mode: str = os.getenv("AGENT_EXECUTION_MODE", "local_demo")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
