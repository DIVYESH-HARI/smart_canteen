"""T2 cleaning + FR-01 reconciliation + FR-03 censoring flags + NFR-03 closure corrections.

The raw log file is never modified. Every change is written to the cleaning log.
"""
from __future__ import annotations

import pandas as pd

from .config import (CLEANING_LOG, CLOSURES, LEDGER, PROCESSED, RAW_LOG, SLOT_ORDER,
                     load_config)

RECON_OK = "ok"
RECON_DISPOSAL = "ok_documented_disposal"
RECON_MISMATCH = "mismatch_undocumented"
RECON_MISSING = "unverifiable_missing_leftover"
RECON_CLOSED = "closure"


def load_raw(path=RAW_LOG) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Raw log not found at {path}. Run: python -m canteen.generate_data")
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def clean(raw: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fix schema inconsistencies. Returns (clean_df, cleaning_log)."""
    log = []
    df = raw.copy()
    df["raw_row"] = range(2, len(df) + 2)        # spreadsheet row number in the raw file

    # item ids
    norm = df["item_id"].str.strip().str.lower()
    for r, a, b in zip(df["raw_row"], df["item_id"], norm):
        if a != b:
            log.append((r, "item_id", a, b, "normalised case/whitespace"))
    df["item_id"] = norm
    unknown = ~df["item_id"].isin(cfg["items"])
    for r, a in zip(df.loc[unknown, "raw_row"], df.loc[unknown, "item_id"]):
        log.append((r, "item_id", a, "<dropped>", "item not in team config"))
    df = df[~unknown]

    # meal slots
    norm = df["meal_slot"].str.strip().str.lower()
    for r, a, b in zip(df["raw_row"], df["meal_slot"], norm):
        if a != b:
            log.append((r, "meal_slot", a, b, "normalised case"))
    df["meal_slot"] = norm

    # dates (ISO or dd/mm/yyyy)
    iso = pd.to_datetime(df["service_date"], format="%Y-%m-%d", errors="coerce")
    dmy = pd.to_datetime(df["service_date"], format="%d/%m/%Y", errors="coerce")
    parsed = iso.fillna(dmy)
    for r, a, p, was_iso in zip(df["raw_row"], df["service_date"], parsed, iso.notna()):
        if not was_iso and pd.notna(p):
            log.append((r, "service_date", a, p.strftime("%Y-%m-%d"), "dd/mm/yyyy -> ISO"))
    bad = parsed.isna()
    for r, a in zip(df.loc[bad, "raw_row"], df.loc[bad, "service_date"]):
        log.append((r, "service_date", a, "<dropped>", "unparseable date"))
    df["service_date"] = parsed
    df = df[~bad]

    # numerics
    for c in ["units_prepared", "units_sold", "other_disposal_units", "event_flag", "rain_flag"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    df["temp_c"] = pd.to_numeric(df["temp_c"], errors="coerce")
    df["leftover_units"] = pd.to_numeric(df["leftover_units"].replace("", None), errors="coerce")

    # exact duplicates
    key = ["service_date", "meal_slot", "item_id"]
    dups = df.duplicated(subset=key, keep="first")
    for r in df.loc[dups, "raw_row"]:
        log.append((r, "<row>", "duplicate", "<dropped>", "duplicate of an earlier entry"))
    df = df[~dups]

    df = df.sort_values(["service_date", "meal_slot", "item_id"]).reset_index(drop=True)
    cl = pd.DataFrame(log, columns=["raw_row", "field", "raw_value", "clean_value", "action"])
    return df, cl


def apply_closures(df: pd.DataFrame, closures_path=CLOSURES) -> pd.DataFrame:
    """NFR-03: manager-entered closure days override the logged day_type."""
    df = df.copy()
    df["closure_reason"] = ""
    if closures_path.exists():
        cl = pd.read_csv(closures_path, dtype=str, keep_default_na=False)
        for _, c in cl.iterrows():
            d = pd.to_datetime(c["service_date"], errors="coerce")
            if pd.isna(d):
                continue
            slots = [s.strip().lower() for s in str(c.get("meal_slots", "all")).split(";") if s.strip()]
            mask = df["service_date"].eq(d)
            if slots and "all" not in slots:
                mask &= df["meal_slot"].isin(slots)
            df.loc[mask, "day_type"] = "closure"
            df.loc[mask, "closure_reason"] = c.get("reason", "")
    return df


def reconcile(df: pd.DataFrame) -> pd.DataFrame:
    """FR-01 check + FR-03 censoring flags."""
    df = df.copy()
    expected = df["units_prepared"] - df["units_sold"] - df["other_disposal_units"]
    df["expected_leftover"] = expected
    df["recon_gap"] = df["leftover_units"] - expected
    status = pd.Series(RECON_OK, index=df.index)
    status[df["other_disposal_units"] > 0] = RECON_DISPOSAL
    status[df["recon_gap"].abs() > 0] = RECON_MISMATCH
    status[df["leftover_units"].isna()] = RECON_MISSING
    status[df["day_type"].eq("closure")] = RECON_CLOSED
    df["recon_status"] = status

    # censoring: everything prepared was sold (or disposed) -> sales are only a lower bound
    left = df["leftover_units"].fillna(expected)
    df["censored"] = (df["units_prepared"] > 0) & (left <= 0) & (df["recon_status"] != RECON_CLOSED)
    df["sellout_frac"] = _sellout_fraction(df)
    # usable for training: sales value is trustworthy
    df["train_ok"] = df["recon_status"].isin([RECON_OK, RECON_DISPOSAL, RECON_MISSING])
    return df


def _sellout_fraction(df: pd.DataFrame) -> pd.Series:
    cfg = load_config()
    out = pd.Series(float("nan"), index=df.index)
    for i, r in df[df["sellout_time"].astype(str).str.len() > 0].iterrows():
        slot = cfg["slots"].get(r["meal_slot"])
        if not slot:
            continue
        o = pd.Timestamp(f"2000-01-01 {slot['open']}")
        c = pd.Timestamp(f"2000-01-01 {slot['close']}")
        t = pd.Timestamp(f"2000-01-01 {r['sellout_time']}")
        out[i] = max(0.02, min(1.0, (t - o) / (c - o)))
    return out


def suggest_closures(df: pd.DataFrame) -> pd.DataFrame:
    """Flag date+slot combinations where every item logged zero prep on a non-closure day."""
    g = df[df["day_type"] != "closure"].groupby(["service_date", "meal_slot"], observed=True)["units_prepared"].sum()
    return g[g == 0].reset_index()[["service_date", "meal_slot"]]


def build_ledger(save: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    cfg = load_config()
    df, clog = clean(load_raw(), cfg)
    df = apply_closures(df)
    df = reconcile(df)
    df["meal_slot"] = pd.Categorical(df["meal_slot"], SLOT_ORDER, ordered=True)
    if save:
        PROCESSED.mkdir(parents=True, exist_ok=True)
        out = df.copy()
        out["service_date"] = out["service_date"].dt.strftime("%Y-%m-%d")
        out.to_csv(LEDGER, index=False)
        clog.to_csv(CLEANING_LOG, index=False)
    return df, clog


def ledger_summary(df: pd.DataFrame) -> dict:
    return {
        "rows": int(len(df)),
        "days": int(df["service_date"].nunique()),
        "recon_status": df["recon_status"].value_counts().to_dict(),
        "censored_rows": int(df["censored"].sum()),
        "censored_share": round(float(df.loc[df["day_type"] != "closure", "censored"].mean()), 3),
        "censored_by_item": df.groupby("item_id")["censored"].sum().astype(int).to_dict(),
    }


if __name__ == "__main__":
    led, cl = build_ledger()
    print(ledger_summary(led))
    print(f"cleaning actions: {len(cl)}")

