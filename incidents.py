"""Root-cause detection. Deterministic -- no AI.

Idea: when something breaks, errors SPIKE together in a short window (a "storm").
The FIRST error in that window is the likely root cause; the rest are symptoms
cascading from it. We find spikes by comparing each time-bucket's error count to
the normal baseline.
"""
from collections import defaultdict
from db import get_connection

BUCKET = 10            # seconds per time-bucket
SPIKE_FACTOR = 3       # a bucket is "spiking" if it has > baseline * this
MIN_SPIKE = 6          # ...and at least this many errors
MIN_STORM = 8          # a storm must total at least this many errors


def detect_storms(limit=20, lookback_days=2):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT l.created_at, l.group_id, l.service, l.message, l.level,
                       g.pattern, g.category
                FROM logs l JOIN error_groups g ON g.id = l.group_id
                WHERE l.level IN ('error','critical')
                  AND l.created_at >= now() - make_interval(days => %s)
                ORDER BY l.created_at;
                """,
                (lookback_days,),
            )
            rows = cur.fetchall()
    if not rows:
        return []

    # 1) count errors per time-bucket
    def bkey(ts): return int(ts.timestamp() // BUCKET)
    buckets = defaultdict(list)
    for r in rows:
        buckets[bkey(r[0])].append(r)
    counts = {k: len(v) for k, v in buckets.items()}

    # 2) baseline = median bucket count; spike threshold from it
    vals = sorted(counts.values())
    baseline = vals[len(vals) // 2]
    threshold = max(baseline * SPIKE_FACTOR, MIN_SPIKE)

    # 3) merge consecutive spiking buckets into storm windows
    spiking = sorted(k for k, c in counts.items() if c >= threshold)
    storms = []
    i = 0
    while i < len(spiking):
        start = end = spiking[i]
        j = i + 1
        while j < len(spiking) and spiking[j] - end <= 1:   # allow 1 quiet bucket
            end = spiking[j]; j += 1
        logs = []
        for k in range(start, end + 1):
            logs += buckets.get(k, [])
        logs.sort(key=lambda r: r[0])

        if len(logs) >= MIN_STORM:
            # first appearance of each group, in order
            seen, order = {}, []
            for r in logs:
                gid = r[1]
                if gid not in seen:
                    seen[gid] = {"group_id": gid, "pattern": r[5], "category": r[6],
                                 "service": r[2], "message": r[3], "at": r[0], "count": 0}
                    order.append(gid)
                seen[gid]["count"] += 1
            root_gid = logs[0][1]

            def out(d):
                return {**d, "at": d["at"].isoformat()}

            storms.append({
                "start": logs[0][0].isoformat(),
                "end": logs[-1][0].isoformat(),
                "duration_s": int((logs[-1][0] - logs[0][0]).total_seconds()),
                "error_count": len(logs),
                "services": sorted({r[2] for r in logs}),
                "root": out(seen[root_gid]),
                "symptoms": [out(seen[g]) for g in order if g != root_gid],
            })
        i = j

    storms.sort(key=lambda s: s["start"], reverse=True)
    return storms[:limit]
