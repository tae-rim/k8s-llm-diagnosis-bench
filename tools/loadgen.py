"""Closed-loop load generator with persistent (keep-alive) HTTP connections,
like a pooling gateway. Prints one line per non-200 result and a summary every 10s.
Env: TARGET (host:port), THREADS, MAX_TOKENS, DURATION (s)."""
import http.client, json, os, threading, time
from collections import Counter

host, port = os.environ.get("TARGET", "llm-server:8000").split(":")
THREADS = int(os.environ.get("THREADS", "4"))
MAXTOK = int(os.environ.get("MAX_TOKENS", "32"))
DUR = float(os.environ.get("DURATION", "300"))
SYSTEM = ("You are a helpful assistant for a cloud operations team. Answer precisely and briefly. "
          * int(os.environ.get("PROMPT_REPEAT", "0")))
BODY = json.dumps({"model": "Qwen/Qwen2.5-0.5B-Instruct", "prompt": SYSTEM + "Explain Kubernetes in one paragraph.",
                   "max_tokens": MAXTOK})
stats, lock, t0 = Counter(), threading.Lock(), time.time()

def worker(i):
    conn = None
    while time.time() - t0 < DUR:
        try:
            if conn is None:
                conn = http.client.HTTPConnection(host, int(port), timeout=60)
            conn.request("POST", "/v1/completions", BODY, {"Content-Type": "application/json"})
            r = conn.getresponse(); data = r.read()
            key = str(r.status)
            if r.status != 200:
                print(f"{time.time()-t0:7.1f}s t{i} HTTP {r.status} {data[:160]!r}", flush=True)
            if r.getheader("connection", "").lower() == "close":
                conn.close(); conn = None
        except Exception as e:
            key = type(e).__name__
            print(f"{time.time()-t0:7.1f}s t{i} {key}: {str(e)[:120]}", flush=True)
            try: conn.close()
            except Exception: pass
            conn = None; time.sleep(0.2)
        with lock: stats[key] += 1

ths = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(THREADS)]
for t in ths: t.start()
while any(t.is_alive() for t in ths):
    time.sleep(10)
    with lock: print(f"{time.time()-t0:7.1f}s SUMMARY {dict(stats)}", flush=True)
