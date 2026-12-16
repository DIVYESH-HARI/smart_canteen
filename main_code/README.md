# Main code: what to show

## Run the whole project in one go

```
python main_code/main_code.py
```

It runs all 8 steps in about 10 seconds and prints each result. Nothing in `reports/` or `models/` is
changed. A saved copy of the output is in `main_code_output.txt`, in case you can't run it live.

| Step | What it shows | Key result |
|---|---|---|
| 1 | Raw kitchen log and the 9 dishes | 866 raw rows |
| 2 | Cleaning and record check | 864 rows, 7 mismatches, 280 sold-out rows (32.6%) |
| 3 | Time split and features | 648 train rows, 216 test rows, 11 features |
| 4 | Training with sold-out correction | spread k per dish; sold-out rows corrected upward |
| 5 | Test on 4 unseen weeks | MAE 45.0 → 33.8 (25% better), 82% range coverage |
| 6 | Newsvendor rule for Veg Biryani | CR = 68 / 114 = 0.596, forecast 280 → cook 291 |
| 7 | Replay of three cooking policies | ₹2,58,767 → ₹1,82,861, saving ₹75,906 (29%) |
| 8 | Tomorrow's cooking list | 1,595 portions for Mon 23 Nov 2026 |

## Where the main functions are (open these to show the code)

| What | File and line |
|---|---|
| Clean the log (names, dates, duplicates) | [canteen/ledger.py:25](../canteen/ledger.py#L25) `clean` |
| Record check + mark sold-out rows | [canteen/ledger.py:99](../canteen/ledger.py#L99) `reconcile` |
| Build the 11 features (no future data) | [canteen/models.py:34](../canteen/models.py#L34) `add_features` |
| Expected demand on a sold-out day, E[D ∣ D ≥ s] | [canteen/models.py:75](../canteen/models.py#L75) `nb_conditional_mean_above` |
| Expected waste / shortage for a quantity | [canteen/models.py:88](../canteen/models.py#L88) `expected_outcomes` |
| Baseline (last 4 same-weekday sales) | [canteen/models.py:103](../canteen/models.py#L103) `SeasonalRollingBaseline` |
| **Training loop with 6 rounds of correction** | [canteen/models.py:159](../canteen/models.py#L159) `CensoredDemandModel.fit` |
| Model pipelines (Poisson GLM, trees) | [canteen/models.py:198](../canteen/models.py#L198) `_build` |
| Spread k by censored maximum likelihood | [canteen/models.py:209](../canteen/models.py#L209) `_estimate_dispersion` |
| Choose GLM vs trees on validation weeks | [canteen/pipeline.py:41](../canteen/pipeline.py#L41) `select_model` |
| **Newsvendor cooking quantity** | [canteen/policy.py:30](../canteen/policy.py#L30) `safe_quantity` |
| Replay of three policies | [canteen/policy.py:51](../canteen/policy.py#L51) `simulate` |
| Surprising-day detector | [canteen/pipeline.py:172](../canteen/pipeline.py#L172) `detect_surprising_days` |
| Next-day cooking list | [canteen/pipeline.py:208](../canteen/pipeline.py#L208) `recommend` |
| Dashboard | [app.py](../app.py) |

**If you only have 2 minutes:** show `CensoredDemandModel.fit` (how the model learns around sold-out
days), then `safe_quantity` (how a forecast becomes a number to cook), then run `main_code.py`.
