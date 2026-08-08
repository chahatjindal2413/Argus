"""Plays the role of a real app writing logs to app.log.

Most of the time it writes normal, independent log lines. Every so often it
emits a CASCADE: one root failure, followed by a burst of downstream errors --
exactly what a real outage looks like. The agent ships these to Argus, and
Argus's root-cause detector finds the storm and points at the root.

    python sample_app.py
"""
import time, random
from datetime import datetime

SERVICES = ["payments", "auth", "checkout", "search", "api-gateway", "inventory", "email"]
NORMAL = [
    ("info", "user {n} logged in"), ("info", "request handled in {n}ms"),
    ("info", "cache hit for key user:{n}"), ("info", "health check ok"),
    ("warning", "slow query took {n}ms"), ("warning", "retrying request attempt {n}"),
    ("error", "payment failed for order {n}"), ("error", "null reference in handler {n}"),
]
# a cascade: one root, then downstream symptoms across services
ROOT = ("critical", "database", "database primary db-1 is DOWN")
DOWNSTREAM = [
    ("error", "checkout", "connection pool exhausted"),
    ("error", "payments", "database timeout on db-1 after {n}ms"),
    ("error", "api-gateway", "api request to /{svc} returned 500"),
    ("error", "auth", "query failed: connection reset"),
    ("critical", "inventory", "service inventory is DOWN"),
    ("error", "search", "database timeout on db-1 after {n}ms"),
]

def ts(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def line(level, svc, msg): return f"{ts()} | {level} | {svc} | {msg}"

def normal_line():
    level, tpl = random.choice(NORMAL)
    svc = random.choice(SERVICES)
    return line(level, svc, tpl.format(n=random.randint(1, 9999)))

def cascade(f):
    f.write(line(ROOT[0], ROOT[1], ROOT[2]) + "\n")   # the root, first
    for _ in range(random.randint(10, 18)):           # the downstream storm
        lvl, svc, tpl = random.choice(DOWNSTREAM)
        f.write(line(lvl, svc, tpl.format(n=random.randint(50, 3000), svc=random.choice(SERVICES))) + "\n")
        time.sleep(random.uniform(0.05, 0.25))

if __name__ == "__main__":
    print("sample app running -> app.log  (occasional outage cascades)")
    with open("app.log", "a", buffering=1) as f:
        while True:
            if random.random() < 0.015:   # ~every 30-60s: an outage
                cascade(f)
            else:
                f.write(normal_line() + "\n")
            time.sleep(random.uniform(0.2, 0.7))
