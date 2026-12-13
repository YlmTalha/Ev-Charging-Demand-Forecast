"""Data-structure experiment: relational table vs JSONB documents in PostgreSQL.
(Veri yapısı deneyi: ilişkisel tablo ile JSONB doküman karşılaştırması.)

Same sessions, stored two ways, then the same query the model needs
(daily kWh per day) is timed on both. Temporary tables only; real tables are untouched.

Run (project folder, Docker DB running, venv active):
    python ml/structure_benchmark.py
"""
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train import connect  # noqa: E402  (reuses .env based connection)

SCALE = 50          # copy the data 50 times so timings are measurable (süreler ölçülebilsin diye)
RUNS = 7


def timed(cur, sql, runs=RUNS):
    cur.execute(sql)  # warm-up (ısınma)
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        cur.execute(sql)
        cur.fetchall()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def main():
    conn = connect()
    conn.autocommit = True
    cur = conn.cursor()
    print(f"Building scaled temp tables (x{SCALE}) ...")
    cur.execute("DROP TABLE IF EXISTS bench_rel, bench_doc")
    # 1) relational: typed columns (ilişkisel: tipli sütunlar)
    cur.execute(f"""CREATE TABLE bench_rel AS
        SELECT s.station_id, s.start_ts, s.kwh, s.quality_flag
        FROM charging_sessions s, generate_series(1, {SCALE}) g""")
    # 2) document: one JSONB per session (doküman: oturum başına bir JSONB)
    cur.execute("""CREATE TABLE bench_doc AS
        SELECT jsonb_build_object('station_id', station_id, 'start_ts', start_ts,
                                  'kwh', kwh, 'quality_flag', quality_flag) AS doc
        FROM bench_rel""")
    cur.execute("ANALYZE bench_rel"); cur.execute("ANALYZE bench_doc")
    cur.execute("SELECT count(*) FROM bench_rel"); rows = cur.fetchone()[0]

    q_rel = """SELECT start_ts::date, SUM(kwh) FROM bench_rel
               WHERE quality_flag IS NULL GROUP BY 1 ORDER BY 1"""
    q_doc = """SELECT (doc->>'start_ts')::timestamp::date, SUM((doc->>'kwh')::numeric) FROM bench_doc
               WHERE doc->>'quality_flag' IS NULL GROUP BY 1 ORDER BY 1"""
    q_rel_week = """SELECT COUNT(*), SUM(kwh) FROM bench_rel
                    WHERE start_ts >= '2026-06-01' AND start_ts < '2026-06-08'"""
    q_doc_week = """SELECT COUNT(*), SUM((doc->>'kwh')::numeric) FROM bench_doc
                    WHERE doc->>'start_ts' >= '2026-06-01'
                      AND doc->>'start_ts' <  '2026-06-08'"""   # ISO text sorts like time (ISO metin zaman gibi sıralanır)

    res = [("Daily kWh (full scan)", timed(cur, q_rel), timed(cur, q_doc), None)]
    res.append(("1-week range, no index", timed(cur, q_rel_week), timed(cur, q_doc_week), None))
    cur.execute("CREATE INDEX ON bench_rel (start_ts)")
    cur.execute("CREATE INDEX ON bench_doc ((doc->>'start_ts'))")   # expression index on JSON field (JSON alanında ifade indeksi)
    cur.execute("ANALYZE bench_rel"); cur.execute("ANALYZE bench_doc")
    res.append(("1-week range, with index", timed(cur, q_rel_week), timed(cur, q_doc_week), None))

    cur.execute("SELECT pg_size_pretty(pg_total_relation_size('bench_rel')), "
                "pg_size_pretty(pg_total_relation_size('bench_doc'))")
    size_rel, size_doc = cur.fetchone()

    print(f"\nRows: {rows:,}   (median of {RUNS} runs, ms)\n")
    print(f"{'Query':<28}{'Relational':>12}{'JSONB':>10}{'JSONB/Rel':>11}")
    for name, a, b, _ in res:
        print(f"{name:<28}{a:>12.1f}{b:>10.1f}{b / a:>10.1f}x")
    print(f"\nStorage (table + indexes): relational {size_rel}, JSONB {size_doc}")
    cur.execute("DROP TABLE bench_rel, bench_doc")
    conn.close()


if __name__ == "__main__":
    main()
