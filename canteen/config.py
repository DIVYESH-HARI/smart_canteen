"""Paths and team configuration (items, cost matrix, shelf life)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "team_config.json"
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
TRUTH = DATA / "synthetic_truth"      # latent demand: ONLY for simulation scoring + tests
MODELS = ROOT / "models"
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"
EVIDENCE = ROOT / "evidence"

RAW_LOG = RAW / "canteen_daily_log_raw.csv"
EVENTS = DATA / "event_calendar.csv"
CLOSURES = DATA / "closures.csv"
OVERRIDES = DATA / "manager_overrides.csv"
LEDGER = PROCESSED / "reconciled_ledger.csv"
CLEANING_LOG = PROCESSED / "cleaning_log.csv"

SLOT_ORDER = ["breakfast", "lunch", "snacks"]
DAY_TYPES = ["regular", "weekend", "exam", "holiday", "closure"]


def load_config(path: Path | None = None) -> dict:
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    validate_config(cfg)
    return cfg


def validate_config(cfg: dict) -> None:
    required = {"price", "unit_cost", "disposal_cost", "goodwill_penalty", "shelf_life_days",
                "max_batch", "slot", "price_band", "name"}
    for item, spec in cfg["items"].items():
        missing = required - set(spec)
        if missing:
            raise ValueError(f"config: item '{item}' is missing {sorted(missing)}")
        if spec["price"] <= spec["unit_cost"]:
            raise ValueError(f"config: item '{item}' price must exceed unit_cost")
        if spec["shelf_life_days"] < 1:
            raise ValueError(f"config: item '{item}' shelf_life_days must be >= 1")
        if spec["slot"] not in cfg["slots"]:
            raise ValueError(f"config: item '{item}' has unknown slot '{spec['slot']}'")


@dataclass(frozen=True)
class ItemCosts:
    """Per-unit economics for one item (NFR-02: declared, never hidden)."""
    price: float
    unit_cost: float
    disposal_cost: float
    goodwill_penalty: float
    shelf_life_days: int
    max_batch: int

    @property
    def overage(self) -> float:          # cost of one wasted unit
        return self.unit_cost + self.disposal_cost

    @property
    def underage(self) -> float:         # cost of one lost sale
        return (self.price - self.unit_cost) + self.goodwill_penalty

    @property
    def critical_ratio(self) -> float:
        return self.underage / (self.underage + self.overage)


def item_costs(cfg: dict, item_id: str, penalty_mult: float = 1.0,
               shelf_life_override: int | None = None) -> ItemCosts:
    s = cfg["items"][item_id]
    return ItemCosts(price=s["price"], unit_cost=s["unit_cost"], disposal_cost=s["disposal_cost"],
                     goodwill_penalty=s["goodwill_penalty"] * penalty_mult,
                     shelf_life_days=shelf_life_override or s["shelf_life_days"],
                     max_batch=s["max_batch"])
