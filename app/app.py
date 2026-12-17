"""Flask page: shows model results and forecasts read back from PostgreSQL.
(Flask sayfası: PostgreSQL'e geri yazılan model sonuçlarını ve tahminleri gösterir.)

Run (project folder, Docker DB running, venv active):
    python app/app.py        ->  http://127.0.0.1:5050
"""
import os
import sys
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request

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


def nice_ticks(lo, hi, n=5):
    """Round axis steps such as 500, 1000. (Eksen için yuvarlak adımlar.)"""
    span = max(hi - lo, 1.0)
    raw = span / n
    mag = 10 ** len(str(int(raw))) / 10
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = int(lo // step) * step
    ticks, t = [], start
    while t <= hi + step * 0.01:
        ticks.append(t)
        t += step
    if ticks[-1] < hi:
        ticks.append(ticks[-1] + step)
    return ticks


def line_chart(rows, width=920, height=320):
    """Actual vs predicted as SVG data, computed on the server (no JS library).
    (Gerçek ve tahmin çizgisi; SVG sunucuda hesaplanır, JS kütüphanesi yok.)"""
    if not rows:
        return None
    left, right, top_, bottom = 64, 16, 16, 40
    actual = [float(r["actual_demand"]) for r in rows]
    pred = [float(r["predicted_demand"]) for r in rows]
    ticks = nice_ticks(min(actual + pred) * 0.9, max(actual + pred))
    lo, hi = ticks[0], ticks[-1]
    n = len(rows)
    x = lambda i: left + (width - left - right) * (i / max(n - 1, 1))
    y = lambda v: top_ + (height - top_ - bottom) * (1 - (v - lo) / (hi - lo))
    path = lambda vals: "M" + " L".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
    # shaded gap between the two lines = error (iki çizgi arası gölge = hata)
    band = path(actual) + " L" + " L".join(f"{x(i):.1f},{y(v):.1f}" for i, v in reversed(list(enumerate(pred)))) + " Z"
    xlabels = [(x(i), rows[i]["target_date"].strftime("%d %b")) for i in range(0, n, max(n // 8, 1))]
    points = [{"x": x(i), "ya": y(a), "yp": y(p), "date": rows[i]["target_date"].strftime("%a %d %b"),
               "a": a, "p": p} for i, (a, p) in enumerate(zip(actual, pred))]
    return {"w": width, "h": height, "left": left, "right": width - right, "bottom": height - bottom,
            "yticks": [(y(t), f"{t:,.0f}") for t in ticks], "xlabels": xlabels,
            "actual": path(actual), "pred": path(pred), "band": band, "points": points}


@app.route("/")
def index():
    overview = query("""
        SELECT (SELECT COUNT(*) FROM charging_sessions)                          AS sessions,
               (SELECT COUNT(*) FROM charging_sessions WHERE quality_flag IS NULL) AS clean,
               (SELECT COUNT(*) FROM stations)                                   AS stations,
               (SELECT COUNT(*) FROM sites)                                      AS sites,
               (SELECT COUNT(*) FROM daily_demand)                               AS days,
               (SELECT MIN(start_ts)::date FROM charging_sessions)               AS first_day,
               (SELECT MAX(start_ts)::date FROM charging_sessions)               AS last_day,
               (SELECT COALESCE(SUM(kwh), 0) FROM charging_sessions WHERE quality_flag IS NULL) AS kwh
    """)[0]
    runs = query("SELECT * FROM model_runs ORDER BY run_id DESC LIMIT 30")
    if not runs:
        return render_template("index.html", o=overview, runs=[], latest=[], chart=None)

    # latest run of each model = the current comparison (her modelin son çalıştırması)
    latest = query("""SELECT DISTINCT ON (model_name) * FROM model_runs
                      ORDER BY model_name, run_id DESC""")
    latest.sort(key=lambda r: r["mae"])
    best = latest[0]
    baseline = next((r for r in latest if r["model_name"].startswith("Naive")), None)
    gain = (1 - float(best["mae"]) / float(baseline["mae"])) * 100 if baseline else None
    worst_mae = max(float(r["mae"]) for r in latest)

    sel = request.args.get("run_id", type=int) or best["run_id"]
    run = next((r for r in runs if r["run_id"] == sel), None) or \
        next((r for r in query("SELECT * FROM model_runs WHERE run_id = %s", (sel,))), None)
    if run is None:
        abort(404)
    rows = query("SELECT target_date, predicted_demand, actual_demand FROM forecasts "
                 "WHERE run_id = %s ORDER BY target_date", (sel,))
    last = rows[-14:][::-1]
    return render_template("index.html", o=overview, runs=runs, latest=latest, best=best,
                           baseline=baseline, gain=gain, worst_mae=worst_mae, run=run, sel=sel,
                           chart=line_chart(rows), last=last)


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
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5050")), debug=False)
