"""Fill the database with fake logs so we can test search + measure speed.
Run:  python seed.py 100000   (defaults to 20000 if no number given)
"""
import sys
import random
from db import get_connection, init_db

SERVICES = ["payments", "auth", "checkout", "search",
            "notifications", "api-gateway", "inventory", "email"]

# (level, weight, message templates) -- weights control how common each level is
LEVELS = [
    ("info", 70, ["user {n} logged in", "request handled in {n}ms",
                  "cache hit for key user:{n}", "health check ok"]),
    ("warning", 20, ["slow query took {n}ms", "retrying request attempt {n}",
                     "cache miss for key user:{n}"]),
    ("error", 8, ["database timeout on db-{n} after {n}ms",
                  "connection pool exhausted", "payment failed for order {n}",
                  "null reference in handler {n}"]),
    ("critical", 2, ["service {n} is DOWN", "disk full on node-{n}",
                     "data corruption detected in shard {n}"]),
]

# build a weighted pool of levels to pick from
LEVEL_POOL = []
for name, weight, _ in LEVELS:
    LEVEL_POOL += [name] * weight
TEMPLATES = {name: templates for name, _, templates in LEVELS}


def make_row():
    level = random.choice(LEVEL_POOL)
    msg = random.choice(TEMPLATES[level]).format(n=random.randint(1, 9999))
    service = random.choice(SERVICES)
    return (level, msg, service)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
    init_db()
    print(f"Inserting {n} fake logs...")
    with get_connection() as conn:
        with conn.cursor() as cur:
            with cur.copy("COPY logs (level, message, service) FROM STDIN") as copy:
                for _ in range(n):
                    copy.write_row(make_row())
        conn.commit()
    print("Done.")


if __name__ == "__main__":
    main()
