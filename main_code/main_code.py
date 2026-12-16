"""
SMART CANTEEN FOOD WASTE PLANNER - MAIN CODE WALKTHROUGH
=========================================================

One file that runs the whole project step by step and prints the result of each step.
It uses the real project code in the `canteen/` package, so what you show here is exactly
what the dashboard uses.

    Run from the project folder:   python main_code/main_code.py

Steps
  1. Load the settings and the raw kitchen log
  2. Clean and check the records (prepared = sold + leftover)
  3. Split by time and build the 11 input features
  4. Train the baseline and the censoring-aware Poisson model
  5. Test both models on the 4 unseen weeks
  6. Turn a forecast into a cooking quantity (newsvendor rule)
  7. Replay the 4 weeks under three cooking policies
  8. Make tomorrow's cooking list

Nothing is saved: the reports/ and models/ folders are not touched.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from canteen.config import RAW_LOG, item_costs, load_config          # settings, costs
from canteen.ledger import build_ledger, ledger_summary               # step 2
from canteen.models import (CensoredDemandModel, SeasonalRollingBaseline,  # step 4
                            add_features, nb_conditional_mean_above, nb_quantile, score)
from canteen.pipeline import load_truth, recommend, time_split        # steps 3, 5, 8
from canteen.policy import safe_quantity, simulate, summarise_simulation  # steps 6, 7

pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 20)


def step(n: int, title: str) -> None:
    print("\n" + "=" * 78)
    print(f" STEP {n}: {title}")
    print("=" * 78)


t0 = time.time()

# ----------------------------------------------------------------------------- 1
step(1, "Load the settings and the raw kitchen log")
cfg = load_config()
raw = pd.read_csv(RAW_LOG)
print(f"Raw log: {len(raw)} rows, {raw.shape[1]} columns  ({cfg['data_start']} to {cfg['data_end']})")
print(f"Dishes : {', '.join(s['name'] for s in cfg['items'].values())}")
print("\nFirst 5 rows of the raw log:")
print(raw[["service_date", "meal_slot", "item_id", "units_prepared", "units_sold",
           "leftover_units", "sellout_time", "day_type", "event_flag", "rain_flag"]].head())

# ----------------------------------------------------------------------------- 2
step(2, "Clean and check the records")
# build_ledger: fixes item names / dates / duplicates, applies closures, then for every row
#   expected_leftover = prepared - sold - other_disposal
# and marks sold-out rows as CENSORED (true demand >= sold).
ledger, cleaning_log = build_ledger(save=False)
summ = ledger_summary(ledger)
print(f"Cleaning actions logged : {len(cleaning_log)}")
print(f"Rows after cleaning     : {summ['rows']}  over {summ['days']} days")
print("Record-check status     :", summ["recon_status"])
print(f"Sold-out (censored) rows: {summ['censored_rows']}  ({summ['censored_share']:.1%})")

# ----------------------------------------------------------------------------- 3
step(3, "Split by time and build the features")
train, test, cutoff = time_split(ledger, cfg["holdout_weeks"])
start = cfg["data_start"]
train_f = add_features(train, ledger, start)
test_f = add_features(test, ledger, start)
test_f = test_f[test_f["day_type"] != "closure"].copy()
print(f"Training rows: {len(train_f)}   (before {cutoff.date()})")
print(f"Test rows    : {len(test_f)}   (last {cfg['holdout_weeks']} weeks, never used for training)")
print("Features     : item_id, meal_slot, dow, day_type, price_band, event_flag, rain_flag,")
print("               temp_c, week_idx, recent_sales, recent_censored")

# ----------------------------------------------------------------------------- 4
step(4, "Train the baseline and the censoring-aware Poisson model")
baseline = SeasonalRollingBaseline().fit(ledger)            # mean of last 4 same-weekday sales
print("Training Poisson GLM with 6 rounds of sold-out correction (EM)...")
glm = CensoredDemandModel(kind="glm", censoring_aware=True).fit(train_f)

print("\nSpread k of the negative binomial, per dish (censored maximum likelihood):")
print({it: round(k, 1) for it, k in glm.k_item.items()})

# show what the correction did on a few sold-out rows
tf = glm.train_frame_
cens = tf[tf["censored"]].head(5)
print("\nSold-out rows: recorded sales vs corrected demand estimate")
print(cens[["service_date", "item_id", "units_sold", "sellout_time", "demand_estimate"]]
      .assign(service_date=lambda d: d["service_date"].dt.date, demand_estimate=lambda d: d["demand_estimate"].round(0))
      .to_string(index=False))

# the maths behind one correction: E[D | D >= sold] under the negative binomial
mu_ex, k_ex, sold_ex = 230.0, glm.k_item["veg_biryani"], 250
print(f"\nExample: forecast mean {mu_ex:.0f}, k {k_ex:.1f}, sold out at {sold_ex} ->"
      f" expected demand E[D | D >= {sold_ex}] = {nb_conditional_mean_above(mu_ex, k_ex, sold_ex):.1f}")

# ----------------------------------------------------------------------------- 5
step(5, "Test both models on the 4 unseen weeks")
truth = load_truth()                                         # only for scoring, never for training
ev = test_f.merge(truth, on=["service_date", "item_id"], how="left")
y = ev["true_demand"].to_numpy(float)
p_base, p_glm = baseline.predict(ev), glm.predict(ev)
k = ev["item_id"].map(glm.k_item).to_numpy(float)
p10, p90 = nb_quantile(p_glm, k, 0.10), nb_quantile(p_glm, k, 0.90)

res = pd.DataFrame([score(y, p_base), score(y, p_glm)], index=["Simple average", "Poisson GLM (sold-out aware)"])
print(res.round(2))
print(f"\nError reduction: {1 - res.loc['Poisson GLM (sold-out aware)', 'MAE'] / res.loc['Simple average', 'MAE']:.0%}")
print(f"80% range coverage: {np.mean((y >= p10) & (y <= p90)):.0%}  (target about 80%)")

# ----------------------------------------------------------------------------- 6
step(6, "Turn a forecast into a cooking quantity (newsvendor rule)")
c = item_costs(cfg, "veg_biryani")
print(f"Veg Biryani: waste cost Co = Rs {c.overage:.0f}, lost-sale cost Cu = Rs {c.underage:.0f}")
print(f"Critical ratio CR = Cu / (Cu + Co) = {c.underage:.0f} / {c.underage + c.overage:.0f} = {c.critical_ratio:.3f}")
sq = safe_quantity(mu=280, k=glm.k_item["veg_biryani"], costs=c)
print(f"Forecast mean 280 -> cook {sq['prep']} portions "
      f"(expected leftover {sq['exp_waste']:.1f}, expected shortage {sq['exp_short']:.1f}, "
      f"chance of running out {sq['p_stockout']:.0%})")

# ----------------------------------------------------------------------------- 7
step(7, "Replay the 4 weeks under three cooking policies")
dist = glm.predict_dist(ev)
frame = ev.assign(baseline_pred=p_base, mu=dist["mu"], k=dist["k"])
sim = simulate(frame, cfg, service_cap=cfg["service_level_cap"])
summary = summarise_simulation(sim)                          # one row per policy
show = summary[["total_cost", "waste_units", "lost_units", "fill_rate"]].rename(
    index={"status_quo": "What the kitchen cooked", "rolling_buffer": "Simple average + 10%",
           "ml_newsvendor": "This planner"})
print(show.round(3))
saving = summary.loc["status_quo", "total_cost"] - summary.loc["ml_newsvendor", "total_cost"]
print(f"\nSaving vs what the kitchen cooked: Rs {saving:,.0f} "
      f"({saving / summary.loc['status_quo', 'total_cost']:.0%})")

# ----------------------------------------------------------------------------- 8
step(8, "Make tomorrow's cooking list (model retrained on all data)")
full = CensoredDemandModel(kind="glm", censoring_aware=True).fit(add_features(ledger, ledger, start))
plan = recommend(full, ledger, cfg, "2026-11-23", rain_flag=0)
print(plan[["item", "meal_slot", "forecast_mean", "p10", "p90", "critical_ratio", "prep", "p_stockout"]]
      .round({"forecast_mean": 0, "critical_ratio": 2, "p_stockout": 2}).to_string(index=False))
print(f"\nTotal portions to cook on Mon 23 Nov 2026: {int(plan['prep'].sum())}")

print(f"\nDone in {time.time() - t0:.0f} s.")
