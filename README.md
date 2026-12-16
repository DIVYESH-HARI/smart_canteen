# Smart Canteen Food Waste Planner (ML-05)

Forecasts next-service demand for each canteen menu item, corrects for stock-outs that hide true demand, and recommends prep quantities that balance food waste against lost sales. It includes a manager dashboard, a CLI and a requirement-mapped test suite.

## One-click (Windows)

Double-click **`run.bat`**. A menu opens; press Enter to launch the dashboard. If anything is missing, it installs the packages, generates the data and trains the model first. Option 6 runs the full setup: install, data, train, tests, evidence and dashboard.

## Share a link from your own PC

In `run.bat`, **option 1** prints two links: one for this computer and one for phones or laptops on the **same Wi-Fi**. **Option 2** also creates a temporary **public link** (`https://….trycloudflare.com`) that anyone on the internet can open while the window stays open. It uses Cloudflare's free `cloudflared` tool; the first time, `run.bat` offers to install it with `winget`.

## Deploy online (free): Render

The repo includes `render.yaml`, which holds every setting Render needs.

1. Push this folder to GitHub, including `render.yaml`, `.python-version`, `models/` and `reports/`.
2. Go to https://render.com and sign in with GitHub.
3. Click **New +** → **Blueprint**, pick the `smart_canteen` repository, then click **Apply**.
4. Wait for the first build (about 3–5 minutes). Your link is `https://smart-canteen-xxxx.onrender.com`.

If you'd rather fill in the settings yourself (**New +** → **Web Service**):

| Setting | Value |
|---|---|
| Runtime | Python 3 |
| Build command | `pip install -r requirements.txt` |
| Start command | `streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true` |
| Instance type | Free |
| Environment variable | `PYTHON_VERSION` = `3.13.7` |
| Health check path | `/_stcore/health` |

Good to know about the free plan:
- **It sleeps after 15 minutes with no visitors.** The next visit takes about 1 minute to wake it, so open the link a few minutes before you present.
- **Changes made in the app (closed days, events) are lost when the service restarts or redeploys.** To keep a change, edit the CSV in `data/` and push it.
- **Every push to `main` redeploys automatically.**

## Deploy online (free): Streamlit Community Cloud

1. Go to https://share.streamlit.io and sign in with GitHub.
2. Click **Create app**, then **Deploy a public app from GitHub**.
3. Repository `DIVYESH-HARI/smart_canteen`, branch `main`, main file `app.py`.
4. Open **Advanced settings** and choose Python **3.12** or **3.13**. Then click **Deploy**.

The first start takes a few minutes while the packages install. If the saved model can't be loaded, the app rebuilds it automatically (about 1 minute).

> **Not Vercel / Netlify.** Those hosts only run short serverless functions. A Streamlit app needs a server that stays running, so use Streamlit Community Cloud, Render, Railway or Hugging Face Spaces.

## Quick start (Windows / macOS / Linux, Python 3.11+)

```
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python cli.py generate            # transparent synthetic dataset  -> data/
python cli.py train               # ledger, models, metrics, simulation, figures -> reports/, models/
python -m pytest -v               # 26 requirement / acceptance tests
python tools/acceptance_evidence.py   # evidence/AT-01..03 markdown
streamlit run app.py              # dashboard at http://localhost:8501
```

Rebuild the PDFs:

```
python tools/md2pdf.py docs/SRS.md SRS.pdf "ML-05 | SRS"
python tools/md2pdf.py docs/final_report.md final_report.pdf "ML-05 | Final report"
```

## CLI examples

```
python cli.py recommend --date 2026-11-25                       # uses the event calendar
python cli.py recommend --date 2026-11-25 --no-event            # AT-02: event cancelled
python cli.py recommend --date 2026-11-24 --penalty 2 --rain 1  # AT-03 / CP-5
python cli.py recommend --date 2026-11-24 --shelf-life veg_puff=1 --carry veg_puff=30
python cli.py simulate --penalty 1.5
```

Invalid input (a Sunday, a bad date, a negative penalty, a missing model) exits with code 2 and a clear message.

## Using the dashboard

The left menu has 4 pages. **Start with "Cooking plan".**

| Page | What you do there | Requirement |
|---|---|---|
| 🍳 **Cooking plan** | **Step 1:** pick the day, the kind of day, whether there's an event, and the weather. **Step 2:** read the cooking list, one card per dish ("Cook 285 portions", expected people, chance it runs out). **Step 3 (optional):** change a number and give a reason. The app shows what the change does, and you can save it or download the list. | FR-03, FR-05, NFR-01, AT-02 |
| 💰 **Savings** | Compares today's way, a simple average and this planner over the last 4 weeks: money, portions thrown away, students missed. | FR-04, NFR-02 |
| 📒 **Records** | Mark closed days, edit the events calendar, and see log entries that don't add up. | FR-01, NFR-03, CP-1/2 |
| 🔬 **Technical details** | For the mentor: model accuracy, forecast vs reality, the shortage-penalty test, the surprising day, the cost sheet, the model card and a "re-learn" button. | FR-02, AT-01, AT-03, CP-3 |

**⚙️ Settings** (bottom of the left menu): "How bad is it when a dish runs out?" (the shortage penalty), the maximum service level, and how many days each dish stays fresh. Every page uses these settings. They are the levers for the CP-5 live demo.

## Repository layout

```
canteen/        config.py  generate_data.py  ledger.py  models.py  policy.py  pipeline.py  plots.py
app.py          Streamlit dashboard          cli.py   command line
config/         team_config.json  - item set + cost matrix + shelf life + batch limits (team variant)
data/           raw/ (never edited), processed/, synthetic_truth/ (scoring only), event_calendar.csv,
                closures.csv, SOURCE_MANIFEST.md
models/         versioned joblib bundles + model_card.json
reports/        results tables, simulation, cost sheet, experiment_journal.md, figures/
evidence/       test_log.txt, junit_results.xml, AT-01..03 evidence
docs/           SRS.md, use_case.md (T1 + traceability), final_report.md
tests/          test_requirements.py (FR/NFR/AT mapping)
```

## Mentor live variation (CP-5)

- **Penalty / perishability:** use the sidebar sliders, or edit `config/team_config.json` (goodwill_penalty, shelf_life_days, max_batch, costs) and run `python cli.py train`.
- **New holdout or data:** replace `data/raw/canteen_daily_log_raw.csv` with a log in the same schema and run `python cli.py train`. The raw file is only read, never written.
- **Event changes:** edit the calendar in the dashboard or in `data/event_calendar.csv` (status `planned` / `cancelled`).

## Reproducibility

Fixed seed (2026) and a time-ordered split (last 4 weeks held out). Model selection uses the last 3 training weeks only. Every run appends its settings, metrics and raw-file hash to `reports/experiment_journal.md` and saves `models/demand_model_v<timestamp>.joblib`.

## Data and sources

Synthetic, generated by the team. See `data/SOURCE_MANIFEST.md`. The two days of real spot counts required by the SRS go in `data/raw/spot_counts_TEMPLATE.csv` and must come from real observation.
