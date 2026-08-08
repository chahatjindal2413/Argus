import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing. Put it in your .env file.")


def get_connection():
    return psycopg.connect(DATABASE_URL)


def init_db():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS logs (
                    id         SERIAL PRIMARY KEY,
                    level      TEXT NOT NULL,
                    message    TEXT NOT NULL,
                    service    TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_logs_level ON logs (level);")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS error_groups (
                    id          SERIAL PRIMARY KEY,
                    fingerprint TEXT UNIQUE NOT NULL,
                    pattern     TEXT NOT NULL,
                    sample      TEXT NOT NULL,
                    category    TEXT NOT NULL DEFAULT 'Other',
                    count       INTEGER NOT NULL DEFAULT 0,
                    first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
                    last_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute(
                "ALTER TABLE logs ADD COLUMN IF NOT EXISTS "
                "group_id INTEGER REFERENCES error_groups(id);"
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_logs_group_id ON logs (group_id);")
            # in case error_groups already existed without the column:
            cur.execute("ALTER TABLE error_groups ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT 'Other';")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS fixes (
                    id         SERIAL PRIMARY KEY,
                    group_id   INTEGER REFERENCES error_groups(id),
                    fix        TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_fixes_group ON fixes (group_id);")
        conn.commit()
    # semantic-search column (pgvector). Isolated: if unavailable, the app still runs.
    try:
        with get_connection() as c2:
            with c2.cursor() as cur2:
                cur2.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                cur2.execute("ALTER TABLE error_groups ADD COLUMN IF NOT EXISTS embedding vector(256);")
            c2.commit()
    except Exception as e:
        print("[db] pgvector setup skipped:", e)
