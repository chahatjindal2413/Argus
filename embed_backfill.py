"""Compute embeddings for all existing incidents. Run once:  python embed_backfill.py
(New incidents get embedded automatically by the API afterwards.)
"""
from db import get_connection
from embeddings import embed_str, DIM


def main():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute(f"ALTER TABLE error_groups ADD COLUMN IF NOT EXISTS embedding vector({DIM});")
            conn.commit()
            cur.execute("SELECT id, pattern FROM error_groups WHERE embedding IS NULL;")
            rows = cur.fetchall()
            print(f"embedding {len(rows)} incidents...")
            for gid, pattern in rows:
                cur.execute("UPDATE error_groups SET embedding = %s::vector WHERE id = %s;",
                            (embed_str(pattern), gid))
        conn.commit()
    print("done.")


if __name__ == "__main__":
    main()
