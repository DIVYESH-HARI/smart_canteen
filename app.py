"""Smart Canteen Planner - simple, guided dashboard.   Run:  streamlit run app.py

Pages (left menu):
  1. Cooking plan      - answer 3 questions, get "cook this many" per dish, change numbers if needed
  2. Savings           - how much money / food this saves compared with today's way
  3. Records           - mark closed days, edit events, see problems found in the daily log
  4. Technical details - model comparison, forecast charts, settings tests (for mentor / review)
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from canteen.config import (CLOSURES, EVENTS, OVERRIDES, RAW, RAW_LOG, REPORTS, item_costs,
                            load_config)
from canteen.ledger import build_ledger, ledger_summary, suggest_closures
from canteen.pipeline import default_day_type, load_model, recommend
from canteen.policy import POLICIES, evaluate_quantity, safe_quantity, simulate, summarise_simulation

st.set_page_config(page_title="Smart Canteen Planner", page_icon="🍛", layout="wide",
                   initial_sidebar_state="expanded")

TEAL, TEAL_L, AMBER, ROSE, SLATE, VIOLET = "#0F766E", "#99D5CF", "#D97706", "#E11D48", "#64748B", "#7C3AED"
POLICY_COLORS = {"status_quo": SLATE, "rolling_buffer": AMBER, "ml_newsvendor": TEAL}
POLICY_PLAIN = {"status_quo": "Today's way", "rolling_buffer": "Simple average", "ml_newsvendor": "This planner"}
POLICY_HOW = {"status_quo": "what the kitchen actually cooked",
              "rolling_buffer": "average of recent sales + 10%",
              "ml_newsvendor": "the numbers this app recommends"}
SLOT_ICON = {"breakfast": "🌅", "lunch": "🍛", "snacks": "☕"}

st.markdown("""
<style>
.block-container {padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1200px;}
html, body, [class*="css"] {font-size: 16px;}
.hero {background: linear-gradient(120deg,#0F766E 0%,#115E59 60%,#134E4A 100%); color:#fff;
       border-radius:18px; padding:20px 26px; margin-bottom:16px; box-shadow:0 8px 24px rgba(15,118,110,.18);}
.hero h1 {color:#fff; font-size:1.7rem; margin:0 0 4px 0;}
.hero p {color:#CCFBF1; margin:0; font-size:1rem;}
.step {display:flex; align-items:center; gap:10px; margin:22px 0 8px 0;}
.step .n {background:#0F766E; color:#fff; width:30px; height:30px; border-radius:50%;
          display:flex; align-items:center; justify-content:center; font-weight:700; flex:none;}
.step .t {font-size:1.2rem; font-weight:700; color:#111827;}
.step .s {font-size:.92rem; color:#6B7280;}
.dish {background:#fff; border:1px solid #E5E7EB; border-radius:14px; padding:14px 16px; margin-bottom:12px;
       box-shadow:0 1px 2px rgba(0,0,0,.04);}
.dish .name {font-size:1.02rem; font-weight:650; color:#111827;}
.dish .cook {font-size:2.1rem; font-weight:800; color:#0F766E; line-height:1.1; margin:6px 0 2px 0;}
.dish .cook span {font-size:.95rem; font-weight:500; color:#6B7280;}
.dish .why {font-size:.88rem; color:#4B5563; margin-top:4px;}
.badge {display:inline-block; padding:3px 10px; border-radius:999px; font-size:.8rem; font-weight:600; margin-top:8px;}
.b-ok {background:#DCFCE7; color:#166534;} .b-mid {background:#FEF9C3; color:#854D0E;}
.b-bad {background:#FFE4E6; color:#9F1239;} .b-cap {background:#FFEDD5; color:#9A3412;}
.big {background:#fff; border:1px solid #E5E7EB; border-radius:14px; padding:16px 18px; height:100%;}
.big .l {font-size:.85rem; color:#6B7280;} .big .v {font-size:1.8rem; font-weight:800; color:#111827;}
.big .s {font-size:.88rem; color:#4B5563; margin-top:2px;}
.big.win {border:2px solid #0F766E; background:#F0FDFA;} .big.win .v {color:#0F766E;}
.help {background:#F0FDFA; border-left:4px solid #0F766E; padding:12px 16px; border-radius:10px;
       font-size:.95rem; color:#134E4A; margin:6px 0 12px 0;}
.warn {background:#FFFBEB; border-left:4px solid #D97706; padding:12px 16px; border-radius:10px;
       font-size:.95rem; color:#78350F; margin:6px 0 12px 0;}
section[data-testid="stSidebar"] {background:#FFFFFF; border-right:1px solid #E5E7EB;}
div[data-testid="stRadio"] label p {font-size:1rem;}
</style>
""", unsafe_allow_html=True)


# ============================================================================ helpers
def inr(x):
    return f"₹{x:,.0f}"


def step(n, title, sub=""):
    st.markdown(f'<div class="step"><div class="n">{n}</div><div><div class="t">{title}</div>'
                f'<div class="s">{sub}</div></div></div>', unsafe_allow_html=True)


def big(col, label, value, sub="", win=False):
    col.markdown(f'<div class="big {"win" if win else ""}"><div class="l">{label}</div>'
                 f'<div class="v">{value}</div><div class="s">{sub}</div></div>', unsafe_allow_html=True)


def chance_words(p):
    if p < 0.2:
        return "very unlikely"
    if p < 0.4:
        return f"about {round(p * 10)} in 10"
    if p < 0.6:
        return "about half the time"
    return "likely"


def style_fig(fig, h=360, legend=True):
    fig.update_layout(template="plotly_white", height=h, margin=dict(l=10, r=10, t=50, b=10),
                      font=dict(family="Inter, Segoe UI, sans-serif", size=13, color="#1F2937"),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0) if legend else None,
                      showlegend=legend)
    if fig.layout.title.text:
        fig.update_layout(margin=dict(l=10, r=10, t=80, b=10),
                          title=dict(y=0.98, yanchor="top", x=0, xanchor="left", font=dict(size=15)))
    fig.update_xaxes(gridcolor="#EEF0F2")
    fig.update_yaxes(gridcolor="#EEF0F2")
    return fig


def mtime(p):
    return p.stat().st_mtime if p.exists() else 0


@st.cache_data(show_spinner=False)
def get_ledger(_raw_m, _clo_m):
    return build_ledger(save=False)


@st.cache_resource(show_spinner=False)
def get_model(_m):
    """Load the saved model; if it is missing or was saved with other library versions, rebuild it."""
    try:
        return load_model()
    except Exception:
        from canteen.pipeline import run_experiment
        with st.spinner("First start: preparing the forecast model (about a minute)..."):
            if not RAW_LOG.exists():
                from canteen.generate_data import main as generate
                generate()
            run_experiment(save=True, verbose=False)
        st.cache_data.clear()
        return load_model()


@st.cache_data(show_spinner=False)
def get_reports(_m):
    r = {}
    for name in ["results_table", "by_item_errors", "error_examples", "surprising_days", "cost_assumption_sheet"]:
        p = REPORTS / f"{name}.csv"
        r[name] = pd.read_csv(p) if p.exists() else pd.DataFrame()
    p = REPORTS / "holdout_predictions.csv"
    r["holdout"] = pd.read_csv(p, parse_dates=["service_date"]) if p.exists() else pd.DataFrame()
    return r


@st.cache_data(show_spinner=False)
def run_sim(_m, penalty, shelf_items, cap):
    sim = simulate(get_reports(_m)["holdout"], load_config(), penalty, dict(shelf_items), cap)
    return sim, summarise_simulation(sim)


# ============================================================================ load
try:
    cfg = load_config()
    led, clog = get_ledger(mtime(RAW_LOG), mtime(CLOSURES))
    bundle = get_model(mtime(REPORTS / "results_table.csv"))
    reports = get_reports(mtime(REPORTS / "results_table.csv"))
except FileNotFoundError:
    st.error("**The app is not set up yet.** Double-click `run.bat` and choose option 6 (Full setup), "
             "or run `python cli.py generate` and then `python cli.py train`.")
    st.stop()
except ValueError as e:
    st.error(f"**There is a problem in config/team_config.json:** {e}")
    st.stop()

model, card = bundle["model"], bundle["card"]
events = pd.read_csv(EVENTS)
items = cfg["items"]
names = {s["name"]: it for it, s in items.items()}
last_day = led["service_date"].max()
next_day = last_day + pd.Timedelta(days=1)
while next_day.dayofweek == 6:
    next_day += pd.Timedelta(days=1)
mkey = mtime(REPORTS / "results_table.csv")

# ============================================================================ sidebar
with st.sidebar:
    st.markdown("## 🍛 Smart Canteen")
    st.caption("Helps you decide how much of each dish to cook, so less food is wasted and fewer dishes run out.")
    page = st.radio("Go to", ["🍳 Cooking plan", "💰 Savings", "📒 Records", "🔬 Technical details"],
                    captions=["Start here: what to cook for the next meal",
                              "Money and food this saves",
                              "Closed days, events, log problems",
                              "For mentor / project review"],
                    label_visibility="collapsed")
    st.divider()
    with st.expander("⚙️ Settings", expanded=False):
        st.caption("You can leave these as they are.")
        penalty = st.select_slider(
            "How bad is it when a dish runs out?",
            options=[0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0], value=1.0,
            format_func=lambda v: {0.0: "Not a problem", 0.5: "Minor", 1.0: "Normal", 1.5: "Bad",
                                   2.0: "Very bad", 3.0: "Serious", 4.0: "Unacceptable"}[v],
            help="Higher = cook a bit more to avoid running out (more leftovers). "
                 "Lower = cook less (fewer leftovers, more run-outs).")
        cap = st.slider("Never aim higher than this chance of having enough", 0.80, 0.99,
                        float(cfg["service_level_cap"]), 0.01,
                        help="Stops the planner from over-cooking expensive dishes.")
        st.markdown("**How many days each dish stays fresh**")
        shelf = {}
        for it, s in items.items():
            v = st.number_input(s["name"], 1, 3, int(s["shelf_life_days"]), key=f"sl_{it}")
            if v != s["shelf_life_days"]:
                shelf[it] = int(v)
    with st.expander("❓ How to use", expanded=False):
        st.markdown("1. Open **Cooking plan**.\n2. Answer the 3 questions about the day.\n"
                    "3. Read the cooking list. Change a number if you know something the app doesn't.\n"
                    "4. Download or print the list for the kitchen.")
    st.caption(f"Data up to {last_day:%d %b %Y} · model v{card['model_version']}")


# ============================================================================ PAGE 1: COOKING PLAN
if page == "🍳 Cooking plan":
    st.markdown('<div class="hero"><h1>What should we cook?</h1>'
                '<p>Answer three quick questions about the day. The app tells you how many portions of each dish '
                'to prepare.</p></div>', unsafe_allow_html=True)

    step(1, "Tell us about the day", "We have filled in what we already know. Change anything that is wrong.")
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        date = pd.Timestamp(c1.date_input("📅 Which day?", value=next_day.date(),
                                          min_value=pd.Timestamp(cfg["data_start"]).date(), format="DD/MM/YYYY"))
        kinds = {"Normal day": "regular", "Saturday": "weekend", "Exam week": "exam",
                 "Holiday": "holiday", "Closed": "closure"}
        default_kind = [k for k, v in kinds.items() if v == default_day_type(date)][0]
        day_type = kinds[c2.selectbox("🏫 What kind of day?", list(kinds), index=list(kinds).index(default_kind))]
        planned = events[(pd.to_datetime(events["date"]) == date)]
        ev_name = planned.iloc[0]["event_name"] if len(planned) else None
        ev_default = bool(len(planned) and planned.iloc[0]["status"] == "planned")
        event_on = c3.radio("🎉 Campus event?", ["No", "Yes"], index=int(ev_default), horizontal=True,
                            help="Fests, sports days, open houses... bring more people.") == "Yes"
        if ev_name:
            c3.caption(f"Calendar: **{ev_name}**" + ("" if ev_default else " (cancelled)"))
        rain = c4.radio("🌦️ Weather?", ["Dry", "Rainy"], horizontal=True) == "Rainy"
        carry = {}
        fresh_ok = [it for it, s in items.items() if shelf.get(it, s["shelf_life_days"]) >= 2]
        if fresh_ok:
            cc = st.columns(4)
            for col, it in zip(cc, fresh_ok):
                carry[it] = col.number_input(f"🥐 {items[it]['name']} left from yesterday (still fresh)",
                                             0, 500, 0, key=f"co_{it}")

    if date.dayofweek == 6:
        st.info("🚪 The canteen is closed on Sundays. Pick another day.")
        st.stop()
    if day_type == "closure":
        st.info("🚪 Canteen closed: nothing to cook. To stop this day from confusing future plans, "
                "mark it on the **Records** page.")
        st.stop()

    plan = recommend(model, led, cfg, date, day_type=day_type, event_flag=int(event_on), rain_flag=int(rain),
                     penalty_mult=penalty, shelf_life_override=shelf, carry_in=carry, service_cap=cap, events=events)

    step(2, "Your cooking list", f"{date:%A, %d %B %Y}")
    t1, t2, t3 = st.columns(3)
    big(t1, "Total portions to cook", f"{int(plan['prep'].sum()):,}", f"across {len(plan)} dishes", win=True)
    big(t2, "Expected leftovers", f"about {plan['exp_waste'].sum():,.0f}",
        f"worth about {inr((plan['exp_waste'] * plan['waste_cost_per_unit']).sum())}")
    risky = plan[plan["p_stockout"] >= 0.5]
    big(t3, "Dishes that may run out", f"{len(risky)}",
        ", ".join(risky["item"]) if len(risky) else "none expected")

    capped = plan[plan["capped_by_batch"]]
    if len(capped):
        st.markdown(f'<div class="warn">⚠️ <b>More people will want {", ".join(capped["item"])} than the kitchen can '
                    f'cook in one batch.</b> The list stops at the kitchen limit. If you can, cook a second batch or '
                    f'offer a substitute dish.</div>', unsafe_allow_html=True)

    for slot in ["breakfast", "lunch", "snacks"]:
        sp = plan[plan["meal_slot"] == slot]
        if sp.empty:
            continue
        o, cl = cfg["slots"][slot]["open"], cfg["slots"][slot]["close"]
        st.markdown(f"#### {SLOT_ICON[slot]} {slot.title()}  <span style='color:#6B7280;font-size:.9rem;"
                    f"font-weight:400'>{o} – {cl}</span>", unsafe_allow_html=True)
        rows_ = [sp.iloc[i:i + 3] for i in range(0, len(sp), 3)]
        cells = []
        for chunk in rows_:
            cols = st.columns(3)
            cells += list(zip(cols, [r for _, r in chunk.iterrows()]))
        for col, r in cells:
            if r["capped_by_batch"]:
                badge = '<span class="badge b-cap">⚠️ Kitchen limit reached</span>'
            elif r["p_stockout"] < 0.2:
                badge = '<span class="badge b-ok">✅ Should be enough</span>'
            elif r["p_stockout"] < 0.5:
                badge = '<span class="badge b-ok">🟢 May sell out just before closing</span>'
            else:
                badge = '<span class="badge b-bad">🔴 Likely to run out</span>'
            extra = f"<br>Uses {int(r['carry_used'])} still-fresh from yesterday." if r["carry_used"] else ""
            col.markdown(
                f'<div class="dish"><div class="name">{r["item"]}</div>'
                f'<div class="cook">{int(r["prep"])} <span>portions</span></div>'
                f'<div class="why">Expected: about <b>{r["forecast_mean"]:.0f}</b> people '
                f'(usually {int(r["p10"])}–{int(r["p90"])}).<br>'
                f'Chance it runs out: <b>{chance_words(r["p_stockout"])}</b>.{extra}</div>{badge}</div>',
                unsafe_allow_html=True)

    with st.expander("🤔 Why these numbers?"):
        st.markdown(
            "- The app looked at past sales for the same kind of day, plus events, exams, holidays and the weather.\n"
            "- On days a dish **sold out**, the record only shows what was cooked, not how many people wanted it. "
            "The app corrects for this, so popular dishes are not under-cooked again and again.\n"
            "- For each dish it weighs **the cost of a leftover portion** (ingredients + disposal) against "
            "**the cost of a student going without** (lost profit + unhappy customer). Cheap dishes that people "
            "love get a little extra; expensive dishes that spoil get a little less.\n"
            "- So it is **normal** for a dish to sometimes sell out near closing time. Never running out would mean "
            "throwing food away most days.\n"
            "- It never goes above the kitchen's batch limit, and never keeps food longer than it stays fresh.")

    step(3, "Want to change a number? (optional)",
         "You know things the app doesn't, like a visiting team or a broken oven. Type your number and the reason.")
    base = plan[["item_id", "item", "prep"]].rename(columns={"prep": "app_says"})
    base["you_cook"] = base["app_says"]
    base["reason"] = ""
    edited = st.data_editor(
        base, hide_index=True, width="stretch", key=f"ovr_{date.date()}_{penalty}_{event_on}_{day_type}_{rain}",
        disabled=["item_id", "item", "app_says"],
        column_config={"item_id": None, "item": "Dish", "app_says": st.column_config.NumberColumn("App says"),
                       "you_cook": st.column_config.NumberColumn("✏️ You will cook", min_value=0, step=1, format="%d"),
                       "reason": st.column_config.TextColumn("✏️ Why? (needed if you change it)")})
    changed = edited[edited["you_cook"] != edited["app_says"]]
    problems = []
    if len(changed):
        log_rows = []
        for _, r in changed.iterrows():
            pr = plan.set_index("item_id").loc[r["item_id"]]
            c = item_costs(cfg, r["item_id"], penalty, shelf.get(r["item_id"]))
            q = int(r["you_cook"])
            if q > c.max_batch:
                problems.append(f"**{r['item']}**: the kitchen can cook at most {c.max_batch} in one batch.")
            if not str(r["reason"]).strip():
                problems.append(f"**{r['item']}**: please write why you changed it.")
            a = evaluate_quantity(pr["forecast_mean"], pr["k"], c, q + int(pr["carry_used"]))
            b = evaluate_quantity(pr["forecast_mean"], pr["k"], c, int(pr["prep"]) + int(pr["carry_used"]))
            more = q > pr["prep"]
            st.markdown(
                f"**{r['item']}: {int(pr['prep'])} → {q}.** "
                f"Leftovers: about {b['exp_waste']:.0f} → **{a['exp_waste']:.0f}**. "
                f"Chance of running out: {b['p_stockout']:.0%} → **{a['p_stockout']:.0%}**. "
                f"Expected cost {'goes up' if a['exp_cost'] > b['exp_cost'] else 'goes down'} by "
                f"**{inr(abs(a['exp_cost'] - b['exp_cost']))}**"
                + (" (more food left over)." if more else " (more students may miss out)."))
            log_rows.append({"saved_at": datetime.now().isoformat(timespec="seconds"),
                             "service_date": str(date.date()), "item": r["item"], "app_said": int(pr["prep"]),
                             "manager_cooks": q, "expected_cost_change": round(a["exp_cost"] - b["exp_cost"], 2),
                             "reason": r["reason"], "model_version": card["model_version"], "penalty_mult": penalty})
        for p in problems:
            st.error(p)
        if st.button("💾 Save my changes", type="primary", disabled=bool(problems)):
            pd.DataFrame(log_rows).to_csv(OVERRIDES, mode="a", header=not OVERRIDES.exists(), index=False)
            st.success("Saved. Your changes are kept in the change log for review.")

    final = plan[["meal_slot", "item"]].copy()
    final["cook"] = edited["you_cook"].values
    final.columns = ["Meal", "Dish", "Portions to cook"]
    st.download_button("⬇️ Download the cooking list for the kitchen", final.to_csv(index=False).encode(),
                       file_name=f"cooking_list_{date.date()}.csv", mime="text/csv", type="secondary")


# ============================================================================ PAGE 2: SAVINGS
elif page == "💰 Savings":
    st.markdown('<div class="hero"><h1>How much does this save?</h1>'
                '<p>We replayed the last 4 weeks three ways, with the same customers each time, and added up the '
                'cost of leftovers plus the cost of students who went without.</p></div>', unsafe_allow_html=True)
    if reports["holdout"].empty:
        st.info("Run the setup first (run.bat → option 6).")
        st.stop()
    sim, summ = run_sim(mkey, penalty, tuple(sorted(shelf.items())), cap)
    sq = summ.loc["status_quo"]
    ml = summ.loc["ml_newsvendor"]
    saving = sq["total_cost"] - ml["total_cost"]
    st.markdown(f'<div class="help">💡 <b>In short:</b> over 4 weeks this planner would have saved about '
                f'<b>{inr(saving)}</b> ({saving / sq["total_cost"]:.0%}), thrown away '
                f'<b>{sq["waste_units"] - ml["waste_units"]:,.0f} fewer portions</b>, and served '
                f'<b>{ml["sold"] - sq["sold"]:,.0f} more portions</b> to students.</div>', unsafe_allow_html=True)
    cols = st.columns(3)
    for col, pol in zip(cols, POLICIES):
        r = summ.loc[pol]
        big(col, f"{POLICY_PLAIN[pol]} — {POLICY_HOW[pol]}", inr(r["total_cost"]),
            f"🗑️ {r['waste_units']:,.0f} portions thrown away<br>😞 {r['lost_units']:,.0f} portions students "
            f"wanted but couldn't get", win=(pol == "ml_newsvendor"))
    fig = go.Figure()
    x = [POLICY_PLAIN[p] for p in summ.index]
    fig.add_trace(go.Bar(x=x, y=summ["waste_cost"], name="🗑️ Cost of leftovers", marker_color=AMBER))
    fig.add_trace(go.Bar(x=x, y=summ["lost_sales_cost"], name="😞 Cost of students going without",
                         marker_color=ROSE, opacity=.85))
    fig.update_layout(barmode="stack", title="Total cost over 4 weeks (lower is better)")
    st.plotly_chart(style_fig(fig, 400))
    with st.expander("📋 See it dish by dish"):
        pi = sim.groupby(["item_id", "policy"])["total_cost"].sum().unstack("policy")
        tbl = pd.DataFrame({"Dish": [items[i]["name"] for i in pi.index],
                            "Today's way ₹": pi["status_quo"].values, "This planner ₹": pi["ml_newsvendor"].values})
        tbl["Saving ₹"] = tbl["Today's way ₹"] - tbl["This planner ₹"]
        st.dataframe(tbl, hide_index=True, width="stretch",
                     column_config={c: st.column_config.NumberColumn(format="%.0f") for c in tbl.columns[1:]})
    with st.expander("📝 What these numbers assume"):
        hs = reports["holdout"]["service_date"]
        st.markdown(
            f"- **Period:** {hs.min():%d %b} – {hs.max():%d %b %Y} (last 4 weeks of the records, not used to train the app).\n"
            f"- **Leftover cost:** ingredients + disposal for each portion thrown away.\n"
            f"- **Going-without cost:** lost profit + an 'unhappy customer' penalty (setting: "
            f"{'normal' if penalty == 1 else f'×{penalty:g}'}).\n"
            "- Food is never kept longer than it stays fresh; the kitchen batch limit is always respected.\n"
            "- The records are realistic **practice data**, so these savings show the method works. "
            "A real canteen's savings must be measured on its own records.")
    st.caption("Tip: change “How bad is it when a dish runs out?” in ⚙️ Settings and watch these numbers move.")


# ============================================================================ PAGE 3: RECORDS
elif page == "📒 Records":
    st.markdown('<div class="hero"><h1>Records</h1><p>The daily sales log the app learns from. Fix closed days and '
                'events here, and see which entries looked wrong.</p></div>', unsafe_allow_html=True)
    ls = ledger_summary(led)
    rs = ls["recon_status"]
    c1, c2, c3 = st.columns(3)
    big(c1, "Days of records", f"{ls['days']}", f"{ls['rows']} dish-meals logged")
    big(c2, "Entries that don't add up", f"{rs.get('mismatch_undocumented', 0) + rs.get('unverifiable_missing_leftover', 0)}",
        "cooked ≠ sold + leftover. These are set aside, never guessed.")
    big(c3, "Times a dish sold out", f"{ls['censored_rows']}", f"{ls['censored_share']:.0%} of the time")

    t1, t2, t3, t4 = st.tabs(["🚪 Closed days", "🎉 Events calendar", "⚠️ Entries that look wrong", "📒 All records"])
    with t1:
        st.markdown('<div class="help">If the canteen closed early or for the whole day (power cut, strike...), add it '
                    'here. Otherwise the app thinks nobody was hungry that day.</div>', unsafe_allow_html=True)
        sug = suggest_closures(led)
        if len(sug):
            st.markdown('<div class="warn">🔎 These look like closures that are not marked yet (nothing was cooked): ' +
                        ", ".join(f"<b>{r.service_date:%d %b} {r.meal_slot}</b>" for r in sug.itertuples()) + "</div>",
                        unsafe_allow_html=True)
        cl = pd.read_csv(CLOSURES, dtype=str) if CLOSURES.exists() else pd.DataFrame(
            columns=["service_date", "meal_slots", "reason", "entered_by"])
        cl_ed = st.data_editor(cl, num_rows="dynamic", width="stretch", key="closures",
                               column_config={"service_date": st.column_config.TextColumn("Date (YYYY-MM-DD)"),
                                              "meal_slots": st.column_config.TextColumn("Which meals? (all, or lunch;snacks)"),
                                              "reason": st.column_config.TextColumn("Reason"),
                                              "entered_by": st.column_config.TextColumn("Your name")})
        if st.button("💾 Save closed days", type="primary"):
            bad = [d for d in cl_ed["service_date"].dropna() if pd.isna(pd.to_datetime(d, format="%Y-%m-%d", errors="coerce"))]
            if bad:
                st.error(f"These dates are not in YYYY-MM-DD form: {bad}")
            elif cl_ed["reason"].fillna("").str.strip().eq("").any():
                st.error("Please give a reason for every closed day.")
            else:
                cl_ed.to_csv(CLOSURES, index=False)
                st.cache_data.clear()
                st.success("Saved. To update the forecasts too, use “Re-learn from records” on the Technical page.")
    with t2:
        st.markdown('<div class="help">Events bring more people. Set status to <b>cancelled</b> if an event is called '
                    'off. The cooking plan updates straight away.</div>', unsafe_allow_html=True)
        ev_ed = st.data_editor(events, num_rows="dynamic", width="stretch", key="events",
                               column_config={"date": "Date (YYYY-MM-DD)", "event_name": "Event",
                                              "status": st.column_config.SelectboxColumn("Status", options=["planned", "cancelled"]),
                                              "event_flag": None, "approved_by": "Approved by"})
        if st.button("💾 Save events", type="primary"):
            ev_ed.to_csv(EVENTS, index=False)
            st.success("Events saved.")
            st.rerun()
    nice_cols = {"service_date": "Date", "meal_slot": "Meal", "item_id": "Dish", "units_prepared": "Cooked",
                 "units_sold": "Sold", "leftover_units": "Leftover", "other_disposal_units": "Other (staff meal etc.)",
                 "recon_status": "Check", "censored": "Sold out?", "sellout_time": "Sold out at"}
    status_words = {"ok": "✅ adds up", "ok_documented_disposal": "✅ adds up (with staff meal etc.)",
                    "mismatch_undocumented": "❌ doesn't add up", "unverifiable_missing_leftover": "❓ leftover not counted",
                    "closure": "🚪 closed"}

    def nice(df):
        d = df[list(nice_cols)].rename(columns=nice_cols).copy()
        d["Check"] = d["Check"].map(status_words)
        d["Dish"] = d["Dish"].map(lambda i: items[i]["name"])
        return d
    with t3:
        st.caption("These entries are kept but not used for learning. Ask the counter staff to re-check them.")
        ex = led[led["recon_status"].isin(["mismatch_undocumented", "unverifiable_missing_leftover"])]
        st.dataframe(nice(ex), hide_index=True, width="stretch",
                     column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")})
        st.caption(f"Also fixed automatically: {len(clog)} small typing differences (dates, capital letters, "
                   f"duplicates). The original log file is never changed.")
    with t4:
        f1, f2 = st.columns(2)
        pick = f1.multiselect("Dishes", list(names), placeholder="All dishes")
        only_out = f2.toggle("Only days a dish sold out")
        v = led.copy()
        if pick:
            v = v[v["item_id"].isin([names[p] for p in pick])]
        if only_out:
            v = v[v["censored"]]
        st.dataframe(nice(v), hide_index=True, width="stretch", height=430,
                     column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")})
    sp = RAW / "spot_counts_TEMPLATE.csv"
    if sp.exists():
        spd = pd.read_csv(sp, dtype=str, keep_default_na=False)
        filled = int((spd["counted_sold"].str.strip() != "").sum())
        st.caption(f"👀 Real spot counts entered: {filled} of {len(spd)} rows "
                   f"(fill `data/raw/spot_counts_TEMPLATE.csv` from 2 days of real counting at the counter).")


# ============================================================================ PAGE 4: TECHNICAL
else:
    st.markdown('<div class="hero"><h1>Technical details</h1><p>For the mentor and project review: how the forecast '
                'model was chosen and how well it works.</p></div>', unsafe_allow_html=True)
    res = reports["results_table"]
    if res.empty:
        st.info("Run the setup first (run.bat → option 6).")
        st.stop()
    tabs = st.tabs(["📊 Model accuracy", "📈 Forecast vs reality", "⚖️ Shortage penalty test", "🔍 Surprising day",
                    "💵 Cost sheet", "🧾 Model card"])
    sel_name = res.loc[res["selected"], "model"].iloc[0]
    r_sel, r_base = res.set_index("model").loc[sel_name], res.set_index("model").loc["seasonal_rolling_baseline"]
    with tabs[0]:
        c1, c2, c3 = st.columns(3)
        big(c1, "Average error, this model", f"{r_sel['MAE_vs_true']:.1f} portions",
            f"simple average: {r_base['MAE_vs_true']:.1f}", win=True)
        big(c2, "80% range contained the real demand", f"{r_sel['coverage80_vs_true']:.0%}", "should be about 80%")
        big(c3, "Model used", {"glm_censoring_aware": "Poisson GLM", "hgb_censoring_aware": "Boosted trees"}.get(sel_name, sel_name),
            "chosen on validation weeks, sold-out aware")
        show = res[["model", "selected", "censored_NLL_validation", "censored_NLL_holdout", "MAE_vs_true",
                    "WAPE_vs_true", "bias_vs_true", "coverage80_vs_true", "pinball_at_CR_vs_true",
                    "MAE_vs_sold_uncensored"]]
        st.dataframe(show, hide_index=True, width="stretch",
                     column_config={c: st.column_config.NumberColumn(format="%.3f") for c in show.columns[2:]})
        bi = reports["by_item_errors"]
        fig = go.Figure()
        for col, nm, colr in [("MAE_baseline", "Simple average", AMBER), ("MAE_hgb_naive", "Trees, ignores sell-outs", SLATE),
                              ("MAE_hgb_aware", "Trees, sold-out aware", "#5EEAD4"), ("MAE_glm_aware", "GLM, sold-out aware", TEAL)]:
            fig.add_trace(go.Bar(x=[items[i]["name"] for i in bi["item_id"]], y=bi[col], name=nm, marker_color=colr))
        fig.update_layout(barmode="group", title="Average error by dish (portions, lower is better)")
        st.plotly_chart(style_fig(fig, 380))
        st.markdown("**Largest errors**")
        st.dataframe(reports["error_examples"], hide_index=True, width="stretch")
    with tabs[1]:
        c1, c2 = st.columns([2, 1])
        sel = names[c1.selectbox("Dish", list(names), index=list(names).index("Veg Biryani"))]
        show_truth = c2.toggle("Show real demand (practice data only)", value=True)
        h = led[(led["item_id"] == sel) & (led["day_type"] != "closure")]
        ho = reports["holdout"][reports["holdout"]["item_id"] == sel]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=h["service_date"], y=h["units_prepared"], name="Cooked",
                                 line=dict(color=SLATE, width=1, dash="dot")))
        fig.add_trace(go.Scatter(x=h["service_date"], y=h["units_sold"], name="Sold", line=dict(color="#334155", width=1.6)))
        cz = h[h["censored"]]
        fig.add_trace(go.Scatter(x=cz["service_date"], y=cz["units_sold"], name="Sold out", mode="markers",
                                 marker=dict(color=ROSE, size=8, symbol="x")))
        fig.add_trace(go.Scatter(x=pd.concat([ho["service_date"], ho["service_date"][::-1]]),
                                 y=pd.concat([ho["p90"], ho["p10"][::-1]]), fill="toself",
                                 fillcolor="rgba(15,118,110,.15)", line=dict(width=0), name="Likely range", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=ho["service_date"], y=ho["mu"], name="Forecast", line=dict(color=TEAL, width=2.4)))
        fig.add_trace(go.Scatter(x=ho["service_date"], y=ho["baseline_pred"], name="Simple average",
                                 line=dict(color=AMBER, width=1.6, dash="dash")))
        if show_truth:
            fig.add_trace(go.Scatter(x=ho["service_date"], y=ho["true_demand"], name="Real demand",
                                     mode="markers", marker=dict(color=VIOLET, size=6)))
        fig.update_layout(title="Last 4 weeks were hidden from the model, then forecast")
        st.plotly_chart(style_fig(fig, 460))
        st.caption("Red crosses: the dish sold out, so 'Sold' is lower than the real demand. "
                   "The forecast corrects for this.")
    with tabs[2]:
        st.caption("AT-03: how the recommended amount and the cost trade-off change with the shortage penalty.")
        s1, s2 = st.columns([1, 2])
        it = names[s1.selectbox("Dish", list(names), index=list(names).index("Samosa"), key="sweep")]
        ref = reports["holdout"][reports["holdout"]["item_id"] == it]
        mu_ref, k_ref = float(ref["mu"].median()), float(ref["k"].median())
        rows = []
        for m in [0, 0.5, 1, 1.5, 2, 3, 4, 6]:
            c = item_costs(cfg, it, m, shelf.get(it))
            q = safe_quantity(mu_ref, k_ref, c, 0, cap)
            rows.append({"penalty ×": m, "cook": q["prep"], "leftover ₹": q["exp_waste"] * c.overage,
                         "going-without ₹": q["exp_short"] * c.underage, "runs out": q["p_stockout"]})
        sw = pd.DataFrame(rows)
        s1.dataframe(sw[["penalty ×", "cook", "runs out"]], hide_index=True, width="stretch",
                     column_config={"runs out": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})
        fig = go.Figure()
        fig.add_trace(go.Bar(x=sw["penalty ×"], y=sw["leftover ₹"], name="Leftover cost", marker_color=AMBER))
        fig.add_trace(go.Bar(x=sw["penalty ×"], y=sw["going-without ₹"], name="Going-without cost", marker_color=ROSE))
        fig.add_trace(go.Scatter(x=sw["penalty ×"], y=sw["cook"], name="Portions to cook", yaxis="y2",
                                 mode="lines+markers", line=dict(color=TEAL, width=3)))
        fig.update_layout(barmode="stack", xaxis_title="shortage penalty ×", yaxis_title="expected ₹ per meal",
                          yaxis2=dict(title="portions", overlaying="y", side="right", showgrid=False))
        s2.plotly_chart(style_fig(fig, 360))
    with tabs[3]:
        sd = reports["surprising_days"].head(5)
        if len(sd):
            top = sd.iloc[0]
            st.markdown(f'<div class="warn">🔍 <b>{pd.Timestamp(top["service_date"]):%A %d %b} {top["meal_slot"]}</b>: '
                        f'{int(top["items_sold_out"])} of {int(top["items"])} dishes sold out (first at {top["earliest_sellout"]}). '
                        f'About {top["excess_units"]:.0f} more portions were wanted than the calendar, events and weather '
                        f'explain. Nothing in the data warned about it in advance.</div>', unsafe_allow_html=True)
        st.dataframe(sd, hide_index=True, width="stretch")
    with tabs[4]:
        st.dataframe(reports["cost_assumption_sheet"], hide_index=True, width="stretch")
        for k, v in cfg["cost_assumptions"].items():
            st.markdown(f"- **{k.replace('_', ' ').capitalize()}**: {v}")
    with tabs[5]:
        st.json(card)
        st.markdown("**Re-learn from records**: after fixing closed days, events or the config.")
        if st.button("🔁 Re-learn from records now"):
            from canteen.pipeline import run_experiment
            with st.spinner("Learning from the records... (about a minute)"):
                run_experiment(save=True, verbose=False)
            st.cache_data.clear()
            st.cache_resource.clear()
            st.success("Done. A new model version was saved.")
            st.rerun()
