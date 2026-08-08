"""AI explanation of an incident. Calls an OpenAI-compatible LLM if a key is set,
otherwise returns a deterministic fallback -- so the feature NEVER breaks when the
AI is missing, slow, or down. That fallback is the whole 'handle the AI being down'
lesson.

.env keys (all optional):
    LLM_API_KEY   = your key (e.g. from Groq -- free, OpenAI-compatible)
    LLM_BASE_URL  = https://api.groq.com/openai/v1   (default)
    LLM_MODEL     = llama-3.1-8b-instant             (default)
"""
import os, json, urllib.request, urllib.error
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ.get("LLM_API_KEY")
BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODEL    = os.environ.get("LLM_MODEL", "openai/gpt-oss-20b")

SYSTEM = ("You are a senior site-reliability engineer. Given an error and its "
          "context, explain the most likely root cause in 2-3 plain sentences, "
          "then give ONE concrete fix. Use ONLY the information provided; if it is "
          "not enough, say what you'd check. Reply as strict JSON: "
          '{"explanation": "...", "fix": "..."}')

# deterministic fallback per category (used when there is no AI)
HINTS = {
 "Database": ("A database dependency likely failed or slowed down, so services waiting on it timed out.",
              "Check the database's health and connection pool. Raise the pool size or add timeouts/retries, and confirm the DB isn't down or overloaded."),
 "Network":  ("A service couldn't be reached -- a downstream service, DNS, or the network path likely failed.",
              "Verify the target service is up and reachable. Add retries with backoff and a circuit breaker for the failing dependency."),
 "Auth":     ("Authentication or permissions failed -- tokens, credentials, or a policy likely changed.",
              "Check token expiry, credentials, and recent permission/config changes. Rotate keys if needed."),
 "Payment":  ("A payment or billing operation failed, possibly a provider outage or bad input.",
              "Check the payment provider's status and the failing request payloads; add idempotent retries."),
 "Memory":   ("The process ran low on memory or disk.",
              "Free or add memory/disk, look for leaks, and add resource alerts before the limit."),
 "Timeout":  ("An operation exceeded its time limit and gave up, usually a slow dependency.",
              "Find the slow call, add/raise sensible timeouts, and cache or optimise the slow path."),
 "Config":   ("A configuration or environment value was wrong or missing.",
              "Compare config against a known-good deploy and fix the missing/incorrect value."),
 "Cache":    ("A caching-layer issue -- the cache may be down or thrashing.",
              "Check the cache service health and hit rate; warm the cache or fix the eviction policy."),
 "API":      ("An API request or handler failed.",
              "Inspect the failing endpoint's logs and inputs; add validation and error handling."),
}


def _fallback(ctx, reason):
    exp, fix = HINTS.get(ctx.get("category"), ("This error type needs a look at its recent occurrences.",
                                               "Inspect the sample messages and the service involved."))
    return {"explanation": exp, "fix": fix, "source": "offline"}


def _parse(text):
    try:
        j = json.loads(text)
        return {"explanation": j.get("explanation", "").strip(), "fix": j.get("fix", "").strip()}
    except Exception:
        t = text.replace("```json", "").replace("```", "").strip()
        try:
            j = json.loads(t)
            return {"explanation": j.get("explanation", ""), "fix": j.get("fix", "")}
        except Exception:
            return {"explanation": text.strip(), "fix": ""}


def _prompt(ctx):
    lines = [f"Error pattern: {ctx.get('pattern','')}",
             f"Category: {ctx.get('category','')}",
             f"Service: {ctx.get('service','')}",
             f"Occurrences: {ctx.get('count','')}"]
    if ctx.get("samples"):
        lines.append("Example log lines:")
        lines += [f"- {s}" for s in ctx["samples"][:5]]
    if ctx.get("symptoms"):
        lines.append("Downstream errors that followed (symptoms):")
        lines += [f"- {s}" for s in ctx["symptoms"][:6]]
    if ctx.get("similar"):
        lines.append("Similar past incidents (for context):")
        lines += [f"- {s}" for s in ctx["similar"][:3]]
    if ctx.get("fixes"):
        lines.append("Fixes our team used for this or similar incidents (PREFER these):")
        lines += [f"- {s}" for s in ctx["fixes"][:4]]
    return "\n".join(lines)


def explain(ctx):
    if not API_KEY:
        return _fallback(ctx, "no_key")
    try:
        body = json.dumps({
            "model": MODEL,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": _prompt(ctx)}],
            "temperature": 0.2,
        }).encode()
        req = urllib.request.Request(BASE_URL.rstrip("/") + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + API_KEY})
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read())
        text = data["choices"][0]["message"]["content"]
        p = _parse(text)
        return {"explanation": p["explanation"], "fix": p["fix"], "source": "ai"}
    except Exception as e:
        print("[ai] LLM call failed, using fallback:", repr(e))   # shows in the server terminal
        return _fallback(ctx, "error")


def check():
    """Diagnose the AI connection. Returns why it works or fails."""
    if not API_KEY:
        return {"ok": False, "key_loaded": False, "detail": "No LLM_API_KEY found in .env"}
    try:
        body = json.dumps({"model": MODEL,
                           "messages": [{"role": "user", "content": "ping"}],
                           "max_tokens": 5}).encode()
        req = urllib.request.Request(BASE_URL.rstrip("/") + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + API_KEY})
        with urllib.request.urlopen(req, timeout=20) as r:
            json.loads(r.read())
        return {"ok": True, "key_loaded": True, "model": MODEL, "detail": "AI reachable"}
    except urllib.error.HTTPError as e:
        try: msg = e.read().decode()[:400]
        except Exception: msg = str(e)
        return {"ok": False, "key_loaded": True, "model": MODEL, "detail": "HTTP " + str(e.code) + " -> " + msg}
    except Exception as e:
        return {"ok": False, "key_loaded": True, "model": MODEL, "detail": repr(e)}
