#!/usr/bin/env python3
"""Submit new and stale URLs from sitemap.xml to IndexNow (Bing, Yandex, Seznam, Naver...).

Runs in the daily GitHub Action after the site is pushed. Submits URLs that were never
sent before, plus anything not re-sent in RESUBMIT_DAYS, and records what it sent in
data/indexnow-state.json. Never fails the build.
"""
import json, os, re, sys, urllib.request, datetime, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "indexnow-state.json"
RESUBMIT_DAYS = 14
MAX_PER_RUN = 1000


def main() -> int:
    key = os.environ.get("INDEXNOW_KEY", "").strip()
    if not key:
        keys = [p.stem for p in ROOT.glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}", p.stem)]
        key = keys[0] if keys else ""
    if not key or not (ROOT / f"{key}.txt").exists():
        print("IndexNow: no key file found; skipping.")
        return 0
    sm = ROOT / "sitemap.xml"
    if not sm.exists():
        print("IndexNow: no sitemap.xml; skipping.")
        return 0
    urls = re.findall(r"<loc>\s*(https?://[^<\s]+)\s*</loc>", sm.read_text(encoding="utf-8"))
    if not urls:
        print("IndexNow: sitemap has no URLs; skipping.")
        return 0
    host = re.match(r"https?://([^/]+)", urls[0]).group(1)
    try:
        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    except Exception:
        state = {}
    today = datetime.date.today()
    def due(u):
        d = state.get(u)
        if not d:
            return True
        try:
            return (today - datetime.date.fromisoformat(d)).days >= RESUBMIT_DAYS
        except ValueError:
            return True
    todo = [u for u in urls if due(u)]
    todo.sort(key=lambda u: 0 if u not in state else 1)   # brand-new pages first
    todo = todo[:MAX_PER_RUN]
    if not todo:
        print("IndexNow: nothing new or stale to submit.")
        return 0
    body = json.dumps({"host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt", "urlList": todo}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        print(f"IndexNow: request failed ({e}); will retry next run.")
        return 0
    print(f"IndexNow: submitted {len(todo)} URL(s) for {host}; response {code}.")
    if code in (200, 202):
        for u in todo:
            state[u] = today.isoformat()
        live = set(urls)
        state = {u: d for u, d in state.items() if u in live}
        STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
