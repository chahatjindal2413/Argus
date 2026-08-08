"""Write ONE outage cascade to app.log right now, so a storm appears instantly.
Run while the agent is running:   python inject_storm.py
"""
import time, random
from datetime import datetime

def ts(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
DOWNSTREAM = [
    ("error", "checkout", "connection pool exhausted"),
    ("error", "payments", "database timeout on db-1 after {n}ms"),
    ("error", "api-gateway", "api request to /payments returned 500"),
    ("error", "auth", "query failed: connection reset"),
    ("critical", "inventory", "service inventory is DOWN"),
]
with open("app.log", "a", buffering=1) as f:
    f.write(f"{ts()} | critical | database | database primary db-1 is DOWN\n")
    for _ in range(14):
        lvl, svc, tpl = random.choice(DOWNSTREAM)
        f.write(f"{ts()} | {lvl} | {svc} | {tpl.format(n=random.randint(50,3000))}\n")
        time.sleep(0.15)
print("Storm injected into app.log.")
