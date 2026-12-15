"""Requirement-to-test mapping: every FR / NFR / AT in the SRS has at least one test here.

Run:  python -m pytest -v
"""
import hashlib

import numpy as np
import pandas as pd
import pytest

from canteen.config import RAW_LOG, item_costs
from canteen.ledger import (RECON_CLOSED, RECON_MISMATCH, apply_closures, clean, load_raw,
                            reconcile, suggest_closures)
from canteen.models import expected_outcomes
from canteen.pipeline import recommend
from canteen.policy import POLICIES, evaluate_quantity, safe_quantity, simulate


# --------------------------------------------------------------------------- T2 / data
def test_T2_raw_log_is_never_modified():
    before = hashlib.sha256(RAW_LOG.read_bytes()).hexdigest()
    from canteen.ledger import build_ledger
    build_ledger(save=False)
    assert hashlib.sha256(RAW_LOG.read_bytes()).hexdigest() == before


def test_T2_schema_inconsistencies_fixed(cfg, ledger):
    assert set(ledger["item_id"]) <= set(cfg["items"])
    assert set(ledger["meal_slot"].astype(str)) <= {"breakfast", "lunch", "snacks"}
    assert not ledger.duplicated(["service_date", "meal_slot", "item_id"]).any()
    assert ledger["service_date"].notna().all()


# --------------------------------------------------------------------------- FR-01
def test_FR01_reconciliation_holds_on_ok_rows(ledger):
    ok = ledger[ledger["recon_status"] == "ok"]
    assert (ok["units_prepared"] == ok["units_sold"] + ok["leftover_units"]).all()
    assert (ok["other_disposal_units"] == 0).all()


def test_FR01_documented_disposal_is_accounted(ledger):
    d = ledger[ledger["recon_status"] == "ok_documented_disposal"]
    assert len(d) > 0
    assert (d["units_prepared"] == d["units_sold"] + d["leftover_units"] + d["other_disposal_units"]).all()
    assert (d["disposal_note"].str.len() > 0).all()


def test_FR01_mismatches_flagged_and_excluded_from_training(ledger):
    mm = ledger[ledger["recon_status"] == RECON_MISMATCH]
    assert len(mm) >= 5
    assert (mm["recon_gap"] != 0).all()
    assert not mm["train_ok"].any()


# --------------------------------------------------------------------------- FR-02
def test_FR02_baseline_and_candidates_exist_and_candidate_wins(experiment):
    r = experiment["results"]
    assert {"seasonal_rolling_baseline", "glm_censoring_aware", "hgb_censoring_aware"} <= set(r.index)
    chosen = r.index[r["selected"]][0]
    assert r.loc[chosen, "censored_NLL_holdout"] < r.loc["seasonal_rolling_baseline", "censored_NLL_holdout"]
    assert r.loc[chosen, "MAE_vs_true"] < r.loc["seasonal_rolling_baseline", "MAE_vs_true"]


def test_FR02_time_ordered_split_no_overlap(experiment):
    assert experiment["train"]["service_date"].max() < experiment["holdout"]["service_date"].min()


def test_FR02_model_selection_does_not_use_holdout(experiment):
    sel = experiment["card"]["selection"]
    assert "holdout untouched" in sel["rule"]
    assert sel["chosen"] in sel["validation_nll"]


# --------------------------------------------------------------------------- FR-03
def test_FR03_censoring_flags(ledger):
    c = ledger[ledger["censored"]]
    assert len(c) > 0
    left = c["leftover_units"].fillna(c["expected_leftover"])
    assert (left <= 0).all()


def test_FR03_safe_quantity_follows_critical_ratio(cfg):
    for it in cfg["items"]:
        c = item_costs(cfg, it)
        mu = 0.6 * c.max_batch                 # demand well inside the batch limit
        q = safe_quantity(mu, 15, c)
        assert not q["capped_by_batch"]
        assert q["quantile"] == pytest.approx(min(c.critical_ratio, 0.97))
        assert q["p_stockout"] <= 1 - q["quantile"] + 0.05
        # when demand exceeds the batch limit the cap wins (NFR-01) and is reported
        big = safe_quantity(3 * c.max_batch, 15, c)
        assert big["capped_by_batch"] and big["prep"] == c.max_batch


# --------------------------------------------------------------------------- FR-04
def test_FR04_three_policies_simulated_with_cost_split(experiment):
    sim = experiment["simulation"]
    assert set(sim["policy"]) == set(POLICIES) and len(POLICIES) == 3
    assert np.allclose(sim["total_cost"], sim["waste_cost"] + sim["lost_sales_cost"])
    # every policy faces the same demand
    d = sim.groupby("policy")["demand"].sum()
    assert d.nunique() == 1
    # sold + lost = demand
    assert ((sim["sold"] + sim["lost_units"]) == sim["demand"]).all()


# --------------------------------------------------------------------------- FR-05
def test_FR05_intervals_ordered_and_calibrated(experiment):
    h = experiment["holdout"]
    assert (h["p10"] <= h["p50"]).all() and (h["p50"] <= h["p90"]).all()
    cov = ((h["true_demand"] >= h["p10"]) & (h["true_demand"] <= h["p90"])).mean()
    assert 0.70 <= cov <= 0.90, cov


def test_FR05_override_changes_expected_cost(cfg):
    c = item_costs(cfg, "samosa")
    rec = safe_quantity(300, 12, c)
    a = evaluate_quantity(300, 12, c, rec["prep"])
    b = evaluate_quantity(300, 12, c, rec["prep"] + 60)
    assert b["exp_waste"] > a["exp_waste"] and b["p_stockout"] < a["p_stockout"]
    assert b["exp_cost"] > a["exp_cost"]          # newsvendor optimum is the cheapest


# --------------------------------------------------------------------------- AT-01
def test_AT01_best_seller_sells_out_early_and_model_does_not_trust_sales(experiment, cfg):
    led = experiment["ledger"]
    open_ = led[led["day_type"] != "closure"]
    best = open_.groupby("item_id")["units_sold"].sum().idxmax()
    rows = open_[open_["item_id"] == best]
    cens = rows[rows["censored"]]
    assert len(cens) / len(rows) > 0.3
    close = cfg["slots"][cfg["items"][best]["slot"]]["close"]
    assert (cens["sellout_time"].replace("", np.nan).dropna() < close).all()
    # training target on sold-out rows is strictly above observed sales
    tr = experiment["model"].train_frame_
    tc = tr[tr["censored"]]
    assert (tc["demand_estimate"] > tc["units_sold"]).all()
    # holdout: forecast on sold-out services sits above sales; naive model sits lower
    h = experiment["holdout"]
    hc = h[(h["item_id"] == best) & h["censored"]]
    assert hc["mu"].mean() > hc["units_sold"].mean()
    assert hc["mu"].mean() > hc["naive_pred"].mean()


# --------------------------------------------------------------------------- AT-02
def test_AT02_cancelled_event_changes_advice(experiment, cfg):
    events = pd.DataFrame([{"date": "2026-11-25", "event_name": "x", "status": "planned"}])
    cancelled = events.assign(status="cancelled")
    kw = dict(rain_flag=0, temp_c=29.0)
    on = recommend(experiment["model"], experiment["ledger"], cfg, "2026-11-25", events=events, **kw)
    off = recommend(experiment["model"], experiment["ledger"], cfg, "2026-11-25", events=cancelled, **kw)
    on, off = on.set_index("item_id"), off.set_index("item_id")
    assert on["forecast_mean"].sum() > off["forecast_mean"].sum()
    for it in ["veg_biryani", "samosa", "paneer_wrap"]:
        assert on.loc[it, "forecast_mean"] > off.loc[it, "forecast_mean"]
        assert on.loc[it, "prep"] >= off.loc[it, "prep"]


# --------------------------------------------------------------------------- AT-03
def test_AT03_penalty_moves_quantity_and_cost_tradeoff(cfg):
    for it in cfg["items"]:
        prev = None
        for m in [0, 0.5, 1, 2, 4]:
            q = safe_quantity(200, 12, item_costs(cfg, it, m), service_cap=0.99)
            if prev:
                assert q["prep"] >= prev["prep"]
                assert q["exp_waste"] >= prev["exp_waste"] - 1e-9
                assert q["exp_short"] <= prev["exp_short"] + 1e-9
            prev = q


def test_AT03_simulated_lost_sales_fall_with_penalty(experiment, cfg):
    h = experiment["holdout"]
    low = simulate(h, cfg, penalty_mult=0.5)
    high = simulate(h, cfg, penalty_mult=3.0)
    ml = lambda s: s[s["policy"] == "ml_newsvendor"]
    assert ml(high)["lost_units"].sum() < ml(low)["lost_units"].sum()
    assert ml(high)["waste_units"].sum() > ml(low)["waste_units"].sum()


# --------------------------------------------------------------------------- NFR-01
def test_NFR01_batch_limit_never_exceeded(experiment, cfg):
    plan = recommend(experiment["model"], experiment["ledger"], cfg, "2026-11-25", penalty_mult=10)
    for _, r in plan.iterrows():
        assert r["prep"] <= cfg["items"][r["item_id"]]["max_batch"]
    sim = experiment["simulation"]
    for it, g in sim[sim["policy"] != "status_quo"].groupby("item_id"):
        assert (g["prep"] <= cfg["items"][it]["max_batch"]).all()


def test_NFR01_no_carry_over_beyond_shelf_life(experiment, cfg):
    c = item_costs(cfg, "veg_biryani")          # shelf life 1 day
    assert safe_quantity(200, 12, c, carry_in=50)["carry_used"] == 0
    sim = experiment["simulation"]
    one_day = [i for i, s in cfg["items"].items() if s["shelf_life_days"] == 1]
    assert (sim[sim["item_id"].isin(one_day)]["carry_in"] == 0).all()


# --------------------------------------------------------------------------- NFR-02
def test_NFR02_costs_assumptions_and_horizon_declared(cfg):
    a = cfg["cost_assumptions"]
    for key in ["waste_cost_per_unit", "lost_sale_cost_per_unit", "horizon", "food_safety"]:
        assert key in a and len(a[key]) > 10


# --------------------------------------------------------------------------- NFR-03
def test_NFR03_manual_closure_correction(tmp_path, cfg):
    df, _ = clean(load_raw(), cfg)
    empty = tmp_path / "none.csv"
    raw_view = reconcile(apply_closures(df, empty))
    sug = suggest_closures(raw_view)
    assert ((sug["service_date"] == "2026-09-03") & (sug["meal_slot"] == "lunch")).any()
    f = tmp_path / "closures.csv"
    pd.DataFrame([{"service_date": "2026-09-03", "meal_slots": "lunch;snacks", "reason": "power cut",
                   "entered_by": "test"}]).to_csv(f, index=False)
    fixed = reconcile(apply_closures(df, f))
    day = fixed[fixed["service_date"] == "2026-09-03"]
    assert (day.loc[day["meal_slot"].isin(["lunch", "snacks"]), "recon_status"] == RECON_CLOSED).all()
    assert (day.loc[day["meal_slot"] == "breakfast", "recon_status"] != RECON_CLOSED).all()
    assert suggest_closures(fixed).empty


# --------------------------------------------------------------------------- team constraint
def test_unique_constraint_surprising_day_detected(experiment):
    top = experiment["surprise"].iloc[0]
    assert str(pd.Timestamp(top["service_date"]).date()) == "2026-10-14"
    assert top["meal_slot"] == "lunch"


# --------------------------------------------------------------------------- T6 / CLI
@pytest.mark.parametrize("args", [["recommend", "--date", "2026-11-29"],
                                  ["recommend", "--date", "not-a-date"],
                                  ["recommend", "--date", "2026-11-25", "--penalty", "-1"]])
def test_T6_cli_rejects_bad_input_gracefully(args, capsys):
    from cli import main
    assert main(args) == 2
    assert "error:" in capsys.readouterr().err


def test_expected_outcomes_identity():
    e = expected_outcomes(100, 10, 110)
    assert e["exp_sold"] + e["exp_short"] == pytest.approx(100, rel=1e-3)
    assert e["exp_sold"] + e["exp_waste"] == pytest.approx(110, rel=1e-3)
