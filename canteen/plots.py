"""Labelled report figures (matplotlib, headless)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .config import FIGURES  # noqa: E402

TEAL, AMBER, ROSE, SLATE, VIOLET = "#0F766E", "#D97706", "#E11D48", "#475569", "#7C3AED"
plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.25, "font.size": 9})


def make_all(out: dict, cfg: dict) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    led = out["ledger"]
    _censoring(led, cfg)
    _daytype(led)
    _recon(led)
    _holdout(out["holdout"], cfg)
    if out["simulation_summary"] is not None:
        _policy(out["simulation_summary"])


def _censoring(led, cfg):
    item = "veg_biryani"
    g = led[(led["item_id"] == item) & (led["day_type"] != "closure")]
    fig, ax = plt.subplots(figsize=(9, 3.4))
    ax.plot(g["service_date"], g["units_prepared"], color=SLATE, lw=1, label="units prepared")
    ax.plot(g["service_date"], g["units_sold"], color=TEAL, lw=1.4, label="units sold (observed)")
    c = g[g["censored"]]
    ax.scatter(c["service_date"], c["units_sold"], color=ROSE, s=16, zorder=3,
               label=f"sold out = censored ({len(c)} of {len(g)} services)")
    ax.set_title(f"Fig 1. {cfg['items'][item]['name']}: observed sales hit the prep ceiling on sold-out days")
    ax.set_ylabel("units"); ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout(); fig.savefig(FIGURES / "fig1_censoring_best_seller.png"); plt.close(fig)


def _daytype(led):
    d = led[(led["day_type"] != "closure") & led["train_ok"]]
    types = ["regular", "weekend", "exam", "holiday"]
    slots = ["breakfast", "lunch", "snacks"]
    fig, axes = plt.subplots(1, 3, figsize=(9, 3.2), sharey=False)
    for ax, s in zip(axes, slots):
        tot = d[d["meal_slot"] == s].groupby(["service_date", "day_type"], observed=True)["units_sold"].sum().reset_index()
        data = [tot.loc[tot["day_type"] == t, "units_sold"] for t in types]
        bp = ax.boxplot(data, tick_labels=types, patch_artist=True, widths=0.6)
        for patch, col in zip(bp["boxes"], [TEAL, SLATE, AMBER, VIOLET]):
            patch.set_facecolor(col); patch.set_alpha(0.55)
        ax.set_title(s); ax.tick_params(axis="x", rotation=30)
    axes[0].set_ylabel("units sold per service (all items)")
    fig.suptitle("Fig 2. Slot demand by day type (exam weeks shift demand towards snacks)", fontsize=10)
    fig.tight_layout(); fig.savefig(FIGURES / "fig2_demand_by_daytype.png"); plt.close(fig)


def _recon(led):
    s = led["recon_status"].value_counts()
    fig, ax = plt.subplots(figsize=(7, 2.6))
    cols = {"ok": TEAL, "ok_documented_disposal": SLATE, "mismatch_undocumented": ROSE,
            "unverifiable_missing_leftover": AMBER, "closure": VIOLET}
    ax.barh(s.index, s.values, color=[cols.get(i, SLATE) for i in s.index])
    for i, v in enumerate(s.values):
        ax.text(v + 5, i, str(v), va="center", fontsize=8)
    ax.set_xscale("log"); ax.set_xlabel("rows (log scale)")
    ax.set_title("Fig 3. FR-01 reconciliation: prepared = sold + leftover (+ documented disposal)")
    fig.tight_layout(); fig.savefig(FIGURES / "fig3_reconciliation.png"); plt.close(fig)


def _holdout(ev, cfg):
    items = ["veg_biryani", "samosa", "paneer_wrap"]
    fig, axes = plt.subplots(len(items), 1, figsize=(9, 7), sharex=True)
    for ax, it in zip(axes, items):
        g = ev[ev["item_id"] == it].sort_values("service_date")
        ax.fill_between(g["service_date"], g["p10"], g["p90"], color=TEAL, alpha=0.18, label="80% interval")
        ax.plot(g["service_date"], g["mu"], color=TEAL, lw=1.6, label="censoring-aware forecast")
        ax.plot(g["service_date"], g["baseline_pred"], color=AMBER, lw=1.2, ls="--", label="rolling baseline")
        if "true_demand" in g:
            ax.plot(g["service_date"], g["true_demand"], "o", color=SLATE, ms=3.5, label="true demand (synthetic)")
        c = g[g["censored"]]
        ax.plot(c["service_date"], c["units_sold"], "x", color=ROSE, ms=5, label="sales on sold-out day")
        ax.set_title(cfg["items"][it]["name"], fontsize=9, loc="left"); ax.set_ylabel("units")
    axes[0].legend(ncol=3, fontsize=7.5, loc="upper left")
    fig.suptitle("Fig 4. Holdout (last 4 weeks): forecasts, intervals and censored sales", fontsize=10)
    fig.tight_layout(); fig.savefig(FIGURES / "fig4_holdout_forecasts.png"); plt.close(fig)


def _policy(s):
    fig, ax = plt.subplots(figsize=(7, 3))
    x = np.arange(len(s))
    ax.bar(x, s["waste_cost"], color=AMBER, label="waste cost")
    ax.bar(x, s["lost_sales_cost"], bottom=s["waste_cost"], color=ROSE, alpha=0.8, label="lost-sales cost")
    for i, t in enumerate(s["total_cost"]):
        ax.text(i, t * 1.01, f"INR {t:,.0f}", ha="center", fontsize=8)
    ax.set_xticks(x, [p.replace("_", " ") for p in s.index])
    ax.set_ylabel("INR over 4-week holdout")
    ax.set_title("Fig 5. FR-04 cost of three prep policies (same demand, same cost matrix)")
    ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(FIGURES / "fig5_policy_costs.png"); plt.close(fig)
