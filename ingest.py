"""Automatic log generation + group rebuilding.

- generate_logs(n, days): create n realistic logs, spread randomly over the
  last `days` days (so timestamps are meaningful).
- rebuild_groups(): recompute every error_group from the logs, with real
  first_seen / last_seen taken from the actual log timestamps.
"""
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from db import get_connection, init_db
from grouping import fingerprint
from categorize import categorize

SERVICES = ["payments", "auth", "checkout", "search",
            "notifications", "api-gateway", "inventory", "email"]

LEVELS = [
    ("info", 68, ["user {n} logged in", "request handled in {n}ms",
                  "cache hit for key user:{n}", "health check ok"]),
    ("warning", 20, ["slow query took {n}ms", "retrying request attempt {n}",
                     "cache miss for key user:{n}", "high latency on {svc} ({n}ms)"]),
    ("error", 9, ["database timeout on db-{n} after {n}ms",
                  "connection pool exhausted", "payment failed for order {n}",
                  "null reference in handler {n}", "api request to /{svc} returned 500"]),
    ("critical", 3, ["service {svc} is DOWN", "disk full on node-{n}",
                     "kafka broker unreachable", "data corruption detected in shard {n}"]),
]
LEVEL_POOL, TEMPLATES = [], {}
for name, weight, tpls in LEVELS:
    LEVEL_POOL += [name] * weight
    TEMPLATES[name] = tpls


def _row(days):
    level = random.choice(LEVEL_POOL)
    svc = random.choice(SERVICES)
    msg = random.choice(TEMPLATES[level]).format(n=random.randint(1, 9999), svc=svc)
    # random moment in the last `days` days (weighted a bit toward recent)
    secs = int(random.random() ** 1.6 * days * 86400)
    ts = datetime.now(timezone.utc) - timedelta(seconds=secs)
    return (level, msg, svc, ts)


def generate_logs(n, days=14):
    init_db()
    with get_connection() as conn:
        with conn.cursor() as cur:
            with cur.copy("COPY logs (level, message, service, created_at) FROM STDIN") as copy:
                for _ in range(n):
                    copy.write_row(_row(days))
        conn.commit()


def rebuild_groups():
    """Recompute all groups from the logs, with real time ranges."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE logs SET group_id = NULL;")
            cur.execute("DELETE FROM error_groups;")
            conn.commit()

            cur.execute("SELECT id, message, created_at FROM logs;")
            rows = cur.fetchall()

            info = {}       # fp -> [pattern, sample, first, last]
            log_fp = []     # (log_id, fp)
            for lid, msg, ts in rows:
                fp, pattern = fingerprint(msg)
                if fp not in info:
                    info[fp] = [pattern, msg, ts, ts]
                else:
                    if ts < info[fp][2]: info[fp][2] = ts
                    if ts > info[fp][3]: info[fp][3] = ts
                log_fp.append((lid, fp))

            counts = Counter(fp for _, fp in log_fp)
            fp_to_id = {}
            for fp, (pattern, sample, first, last) in info.items():
                cur.execute(
                    "INSERT INTO error_groups (fingerprint, pattern, sample, category, count, first_seen, last_seen) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id;",
                    (fp, pattern, sample, categorize(pattern), counts[fp], first, last),
                )
                fp_to_id[fp] = cur.fetchone()[0]
            conn.commit()

            cur.execute("CREATE TEMP TABLE tmp_map (log_id INT, group_id INT);")
            with cur.copy("COPY tmp_map (log_id, group_id) FROM STDIN") as copy:
                for lid, fp in log_fp:
                    copy.write_row((lid, fp_to_id[fp]))
            cur.execute("UPDATE logs SET group_id = t.group_id FROM tmp_map t WHERE logs.id = t.log_id;")
            conn.commit()
    return len(fp_to_id)
