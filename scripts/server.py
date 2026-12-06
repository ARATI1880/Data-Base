#!/usr/bin/env python3
"""Local dashboard server with a tiny automation API.

Serves the static dashboard and exposes:
    GET  /api/status   pipeline state, pending counts, log tail
    GET  /api/health   {"ok": true}
    POST /api/start    {"mode": "once"|"loop", "daily_requests": 500}
    POST /api/stop     terminate the running pipeline

Binds to 127.0.0.1 by default. There is no authentication: do not expose it
publicly.

Usage:
    python scripts/server.py
    python scripts/server.py --port 8000
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "scripts"))
import doctor  # noqa: E402
PID_FILE = DATA / "pipeline.pid"
STATE_FILE = DATA / "pipeline_state.json"
STATUS_FILE = DATA / "pipeline_status.json"
LOG_FILE = DATA / "pipeline.log"


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def current_pid() -> int | None:
    try:
        return int(PID_FILE.read_text().strip())
    except Exception:
        return None


def pending() -> dict:
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import pipeline
        args = SimpleNamespace(
            plan=DATA / "plan.json",
            generated=DATA / "generated.jsonl",
            verification=DATA / "verification.jsonl",
            bilingual=DATA / "bilingual.jsonl",
        )
        return pipeline.pending(args)
    except Exception:
        return {}


def tail(lines: int = 12) -> list[str]:
    if not LOG_FILE.exists():
        return []
    text = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    return [line for line in text if line.strip()][-lines:]


def readiness() -> tuple[bool, list[str]]:
    checks = doctor.quick_checks()
    failed = [f"{c['name']}: {c['detail']}" for c in checks if not c["ok"]]
    return all(c["ok"] for c in checks), failed


def status_payload() -> dict:
    pid = current_pid()
    running = pid_alive(pid)
    extra = read_json(STATUS_FILE)
    state = read_json(STATE_FILE) or extra.get("state", {})
    recent = tail()
    ready, reasons = readiness()
    last_error = extra.get("last_error")
    if not last_error:
        for line in reversed(recent):
            low = line.lower()
            if "traceback" in low or "error" in low or "exited with" in low:
                last_error = line
                break
    return {
        "backend": True,
        "running": running,
        "pid": pid if running else None,
        "state": state,
        "pending": pending(),
        "mode": extra.get("mode"),
        "last_error": last_error,
        "recent": recent,
        "ready": ready,
        "reasons": reasons,
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj: dict, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/status"):
            return self.send_json(status_payload())
        if self.path.startswith("/api/check"):
            checks = doctor.run_checks(api=("api=1" in self.path))
            return self.send_json({"ready": all(c["ok"] for c in checks), "checks": checks})
        if self.path.startswith("/api/health"):
            return self.send_json({"ok": True})
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/start"):
            return self.start_pipeline()
        if self.path.startswith("/api/stop"):
            return self.stop_pipeline()
        self.send_error(404)

    def start_pipeline(self):
        if pid_alive(current_pid()):
            return self.send_json({"error": "pipeline is already running"}, 409)
        if not os.environ.get("GEMINI_API_KEY"):
            _, reasons = readiness()
            return self.send_json({
                "error": "GEMINI_API_KEY is not set. Add it to .env or export it, then restart the server.",
                "reasons": reasons,
            }, 400)

        length = int(self.headers.get("Content-Length", "0") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            body = {}
        mode = "loop" if body.get("mode") == "loop" else "once"
        daily = int(body.get("daily_requests", 500))

        cmd = [
            sys.executable, str(ROOT / "scripts/pipeline.py"),
            "--loop" if mode == "loop" else "--once",
            "--daily-requests", str(daily),
        ]
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        log = LOG_FILE.open("a", encoding="utf-8")
        proc = subprocess.Popen(
            cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        PID_FILE.write_text(str(proc.pid))
        return self.send_json({"ok": True, "pid": proc.pid, "mode": mode})

    def stop_pipeline(self):
        pid = current_pid()
        if not pid_alive(pid):
            PID_FILE.unlink(missing_ok=True)
            return self.send_json({"ok": True, "running": False})
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
        for _ in range(30):
            if not pid_alive(pid):
                break
            time.sleep(0.1)
        PID_FILE.unlink(missing_ok=True)
        return self.send_json({"ok": True, "running": False})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.host not in ("127.0.0.1", "localhost"):
        print("WARNING: this server has no auth; do not expose it publicly", file=sys.stderr)

    doctor.load_env()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Dashboard + automation API: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
