# AT-02 — One planned event is cancelled

Generated 2026-12-12 19:15 · model v20261212-190629 · raw sha 6b2ee3e0748b

**Condition.** `2026-11-25` has the planned event **Placement pre-talk + open house** in `data/event_calendar.csv`. We re-run the
advice with that row's status set to `cancelled` (the same edit a manager makes in the dashboard's
calendar editor or with `python cli.py recommend --date 2026-11-25 --no-event`).

**Expected.** New prep advice responds to the changed event feature.

**Observed.** Total prep goes from **1914** to **1735** units; expected cost
goes from ₹20,591 to ₹8,548. The event-driven items
(biryani, paneer wrap, samosa, puff) drop the most.

| item | forecast (event) | prep (event) | forecast (cancelled) | prep (cancelled) | Δ prep |
|---|---|---|---|---|---|
| Idli Sambar | 182.40 | 193 | 212.40 | 224 | 31 |
| Masala Dosa | 128.90 | 138 | 143.80 | 153 | 15 |
| Ven Pongal | 101.30 | 109 | 89.70 | 97 | -12 |
| Veg Biryani | 489.20 | 320 | 310.30 | 320 | 0 |
| Lemon Rice | 170.20 | 182 | 160.70 | 172 | -10 |
| Curd Rice | 153.80 | 162 | 142.90 | 150 | -12 |
| Paneer Wrap | 216.40 | 160 | 115.10 | 119 | -41 |
| Samosa | 402.80 | 400 | 280.60 | 311 | -89 |
| Veg Puff | 302.30 | 250 | 178.00 | 189 | -61 |

Note: on the event day, biryani and paneer wrap hit the kitchen batch limit (`capped_by_batch=True`), so the
plan stops at the limit and the dashboard warns the manager (NFR-01).

**Result: PASS** (also asserted by `tests/test_requirements.py::test_AT02_*`).
