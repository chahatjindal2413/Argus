"""Label all EXISTING groups. Run once:  python categorize_backfill.py"""
from db import get_connection, init_db
from categorize import categorize


def main():
    init_db()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, pattern FROM error_groups;")
            groups = cur.fetchall()
            for gid, pattern in groups:
                cur.execute("UPDATE error_groups SET category = %s WHERE id = %s;",
                            (categorize(pattern), gid))
        conn.commit()
    print(f"labelled {len(groups)} groups.")


if __name__ == "__main__":
    main()
