"""Command-line interface for the Smart Canteen Food Waste Planner.

Examples
    python cli.py generate                       # (re)create the transparent synthetic dataset
    python cli.py train                          # ledger -> models -> metrics -> simulation -> save
    python cli.py recommend --date 2026-11-25    # next-service prep plan
    python cli.py recommend --date 2026-11-25 --no-event --penalty 2.0 --rain 1
    python cli.py simulate --penalty 1.5 --shelf-life veg_puff=1
"""
from __future__ import annotations

import argparse
import sys

import pandas as pd


def _shelf(values):
    out = {}
    for v in values or []:
        try:
            k, n = v.split("=")
            out[k.strip()] = int(n)
        except ValueError:
            raise SystemExit(f"--shelf-life expects item=days, got '{v}'")
        if out[k.strip()] < 1:
            raise SystemExit("shelf life must be at least 1 day")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Smart Canteen Food Waste Planner (ML-05)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate", help="create the synthetic demand dataset")
    sub.add_parser("train", help="run the full reproducible experiment and save the model")
    sub.add_parser("ledger", help="rebuild the reconciled ledger and print a summary")

    r = sub.add_parser("recommend", help="prep advice for one service date")
    r.add_argument("--date", required=True, help="YYYY-MM-DD")
    r.add_argument("--day-type", choices=["regular", "weekend", "exam", "holiday"])
    ev = r.add_mutually_exclusive_group()
    ev.add_argument("--event", dest="event", action="store_const", const=1)
    ev.add_argument("--no-event", dest="event", action="store_const", const=0)
    r.add_argument("--rain", type=int, choices=[0, 1], default=0)
    r.add_argument("--temp", type=float, default=29.0)
    r.add_argument("--penalty", type=float, default=1.0, help="shortage-penalty multiplier")
    r.add_argument("--shelf-life", nargs="*", help="item=days overrides")
    r.add_argument("--carry", nargs="*", help="item=units of safe carry-over stock")

    s = sub.add_parser("simulate", help="three-policy cost simulation on the holdout")
    s.add_argument("--penalty", type=float, default=1.0)
    s.add_argument("--shelf-life", nargs="*")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "generate":
            from canteen.generate_data import main as gen
            gen()
        elif a.cmd == "train":
            from canteen.pipeline import run_experiment
            run_experiment()
        elif a.cmd == "ledger":
            from canteen.ledger import build_ledger, ledger_summary
            led, _ = build_ledger()
            print(ledger_summary(led))
        elif a.cmd == "recommend":
            from canteen.config import load_config
            from canteen.ledger import build_ledger
            from canteen.pipeline import load_model, recommend
            if a.penalty < 0:
                raise ValueError("--penalty must be >= 0")
            try:
                date = pd.Timestamp(a.date)
            except ValueError:
                raise ValueError(f"invalid date '{a.date}', expected YYYY-MM-DD")
            bundle = load_model()
            cfg = load_config()
            led, _ = build_ledger(save=False)
            plan = recommend(bundle["model"], led, cfg, date, day_type=a.day_type, event_flag=a.event,
                             rain_flag=a.rain, temp_c=a.temp, penalty_mult=a.penalty,
                             shelf_life_override=_shelf(a.shelf_life), carry_in=_shelf(a.carry))
            print(f"Prep plan for {date.date()} (model v{bundle['card']['model_version']}, "
                  f"penalty x{a.penalty})")
            cols = ["item", "meal_slot", "forecast_mean", "p10", "p90", "quantile", "prep",
                    "exp_waste", "exp_short", "p_stockout", "exp_cost"]
            print(plan[cols].round(2).to_string(index=False))
            print(f"\nTotal prep {int(plan['prep'].sum())} units | expected cost INR {plan['exp_cost'].sum():,.0f}")
        elif a.cmd == "simulate":
            from canteen.config import REPORTS, load_config
            from canteen.policy import simulate, summarise_simulation
            p = REPORTS / "holdout_predictions.csv"
            if not p.exists():
                raise FileNotFoundError("run 'python cli.py train' first")
            ev = pd.read_csv(p, parse_dates=["service_date"])
            cfg = load_config()
            summ = summarise_simulation(simulate(ev, cfg, a.penalty, _shelf(a.shelf_life),
                                                 cfg["service_level_cap"]))
            print(f"Holdout {ev['service_date'].min().date()} .. {ev['service_date'].max().date()}, "
                  f"penalty x{a.penalty}")
            print(summ.drop(columns="description").round(3).T.to_string())
    except (ValueError, FileNotFoundError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
