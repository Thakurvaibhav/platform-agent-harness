#!/usr/bin/env python3
"""dupin: a local situational-awareness dashboard.

Discovers every collector under collect/, polls it on its own tier, and serves the
aggregate at 127.0.0.1. Stdlib only, /usr/bin/python3 (3.9). The collector contract
lives in CONTRACT.md; nothing here is panel-specific.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
COLLECT_DIR = Path(os.environ.get("DUPIN_COLLECT_DIR") or (BASE / "collect"))
CACHE_DIR = Path(os.environ.get("DUPIN_CACHE_DIR") or (BASE / ".cache"))
# Rows that must never claim the summary line, as "<panel>:<label prefix>" (e.g. "auth:AWS").
# The operator's call, not the collector's: the row still renders with its own status.
URGENT_MUTE = tuple(
    (p.split(":", 1)[0].strip().lower(), p.split(":", 1)[1].strip().lower())
    for p in os.environ.get("DUPIN_URGENT_MUTE", "").split() if ":" in p)


def muted(panel_name, row):
    label = str(row.get("label") or "").strip().lower()
    name = panel_name.strip().lower()
    return any(name == pn and label.startswith(pfx) for pn, pfx in URGENT_MUTE)


PANEL_CACHE_DIR = CACHE_DIR / "panels"
TEMPLATE = BASE / "template.html"
PORT = int(os.environ.get("DUPIN_PORT") or 8787)

TIERS = {1: {"interval": 15, "timeout": 10}, 2: {"interval": 180, "timeout": 30}}
DEFAULT_TIER = 2
DEFAULT_ORDER = 100
META_TIMEOUT = 10

PANELS = []
_states = {}
_lock = threading.Lock()


def log(msg):
    sys.stderr.write("%s dupin: %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg))
    sys.stderr.flush()


def blank_state():
    return {
        "ok": False,
        "rows": [],
        "groups": [],
        "error": "waiting for first run",
        "light": None,
        "ts": 0.0,
        "last_success_ts": None,
        "last_rows": [],
        "last_groups": [],
    }


def failed(error, light=None):
    return {"ok": False, "rows": [], "groups": [], "error": error, "light": light}


def clean_light(value):
    return value if value in ("ok", "crit") else None


def read_meta(path):
    try:
        proc = subprocess.run(
            [str(path), "meta"], capture_output=True, text=True,
            errors="replace", timeout=META_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        log("skipping %s: meta timed out after %ds" % (path.name, META_TIMEOUT))
        return None
    except OSError as exc:
        log("skipping %s: meta could not run (%s)" % (path.name, exc))
        return None
    if proc.returncode != 0:
        log("skipping %s: meta exited %d (%s)"
            % (path.name, proc.returncode, (proc.stderr or "").strip()[:200]))
        return None
    try:
        raw = json.loads(proc.stdout)
    except ValueError as exc:
        log("skipping %s: meta is not valid JSON (%s)" % (path.name, exc))
        return None
    if not isinstance(raw, dict):
        log("skipping %s: meta is not a JSON object" % path.name)
        return None
    try:
        tier = int(raw.get("tier", DEFAULT_TIER))
        order = int(raw.get("order", DEFAULT_ORDER))
    except (TypeError, ValueError):
        log("skipping %s: meta tier/order are not numbers" % path.name)
        return None
    if tier not in TIERS:
        log("skipping %s: meta tier %r is not one of %s"
            % (path.name, tier, sorted(TIERS)))
        return None
    name = str(raw.get("name") or path.stem)
    return {
        "name": name,
        "title": str(raw.get("title") or name),
        "tier": tier,
        "order": order,
        "path": path,
    }


def discover():
    panels = []
    seen = set()
    for path in sorted(COLLECT_DIR.glob("*.sh")):
        meta = read_meta(path)
        if meta is None:
            continue
        if meta["name"] in seen:
            log("skipping %s: duplicate panel name %r" % (path.name, meta["name"]))
            continue
        seen.add(meta["name"])
        panels.append(meta)
    panels.sort(key=lambda p: (p["order"], p["name"]))
    return panels


def cache_path(name):
    return PANEL_CACHE_DIR / ("%s.json" % name)


def write_cache(name, payload):
    target = cache_path(name)
    tmp = target.with_suffix(".json.tmp")
    try:
        tmp.write_text(payload, encoding="utf-8")
        os.replace(str(tmp), str(target))
    except OSError as exc:
        log("could not write cache for %s: %s" % (name, exc))


def load_cache(panels):
    for panel in panels:
        try:
            raw = json.loads(cache_path(panel["name"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        state = {key: raw.get(key, default) for key, default in blank_state().items()}
        state["groups"] = clean_groups(panel["name"], state["groups"])
        state["last_groups"] = clean_groups(panel["name"], state["last_groups"])
        with _lock:
            _states[panel["name"]] = state
        log("restored %s from cache" % panel["name"])


def clean_groups(name, value):
    if value is None:
        return []
    if not isinstance(value, list):
        log("%s: groups is %s, not a list: ignoring" % (name, type(value).__name__))
        return []
    groups = []
    for item in value:
        key = item.get("key") if isinstance(item, dict) else None
        if not isinstance(key, str) or not key:
            log("%s: dropping a group with no usable key" % name)
            continue
        group = {"key": key,
                 "label": str(item.get("label") or key),
                 "hidden": item.get("hidden") is True}
        # Optional: the number the toggle shows, when the rows behind it are a
        # subset of what the group stands for. bool is an int, so exclude it.
        count = item.get("count")
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            group["count"] = count
        groups.append(group)
    return groups


def run_collector(panel, timeout):
    try:
        proc = subprocess.run(
            [str(panel["path"]), "run"], capture_output=True, text=True,
            errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return failed("timed out after %ds" % timeout)
    except OSError as exc:
        return failed("could not run collector: %s" % exc)
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip()[:200] or "no stderr"
        return failed("collector exited %d: %s" % (proc.returncode, detail))
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        return failed("stdout is not JSON: %s" % (proc.stdout.strip()[:200] or "empty"))
    if not isinstance(payload, dict):
        return failed("stdout is not a JSON object")
    if payload.get("ok") is not True:
        return failed(str(payload.get("error") or "collector reported failure"),
                      clean_light(payload.get("light")))
    rows = payload.get("rows")
    return {"ok": True,
            "rows": rows if isinstance(rows, list) else [],
            "groups": clean_groups(panel["name"], payload.get("groups")),
            "light": clean_light(payload.get("light")),
            "error": None}


def record(name, result):
    now = time.time()
    with _lock:
        state = _states[name]
        state["ok"] = result["ok"]
        state["error"] = result["error"]
        state["light"] = result["light"]
        state["ts"] = now
        state["rows"] = result["rows"]
        state["groups"] = result["groups"]
        if result["ok"]:
            state["last_rows"] = result["rows"]
            state["last_groups"] = result["groups"]
            state["last_success_ts"] = now
        payload = json.dumps(state)
    write_cache(name, payload)


def collect_once(panel, timeout):
    try:
        record(panel["name"], run_collector(panel, timeout))
    except Exception as exc:  # a broken collector must not take its tier's loop down
        log("collector %s raised %r" % (panel["name"], exc))
        record(panel["name"], failed("internal error: %s" % exc))


def tier_loop(panels, tier, stop):
    interval = TIERS[tier]["interval"]
    timeout = TIERS[tier]["timeout"]
    while not stop.is_set():
        started = time.time()
        # Daemon threads rather than a pool: a collector still running at shutdown must
        # not hold the interpreter open waiting on its subprocess.
        workers = [threading.Thread(target=collect_once, args=(p, timeout), daemon=True)
                   for p in panels]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        if stop.wait(max(0.0, interval - (time.time() - started))):
            break


def build_data():
    now = time.time()
    with _lock:
        # A shallow copy suffices: record() rebinds these keys and never mutates the
        # lists in place, so a concurrent poll cannot tear the snapshot.
        snapshots = [(p, dict(_states[p["name"]])) for p in PANELS]
    panels = []
    urgent = []
    for panel, state in snapshots:
        interval = TIERS[panel["tier"]]["interval"]
        stale = (not state["ok"]) or (now - state["ts"] > interval * 3)
        rows = state["rows"] if state["ok"] else state["last_rows"]
        groups = state["groups"] if state["ok"] else state["last_groups"]
        hidden = set(g["key"] for g in groups if g["hidden"])
        panels.append({
            "name": panel["name"],
            "title": panel["title"],
            "tier": panel["tier"],
            "order": panel["order"],
            "ok": state["ok"],
            "error": state["error"],
            "light": state.get("light"),
            "ts": state["ts"],
            "last_success_ts": state["last_success_ts"],
            "stale": stale,
            "groups": groups,
            "rows": rows,
        })
        for row in rows:
            if not isinstance(row, dict) or not row.get("urgent"):
                continue
            # A band the reader chose to collapse cannot also be demanding attention
            # right now: enforced here so no collector can get it wrong.
            group = row.get("group")
            if (not isinstance(group, str) or group not in hidden) \
                    and not muted(panel["name"], row):
                item = dict(row)
                item["panel"] = panel["name"]
                item["stale"] = stale
                urgent.append(item)
    return {"generated_at": now, "panels": panels, "urgent": urgent}


class Handler(BaseHTTPRequestHandler):
    server_version = "dupin"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/":
            try:
                self._respond(200, TEMPLATE.read_bytes(), "text/html; charset=utf-8")
            except OSError as exc:
                self._respond(500, ("template.html unreadable: %s" % exc).encode("utf-8"),
                              "text/plain; charset=utf-8")
        elif route == "/data.json":
            self._respond(200, json.dumps(build_data()).encode("utf-8"), "application/json")
        elif route == "/healthz":
            self._respond(200, b"ok", "text/plain; charset=utf-8")
        else:
            self._respond(404, b"not found", "text/plain; charset=utf-8")

    def _respond(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def prune_orphan_caches():
    """Drop cached panels whose collector file is gone, so `status` stops
    reporting a panel that no longer exists. Keyed on the script's absence, not
    on discovery: a collector that is merely broken this run still fails `meta`,
    and deleting its cache would throw away the last good payload it had."""
    for cached in PANEL_CACHE_DIR.glob("*.json"):
        if not (COLLECT_DIR / ("%s.sh" % cached.stem)).exists():
            try:
                cached.unlink()
                log("pruned cache for removed collector %r" % cached.stem)
            except OSError as exc:
                log("could not prune %s: %s" % (cached, exc))


def main():
    global PANELS
    PANEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    prune_orphan_caches()
    PANELS = discover()
    if PANELS:
        log("panels: %s" % ", ".join("%s(t%d)" % (p["name"], p["tier"]) for p in PANELS))
    else:
        log("no usable collectors in %s: serving an empty dashboard" % COLLECT_DIR)
    for panel in PANELS:
        _states[panel["name"]] = blank_state()
    load_cache(PANELS)

    stop = threading.Event()
    for tier in sorted(TIERS):
        in_tier = [p for p in PANELS if p["tier"] == tier]
        if in_tier:
            threading.Thread(target=tier_loop, args=(in_tier, tier, stop),
                             daemon=True).start()

    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    httpd.daemon_threads = True

    def shutdown(signum, _frame):
        log("signal %d received, shutting down" % signum)
        stop.set()
        # shutdown() blocks until serve_forever() returns, and this handler runs on the
        # thread that is serving: calling it inline would deadlock.
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    log("listening on http://127.0.0.1:%d" % PORT)
    try:
        httpd.serve_forever()
    finally:
        stop.set()
        httpd.server_close()
        log("stopped")


if __name__ == "__main__":
    main()
