from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel
from db import get_connection, init_db
from grouping import fingerprint
from categorize import categorize
from ingest import generate_logs, rebuild_groups
from incidents import detect_storms
from ai import explain as ai_explain, check as ai_check
try:
    from embeddings import embed_str
except Exception as _e:   # numpy/model2vec not installed -> semantic search just turns off
    print("[main] embeddings unavailable:", _e)
    def embed_str(_text):
        raise RuntimeError("embeddings unavailable")

app = FastAPI()
init_db()


class LogIn(BaseModel):
    level: str
    message: str
    service: str


class FixIn(BaseModel):
    group_id: int
    fix: str


class ExplainIn(BaseModel):
    group_id: int | None = None
    message: str | None = None


class SimIn(BaseModel):
    n: int = 2000
    days: int = 14
    replace: bool = False


@app.get("/")
def home():
    return {"message": "Argus is alive!"}


@app.get("/dashboard")
def dashboard():
    return FileResponse("dashboard.html")


@app.post("/logs")
def create_log(log: LogIn):
    fp, pattern = fingerprint(log.message)
    category = categorize(pattern)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO error_groups (fingerprint, pattern, sample, category, count)
                VALUES (%s, %s, %s, %s, 1)
                ON CONFLICT (fingerprint)
                DO UPDATE SET count = error_groups.count + 1, last_seen = now()
                RETURNING id;
                """,
                (fp, pattern, log.message, category),
            )
            group_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO logs (level, message, service, group_id) "
                "VALUES (%s, %s, %s, %s) "
                "RETURNING id, level, message, service, created_at, group_id;",
                (log.level, log.message, log.service, group_id),
            )
            row = cur.fetchone()
        conn.commit()
    # best-effort: embed brand-new incidents for semantic search (never blocks ingestion)
    try:
        with get_connection() as c2:
            with c2.cursor() as cur2:
                cur2.execute("SELECT embedding IS NULL FROM error_groups WHERE id=%s;", (row[5],))
                r = cur2.fetchone()
                if r and r[0]:
                    cur2.execute("UPDATE error_groups SET embedding=%s::vector WHERE id=%s;",
                                 (embed_str(pattern), row[5]))
            c2.commit()
    except Exception:
        pass
    return {"id": row[0], "level": row[1], "message": row[2],
            "service": row[3], "created_at": row[4], "group_id": row[5]}


@app.get("/logs")
def list_logs(level: str | None = None, q: str | None = None,
              group_id: int | None = None, limit: int = 50, offset: int = 0):
    clauses, params = [], []
    if level is not None:
        clauses.append("level = %s"); params.append(level)
    if q is not None:
        clauses.append("message ILIKE %s"); params.append(f"%{q}%")
    if group_id is not None:
        clauses.append("group_id = %s"); params.append(group_id)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = (f"SELECT id, level, message, service, created_at, group_id "
           f"FROM logs {where} ORDER BY id DESC LIMIT %s OFFSET %s;")
    params.extend([limit, offset])
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [{"id": r[0], "level": r[1], "message": r[2], "service": r[3],
             "created_at": r[4], "group_id": r[5]} for r in rows]


@app.get("/groups")
def list_groups(category: str | None = None, limit: int = 100):
    clauses, params = [], []
    if category is not None:
        clauses.append("category = %s"); params.append(category)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = (f"SELECT id, pattern, sample, category, count, first_seen, last_seen "
           f"FROM error_groups {where} ORDER BY count DESC LIMIT %s;")
    params.append(limit)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [{"id": r[0], "pattern": r[1], "sample": r[2], "category": r[3],
             "count": r[4], "first_seen": r[5], "last_seen": r[6]} for r in rows]


@app.get("/categories")
def categories():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT category, COUNT(*) AS groups, SUM(count) AS total "
                "FROM error_groups GROUP BY category ORDER BY total DESC;"
            )
            rows = cur.fetchall()
    return [{"category": r[0], "groups": r[1], "total": int(r[2])} for r in rows]


@app.get("/stats")
def stats():
    """The headline numbers the dashboard shows."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM logs;")
            total_logs = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM error_groups;")
            total_groups = cur.fetchone()[0]
            cur.execute("SELECT level, COUNT(*) FROM logs GROUP BY level ORDER BY COUNT(*) DESC;")
            levels = [{"level": r[0], "count": r[1]} for r in cur.fetchall()]
    return {"total_logs": total_logs, "total_groups": total_groups, "levels": levels}


@app.get("/services")
def services():
    """Which services produce the most logs (for Analytics)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT service, COUNT(*) AS total FROM logs "
                "GROUP BY service ORDER BY total DESC;"
            )
            rows = cur.fetchall()
    return [{"service": r[0], "total": r[1]} for r in rows]


@app.post("/simulate")
def simulate(sim: SimIn):
    """Auto-generate n realistic logs spread over the last `days` days, then regroup."""
    n = max(1, min(sim.n, 100000))
    if sim.replace:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM logs;")
            conn.commit()
    generate_logs(n, sim.days)
    groups = rebuild_groups()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM logs;")
            total = cur.fetchone()[0]
    return {"added": n, "total_logs": total, "total_groups": groups}


@app.get("/trend")
def trend(days: int = 14):
    """Events per day over the last `days` days (total + error/critical)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT date_trunc('day', created_at) AS d,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE level IN ('error','critical')) AS errors
                FROM logs
                WHERE created_at >= now() - make_interval(days => %s)
                GROUP BY d ORDER BY d;
                """,
                (days,),
            )
            rows = cur.fetchall()
    return [{"day": r[0].strftime("%Y-%m-%d"), "total": r[1], "errors": r[2]} for r in rows]


@app.get("/incidents")
def incidents(limit: int = 20):
    """Correlated error storms with their likely root cause (deterministic)."""
    return detect_storms(limit=limit)


@app.get("/similar")
def similar(group_id: int, k: int = 5):
    """Incidents most similar in MEANING to the given one (vector search)."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT embedding FROM error_groups WHERE id=%s;", (group_id,))
                row = cur.fetchone()
                if not row or row[0] is None:
                    return []
                cur.execute(
                    "SELECT id, pattern, category, count, "
                    "1 - (embedding <=> %s) AS score "
                    "FROM error_groups WHERE embedding IS NOT NULL AND id != %s "
                    "ORDER BY embedding <=> %s LIMIT %s;",
                    (row[0], group_id, row[0], k),
                )
                rows = cur.fetchall()
        return [{"id": r[0], "pattern": r[1], "category": r[2], "count": r[3],
                 "score": round(float(r[4]), 3)} for r in rows]
    except Exception:
        return []


@app.get("/search-semantic")
def search_semantic(q: str, k: int = 8):
    """Find incidents by MEANING for a free-text query."""
    try:
        vec = embed_str(q)
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, pattern, category, count, "
                    "1 - (embedding <=> %s::vector) AS score "
                    "FROM error_groups WHERE embedding IS NOT NULL "
                    "ORDER BY embedding <=> %s::vector LIMIT %s;",
                    (vec, vec, k),
                )
                rows = cur.fetchall()
        return [{"id": r[0], "pattern": r[1], "category": r[2], "count": r[3],
                 "score": round(float(r[4]), 3)} for r in rows]
    except Exception:
        return []


@app.post("/fixes")
def add_fix(f: FixIn):
    """Save an engineer's fix for an incident (the flywheel)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO fixes (group_id, fix) VALUES (%s, %s) RETURNING id, created_at;",
                        (f.group_id, f.fix))
            row = cur.fetchone()
        conn.commit()
    return {"id": row[0], "group_id": f.group_id, "fix": f.fix, "created_at": row[1]}


@app.get("/fixes")
def list_fixes(group_id: int):
    """Fixes saved for THIS incident."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, fix, created_at FROM fixes WHERE group_id=%s ORDER BY id DESC;", (group_id,))
            rows = cur.fetchall()
    return [{"id": r[0], "fix": r[1], "created_at": r[2]} for r in rows]


@app.get("/related-fixes")
def related_fixes(group_id: int, k: int = 4):
    """Fixes from incidents that are SIMILAR in meaning to this one."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT embedding FROM error_groups WHERE id=%s;", (group_id,))
                row = cur.fetchone()
                if not row or row[0] is None:
                    return []
                cur.execute(
                    "SELECT g.pattern, g.category, f.fix, 1-(g.embedding <=> %s) AS score "
                    "FROM error_groups g JOIN fixes f ON f.group_id=g.id "
                    "WHERE g.embedding IS NOT NULL AND g.id != %s "
                    "ORDER BY g.embedding <=> %s LIMIT %s;",
                    (row[0], group_id, row[0], k),
                )
                rows = cur.fetchall()
        return [{"pattern": r[0], "category": r[1], "fix": r[2], "score": round(float(r[3]), 3)} for r in rows]
    except Exception:
        return []


@app.get("/knowledge")
def knowledge():
    """All saved fixes across incidents -- the team knowledge base."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT f.id, g.pattern, g.category, f.fix, f.created_at "
                "FROM fixes f JOIN error_groups g ON g.id=f.group_id ORDER BY f.id DESC;"
            )
            rows = cur.fetchall()
    return [{"id": r[0], "pattern": r[1], "category": r[2], "fix": r[3], "created_at": r[4]} for r in rows]


@app.get("/ai-check")
def ai_check_endpoint():
    """Tells you if the AI key/model works, and the exact error if not."""
    return ai_check()


@app.post("/explain")
def explain(req: ExplainIn):
    """AI (or fallback) explanation + suggested fix for a group or a raw message."""
    ctx = {}
    if req.group_id is not None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pattern, category, sample, count FROM error_groups WHERE id=%s;", (req.group_id,))
                row = cur.fetchone()
                if not row:
                    return {"explanation": "Unknown incident.", "fix": "", "source": "offline"}
                cur.execute("SELECT message FROM logs WHERE group_id=%s ORDER BY id DESC LIMIT 5;", (req.group_id,))
                samples = [r[0] for r in cur.fetchall()]
        ctx = {"pattern": row[0], "category": row[1], "service": "", "count": row[3], "samples": samples}
        try:
            sim = similar(req.group_id, k=3)
            if sim:
                ctx["similar"] = [s2["pattern"] for s2 in sim]
        except Exception:
            pass
        try:
            own = [x["fix"] for x in list_fixes(req.group_id)]
            rel = [r["fix"] for r in related_fixes(req.group_id, k=3)]
            fixes = own + rel
            if fixes:
                ctx["fixes"] = fixes[:4]
        except Exception:
            pass
    elif req.message:
        ctx = {"pattern": req.message, "category": categorize(req.message), "samples": [req.message]}
    else:
        return {"explanation": "Provide a group_id or a message.", "fix": "", "source": "offline"}
    return ai_explain(ctx)
