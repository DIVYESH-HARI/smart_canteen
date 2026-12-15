# AT-01 — A best-selling item sells out early

Generated 2026-12-12 19:15 · model v20261212-190629 · raw sha 6b2ee3e0748b

**Condition.** Best seller by total sales: **Samosa** (`samosa`). It sold out on
**38 of 95** open services (40%); median sell-out time
**18:03**
against a slot close of 18:30.

**Expected.** The model cannot assume observed sales equal unconstrained demand.

**Observed.**
- Every sold-out row is flagged `censored=True` in the reconciled ledger.
- In training, the target on sold-out rows is replaced by a demand estimate that is **always above sales**:
  mean sales on those rows 317.9 → mean demand estimate 389.0
  (min uplift 13.8 units).
- On sold-out holdout services the censoring-aware forecast averages **340.5**, versus
  325.8 sold, 266.5 for the same model trained on raw sales, and
  248.0 for the rolling baseline. Synthetic true demand averaged 423.2.

Sold-out holdout services:

| service_date | units_prepared | units_sold | sellout_time | naive_pred | baseline_pred | mu | p90 | true_demand |
|---|---|---|---|---|---|---|---|---|
| 2026-10-27 | 380 | 380 | 17:55 | 320.90 | 261.20 | 364.70 | 483.00 | 495 |
| 2026-10-28 | 400 | 400 | 18:16 | 276.60 | 336.80 | 299.40 | 397.00 | 439 |
| 2026-10-30 | 400 | 400 | 17:35 | 401.50 | 254.00 | 455.40 | 602.00 | 631 |
| 2026-11-07 | 172 | 172 | 17:34 | 133.70 | 148.50 | 172.30 | 229.00 | 274 |
| 2026-11-12 | 251 | 251 | 17:58 | 340.80 | 244.50 | 261.10 | 346.00 | 318 |
| 2026-11-13 | 394 | 394 | 17:41 | 334.90 | 308.20 | 316.30 | 419.00 | 581 |
| 2026-11-14 | 182 | 182 | 18:00 | 132.70 | 148.20 | 173.80 | 231.00 | 226 |
| 2026-11-16 | 358 | 358 | 18:04 | 291.50 | 240.00 | 495.40 | 655.00 | 433 |
| 2026-11-17 | 400 | 400 | 18:00 | 289.60 | 284.00 | 504.10 | 666.00 | 500 |
| 2026-11-18 | 400 | 400 | 17:50 | 252.80 | 304.20 | 401.70 | 531.00 | 543 |
| 2026-11-19 | 273 | 273 | 18:01 | 309.20 | 217.80 | 431.40 | 571.00 | 337 |
| 2026-11-20 | 400 | 400 | 18:21 | 247.80 | 324.80 | 315.30 | 418.00 | 423 |
| 2026-11-21 | 225 | 225 | 17:52 | 132.60 | 152.00 | 235.80 | 313.00 | 301 |

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT01_*`).
