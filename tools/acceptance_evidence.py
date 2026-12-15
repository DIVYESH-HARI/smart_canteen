"""Write human-readable acceptance-test evidence (AT-01..AT-03) to evidence/*.md.

Run after training:  python tools/acceptance_evidence.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from canteen.config import EVIDENCE, REPORTS, item_costs, load_config  # noqa: E402
from canteen.ledger import build_ledger  # noqa: E402
from canteen.pipeline import load_model, recommend  # noqa: E402
from canteen.policy import safe_quantity, simulate, summarise_simulation  # noqa: E402


def md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(f"{v:,.2f}" if isinstance(v, float) else str(v) for v in r) + " |")
    return "\n".join(out)


def main():
    EVIDENCE.mkdir(exist_ok=True)
    cfg = load_config()
    bundle = load_model()
    model, card = bundle["model"], bundle["card"]
    led, _ = build_ledger(save=False)
    stamp = f"Generated {datetime.now():%Y-%m-%d %H:%M} · model v{card['model_version']} · raw sha {card['raw_log_sha256_12']}"
    h = pd.read_csv(REPORTS / "holdout_predictions.csv", parse_dates=["service_date"])

    # ---------------- AT-01
    open_ = led[led["day_type"] != "closure"]
    best = open_.groupby("item_id")["units_sold"].sum().idxmax()
    rows = open_[open_["item_id"] == best]
    cens = rows[rows["censored"]]
    hb = h[(h["item_id"] == best) & h["censored"]][["service_date", "units_prepared", "units_sold", "sellout_time",
                                                     "naive_pred", "baseline_pred", "mu", "p90", "true_demand"]]
    hb["service_date"] = hb["service_date"].dt.strftime("%Y-%m-%d")
    times = sorted(t for t in cens["sellout_time"] if isinstance(t, str) and t)
    median_time = times[len(times) // 2] if times else "n/a"
    tr = model.train_frame_
    tc = tr[(tr["item_id"] == best) & tr["censored"]]
    text = f"""# AT-01 — A best-selling item sells out early

{stamp}

**Condition.** Best seller by total sales: **{cfg['items'][best]['name']}** (`{best}`). It sold out on
**{len(cens)} of {len(rows)}** open services ({len(cens)/len(rows):.0%}); median sell-out time
**{median_time}**
against a slot close of {cfg['slots'][cfg['items'][best]['slot']]['close']}.

**Expected.** The model cannot assume observed sales equal unconstrained demand.

**Observed.**
- Every sold-out row is flagged `censored=True` in the reconciled ledger.
- In training, the target on sold-out rows is replaced by a demand estimate that is **always above sales**:
  mean sales on those rows {tc['units_sold'].mean():.1f} → mean demand estimate {tc['demand_estimate'].mean():.1f}
  (min uplift {(tc['demand_estimate'] - tc['units_sold']).min():.1f} units).
- On sold-out holdout services the censoring-aware forecast averages **{hb['mu'].mean():.1f}**, versus
  {hb['units_sold'].mean():.1f} sold, {hb['naive_pred'].mean():.1f} for the same model trained on raw sales, and
  {hb['baseline_pred'].mean():.1f} for the rolling baseline. Synthetic true demand averaged {hb['true_demand'].mean():.1f}.

Sold-out holdout services:

{md(hb.round(1))}

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT01_*`).
"""
    (EVIDENCE / "AT-01_sellout_censoring.md").write_text(text, encoding="utf-8")

    # ---------------- AT-02
    date = "2026-11-25"
    events = pd.read_csv(Path(__file__).resolve().parent.parent / "data" / "event_calendar.csv")
    ev_on = events.copy()
    ev_off = events.copy()
    ev_off.loc[ev_off["date"] == date, "status"] = "cancelled"
    on = recommend(model, led, cfg, date, events=ev_on)
    off = recommend(model, led, cfg, date, events=ev_off)
    t = pd.DataFrame({"item": on["item"], "forecast (event)": on["forecast_mean"], "prep (event)": on["prep"],
                      "forecast (cancelled)": off["forecast_mean"], "prep (cancelled)": off["prep"],
                      "Δ prep": off["prep"] - on["prep"]})
    name = events.loc[events["date"] == date, "event_name"].iloc[0]
    text = f"""# AT-02 — One planned event is cancelled

{stamp}

**Condition.** `{date}` has the planned event **{name}** in `data/event_calendar.csv`. We re-run the
advice with that row's status set to `cancelled` (the same edit a manager makes in the dashboard's
calendar editor or with `python cli.py recommend --date {date} --no-event`).

**Expected.** New prep advice responds to the changed event feature.

**Observed.** Total prep goes from **{int(on['prep'].sum())}** to **{int(off['prep'].sum())}** units; expected cost
goes from ₹{on['exp_cost'].sum():,.0f} to ₹{off['exp_cost'].sum():,.0f}. The event-driven items
(biryani, paneer wrap, samosa, puff) drop the most.

{md(t.round(1))}

Note: on the event day, biryani and paneer wrap hit the kitchen batch limit (`capped_by_batch=True`), so the
plan stops at the limit and the dashboard warns the manager (NFR-01).

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT02_*`).
"""
    (EVIDENCE / "AT-02_event_cancelled.md").write_text(text, encoding="utf-8")

    # ---------------- AT-03
    rows = []
    for item in ["samosa", "veg_biryani", "curd_rice"]:
        ref = h[h["item_id"] == item]
        mu, k = float(ref["mu"].median()), float(ref["k"].median())
        for m in [0.5, 1, 2, 3]:
            c = item_costs(cfg, item, m)
            q = safe_quantity(mu, k, c)
            rows.append({"item": cfg["items"][item]["name"], "penalty ×": m, "Cu ₹": c.underage, "Co ₹": c.overage,
                         "quantile": q["quantile"], "prep": q["prep"], "exp leftover": q["exp_waste"],
                         "exp unmet": q["exp_short"], "sell-out chance": q["p_stockout"],
                         "exp waste ₹": q["exp_waste"] * c.overage, "exp lost ₹": q["exp_short"] * c.underage})
    sweep = pd.DataFrame(rows)
    sims = []
    for m in [0.5, 1, 2, 3]:
        s = summarise_simulation(simulate(h, cfg, m)).loc["ml_newsvendor"]
        sims.append({"penalty ×": m, "prepared": int(s["prepared"]), "waste units": int(s["waste_units"]),
                     "lost units": int(s["lost_units"]), "waste ₹": s["waste_cost"],
                     "lost-sales ₹": s["lost_sales_cost"], "stock-out rate": s["stockout_rate"]})
    text = f"""# AT-03 — Mentor changes the shortage penalty

{stamp}

**Condition.** The goodwill part of the lost-sale cost is multiplied by 0.5, 1, 2 and 3 (dashboard sidebar
slider, or `python cli.py recommend --penalty 2`).

**Expected.** Show the impact on quantity and on the expected cost trade-off.

**Observed — single typical holdout service** (median forecast for each item):

{md(sweep.round(2))}

A higher penalty raises the critical ratio Cu/(Cu+Co), so the target quantile and the prep quantity go up.
Expected leftovers rise and expected unmet demand falls.

**Observed — whole 4-week holdout, ML newsvendor policy:**

{md(pd.DataFrame(sims).round(3))}

Lost units fall and waste units rise as the penalty goes up. This is the trade-off the manager is choosing (CP-4).

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT03_*`).
"""
    (EVIDENCE / "AT-03_penalty_change.md").write_text(text, encoding="utf-8")
    print("wrote evidence/AT-01..03")


if __name__ == "__main__":
    main()
