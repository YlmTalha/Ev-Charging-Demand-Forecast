"""Index experiment: how does an index change query time on PostgreSQL?

The real table has only ~24k rows, too small to show a difference, so a scaled copy
(bench_sessions, x100 = ~2.4M rows, timestamps shifted) is generated, measured WITHOUT
and WITH indexes, and then dropped. The original tables are not modified.

Run: python ml/index_benchmark.py
"""
import statistics
import time

from train import connect

SCALE = 100       # copies of the real data
RUNS = 7          # each query is timed this many times; median is reported


def timed(cur, sql, params=()):
    t = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        cur.execute(sql, params)
        cur.fetchall()
        t.append((time.perf_counter() - t0) * 1000)
    return statistics.median(t)


def plan_node(cur, sql, params=()):
    cur.execute("EXPLAIN " + sql, params)
    first = cur.fetchall()
    text = " ".join(r[0] for r in first)
    for key in ("Index Only Scan", "Bitmap Index Scan", "Index Scan", "Seq Scan"):
        if key in text:
            return key
    return "?"


def main():
    conn = connect()
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute("DROP TABLE IF EXISTS bench_sessions")
    print(f"Creating scaled copy (x{SCALE}) ...")
    cur.execute(
        """CREATE TABLE bench_sessions AS
           SELECT cs.station_id, cs.user_code, cs.kwh,
                  cs.start_ts + k * interval '333 days' AS start_ts
           FROM charging_sessions cs, generate_series(0, %s) AS k""",
        (SCALE - 1,),
    )
    cur.execute("ANALYZE bench_sessions")
    cur.execute("SELECT count(*) FROM bench_sessions")
    n = cur.fetchone()[0]

    # a representative station (median number of sessions)
    cur.execute("""SELECT station_id FROM charging_sessions GROUP BY 1
                   ORDER BY count(*) OFFSET (SELECT count(DISTINCT station_id)/2 FROM charging_sessions) LIMIT 1""")
    station = cur.fetchone()[0]

    queries = {
        "Q1: 1-week range on start_ts": (
            "SELECT count(*), sum(kwh) FROM bench_sessions "
            "WHERE start_ts >= '2026-10-01' AND start_ts < '2026-10-08'", ()),
        "Q2: one station (station_id =)": (
            "SELECT count(*), sum(kwh) FROM bench_sessions WHERE station_id = %s", (station,)),
    }

    before = {k: (timed(cur, q, p), plan_node(cur, q, p)) for k, (q, p) in queries.items()}

    cur.execute("CREATE INDEX idx_bench_start ON bench_sessions (start_ts)")
    cur.execute("CREATE INDEX idx_bench_station ON bench_sessions (station_id)")
    cur.execute("ANALYZE bench_sessions")

    after = {k: (timed(cur, q, p), plan_node(cur, q, p)) for k, (q, p) in queries.items()}

    print(f"\nRows: {n:,}   (median of {RUNS} runs, ms)\n")
    print(f"{'Query':<34}{'No index':>12}{'Plan':>20}{'With index':>13}{'Plan':>20}{'Speed-up':>10}")
    for k in queries:
        b, a = before[k], after[k]
        print(f"{k:<34}{b[0]:>12.1f}{b[1]:>20}{a[0]:>13.1f}{a[1]:>20}{b[0] / a[0]:>9.1f}x")

    cur.execute("DROP TABLE bench_sessions")
    conn.close()


if __name__ == "__main__":
    main()
