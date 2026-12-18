# EV Charging Demand Forecasting (DBMS Project)

Database + machine learning integration: daily charging demand (kWh) is read from PostgreSQL with SQL,
three models are trained, and the forecasts are written back to PostgreSQL and shown on a Flask page.

Data: anonymised charging sessions of a real charging operator, Jan-Nov 2026 (not included in the repo).

## Screenshots
![Dashboard](docs/screenshots/dashboard.png)

## Flow
CSV -> PostgreSQL (Docker, `raw_sessions` -> normalised tables) -> `daily_demand` view -> `ml/train.py`
(naive baseline, Linear Regression, Random Forest) -> `model_runs` + `forecasts` tables;
the best model is refit on all days and the next 7 days go to `next_forecasts` -> Flask page.

## Run
```bash
cp .env.example .env            # set a password
# put sessions_clean.csv into ./data  (not in git)
docker compose up -d --build    # first start loads the CSV; app serves on :5050

python -m venv .venv && source .venv/bin/activate
pip install -r ml/requirements.txt
python ml/train.py              # trains, writes model_runs + forecasts + next_forecasts
python ml/index_benchmark.py    # index experiment on a 2.4M-row temp table
python ml/structure_benchmark.py # relational vs JSONB comparison
```
Open http://127.0.0.1:5050. The **Retrain models** button on the page runs the same training
(`POST /retrain`) and refreshes the results and the 7-day forecast.

The CSV is loaded only when the database volume is created. To reload from scratch, remove the
`pgdata` volume (`docker compose down -v`) and start again.

## Results
Test period 2026-10-01 to 2026-11-27 (58 days), trained on 245 days before it.

| Model | MAE (kWh) | RMSE (kWh) | MAPE (%) |
|---|---|---|---|
| Naive (same day last week) | 345.2 | 438.8 | 13.7 |
| Linear Regression | 319.9 | 420.3 | 11.9 |
| Random Forest | 319.1 | 405.9 | 12.3 |

Next 7 days (Random Forest refit on all days, recursive: each prediction feeds the next day's lags;
values can differ by a few kWh between scikit-learn versions):

| Date | Day | Predicted kWh |
|---|---|---|
| 2026-11-28 | Sat | 2,622 |
| 2026-11-29 | Sun | 2,627 |
| 2026-11-30 | Mon | 2,702 |
| 2026-12-01 | Tue | 2,701 |
| 2026-12-02 | Wed | 2,698 |
| 2026-12-03 | Thu | 2,589 |
| 2026-12-04 | Fri | 2,696 |

Index on `start_ts` (2.45M rows): one-week range 54.8 ms -> 0.2 ms (256x).
Relational vs JSONB (1.22M rows): daily kWh 93.8 ms vs 424.8 ms, storage 80 MB vs 183 MB.

## Files
- `sql/` schema and loader
- `ml/` training (`train.py`), index benchmark, relational vs JSONB benchmark
- `app/` Flask page, `POST /retrain`, and JSON endpoints `/api/forecasts?run_id=` and `/api/next`
- `docs/` architecture diagram (`architecture.png`, `architecture.svg`)
