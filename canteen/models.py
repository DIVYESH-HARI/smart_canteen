"""FR-02 baseline + candidate demand models, FR-03 censoring-aware training, FR-05 uncertainty.

Models
------
* ``SeasonalRollingBaseline`` - mean of the last 4 observed sales for the same item and
  weekday (classic canteen rule of thumb). It treats sales as demand, so it is biased low
  whenever an item sold out.
* ``CensoredDemandModel(kind="glm")`` - Poisson GLM on one-hot calendar/event/weather features.
* ``CensoredDemandModel(kind="hgb")`` - gradient-boosted trees with Poisson loss.

Both candidate models are trained with an EM-style censoring correction: on sold-out rows,
the target is replaced by E[D | D >= sold] under a negative-binomial predictive distribution,
combined with a sell-out-time rate estimate when the time was logged. Uncertainty is the
same negative-binomial distribution with a per-item dispersion estimated from uncensored rows.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import PoissonRegressor
from sklearn.model_selection import KFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CAT = ["item_id", "meal_slot", "dow", "day_type", "price_band"]
NUM = ["event_flag", "rain_flag", "temp_c", "week_idx", "recent_sales", "recent_censored"]
DAY_TYPES_MODEL = ["regular", "weekend", "exam", "holiday"]


# --------------------------------------------------------------------------- features
def add_features(df: pd.DataFrame, history: pd.DataFrame, start_date) -> pd.DataFrame:
    """Calendar features plus leakage-safe recent-level features.

    ``recent_sales`` / ``recent_censored`` only use ``history`` rows strictly before each
    row's service_date (so a row never sees its own outcome).
    """
    out = df.copy()
    out["dow"] = out["service_date"].dt.dayofweek.astype(str)
    out["week_idx"] = (out["service_date"] - pd.Timestamp(start_date)).dt.days / 7.0
    out["meal_slot"] = out["meal_slot"].astype(str)
    h = history[history["day_type"] != "closure"][["service_date", "item_id", "units_sold", "censored"]]
    h = h.sort_values("service_date")
    rec_s, rec_c = [], []
    by_item = {k: g for k, g in h.groupby("item_id")}
    for d, item in zip(out["service_date"], out["item_id"]):
        g = by_item.get(item)
        if g is None:
            rec_s.append(np.nan); rec_c.append(0.0); continue
        prev = g[g["service_date"] < d].tail(12)
        rec_s.append(prev["units_sold"].mean() if len(prev) else np.nan)
        rec_c.append(prev["censored"].mean() if len(prev) else 0.0)
    out["recent_sales"] = rec_s
    out["recent_censored"] = rec_c
    out["recent_sales"] = out["recent_sales"].fillna(out.groupby("item_id")["units_sold"].transform("mean")
                                                     if "units_sold" in out else 0).fillna(0)
    out["temp_c"] = out["temp_c"].fillna(30.0)
    return out


# --------------------------------------------------------------------------- NB helpers
def nb_params(mu, k):
    mu = np.maximum(np.asarray(mu, float), 1e-6)
    k = np.asarray(k, float)
    return k, k / (k + mu)                       # scipy nbinom(n, p)


def nb_quantile(mu, k, q):
    n, p = nb_params(mu, k)
    return stats.nbinom.ppf(q, n, p)


def nb_conditional_mean_above(mu: float, k: float, s: int) -> float:
    """E[D | D >= s] for D ~ NB(mean mu, dispersion k)."""
    n, p = nb_params(mu, k)
    if s <= 0:
        return float(mu)
    d = np.arange(0, s)
    pmf = stats.nbinom.pmf(d, n, p)
    tail = 1.0 - pmf.sum()
    if tail < 1e-9:
        return float(s)
    return float(max(s, (mu - (d * pmf).sum()) / tail))


def expected_outcomes(mu, k, Q):
    """Expected waste, shortage and stock-out probability for prep quantity Q."""
    n, p = nb_params(mu, k)
    hi = int(max(Q, stats.nbinom.ppf(0.9999, n, p))) + 1
    d = np.arange(0, hi + 1)
    pmf = stats.nbinom.pmf(d, n, p)
    pmf = pmf / pmf.sum()
    waste = float((np.maximum(Q - d, 0) * pmf).sum())
    short = float((np.maximum(d - Q, 0) * pmf).sum())
    p_out = float(pmf[d > Q].sum())
    return {"exp_waste": waste, "exp_short": short, "p_stockout": p_out,
            "exp_sold": float((np.minimum(d, Q) * pmf).sum())}


# --------------------------------------------------------------------------- baseline
class SeasonalRollingBaseline:
    name = "seasonal_rolling_baseline"

    def __init__(self, window: int = 4):
        self.window = window

    def fit(self, history: pd.DataFrame):
        self.history = history[(history["day_type"] != "closure") & history["train_ok"]].copy()
        self.history["dow"] = self.history["service_date"].dt.dayofweek
        return self

    def update_history(self, history: pd.DataFrame):
        return self.fit(history)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        h = self.history
        preds = []
        for d, item in zip(df["service_date"], df["item_id"]):
            g = h[(h["item_id"] == item) & (h["service_date"] < d)]
            same = g[g["dow"] == d.dayofweek].tail(self.window)
            src = same if len(same) >= 2 else g.tail(self.window)
            preds.append(src["units_sold"].mean() if len(src) else 0.0)
        return np.asarray(preds, float)


# --------------------------------------------------------------------------- candidates
def _interactions(X: pd.DataFrame) -> pd.DataFrame:
    """Item-specific effects for the GLM (trees learn these on their own)."""
    X = X.copy()
    for c in ["event_flag", "rain_flag"]:
        X[c + "_x_item"] = X["item_id"] + "_" + X[c].astype(int).astype(str)
    X["daytype_x_item"] = X["item_id"] + "_" + X["day_type"]
    return X


class CensoredDemandModel:
    def __init__(self, kind: str = "hgb", censoring_aware: bool = True, n_iter: int = 6,
                 use_sellout_time: bool = True, time_weight: float = 0.75, seed: int = 2026):
        self.kind = kind
        self.censoring_aware = censoring_aware
        self.n_iter = n_iter
        self.use_sellout_time = use_sellout_time
        self.time_weight = time_weight
        self.seed = seed
        self.name = f"{kind}_{'censoring_aware' if censoring_aware else 'naive_sales'}"

    # columns actually fed to the estimator
    def _X(self, df):
        X = df[CAT + NUM].copy()
        if self.kind == "glm":
            X = _interactions(X)
        return X

    def _cats(self):
        return CAT + (["event_flag_x_item", "rain_flag_x_item", "daytype_x_item"] if self.kind == "glm" else [])

    def fit(self, train: pd.DataFrame):
        tr = train[(train["day_type"] != "closure") & train["train_ok"]].copy()
        X = self._X(tr)
        cats = self._cats()
        est = self._build(cats)
        y_obs = tr["units_sold"].to_numpy(float)
        cens = tr["censored"].to_numpy(bool)
        y = y_obs.copy()
        time_est = np.full(len(tr), np.nan)
        if self.use_sellout_time:
            frac = tr["sellout_frac"].to_numpy(float)
            ok = cens & ~np.isnan(frac)
            time_est[ok] = np.minimum(y_obs[ok] / frac[ok], 2.5 * y_obs[ok])
        if self.censoring_aware:
            y[cens] = np.where(np.isnan(time_est[cens]), y_obs[cens] * 1.15, time_est[cens])
        self.k_item = {it: 25.0 for it in tr["item_id"].unique()}
        iters = self.n_iter if self.censoring_aware else 1
        # Out-of-fold predictions (5 contiguous time blocks) drive the E-step and the
        # dispersion estimate: in-sample tree predictions would hug the data and make the
        # demand distribution look far narrower than it is.
        folds = KFold(n_splits=5, shuffle=False)
        for _ in range(iters):
            mu = np.maximum(cross_val_predict(self._build(cats), X, y, cv=folds), 0.5)
            self._estimate_dispersion(tr, mu, cens)
            if not self.censoring_aware:
                break
            k = tr["item_id"].map(self.k_item).to_numpy(float)
            em = np.array([nb_conditional_mean_above(m, kk, int(s))
                           for m, kk, s in zip(mu[cens], k[cens], y_obs[cens])])
            te = time_est[cens]
            y_new = np.where(np.isnan(te), em, (1 - self.time_weight) * em + self.time_weight * np.maximum(te, y_obs[cens]))
            y[cens] = y_new
        est.fit(X, y)
        self.oof_mu_ = mu
        self.est = est
        tr["demand_estimate"] = y
        self.train_frame_ = tr
        return self

    def _build(self, cats):
        if self.kind == "hgb":
            pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cats)],
                                    remainder="passthrough")
            return make_pipeline(pre, HistGradientBoostingRegressor(
                loss="poisson", max_iter=350, learning_rate=0.05, max_leaf_nodes=15,
                min_samples_leaf=8, l2_regularization=1.0, random_state=self.seed))
        pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cats),
                                 ("num", StandardScaler(), NUM)])
        return make_pipeline(pre, PoissonRegressor(alpha=1e-3, max_iter=3000))

    def _estimate_dispersion(self, tr, mu, cens):
        """Censored maximum likelihood for the NB dispersion k, per item.

        Uncensored rows contribute log P(D = sold); sold-out rows contribute
        log P(D >= sold) (Tobit-style). Using only uncensored rows would understate the
        spread, because those are exactly the low-demand days.
        """
        from scipy.optimize import minimize_scalar
        items = tr["item_id"].to_numpy()
        y_all = tr["units_sold"].to_numpy(float)
        for it in np.unique(items):
            m = items == it
            if m.sum() < 10:
                continue
            y, mm, c = y_all[m], np.maximum(mu[m], 0.5), cens[m]

            def nll(logk):
                k = np.exp(logk)
                n, p = k, k / (k + mm)
                ll_u = stats.nbinom.logpmf(y[~c], n, p[~c]) if (~c).any() else 0.0
                ll_c = stats.nbinom.logsf(y[c] - 1, n, p[c]) if c.any() else 0.0
                return -(np.sum(ll_u) + np.sum(ll_c))

            res = minimize_scalar(nll, bounds=(np.log(2.0), np.log(500.0)), method="bounded")
            self.k_item[it] = float(np.exp(res.x))

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.maximum(self.est.predict(self._X(df)), 0.0)

    def predict_dist(self, df: pd.DataFrame) -> pd.DataFrame:
        mu = self.predict(df)
        k = df["item_id"].map(self.k_item).fillna(25.0).to_numpy(float)
        return pd.DataFrame({"mu": mu, "k": k,
                             "p10": nb_quantile(mu, k, 0.10), "p50": nb_quantile(mu, k, 0.50),
                             "p90": nb_quantile(mu, k, 0.90)}, index=df.index)


# --------------------------------------------------------------------------- metrics
def censored_nll(df: pd.DataFrame, mu, k) -> float:
    """Mean negative log-likelihood that respects censoring (usable on real logs).

    Uncensored rows score log P(D = sold); sold-out rows score log P(D >= sold).
    Lower is better. Unlike MAE on sales, it does not reward forecasting the prep ceiling.
    """
    n, p = nb_params(mu, k)
    y = df["units_sold"].to_numpy(float)
    c = df["censored"].to_numpy(bool)
    ll = np.where(c, stats.nbinom.logsf(y - 1, n, p), stats.nbinom.logpmf(y, n, p))
    return float(-np.mean(ll))


def pinball(y, q_pred, q):
    d = np.asarray(y, float) - np.asarray(q_pred, float)
    return float(np.mean(np.maximum(q * d, (q - 1) * d)))


def score(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, float)
    y_pred = np.asarray(y_pred, float)
    err = y_pred - y_true
    return {"MAE": float(np.mean(np.abs(err))),
            "WAPE": float(np.sum(np.abs(err)) / max(np.sum(y_true), 1)),
            "bias": float(np.mean(err)),
            "RMSE": float(np.sqrt(np.mean(err ** 2)))}


