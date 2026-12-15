"""Transparent synthetic demand generator (allowed source per SRS section 05).

Every mechanism is written out below so a reviewer can audit it. Outputs:

* data/raw/canteen_daily_log_raw.csv  - what canteen staff would have *logged* (sales are
  censored by stock-outs; includes realistic data-entry inconsistencies). Never edited later.
* data/event_calendar.csv             - planned campus events, past and upcoming.
* data/closures.csv                   - manual closure corrections (NFR-03).
* data/synthetic_truth/true_demand.csv - latent, unconstrained demand. Used ONLY to score
  policy simulations and tests; never used for training.
* data/raw/spot_counts_TEMPLATE.csv   - blank sheet for the 2 days of real observed counts.

Run:  python -m canteen.generate_data
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import CLOSURES, EVENTS, RAW, RAW_LOG, TRUTH, load_config

BASE = {"idli_sambar": 180, "masala_dosa": 130, "pongal": 90, "veg_biryani": 265,
        "lemon_rice": 150, "curd_rice": 120, "paneer_wrap": 95, "samosa": 280, "veg_puff": 160}
DOW = {0: 1.00, 1: 1.03, 2: 1.05, 3: 1.00, 4: 0.92, 5: 0.55}          # Mon..Sat
EXAM = {"breakfast": 1.10, "lunch": 0.90, "snacks": 1.35}
EXAM_ITEM = {"veg_biryani": 0.85, "curd_rice": 1.20}
EVENT_UPLIFT = {"veg_biryani": 1.45, "paneer_wrap": 1.55, "samosa": 1.60, "veg_puff": 1.50,
                "lemon_rice": 1.10, "curd_rice": 1.05}
RAIN = {"samosa": 1.25, "veg_puff": 1.25, "curd_rice": 0.85}
TREND_PER_WEEK = {"paneer_wrap": 0.012, "pongal": -0.008}
NB_K = 25.0                                    # negative-binomial dispersion (overdispersion)

HOLIDAYS = {"2026-08-15": "Independence Day", "2026-10-02": "Gandhi Jayanti",
            "2026-10-19": "Dussehra break", "2026-10-20": "Dussehra break"}
EXAM_WEEKS = [("2026-09-21", "2026-09-26"), ("2026-11-16", "2026-11-21")]
EVENTS_PLAN = [
    ("2026-08-28", "Cultural fest day 1", "planned"), ("2026-08-29", "Cultural fest day 2", "planned"),
    ("2026-09-11", "Inter-department sports day", "planned"),
    ("2026-10-09", "Technical symposium", "planned"), ("2026-10-30", "Alumni meet", "planned"),
    ("2026-11-06", "24h hackathon", "planned"),
    # upcoming (after the log ends) - used for next-service advice and AT-02
    ("2026-11-25", "Placement pre-talk + open house", "planned"),
    ("2026-11-27", "Freshers' cultural evening", "planned"),
]
UNPLANNED_CLOSURE = ("2026-09-03", ["lunch", "snacks"], "Power outage from 11:00, canteen shut")
SURPRISE_DAY = ("2026-10-14", {"lunch": 1.75, "snacks": 1.6},
                "Nearby private mess closed for a surprise inspection; hostel students "
                "came to the campus canteen. Not visible in any feature.")


def _day_type(d: pd.Timestamp) -> str:
    ds = d.strftime("%Y-%m-%d")
    if ds in HOLIDAYS:
        return "holiday"
    for a, b in EXAM_WEEKS:
        if a <= ds <= b:
            return "exam"
    return "weekend" if d.dayofweek == 5 else "regular"


def _weather(rng: np.random.Generator, d: pd.Timestamp) -> tuple[int, float]:
    p_rain = {8: 0.30, 9: 0.30, 10: 0.45, 11: 0.50}.get(d.month, 0.3)   # NE monsoon Oct-Nov
    rain = int(rng.random() < p_rain)
    temp = {8: 33, 9: 32, 10: 30, 11: 28}.get(d.month, 30) - 2.5 * rain + rng.normal(0, 1.2)
    return rain, round(float(temp), 1)


def _nb(rng: np.random.Generator, mean: float, k: float = NB_K) -> int:
    lam = rng.gamma(k, mean / k)
    return int(rng.poisson(lam))


def expected_demand(item: str, slot: str, d: pd.Timestamp, day_type: str, event: int,
                    rain: int, temp: float, week_idx: int) -> float:
    m = BASE[item] * DOW[d.dayofweek]
    if day_type == "exam":
        m *= EXAM[slot] * EXAM_ITEM.get(item, 1.0)
    elif day_type == "holiday":
        m *= 0.45
    if event:
        m *= EVENT_UPLIFT.get(item, 1.0)
    if rain:
        m *= RAIN.get(item, 1.05)
    if item == "curd_rice":
        m *= 1 + 0.02 * max(0.0, temp - 30)
    m *= 1 + TREND_PER_WEEK.get(item, 0.0) * week_idx
    return m


def _hhmm(open_s: str, close_s: str, frac: float) -> str:
    o = pd.Timestamp(f"2000-01-01 {open_s}")
    c = pd.Timestamp(f"2000-01-01 {close_s}")
    t = o + (c - o) * float(np.clip(frac, 0.02, 0.99))
    return t.strftime("%H:%M")


def generate(seed: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    cfg = load_config()
    rng = np.random.default_rng(seed if seed is not None else cfg["random_seed"])
    days = [d for d in pd.date_range(cfg["data_start"], cfg["data_end"]) if d.dayofweek != 6]
    events = {d: n for d, n, s in EVENTS_PLAN if s == "planned"}
    prep_hist: dict[tuple[str, int], list[int]] = {}
    rows, truth = [], []

    for d in days:
        ds = d.strftime("%Y-%m-%d")
        dtype = _day_type(d)
        rain, temp = _weather(rng, d)
        event = int(ds in events)
        week_idx = (d - pd.Timestamp(cfg["data_start"])).days // 7
        for item, spec in cfg["items"].items():
            slot = spec["slot"]
            mu = expected_demand(item, slot, d, dtype, event, rain, temp, week_idx)
            surprise = SURPRISE_DAY[1].get(slot, 1.0) if ds == SURPRISE_DAY[0] else 1.0
            demand = _nb(rng, mu * surprise)

            # --- the manager's current habit (status quo) decides prep -------------
            hist = prep_hist.setdefault((item, d.dayofweek), [])
            if len(hist) >= 2:
                prepared = np.mean(hist[-3:]) * 1.25
            else:
                prepared = BASE[item] * DOW[d.dayofweek]
            if event:
                prepared *= 1.25
            if dtype == "holiday":
                prepared *= 0.55
            if item == "veg_biryani":                       # expensive: manager caps it
                prepared = min(prepared, 250)
            prepared = int(min(round(prepared + rng.normal(0, 6)), spec["max_batch"]))

            closed = ds == UNPLANNED_CLOSURE[0] and slot in UNPLANNED_CLOSURE[1]
            if closed:
                prepared, sold = 0, 0
            else:
                sold = min(demand, prepared)
            other, note = 0, ""
            leftover = prepared - sold
            if leftover > 8 and rng.random() < 0.05:
                other = int(rng.integers(2, 9))
                note = rng.choice(["staff meal", "dropped tray", "sent to hostel warden (logged)"])
                leftover -= other
            sellout = ""
            if not closed and demand > prepared and prepared > 0:
                frac = prepared / demand                       # uniform arrivals assumption
                sellout = _hhmm(cfg["slots"][slot]["open"], cfg["slots"][slot]["close"], frac)
            if not closed:
                hist.append(sold if sold < prepared else int(prepared * 1.15))

            rows.append({"service_date": ds, "meal_slot": slot, "item_id": item,
                         "units_prepared": prepared, "units_sold": sold,
                         "leftover_units": leftover, "other_disposal_units": other,
                         "disposal_note": note, "sellout_time": sellout,
                         "price_band": spec["price_band"], "event_flag": event,
                         "day_type": dtype, "rain_flag": rain, "temp_c": temp,
                         "logged_by": "counter-staff"})
            truth.append({"service_date": ds, "meal_slot": slot, "item_id": item,
                          "true_demand": 0 if closed else demand,
                          "expected_demand": round(0 if closed else mu, 2),
                          "surprise_multiplier": surprise, "closed": closed})

    raw = pd.DataFrame(rows)
    raw = _inject_entry_issues(raw, rng)
    return raw, pd.DataFrame(truth)


def _inject_entry_issues(raw: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Realistic manual-log problems, so T2 cleaning and FR-01 checks have real work to do."""
    raw = raw.copy()
    n = len(raw)
    idx = rng.choice(n, size=n, replace=False)
    # 1) undocumented leftover mismatches (typos)
    for i in idx[:7]:
        if raw.at[i, "units_prepared"] > 0:
            raw.at[i, "leftover_units"] = raw.at[i, "leftover_units"] + int(rng.choice([-7, 5, 10, 12]))
    # 2) missing leftover counts
    raw["leftover_units"] = raw["leftover_units"].astype("object")
    for i in idx[7:12]:
        raw.at[i, "leftover_units"] = ""
    # 3) inconsistent item ids / slot case / date format
    for i in idx[12:40]:
        raw.at[i, "item_id"] = rng.choice([raw.at[i, "item_id"].upper(),
                                           " " + raw.at[i, "item_id"].title() + " "])
    for i in idx[40:70]:
        raw.at[i, "meal_slot"] = raw.at[i, "meal_slot"].capitalize()
    for i in idx[70:95]:
        raw.at[i, "service_date"] = pd.Timestamp(raw.at[i, "service_date"]).strftime("%d/%m/%Y")
    # 4) accidental duplicate entries
    dup = raw.iloc[idx[95:97]]
    raw = pd.concat([raw, dup], ignore_index=True)
    return raw


def main() -> None:
    raw, truth = generate()
    RAW.mkdir(parents=True, exist_ok=True)
    TRUTH.mkdir(parents=True, exist_ok=True)
    raw.to_csv(RAW_LOG, index=False)
    truth.to_csv(TRUTH / "true_demand.csv", index=False)
    pd.DataFrame(EVENTS_PLAN, columns=["date", "event_name", "status"]) \
        .assign(event_flag=1, approved_by="(mentor CP-2)") \
        .to_csv(EVENTS, index=False)
    if not CLOSURES.exists():
        pd.DataFrame([{"service_date": UNPLANNED_CLOSURE[0],
                       "meal_slots": ";".join(UNPLANNED_CLOSURE[1]),
                       "reason": UNPLANNED_CLOSURE[2], "entered_by": "manager"}]) \
            .to_csv(CLOSURES, index=False)
    (TRUTH / "scenario_notes.json").write_text(json.dumps({
        "warning": "Synthetic ground truth. Not observed data. Used only to score simulations/tests.",
        "surprise_day": {"date": SURPRISE_DAY[0], "multipliers": SURPRISE_DAY[1],
                         "story": SURPRISE_DAY[2]},
        "unplanned_closure": {"date": UNPLANNED_CLOSURE[0], "slots": UNPLANNED_CLOSURE[1],
                              "reason": UNPLANNED_CLOSURE[2]},
        "nb_dispersion_k": NB_K}, indent=2), encoding="utf-8")
    spot = RAW / "spot_counts_TEMPLATE.csv"
    if not spot.exists():
        cfg = load_config()
        pd.DataFrame([{"service_date": "YYYY-MM-DD", "meal_slot": s["slot"], "item_id": k,
                       "observer": "", "counted_prepared": "", "counted_sold": "",
                       "counted_leftover": "", "notes": "FILL IN FROM A REAL OBSERVATION - do not invent"}
                      for _ in range(2) for k, s in cfg["items"].items()]).to_csv(spot, index=False)
    print(f"raw log rows: {len(raw)}  ->  {RAW_LOG}")


if __name__ == "__main__":
    main()


