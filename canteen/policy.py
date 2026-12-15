"""FR-03 safe-quantity rule and FR-04 three-policy cost simulation.

Safe quantity rule (newsvendor)
-------------------------------
    critical ratio  CR = Cu / (Cu + Co)
    Cu (lost sale)  = (price - unit_cost) + goodwill_penalty
    Co (waste)      = unit_cost + disposal_cost
    target stock    = NB-quantile(CR) of next-service demand, capped by the service cap
    prep            = clip(target - usable carry-over, 0, max_batch)

NFR-01: carry-over is only counted for items whose shelf life allows it and only for units
younger than the shelf life; the kitchen's max batch is never exceeded. The planner never
extends a shelf life to save cost.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import ItemCosts, item_costs
from .models import expected_outcomes, nb_quantile

POLICIES = {
    "status_quo": "Status quo - manager's logged prep (habit: recent sales + buffer)",
    "rolling_buffer": "Rolling baseline - same-weekday 4-week mean of sales + 10% buffer",
    "ml_newsvendor": "ML newsvendor - censoring-aware forecast at the cost-based quantile",
}


def safe_quantity(mu: float, k: float, costs: ItemCosts, carry_in: int = 0,
                  service_cap: float = 0.97) -> dict:
    q = min(costs.critical_ratio, service_cap)
    target = int(nb_quantile(mu, k, q))
    usable_carry = carry_in if costs.shelf_life_days >= 2 else 0
    prep = int(np.clip(target - usable_carry, 0, costs.max_batch))
    capped = target - usable_carry > costs.max_batch
    stock = prep + usable_carry
    ex = expected_outcomes(mu, k, stock)
    return {"quantile": q, "target_stock": target, "carry_used": usable_carry, "prep": prep,
            "capped_by_batch": bool(capped), **ex,
            "exp_cost": ex["exp_waste"] * costs.overage + ex["exp_short"] * costs.underage}


def evaluate_quantity(mu: float, k: float, costs: ItemCosts, stock: int) -> dict:
    ex = expected_outcomes(mu, k, stock)
    return {**ex, "waste_cost": ex["exp_waste"] * costs.overage,
            "short_cost": ex["exp_short"] * costs.underage,
            "exp_cost": ex["exp_waste"] * costs.overage + ex["exp_short"] * costs.underage}


def simulate(frame: pd.DataFrame, cfg: dict, penalty_mult: float = 1.0,
             shelf_life_override: dict | None = None, service_cap: float = 0.97) -> pd.DataFrame:
    """Replay the holdout under each policy against the (synthetic) true demand.

    ``frame`` columns: service_date, item_id, true_demand, units_prepared (status quo),
    baseline_pred, mu, k. Returns one row per (policy, date, item).
    """
    shelf_life_override = shelf_life_override or {}
    rows = []
    for item, g in frame.sort_values("service_date").groupby("item_id"):
        costs = item_costs(cfg, item, penalty_mult, shelf_life_override.get(item))
        for policy in POLICIES:
            carry: list[list[int]] = []                  # [units, age_days]
            for _, r in g.iterrows():
                carry_units = sum(u for u, a in carry)
                if policy == "status_quo":
                    prep, carry, carry_units = int(r["units_prepared"]), [], 0
                elif policy == "rolling_buffer":
                    target = int(round(r["baseline_pred"] * 1.10))
                    prep = int(np.clip(target - carry_units, 0, costs.max_batch))
                else:
                    prep = safe_quantity(r["mu"], r["k"], costs, carry_units, service_cap)["prep"]
                demand = int(r["true_demand"])
                # sell oldest first (FIFO)
                remaining = demand
                for lot in carry:
                    take = min(lot[0], remaining); lot[0] -= take; remaining -= take
                sold_fresh = min(prep, remaining); remaining -= sold_fresh
                sold = demand - remaining
                lost = remaining
                lots = [l for l in carry if l[0] > 0] + [[prep - sold_fresh, 0]]
                waste, new_carry = 0, []
                for units, age in lots:
                    if units <= 0:
                        continue
                    if policy != "status_quo" and age + 1 < costs.shelf_life_days:
                        new_carry.append([units, age + 1])
                    else:
                        waste += units
                carry = new_carry
                rows.append({"policy": policy, "service_date": r["service_date"], "item_id": item,
                             "prep": prep, "carry_in": carry_units, "demand": demand, "sold": sold,
                             "waste_units": waste, "lost_units": lost,
                             "waste_cost": waste * costs.overage,
                             "lost_sales_cost": lost * costs.underage,
                             "revenue": sold * costs.price,
                             "food_cost": prep * costs.unit_cost})
    out = pd.DataFrame(rows)
    out["total_cost"] = out["waste_cost"] + out["lost_sales_cost"]
    return out


def summarise_simulation(sim: pd.DataFrame) -> pd.DataFrame:
    g = sim.groupby("policy").agg(
        prepared=("prep", "sum"), demand=("demand", "sum"), sold=("sold", "sum"),
        waste_units=("waste_units", "sum"), lost_units=("lost_units", "sum"),
        waste_cost=("waste_cost", "sum"), lost_sales_cost=("lost_sales_cost", "sum"),
        total_cost=("total_cost", "sum"), revenue=("revenue", "sum"),
        stockout_services=("lost_units", lambda s: int((s > 0).sum())),
        services=("lost_units", "size"))
    g["waste_rate"] = g["waste_units"] / g["prepared"].clip(lower=1)
    g["fill_rate"] = g["sold"] / g["demand"].clip(lower=1)
    g["stockout_rate"] = g["stockout_services"] / g["services"]
    g = g.reindex([p for p in POLICIES if p in g.index])
    g.insert(0, "description", [POLICIES[p] for p in g.index])
    return g
