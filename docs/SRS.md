# Software Requirements Specification

## Smart Canteen Food Waste Planner

**Project Code:** ML-05  |  **Focus:** Demand Forecast + Decision Analytics
**Level:** Advanced beginner  |  **Duration:** 4 weeks  |  **Submission:** Working prototype + evidence-based report

---

## 01 | Problem Statement

How much of each menu item should a campus canteen prepare to reduce waste without causing frequent stock-outs?

## 02 | Project Description

Demand changes across exam schedules, weather, events and menu popularity. A canteen manager can tolerate limited stock-outs but cannot overproduce expensive perishable items.

## 03 | Project Objectives

At the end of this project, the student team must demonstrate the following measurable outcomes:

- **FR-01.** Check prepared = sold + leftover when no other disposal is documented.
- **FR-02.** Build a seasonal/rolling baseline and candidate demand model.
- **FR-03.** Estimate safe quantity rules and document stock-out censoring.
- **FR-04.** Simulate waste cost and lost-sales cost under three policies.
- **FR-05.** Present per-item uncertainty and a manager override feature.

## 04 | Scope and Exclusions

Forecast next-service item demand and recommend prep quantities under unit cost, shelf-life and shortage penalty assumptions. No automated food-safety judgments.

### Student Assignment Register

| Team / Student ID | Mentor Assigned | Data / Variant |
|---|---|---|
| &nbsp; | &nbsp; | &nbsp; |

---

## 05 | Dataset & Data Sources

**Minimum schema / fields:** service_date, meal_slot, item_id, units_prepared, units_sold, leftover_units, price_band, event_flag, day_type; track censoring when stock-outs hide true demand.

**Allowed dataset source:** Canteen-approved manual daily log over 4+ weeks, or transparent synthetic demand plus 2 days of observed spot counts.

All functional requirements must be demonstrated with evidence, test logs, and a requirement-to-test mapping.

## 06 | Functional Requirements

| ID | Required System Behaviour |
|---|---|
| FR-01 | Check prepared = sold + leftover when no other disposal is documented. |
| FR-02 | Build a seasonal/rolling baseline and candidate demand model. |
| FR-03 | Estimate safe quantity rules and document stock-out censoring. |
| FR-04 | Simulate waste cost and lost-sales cost under three policies. |
| FR-05 | Present per-item uncertainty and a manager override feature. |

## 07 | Non-Functional Requirements

| ID | Quality / Safety Requirement |
|---|---|
| NFR-01 | Never optimize costs by ignoring food-safety or stock-life constraints. |
| NFR-02 | Every savings estimate must declare costs, assumptions and time horizon. |
| NFR-03 | Allow manual correction of unusual closure days. |

## 08 | Unique Team Constraint

Different item sets and distinct cost matrices for each student/team; observe and document one genuinely surprising demand day.

The mentor will define a team-specific input variation and holdout sample. The final evaluation will include data or scenarios not supplied in an online tutorial.

---

## 09 | Required Student Tasks

| Task | Work to Complete |
|---|---|
| T1 / Definition | Write a one-page use-case, target/output definition, decision user, exclusions and a requirement traceability table. |
| T2 / Data acquisition | Gather permitted data, record exact source/licensing, fix schema inconsistencies, and keep unchanged raw records. |
| T3 / EDA and validity | Document missing values, distributions, outliers, grouping, time ordering and target/feature leakage risks. |
| T4 / Baseline and modelling | Implement a simple baseline plus suitable ML alternatives, with a reproducible split and logged experiment settings. |
| T5 / Verification | Run the listed acceptance tests, inspect errors by data subset, and justify the metric and any prediction uncertainty. |
| T6 / Prototype | Build a small, reliable user interface or CLI with valid inputs/outputs, graceful error handling and saved model version. |
| T7 / Review-ready evidence | Maintain an experiment journal, repo history, source attribution, AI-usage disclosure, setup README and final report. |

## 10 | Acceptance Test Cases

Students must test these specific conditions and attach screenshots/logs showing the actual outcome.

| Case | Instructor / Input Condition | Expected Evidence |
|---|---|---|
| AT-01 | A best-selling item sells out early | Model cannot assume observed sales equal unconstrained demand. |
| AT-02 | One planned event is cancelled | New prep advice responds to the changed event feature. |
| AT-03 | Mentor changes shortage penalty | Show impact on quantity and expected cost trade-off. |

**Submission Rule:** Show the result of your own data partition and model. A copied notebook, generic dataset result, or UI screenshot without repeatable validation does not satisfy these tests.

---

## 11 | Mentor Checkpoints

Each checkpoint requires proof and mentor feedback before proceeding. Changes must be documented in the experiment log.

| Review | Checkpoint / Evidence to Present |
|---|---|
| CP-1 | Verify inventory reconciliation and identify censored days. |
| CP-2 | Approve event calendar and prohibit fabricated observed sales. |
| CP-3 | Check baseline, forecast intervals and by-item errors. |
| CP-4 | Have students defend waste-vs-stock-out penalty choices. |
| CP-5 | Vary perishability or penalty during the live demonstration. |

## 12 | Final Report Format (Mandatory)

| Section | What to Include |
|---|---|
| 1. Cover & abstract | Project code/title, student/team IDs, mentor, 150-200 word abstract. |
| 2. Problem & objectives | Local problem context, measurable outcomes, scope, exclusions, stakeholders. |
| 3. Literature & sources | Minimum 3 relevant references plus dataset license/permission statement. |
| 4. Data & EDA | Schema, cleaning log, missingness, statistics and 3 labelled visualizations. |
| 5. Design & methods | System architecture, train/test strategy, baseline and model rationale. |
| 6. Results & experiments | Metrics, baseline comparison, model table, 3 error examples, test logs. |
| 7. Safety & limitations | Privacy, data suitability, failures, confidence and known constraints. |
| 8. Conclusion & appendix | Practical findings, future improvements, source files, screenshots and repo link. |

## 13 | Required Submission Artifacts

Reconciled item ledger, baseline plots, holdout errors, scenario simulator, cost assumption sheet, manager-facing dashboard.

**Mandatory files:** SRS.pdf, final_report.pdf, README.md, requirements.txt / environment.yml, source code, data/source manifest, results table, acceptance-test evidence and a 3-5 minute demonstration.

## 14 | Final Review / Verification

| Student / Team | Mentor | Date |
|---|---|---|
| &nbsp; | &nbsp; | &nbsp; |

**Checkpoint approval:** CP-1 [ ]  CP-2 [ ]  CP-3 [ ]  CP-4 [ ]  CP-5 [ ]    **Revision required:** Yes [ ]  No [ ]

AI tools may assist learning, but the student must be able to reproduce all code, explain design choices, and complete a fair mentor-supplied live variation.
