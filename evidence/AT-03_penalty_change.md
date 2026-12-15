# AT-03 — Mentor changes the shortage penalty

Generated 2026-12-12 19:15 · model v20261212-190629 · raw sha 6b2ee3e0748b

**Condition.** The goodwill part of the lost-sale cost is multiplied by 0.5, 1, 2 and 3 (dashboard sidebar
slider, or `python cli.py recommend --penalty 2`).

**Expected.** Show the impact on quantity and on the expected cost trade-off.

**Observed — single typical holdout service** (median forecast for each item):

| item | penalty × | Cu ₹ | Co ₹ | quantile | prep | exp leftover | exp unmet | sell-out chance | exp waste ₹ | exp lost ₹ |
|---|---|---|---|---|---|---|---|---|---|---|
| Samosa | 0.50 | 15.50 | 8 | 0.66 | 333 | 45.33 | 19.64 | 0.34 | 362.61 | 304.39 |
| Samosa | 1.00 | 18.00 | 8 | 0.69 | 340 | 50.05 | 17.36 | 0.31 | 400.41 | 312.53 |
| Samosa | 2.00 | 23.00 | 8 | 0.74 | 352 | 58.64 | 13.95 | 0.26 | 469.13 | 320.91 |
| Samosa | 3.00 | 28.00 | 8 | 0.78 | 362 | 66.23 | 11.55 | 0.22 | 529.87 | 323.27 |
| Veg Biryani | 0.50 | 58.00 | 46 | 0.56 | 272 | 26.95 | 22.56 | 0.44 | 1,239.79 | 1,308.23 |
| Veg Biryani | 1.00 | 68.00 | 46 | 0.60 | 278 | 30.41 | 20.01 | 0.40 | 1,398.83 | 1,360.90 |
| Veg Biryani | 2.00 | 88.00 | 46 | 0.66 | 289 | 37.31 | 15.92 | 0.34 | 1,716.39 | 1,400.66 |
| Veg Biryani | 3.00 | 108.00 | 46 | 0.70 | 297 | 42.76 | 13.37 | 0.29 | 1,967.18 | 1,443.80 |
| Curd Rice | 0.50 | 27.00 | 19 | 0.59 | 132 | 14.80 | 10.20 | 0.41 | 281.16 | 275.39 |
| Curd Rice | 1.00 | 30.00 | 19 | 0.61 | 134 | 16.00 | 9.40 | 0.38 | 303.97 | 282.01 |
| Curd Rice | 2.00 | 36.00 | 19 | 0.65 | 138 | 18.54 | 7.94 | 0.34 | 352.30 | 285.99 |
| Curd Rice | 3.00 | 42.00 | 19 | 0.69 | 141 | 20.57 | 6.97 | 0.30 | 390.83 | 292.81 |

A higher penalty raises the critical ratio Cu/(Cu+Co), so the target quantile and the prep quantity go up.
Expected leftovers rise and expected unmet demand falls.

**Observed — whole 4-week holdout, ML newsvendor policy:**

| penalty × | prepared | waste units | lost units | waste ₹ | lost-sales ₹ | stock-out rate |
|---|---|---|---|---|---|---|
| 0.50 | 37,037.00 | 3,857.00 | 3,174.00 | 73,124.00 | 96,585.50 | 0.35 |
| 1.00 | 37,625.00 | 4,211.00 | 2,943.00 | 80,629.00 | 102,232.00 | 0.32 |
| 2.00 | 38,580.00 | 4,827.00 | 2,609.00 | 93,753.00 | 112,920.00 | 0.30 |
| 3.00 | 39,313.00 | 5,311.00 | 2,364.00 | 103,736.00 | 122,237.00 | 0.27 |

Lost units fall and waste units rise as the penalty goes up. This is the trade-off the manager is choosing (CP-4).

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT03_*`).
