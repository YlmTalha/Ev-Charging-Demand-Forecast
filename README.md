# EV Charging Demand Forecasting (DBMS Project)

Database + machine learning integration: daily charging demand (kWh) is read from PostgreSQL with SQL,
three models are trained, and the forecasts are written back to PostgreSQL and shown on a Flask page.

Data: anonymised charging sessions of a real charging operator, Jan-Nov 2026 (not included in the repo).

## Flow
CSV -> PostgreSQL (Docker, `raw_sessions` -> normalised tables) -> `daily_demand` view -> `ml/train.py`
(naive baseline, Linear Regression, Random Forest) -> `model_runs` + `forecasts` tables -> Flask page.

## Run
```bash
cp .env.example .env            # set a password
# put sessions_clean.csv into ./data  (not in git)
docker compose up -d --build    # first start loads the CSV; app serves on :5050

python -m venv .venv && source .venv/bin/activate
pip install -r ml/requirements.txt
python ml/train.py              # trains, writes model_runs + forecasts
python ml/index_benchmark.py    # index experiment on a 2.4M-row temp table
python ml/structure_benchmark.py # relational vs JSONB comparison
```
Open http://127.0.0.1:5050

The CSV is loaded only when the database volume is created. To reload from scratch, remove the
`pgdata` volume (`docker compose down -v`) and start again.

## Files
- `sql/` schema and loader, `ml/` training and index benchmark, `app/` Flask page, `docs/` architecture diagram.
