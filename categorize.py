"""Give an error a category by looking for keywords. Cheap, instant, no AI.

First matching rule wins, so the order matters (most specific first).
Anything we can't recognise becomes 'Other' -- those are the ones an AI
could label better later.
"""

RULES = [
    ("Database", ["database", "db-", "sql", "query", "connection pool", "deadlock", "postgres"]),
    ("Auth",     ["auth", "login", "logged in", "token", "password", "unauthorized", "permission"]),
    ("Payment",  ["payment", "charge", "billing", "invoice"]),
    ("Network",  ["network", "unreachable", "connection refused", "dns", "socket", "broker", "down"]),
    ("Memory",   ["memory", "oom", "heap", "disk full", "out of space"]),
    ("Cache",    ["cache"]),
    ("Config",   ["config", "missing env", "environment variable", "setting"]),
    ("Timeout",  ["timeout", "timed out", "deadline"]),
    ("API",      ["request", "endpoint", "http", "handler", "route"]),
]


def categorize(text: str) -> str:
    t = text.lower()
    for label, keywords in RULES:
        for kw in keywords:
            if kw in t:
                return label
    return "Other"
