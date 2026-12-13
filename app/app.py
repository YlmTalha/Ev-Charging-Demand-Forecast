"""Flask page: shows model results and forecasts read back from PostgreSQL.

Run (project folder, Docker DB running, venv active):
    python app/app.py        ->  http://127.0.0.1:5050
"""
import base64
import io
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from flask import Flask, abort, jsonify, render_template_string, request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ml"))
from train import connect  # noqa: E402  (reuses .env based connection)

app = Flask(__name__)


def query(sql, params=()):
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def chart_png(rows, title):
    fig, ax = plt.subplots(figsize=(10, 3.8))
    days = [r["target_date"] for r in rows]
    ax.plot(days, [float(r["actual_demand"]) for r in rows], label="Actual", linewidth=1.6, color="#1f2937")
    ax.plot(days, [float(r["predicted_demand"]) for r in rows], label="Predicted",
            linewidth=1.6, color="#0f9d8a")
    ax.set_title(title, fontsize=11, loc="left")
    ax.set_ylabel("Daily demand (kWh)")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EV Charging Demand Forecast</title>
<style>
 body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f6f7f9;color:#1f2937}
 main{max-width:980px;margin:0 auto;padding:24px 16px 48px}
 h1{font-size:22px;margin:0 0 4px} p.sub{margin:0 0 20px;color:#6b7280;font-size:14px}
 .card{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:16px;margin-bottom:16px}
 table{border-collapse:collapse;width:100%;font-size:14px}
 th,td{text-align:left;padding:7px 10px;border-bottom:1px solid #eef0f3}
 th{color:#6b7280;font-weight:600} td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
 tr.sel{background:#ecfdf8} a{color:#0f766e;text-decoration:none} a:hover{text-decoration:underline}
 img{max-width:100%;height:auto} .best{color:#0f766e;font-weight:600}
</style></head><body><main>
<h1>EV Charging Demand Forecast</h1>
<p class="sub">Source: PostgreSQL (<code>model_runs</code>, <code>forecasts</code>, <code>daily_demand</code>) &middot;
 data: Şarj Mahal sessions, Jan–Nov 2026 (anonymised)</p>

<div class="card"><b>Model runs</b> (test period {{ test_range }}; lower is better)
<table><tr><th>Run</th><th>Model</th><th class="n">MAE (kWh)</th><th class="n">RMSE (kWh)</th><th class="n">MAPE %</th><th>Trained at</th></tr>
{% for r in runs %}<tr class="{{ 'sel' if r.run_id == sel else '' }}">
<td><a href="/?run_id={{ r.run_id }}">#{{ r.run_id }}</a></td><td>{{ r.model_name }}</td>
<td class="n {{ 'best' if r.run_id == best else '' }}">{{ '%.1f'|format(r.mae) }}</td>
<td class="n">{{ '%.1f'|format(r.rmse) }}</td><td class="n">{{ '%.1f'|format(r.mape) }}</td>
<td>{{ r.trained_at.strftime('%Y-%m-%d %H:%M') }}</td></tr>{% endfor %}</table></div>

{% if img %}<div class="card"><img src="data:image/png;base64,{{ img }}" alt="actual vs predicted"></div>
<div class="card"><b>Forecasts for run #{{ sel }}</b> (last 14 days of test period)
<table><tr><th>Date</th><th class="n">Predicted (kWh)</th><th class="n">Actual (kWh)</th><th class="n">Error</th></tr>
{% for f in last %}<tr><td>{{ f.target_date }}</td><td class="n">{{ '%.0f'|format(f.predicted_demand) }}</td>
<td class="n">{{ '%.0f'|format(f.actual_demand) }}</td>
<td class="n">{{ '%+.0f'|format(f.predicted_demand - f.actual_demand) }}</td></tr>{% endfor %}</table></div>
{% else %}<div class="card">No runs yet. Run <code>python ml/train.py</code> first.</div>{% endif %}
</main></body></html>"""


@app.route("/")
def index():
    runs = query("SELECT * FROM model_runs ORDER BY run_id DESC LIMIT 30")
    if not runs:
        return render_template_string(PAGE, runs=[], img=None, sel=None, best=None, last=[], test_range="-")
    sel = request.args.get("run_id", type=int) or runs[0]["run_id"]
    run = next((r for r in runs if r["run_id"] == sel), None)
    if run is None:
        abort(404)
    rows = query("SELECT target_date, predicted_demand, actual_demand FROM forecasts "
                 "WHERE run_id = %s ORDER BY target_date", (sel,))
    best = min(runs, key=lambda r: r["mae"])["run_id"]
    img = chart_png(rows, f"Run #{sel}: {run['model_name']} - actual vs predicted")
    test_range = f"{run['test_start']} to {run['test_end']}"
    return render_template_string(PAGE, runs=runs, img=img, sel=sel, best=best,
                                  last=rows[-14:][::-1], test_range=test_range)


@app.route("/api/forecasts")
def api_forecasts():
    run_id = request.args.get("run_id", type=int)
    if run_id is None:
        abort(400, "run_id is required")
    rows = query("SELECT target_date, predicted_demand, actual_demand FROM forecasts "
                 "WHERE run_id = %s ORDER BY target_date", (run_id,))
    return jsonify([{k: (str(v) if k == "target_date" else float(v)) for k, v in r.items()} for r in rows])


if __name__ == "__main__":
    # HOST/PORT can be overridden; Docker uses 0.0.0.0. (HOST/PORT değiştirilebilir; Docker 0.0.0.0 kullanır.)
    import os
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5050")), debug=False)
