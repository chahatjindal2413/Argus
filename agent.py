"""The Argus agent. Watches a log file and ships every line to Argus, live.

    python agent.py                # watches app.log
    python agent.py C:\\path\\to\\real.log --service myapp

It ships everything already in the file, then follows new lines as they appear
(like `tail -f`). Point it at ANY plaintext log file.
"""
import sys, time, json, urllib.request

API = "http://127.0.0.1:8000/logs"


def infer_level(text):
    t = text.lower()
    if any(w in t for w in ["critical", "fatal", " down", "unreachable"]): return "critical"
    if any(w in t for w in ["error", "exception", "failed", "timeout", "500"]): return "error"
    if any(w in t for w in ["warn", "retry", "slow"]): return "warning"
    return "info"


def parse(line, default_service):
    # our sample_app format:  TS | LEVEL | SERVICE | MESSAGE
    parts = [p.strip() for p in line.split("|")]
    if len(parts) >= 4:
        return {"level": parts[1], "service": parts[2], "message": parts[3]}
    # any other log file: infer level, use default service, whole line = message
    return {"level": infer_level(line), "service": default_service, "message": line.strip()}


def ship(entry):
    data = json.dumps(entry).encode()
    req = urllib.request.Request(API, data=data, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "app.log"
    service = "app"
    if "--service" in sys.argv:
        service = sys.argv[sys.argv.index("--service") + 1]

    print(f"Argus agent watching '{path}'  ->  {API}")
    sent = 0
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        while True:
            line = f.readline()
            if line:
                if line.strip():
                    try:
                        ship(parse(line, service)); sent += 1
                        if sent % 10 == 0:
                            print(f"  shipped {sent} logs...")
                    except Exception as e:
                        print("  skip (backend down?):", e)
            else:
                time.sleep(0.4)   # no new line yet -> wait, then check again


if __name__ == "__main__":
    main()
