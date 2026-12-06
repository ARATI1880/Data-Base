#!/usr/bin/env python3
"""Readiness check for the question-bank pipeline.

Usage:
    python scripts/doctor.py            # config checks, no API call
    python scripts/doctor.py --api      # also validates the key with one tiny call
    python scripts/doctor.py --json
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_env() -> None:
    """Load KEY=VALUE pairs from .env without overriding the real environment."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def mask_key(key: str) -> str:
    if len(key) <= 8:
        return "set"
    return f"{key[:4]}…{key[-4:]}"


def check_python() -> dict:
    version = sys.version_info
    ok = version >= (3, 10)
    return {
        "name": "Python 3.10+",
        "ok": ok,
        "detail": f"{version.major}.{version.minor}.{version.micro}",
    }


def check_dependency() -> dict:
    try:
        from google import genai  # noqa: F401
        return {"name": "google-genai", "ok": True, "detail": "installed"}
    except Exception as exc:
        return {"name": "google-genai", "ok": False, "detail": f"missing ({exc})"}


def check_key() -> dict:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return {"name": "GEMINI_API_KEY", "ok": True, "detail": mask_key(key)}
    return {
        "name": "GEMINI_API_KEY",
        "ok": False,
        "detail": "missing — add it to .env or export it, then restart",
    }


def check_plan() -> dict:
    path = DATA / "plan.json"
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
        total = int(plan.get("target_total", 0))
        topics = len(plan.get("topics", []))
        subtopics = sum(len(t.get("subtopics", [])) for t in plan.get("topics", []))
        return {
            "name": "data/plan.json",
            "ok": total > 0,
            "detail": f"{total:,} target · {topics} topics · {subtopics} subtopics",
        }
    except Exception as exc:
        return {"name": "data/plan.json", "ok": False, "detail": str(exc)}


def check_config() -> dict:
    path = DATA / "config.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        return {
            "name": "data/config.json",
            "ok": True,
            "detail": f"chunk {cfg.get('chunk_size')} · buckets {cfg.get('search_buckets')}",
        }
    except Exception as exc:
        return {"name": "data/config.json", "ok": False, "detail": str(exc)}


def check_writable() -> dict:
    try:
        probe = DATA / ".doctor-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return {"name": "data/ writable", "ok": True, "detail": "yes"}
    except Exception as exc:
        return {"name": "data/ writable", "ok": False, "detail": str(exc)}


def check_api(model: str) -> dict:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return {
            "name": "Gemini API key works",
            "ok": False,
            "detail": "skipped — GEMINI_API_KEY missing",
        }
    try:
        from google import genai
        client = genai.Client(api_key=key)
        response = client.models.generate_content(model=model, contents="Reply with OK")
        text = (getattr(response, "text", "") or "").strip().replace("\n", " ")
        return {"name": "Gemini API key works", "ok": True, "detail": text[:60] or "OK"}
    except Exception as exc:
        return {"name": "Gemini API key works", "ok": False, "detail": str(exc)[:220]}


def quick_checks() -> list[dict]:
    """Cheap checks suitable for the dashboard status poll."""
    load_env()
    return [check_python(), check_dependency(), check_key(), check_plan()]


def run_checks(api: bool = False, model: str = "gemini-3.5-flash-lite") -> list[dict]:
    load_env()
    checks = [
        check_python(),
        check_dependency(),
        check_key(),
        check_plan(),
        check_config(),
        check_writable(),
    ]
    if api:
        checks.append(check_api(model))
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", action="store_true", help="make one tiny Gemini call")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    checks = run_checks(api=args.api, model=args.model)
    ready = all(c["ok"] for c in checks)

    if args.json:
        print(json.dumps({"ready": ready, "checks": checks}, indent=2))
        return 0 if ready else 1

    for check in checks:
        print(f"{'PASS' if check['ok'] else 'FAIL'}  {check['name']}: {check['detail']}")
    if ready:
        print("\nReady to run.")
        return 0
    failed = [c["name"] for c in checks if not c["ok"]]
    print(f"\nNot ready: {', '.join(failed)}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
