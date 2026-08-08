"""Prove an index makes filtering faster. Run:  python benchmark.py
It measures the SAME query with the index OFF, then ON.
"""
from db import get_connection

QUERY = "SELECT id, level, message, service, created_at FROM logs WHERE level = 'critical';"


def time_query(cur):
    cur.execute("EXPLAIN (ANALYZE, TIMING) " + QUERY)
    plan = cur.fetchall()
    scan_type = "Index Scan" if any("Index Scan" in r[0] for r in plan) else "Seq Scan (reads every row)"
    exec_line = [r[0] for r in plan if "Execution Time" in r[0]][0]
    ms = float(exec_line.split(":")[1].strip().split(" ")[0])
    return scan_type, ms


def main():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM logs;")
            total = cur.fetchone()[0]
            print(f"Table has {total} logs.\n")

            # BEFORE: no index
            cur.execute("DROP INDEX IF EXISTS idx_logs_level;")
            conn.commit()
            before_scan, before_ms = time_query(cur)
            print(f"WITHOUT index:  {before_ms:.2f} ms   ({before_scan})")

            # AFTER: with index
            cur.execute("CREATE INDEX idx_logs_level ON logs (level);")
            conn.commit()
            cur.execute("ANALYZE logs;")   # let Postgres refresh its stats
            conn.commit()
            after_scan, after_ms = time_query(cur)
            print(f"WITH index:     {after_ms:.2f} ms   ({after_scan})")

            speedup = before_ms / after_ms if after_ms else 0
            print(f"\n>>> {speedup:.1f}x faster with the index.")


if __name__ == "__main__":
    main()
