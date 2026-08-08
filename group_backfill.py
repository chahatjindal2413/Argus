"""Group all EXISTING logs into error_groups. Run once:  python group_backfill.py
(New logs sent after this get grouped automatically by the API.)
"""
from collections import Counter
from db import get_connection, init_db
from grouping import fingerprint


def main():
    init_db()
    with get_connection() as conn:
        with conn.cursor() as cur:
            # start clean so re-running is safe
            cur.execute("UPDATE logs SET group_id = NULL;")
            cur.execute("DELETE FROM error_groups;")
            conn.commit()

            # 1) read every log
            cur.execute("SELECT id, message FROM logs;")
            logs = cur.fetchall()
            print(f"processing {len(logs)} logs...")

            # 2) fingerprint each; remember the distinct patterns
            groups = {}        # fingerprint -> (pattern, sample_message)
            log_fp = []        # (log_id, fingerprint)
            for log_id, message in logs:
                fp, pattern = fingerprint(message)
                groups.setdefault(fp, (pattern, message))
                log_fp.append((log_id, fp))

            counts = Counter(fp for _, fp in log_fp)

            # 3) insert the distinct groups (only a few!) with their counts
            fp_to_id = {}
            for fp, (pattern, sample) in groups.items():
                cur.execute(
                    "INSERT INTO error_groups (fingerprint, pattern, sample, count) "
                    "VALUES (%s, %s, %s, %s) RETURNING id;",
                    (fp, pattern, sample, counts[fp]),
                )
                fp_to_id[fp] = cur.fetchone()[0]
            conn.commit()
            print(f"collapsed into {len(fp_to_id)} groups")

            # 4) link every log to its group in ONE fast bulk update
            cur.execute("CREATE TEMP TABLE tmp_map (log_id INT, group_id INT);")
            with cur.copy("COPY tmp_map (log_id, group_id) FROM STDIN") as copy:
                for log_id, fp in log_fp:
                    copy.write_row((log_id, fp_to_id[fp]))
            cur.execute(
                "UPDATE logs SET group_id = t.group_id "
                "FROM tmp_map t WHERE logs.id = t.log_id;"
            )
            conn.commit()
            print("linked all logs to their groups.")


if __name__ == "__main__":
    main()
