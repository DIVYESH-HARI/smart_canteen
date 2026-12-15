# T1 — Use case, target and requirement traceability

**Project:** ML-05 Smart Canteen Food Waste Planner  |  **Team:** TEAM-ML05-A

## Use case (one page)

**Decision user.** The canteen manager, who decides each afternoon or early morning how many portions of each menu item the kitchen should prepare for the next service (breakfast, lunch, snacks).

**Today.** Quantities come from habit: roughly last week's sales plus a margin. Two things go wrong. Popular items sell out early, so students leave unserved. Cooked food is also thrown away at closing on slow days (exam weeks, holidays, rainy days). The log only records what was *sold*. On sold-out days that is the amount *prepared*, not the amount *wanted*, so habit-based planning keeps under-preparing the best sellers.

**With the planner.** For the next service the manager enters the date, day type, whether a campus event is on, and the weather. The planner returns, for each item:
- expected demand with an 80 % range;
- a recommended prep quantity that balances the cost of a wasted portion against the cost of a lost sale, within the kitchen's batch and shelf-life limits;
- the expected leftovers, expected unmet demand, chance of selling out and expected cost.

The manager can override any quantity. The planner shows the cost of the change, and the override is logged with a reason.

**Target / output definition.**
- *Target:* unconstrained next-service demand `D(item, date, slot)` in portions. It is observed exactly when the item did not sell out, and only as a lower bound (`D ≥ sold`) when it did.
- *Output:* prep quantity `Q = clip(F⁻¹(Cu/(Cu+Co)) − safe carry-over, 0, max_batch)`, plus the predictive interval and expected-cost figures.

**Exclusions.** No food-safety judgments (shelf life and batch limits are kitchen inputs). No menu design, pricing, purchasing or staff scheduling. No multi-day production plans. No personal data about students.

**Stakeholders.** Canteen manager (user), kitchen staff (execute the plan, record sales and leftovers), students (affected by stock-outs), college administration (food-waste targets and budget), and the mentor (approves the event calendar and cost assumptions).

## Requirement traceability

| Req | Implementation | Test(s) | Evidence |
|---|---|---|---|
| FR-01 | `canteen/ledger.py::reconcile` | `test_FR01_*` (3) | `data/processed/reconciled_ledger.csv`, Fig 3, dashboard → Ledger |
| FR-02 | `models.py::SeasonalRollingBaseline`, `CensoredDemandModel` (GLM, trees) | `test_FR02_*` (3) | `reports/results_table.csv`, Fig 4 |
| FR-03 | `policy.py::safe_quantity`; censoring flags + EM correction | `test_FR03_*` (2), `test_AT01_*` | `evidence/AT-01_*.md`, Fig 1 |
| FR-04 | `policy.py::simulate` (3 policies) | `test_FR04_*` | `reports/policy_simulation_summary.csv`, Fig 5 |
| FR-05 | `predict_dist` intervals; dashboard override + `evaluate_quantity` | `test_FR05_*` (2) | dashboard → Prep plan, `data/manager_overrides.csv` |
| NFR-01 | `max_batch` cap, shelf-life-aware carry-over | `test_NFR01_*` (2) | AT-02 evidence (cap warning) |
| NFR-02 | `config/team_config.json › cost_assumptions`, cost sheet | `test_NFR02_*` | `reports/cost_assumption_sheet.csv`, simulator scope note |
| NFR-03 | `ledger.py::apply_closures`, `suggest_closures`, dashboard editor | `test_NFR03_*` | dashboard → Ledger → Closures |
| AT-01 | censoring-aware training | `test_AT01_*` | `evidence/AT-01_sellout_censoring.md` |
| AT-02 | `event_flag` from calendar | `test_AT02_*` | `evidence/AT-02_event_cancelled.md` |
| AT-03 | penalty multiplier | `test_AT03_*` (2) | `evidence/AT-03_penalty_change.md` |
| Team constraint | `pipeline.py::detect_surprising_days` | `test_unique_constraint_*` | `reports/surprising_days.csv` |
| T6 | `cli.py`, `app.py`, saved model + card | `test_T6_*` (3) | `models/model_card.json` |
