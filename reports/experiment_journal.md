# Experiment journal

Appended automatically by `python -m canteen.pipeline`.

## Run 20261212-190031

- raw log sha256[:12]: `6b2ee3e0748b`; seed 2026; holdout from 2026-10-25 (4 weeks)
- ledger: {'ok': 820, 'ok_documented_disposal': 26, 'mismatch_undocumented': 7, 'closure': 6, 'unverifiable_missing_leftover': 5}; censored rows 280
- seasonal_rolling_baseline: MAE_vs_true=44.999, WAPE_vs_true=0.268, bias_vs_true=-26.052, coverage80_vs_true=0.347, MAE_vs_sold_uncensored=23.909
- glm_censoring_aware: MAE_vs_true=33.465, WAPE_vs_true=0.199, bias_vs_true=0.591, coverage80_vs_true=0.718, MAE_vs_sold_uncensored=25.729
- hgb_naive_sales: MAE_vs_true=39.422, WAPE_vs_true=0.234, bias_vs_true=-23.007, coverage80_vs_true=0.361, MAE_vs_sold_uncensored=21.652
- hgb_censoring_aware: MAE_vs_true=37.809, WAPE_vs_true=0.225, bias_vs_true=-16.262, coverage80_vs_true=0.398, MAE_vs_sold_uncensored=23.994
- policy total cost (holdout): status_quo=258767, rolling_buffer=260186, ml_newsvendor=218082

## Run 20261212-190107

- raw log sha256[:12]: `6b2ee3e0748b`; seed 2026; holdout from 2026-10-25 (4 weeks)
- ledger: {'ok': 820, 'ok_documented_disposal': 26, 'mismatch_undocumented': 7, 'closure': 6, 'unverifiable_missing_leftover': 5}; censored rows 280
- seasonal_rolling_baseline: MAE_vs_true=44.999, WAPE_vs_true=0.268, bias_vs_true=-26.052, coverage80_vs_true=0.352, MAE_vs_sold_uncensored=23.909
- glm_censoring_aware: MAE_vs_true=33.583, WAPE_vs_true=0.200, bias_vs_true=0.792, coverage80_vs_true=0.755, MAE_vs_sold_uncensored=25.885
- hgb_naive_sales: MAE_vs_true=39.422, WAPE_vs_true=0.234, bias_vs_true=-23.007, coverage80_vs_true=0.403, MAE_vs_sold_uncensored=21.652
- hgb_censoring_aware: MAE_vs_true=37.494, WAPE_vs_true=0.223, bias_vs_true=-16.623, coverage80_vs_true=0.468, MAE_vs_sold_uncensored=24.007
- policy total cost (holdout): status_quo=258767, rolling_buffer=260186, ml_newsvendor=219672

## Run 20261212-190408

- raw log sha256[:12]: `6b2ee3e0748b`; seed 2026; holdout from 2026-10-25 (4 weeks)
- ledger: {'ok': 820, 'ok_documented_disposal': 26, 'mismatch_undocumented': 7, 'closure': 6, 'unverifiable_missing_leftover': 5}; censored rows 280
- seasonal_rolling_baseline: MAE_vs_true=44.999, WAPE_vs_true=0.268, bias_vs_true=-26.052, coverage80_vs_true=0.755, MAE_vs_sold_uncensored=23.909
- glm_censoring_aware: MAE_vs_true=33.900, WAPE_vs_true=0.202, bias_vs_true=1.047, coverage80_vs_true=0.815, MAE_vs_sold_uncensored=25.975
- hgb_naive_sales: MAE_vs_true=39.422, WAPE_vs_true=0.234, bias_vs_true=-23.007, coverage80_vs_true=0.769, MAE_vs_sold_uncensored=21.652
- hgb_censoring_aware: MAE_vs_true=38.830, WAPE_vs_true=0.231, bias_vs_true=-18.425, coverage80_vs_true=0.801, MAE_vs_sold_uncensored=24.586
- policy total cost (holdout): status_quo=258767, rolling_buffer=260186, ml_newsvendor=221033

## Run 20261212-190514

- raw log sha256[:12]: `6b2ee3e0748b`; seed 2026; holdout from 2026-10-25 (4 weeks)
- ledger: {'ok': 820, 'ok_documented_disposal': 26, 'mismatch_undocumented': 7, 'closure': 6, 'unverifiable_missing_leftover': 5}; censored rows 280
- seasonal_rolling_baseline: MAE_vs_true=44.999, WAPE_vs_true=0.268, bias_vs_true=-26.052, coverage80_vs_true=0.755, MAE_vs_sold_uncensored=23.909
- glm_censoring_aware: MAE_vs_true=33.779, WAPE_vs_true=0.201, bias_vs_true=1.786, coverage80_vs_true=0.819, MAE_vs_sold_uncensored=26.378
- hgb_naive_sales: MAE_vs_true=39.422, WAPE_vs_true=0.234, bias_vs_true=-23.007, coverage80_vs_true=0.769, MAE_vs_sold_uncensored=21.652
- hgb_censoring_aware: MAE_vs_true=38.149, WAPE_vs_true=0.227, bias_vs_true=-18.258, coverage80_vs_true=0.810, MAE_vs_sold_uncensored=23.610
- policy total cost (holdout): status_quo=258767, rolling_buffer=260186, ml_newsvendor=210846

## Run 20261212-190629

- raw log sha256[:12]: `6b2ee3e0748b`; seed 2026; holdout from 2026-10-25 (4 weeks)
- ledger: {'ok': 820, 'ok_documented_disposal': 26, 'mismatch_undocumented': 7, 'closure': 6, 'unverifiable_missing_leftover': 5}; censored rows 280
- seasonal_rolling_baseline: MAE_vs_true=44.999, WAPE_vs_true=0.268, bias_vs_true=-26.052, coverage80_vs_true=0.653, MAE_vs_sold_uncensored=23.909
- glm_censoring_aware: MAE_vs_true=33.779, WAPE_vs_true=0.201, bias_vs_true=1.786, coverage80_vs_true=0.819, MAE_vs_sold_uncensored=26.378
- hgb_naive_sales: MAE_vs_true=39.422, WAPE_vs_true=0.234, bias_vs_true=-23.007, coverage80_vs_true=0.769, MAE_vs_sold_uncensored=21.652
- hgb_censoring_aware: MAE_vs_true=38.149, WAPE_vs_true=0.227, bias_vs_true=-18.258, coverage80_vs_true=0.810, MAE_vs_sold_uncensored=23.610
- policy total cost (holdout): status_quo=258767, rolling_buffer=260186, ml_newsvendor=182861
