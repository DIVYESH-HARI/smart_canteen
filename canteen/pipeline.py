"""End-to-end, reproducible experiment: ledger -> split -> models -> metrics -> simulation -> save.

Run:  python -m canteen.pipeline            (writes reports/, models/, figures)
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

import joblib
import numpy as np
import pandas as pd

from . import __version__
from .config import (EVENTS, FIGURES, MODELS, RAW_LOG, REPORTS, TRUTH, item_costs, load_config)
from .ledger import build_ledger, ledger_summary
from .models import (CensoredDemandModel, SeasonalRollingBaseline, add_features, censored_nll, nb_quantile,
                     pinball, score)
from .policy import safe_quantity, simulate, summarise_simulation


# --------------------------------------------------------------------------- split
def time_split(led: pd.DataFrame, holdout_weeks: int):
    cutoff = led["service_date"].max() - pd.Timedelta(weeks=holdout_weeks) + pd.Timedelta(days=1)
    return led[led["service_date"] < cutoff].copy(), led[led["service_date"] >= cutoff].copy(), cutoff


def load_truth() -> pd.DataFrame | None:
    p = TRUTH / "true_demand.csv"
    if not p.exists():
        return None
    t = pd.read_csv(p, parse_dates=["service_date"])
    return t[["service_date", "item_id", "true_demand", "surprise_multiplier"]]


def file_sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]


def select_model(train: pd.DataFrame, led: pd.DataFrame, cfg: dict, val_weeks: int = 3) -> dict:
    """Pick the candidate on an inner validation window using censored NLL.

    The holdout is never looked at, and the score works on real logs (no ground truth).
    """
    inner, val, _ = time_split(train, val_weeks)
    start = cfg["data_start"]
    inner_f, val_f = add_features(inner, led, start), add_features(val, led, start)
    val_f = val_f[(val_f["day_type"] != "closure") & val_f["train_ok"]]
    scores = {}
    for kind in ["glm", "hgb"]:
        m = CensoredDemandModel(kind, True).fit(inner_f)
        k = val_f["item_id"].map(m.k_item).to_numpy(float)
        scores[f"{kind}_censoring_aware"] = censored_nll(val_f, m.predict(val_f), k)
    return {"val_nll": scores, "chosen": min(scores, key=scores.get)}


# --------------------------------------------------------------------------- experiment
def run_experiment(save: bool = True, verbose: bool = True) -> dict:
    cfg = load_config()
    led, clog = build_ledger(save=save)
    train, test, cutoff = time_split(led, cfg["holdout_weeks"])
    start = cfg["data_start"]
    train_f = add_features(train, led, start)
    test_f = add_features(test, led, start)
    test_f = test_f[test_f["day_type"] != "closure"].copy()

    models = {
        "seasonal_rolling_baseline": SeasonalRollingBaseline().fit(led),
        "glm_censoring_aware": CensoredDemandModel("glm", True).fit(train_f),
        "hgb_naive_sales": CensoredDemandModel("hgb", False).fit(train_f),
        "hgb_censoring_aware": CensoredDemandModel("hgb", True).fit(train_f),
    }
    selection = select_model(train, led, cfg)
    chosen = selection["chosen"]

    truth = load_truth()
    ev = test_f.merge(truth, on=["service_date", "item_id"], how="left") if truth is not None else test_f
    rows, preds = [], {}
    for name, m in models.items():
        p = m.predict(ev)
        preds[name] = p
        if hasattr(m, "k_item"):
            k = ev["item_id"].map(m.k_item).to_numpy(float)
        else:   # baseline: borrow dispersion of the chosen model so intervals are comparable
            k = ev["item_id"].map(models[chosen].k_item).to_numpy(float)
        p10, p90 = nb_quantile(p, k, 0.1), nb_quantile(p, k, 0.9)
        cr = np.array([item_costs(cfg, it).critical_ratio for it in ev["item_id"]])
        qcr = nb_quantile(p, k, np.minimum(cr, cfg["service_level_cap"]))
        unc = ~ev["censored"].to_numpy(bool) & ev["train_ok"].to_numpy(bool)
        r = {"model": name}
        if truth is not None:
            t = ev["true_demand"].to_numpy(float)
            r.update({f"{k_}_vs_true": v for k_, v in score(t, p).items()})
            r["coverage80_vs_true"] = float(np.mean((t >= p10) & (t <= p90)))
            r["pinball_at_CR_vs_true"] = float(np.mean([pinball([a], [b], c) for a, b, c in zip(t, qcr, cr)]))
        r.update({f"{k_}_vs_sold_uncensored": v for k_, v in score(ev["units_sold"][unc], p[unc]).items()})
        r["bias_on_censored_rows_vs_sold"] = float(np.mean(p[~unc] - ev["units_sold"].to_numpy()[~unc]))
        okr = ev["train_ok"].to_numpy(bool)
        r["censored_NLL_holdout"] = censored_nll(ev[okr], p[okr], k[okr])
        r["censored_NLL_validation"] = selection["val_nll"].get(name, np.nan)
        r["selected"] = name == chosen
        rows.append(r)
    results = pd.DataFrame(rows).set_index("model")

    best = models[chosen]
    dist = best.predict_dist(ev)
    ev = ev.assign(baseline_pred=preds["seasonal_rolling_baseline"], mu=dist["mu"], k=dist["k"],
                   p10=dist["p10"], p50=dist["p50"], p90=dist["p90"],
                   glm_pred=preds["glm_censoring_aware"], hgb_pred=preds["hgb_censoring_aware"],
                   naive_pred=preds["hgb_naive_sales"])

    by_item = []
    for it, g in ev.groupby("item_id"):
        d = {"item_id": it, "rows": len(g), "censored_rows": int(g["censored"].sum())}
        if truth is not None:
            for nm, col in [("baseline", "baseline_pred"), ("glm_aware", "glm_pred"),
                            ("hgb_aware", "hgb_pred"), ("hgb_naive", "naive_pred")]:
                d[f"MAE_{nm}"] = float(np.mean(np.abs(g[col] - g["true_demand"])))
            d["bias_selected"] = float(np.mean(g["mu"] - g["true_demand"]))
            d["coverage80_selected"] = float(np.mean((g["true_demand"] >= g["p10"]) & (g["true_demand"] <= g["p90"])))
        by_item.append(d)
    by_item = pd.DataFrame(by_item)

    sim = simulate(ev, cfg, service_cap=cfg["service_level_cap"]) if truth is not None else None
    sim_sum = summarise_simulation(sim) if sim is not None else None

    # error examples: 3 largest absolute errors of the chosen model
    ev["abs_err"] = (ev["mu"] - ev.get("true_demand", ev["units_sold"])).abs()
    errors = ev.sort_values("abs_err", ascending=False).head(3)[
        ["service_date", "meal_slot", "item_id", "day_type", "event_flag", "rain_flag", "units_prepared",
         "units_sold", "censored", "true_demand", "mu", "p10", "p90", "baseline_pred"]]

    # production model: refit on all trustworthy history for next-service advice
    full_f = add_features(led, led, start)
    prod = CensoredDemandModel(chosen.split("_")[0], True).fit(full_f)
    surprise = detect_surprising_days(prod)
    version = datetime.now().strftime("%Y%m%d-%H%M%S")
    card = {
        "model_version": version, "package_version": __version__, "model": prod.name,
        "trained_on_rows": int(len(prod.train_frame_)), "data_end": str(led["service_date"].max().date()),
        "raw_log_sha256_12": file_sha(RAW_LOG), "holdout_start": str(cutoff.date()),
        "holdout_weeks": cfg["holdout_weeks"], "seed": cfg["random_seed"],
        "dispersion_k_by_item": {k: round(v, 1) for k, v in prod.k_item.items()},
        "selection": {"rule": "lowest censored NLL on the last 3 training weeks (holdout untouched)",
                      "validation_nll": {k: round(v, 4) for k, v in selection["val_nll"].items()},
                      "chosen": chosen},
        "holdout_metrics": {k: (round(v, 4) if isinstance(v, float) else v)
                            for k, v in results.loc[chosen].to_dict().items()},
        "hyperparameters": ({"loss": "poisson", "max_iter": 350, "learning_rate": 0.05,
                             "max_leaf_nodes": 15, "min_samples_leaf": 8, "l2": 1.0}
                            if prod.kind == "hgb" else
                            {"family": "poisson", "alpha": 1e-3, "interactions": "item x event/rain/day_type"})
                           | {"em_iterations": prod.n_iter, "use_sellout_time": prod.use_sellout_time,
                              "sellout_time_weight": prod.time_weight},
    }
    out = {"ledger": led, "cleaning_log": clog, "train": train_f, "holdout": ev, "results": results,
           "by_item": by_item, "simulation": sim, "simulation_summary": sim_sum, "errors": errors,
           "surprise": surprise, "model": prod, "eval_model": best, "card": card, "cutoff": cutoff,
           "ledger_summary": ledger_summary(led)}
    if save:
        _save(out, cfg)
    if verbose:
        pd.set_option("display.width", 200)
        print(results.round(3).T)
        if sim_sum is not None:
            print(sim_sum.drop(columns="description").round(3))
        print("surprising day-slots:\n", surprise.head(3))
    return out


def detect_surprising_days(model: CensoredDemandModel) -> pd.DataFrame:
    """Day-slots where demand most exceeded what the calendar/event/weather features explain.

    Uses out-of-fold predictions (a day never predicts itself) and, for sold-out rows, the
    sell-out-time rate estimate - otherwise a surprise day hides behind the prep ceiling.
    """
    df = model.train_frame_.copy()
    mu = model.oof_mu_
    adj = df["units_sold"].to_numpy(float)
    frac = df["sellout_frac"].to_numpy(float)
    cens = df["censored"].to_numpy(bool)
    ok = cens & ~np.isnan(frac)
    adj[ok] = np.minimum(adj[ok] / frac[ok], 2.5 * adj[ok])
    k = df["item_id"].map(model.k_item).to_numpy(float)
    df["z"] = (adj - mu) / np.sqrt(mu + mu ** 2 / k)
    df["excess_units"] = adj - mu
    g = df.groupby(["service_date", "meal_slot"], observed=True).agg(
        mean_z=("z", "mean"), excess_units=("excess_units", "sum"),
        items_sold_out=("censored", "sum"), items=("z", "size"),
        day_type=("day_type", "first"), event_flag=("event_flag", "first"),
        rain_flag=("rain_flag", "first"),
        earliest_sellout=("sellout_time", lambda s: min([x for x in s if x] or ["-"])))
    return g.sort_values("mean_z", ascending=False).reset_index()


# --------------------------------------------------------------------------- next service
def default_day_type(date: pd.Timestamp) -> str:
    return "weekend" if date.dayofweek == 5 else "regular"


def event_flag_for(date: pd.Timestamp, events: pd.DataFrame | None = None) -> int:
    events = events if events is not None else pd.read_csv(EVENTS)
    e = events[(pd.to_datetime(events["date"]) == date) & (events["status"] == "planned")]
    return int(len(e) > 0)


def recommend(model: CensoredDemandModel, led: pd.DataFrame, cfg: dict, date, *,
              day_type: str | None = None, event_flag: int | None = None, rain_flag: int = 0,
              temp_c: float = 29.0, penalty_mult: float = 1.0, shelf_life_override: dict | None = None,
              carry_in: dict | None = None, service_cap: float | None = None,
              events: pd.DataFrame | None = None) -> pd.DataFrame:
    """FR-03/FR-05: per-item next-service prep advice with uncertainty."""
    date = pd.Timestamp(date)
    if date.dayofweek == 6:
        raise ValueError(f"{date.date()} is a Sunday - the canteen is closed on Sundays.")
    day_type = day_type or default_day_type(date)
    if day_type == "closure":
        raise ValueError("Closure day selected - nothing to prepare.")
    if event_flag is None:
        event_flag = event_flag_for(date, events)
    shelf_life_override = shelf_life_override or {}
    carry_in = carry_in or {}
    service_cap = service_cap or cfg["service_level_cap"]
    rows = pd.DataFrame([{"service_date": date, "meal_slot": s["slot"], "item_id": it,
                          "price_band": s["price_band"], "event_flag": int(event_flag),
                          "day_type": day_type, "rain_flag": int(rain_flag), "temp_c": float(temp_c),
                          "units_sold": np.nan} for it, s in cfg["items"].items()])
    f = add_features(rows, led, cfg["data_start"])
    dist = model.predict_dist(f)
    out = []
    for (i, r), (_, d) in zip(f.iterrows(), dist.iterrows()):
        c = item_costs(cfg, r["item_id"], penalty_mult, shelf_life_override.get(r["item_id"]))
        sq = safe_quantity(d["mu"], d["k"], c, int(carry_in.get(r["item_id"], 0)), service_cap)
        out.append({"item_id": r["item_id"], "item": cfg["items"][r["item_id"]]["name"],
                    "meal_slot": r["meal_slot"], "forecast_mean": d["mu"], "p10": d["p10"],
                    "p50": d["p50"], "p90": d["p90"], "k": d["k"],
                    "waste_cost_per_unit": c.overage, "lost_sale_cost_per_unit": c.underage,
                    "critical_ratio": c.critical_ratio, "shelf_life_days": c.shelf_life_days,
                    "max_batch": c.max_batch, **sq})
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- persistence
def _save(out: dict, cfg: dict) -> None:
    for p in (REPORTS, FIGURES, MODELS):
        p.mkdir(parents=True, exist_ok=True)
    out["results"].round(4).to_csv(REPORTS / "results_table.csv")
    out["by_item"].round(3).to_csv(REPORTS / "by_item_errors.csv", index=False)
    h = out["holdout"].copy()
    h["service_date"] = h["service_date"].dt.strftime("%Y-%m-%d")
    h.drop(columns=["raw_row"], errors="ignore").round(3).to_csv(REPORTS / "holdout_predictions.csv", index=False)
    if out["simulation"] is not None:
        out["simulation"].to_csv(REPORTS / "policy_simulation_detail.csv", index=False)
        out["simulation_summary"].round(4).to_csv(REPORTS / "policy_simulation_summary.csv")
    out["errors"].round(2).to_csv(REPORTS / "error_examples.csv", index=False)
    out["surprise"].head(10).round(3).to_csv(REPORTS / "surprising_days.csv", index=False)
    write_cost_sheet(cfg)
    card = out["card"]
    bundle = {"model": out["model"], "card": card}
    path = MODELS / f"demand_model_v{card['model_version']}.joblib"
    joblib.dump(bundle, path)
    joblib.dump(bundle, MODELS / "demand_model_latest.joblib")
    (MODELS / "model_card.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    _journal(out, card)
    from .plots import make_all
    make_all(out, cfg)


def write_cost_sheet(cfg: dict) -> None:
    rows = []
    for it, s in cfg["items"].items():
        c = item_costs(cfg, it)
        rows.append({"item_id": it, "item": s["name"], "slot": s["slot"], "price": s["price"],
                     "unit_cost": s["unit_cost"], "disposal_cost": s["disposal_cost"],
                     "goodwill_penalty": s["goodwill_penalty"], "waste_cost_per_unit (Co)": c.overage,
                     "lost_sale_cost_per_unit (Cu)": c.underage, "critical_ratio": round(c.critical_ratio, 3),
                     "shelf_life_days": s["shelf_life_days"], "max_batch": s["max_batch"]})
    pd.DataFrame(rows).to_csv(REPORTS / "cost_assumption_sheet.csv", index=False)


def _journal(out: dict, card: dict) -> None:
    p = REPORTS / "experiment_journal.md"
    new = not p.exists()
    r = out["results"]
    with open(p, "a", encoding="utf-8") as f:
        if new:
            f.write("# Experiment journal\n\nAppended automatically by `python -m canteen.pipeline`.\n")
        f.write(f"\n## Run {card['model_version']}\n\n")
        f.write(f"- raw log sha256[:12]: `{card['raw_log_sha256_12']}`; seed {card['seed']}; "
                f"holdout from {card['holdout_start']} ({card['holdout_weeks']} weeks)\n")
        f.write(f"- ledger: {out['ledger_summary']['recon_status']}; censored rows "
                f"{out['ledger_summary']['censored_rows']}\n")
        cols = [c for c in ["MAE_vs_true", "WAPE_vs_true", "bias_vs_true", "coverage80_vs_true",
                            "MAE_vs_sold_uncensored"] if c in r.columns]
        for m in r.index:
            f.write(f"- {m}: " + ", ".join(f"{c}={r.loc[m, c]:.3f}" for c in cols) + "\n")
        if out["simulation_summary"] is not None:
            s = out["simulation_summary"]
            f.write("- policy total cost (holdout): " +
                    ", ".join(f"{p}={s.loc[p, 'total_cost']:.0f}" for p in s.index) + "\n")


def load_model():
    p = MODELS / "demand_model_latest.joblib"
    if not p.exists():
        raise FileNotFoundError("No saved model. Run: python -m canteen.pipeline")
    return joblib.load(p)


if __name__ == "__main__":
    run_experiment()

