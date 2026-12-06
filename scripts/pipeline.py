#!/usr/bin/env python3
"""Daily quota-aware pipeline: generate -> verify -> translate -> build -> index.

It tracks API calls in data/pipeline_state.json against a daily request limit
(default 500, the Gemini free-tier RPD). When the limit is reached it stops and
waits for the next Pacific-midnight reset, then resumes automatically.

Examples:
    python scripts/pipeline.py --dry-run
    python scripts/pipeline.py --once --daily-requests 500
    python scripts/pipeline.py --loop --daily-requests 500

Run --once from cron/GitHub Actions; use --loop for an always-on machine.
"""
import argparse
import atexit
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PACIFIC = ZoneInfo("America/Los_Angeles")


def load_env() -> None:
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


def now_pacific() -> datetime:
    return datetime.now(PACIFIC)


def pacific_date() -> str:
    return now_pacific().strftime("%Y-%m-%d")


def next_reset() -> datetime:
    tomorrow = (now_pacific() + timedelta(days=1)).date()
    return datetime.combine(tomorrow, datetime.min.time(), tzinfo=PACIFIC)


def log(msg: str, log_path: Path) -> None:
    line = f"[{now_pacific().strftime('%Y-%m-%d %H:%M:%S %Z')}] {msg}"
    print(line, flush=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def load_state(path: Path, limit: int) -> dict:
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    else:
        state = {}
    state.setdefault("date", pacific_date())
    state.setdefault("used", 0)
    state.setdefault("cycles", 0)
    state["limit"] = limit
    return state


def save_state(path: Path, state: dict) -> None:
    state["updated"] = now_pacific().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def write_status(path: Path, state: dict, info: dict, running: bool,
                 mode: str, last_error: str | None = None) -> None:
    try:
        recent = []
        log_path = path.parent / "pipeline.log"
        if log_path.exists():
            recent = [
                line for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                if line.strip()
            ][-12:]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "updated": now_pacific().isoformat(),
            "running": running,
            "mode": mode,
            "pid": os.getpid(),
            "state": state,
            "pending": info,
            "last_error": last_error,
            "recent": recent,
        }, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def reset_if_new_day(state: dict) -> bool:
    today = pacific_date()
    if state.get("date") != today:
        state["date"] = today
        state["used"] = 0
        state["cycles"] = 0
        return True
    return False


def count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip())


def count_ids(path: Path, lang: str | None = None) -> int:
    if not path.exists():
        return 0
    seen = set()
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if lang and lang not in rec.get("question", {}):
                continue
            if rec.get("id"):
                seen.add(rec["id"])
    return len(seen)


def plan_total(path: Path) -> int:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
        return sum(int(t.get("target", 0)) for t in plan.get("topics", []))
    except Exception:
        return 0


def allocate(remaining: int, shares: dict[str, float]) -> dict[str, int]:
    active = {k: v for k, v in shares.items() if v > 0}
    if not active or remaining <= 0:
        return {k: 0 for k in shares}
    out = {k: 0 for k in shares}
    if remaining < len(active):
        for key in sorted(active, key=lambda k: active[k], reverse=True)[:remaining]:
            out[key] = 1
        return out

    total = sum(active.values())
    left = remaining
    for key, share in active.items():
        value = int(remaining * share / total)
        out[key] = value
        left -= value
    order = sorted(active, key=lambda k: (remaining * active[k] / total) - out[k], reverse=True)
    i = 0
    while left > 0:
        out[order[i % len(order)]] += 1
        left -= 1
        i += 1
    return out


def read_stats(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def run(cmd: list[str], label: str, log_path: Path) -> int:
    log(f"run {label}: {' '.join(cmd[1:])}", log_path)
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0:
        log(f"{label} exited with {proc.returncode}", log_path)
    return proc.returncode


def pending(args) -> dict:
    gen_count = count_lines(args.generated)
    verified = count_ids(args.verification)
    translated = count_ids(args.bilingual, "as")
    total = plan_total(args.plan)
    return {
        "generated": gen_count,
        "verified": verified,
        "translated": translated,
        "plan_total": total,
        "gen_pending": max(0, total - gen_count),
        "verify_pending": max(0, gen_count - verified),
        "translate_pending": max(0, gen_count - translated),
    }


def build_and_index(args, log_path: Path) -> None:
    if args.no_build:
        return
    if not args.bilingual.exists() or args.bilingual.stat().st_size < 3:
        return
    run([
        sys.executable, str(ROOT / "scripts/build.py"),
        "--input", str(args.bilingual),
        "--output", str(args.final),
        "--require", "en", "as",
        "--verification", str(args.verification),
        "--require-pass",
    ], "build", log_path)
    if args.final.exists() and args.final.stat().st_size > 2:
        run([
            sys.executable, str(ROOT / "scripts/index_build.py"),
            "--input", str(args.final),
            "--outdir", str(args.data_dir),
            "--chunk", str(args.chunk),
        ], "index", log_path)


def run_cycle(args, state: dict, log_path: Path) -> str:
    remaining = max(0, int(state["limit"]) - int(state["used"]))
    if remaining <= 0:
        return "quota"

    info = pending(args)
    shares = {
        "generate": args.gen_share if info["gen_pending"] > 0 else 0,
        "verify": args.verify_share if info["verify_pending"] > 0 else 0,
        "translate": args.translate_share if info["translate_pending"] > 0 else 0,
    }
    budgets = allocate(remaining, shares)
    if sum(budgets.values()) == 0:
        log(f"no work left {info}", log_path)
        return "idle"

    log(f"cycle {state['cycles'] + 1}: remaining {remaining}, budgets {budgets}, pending {info}", log_path)

    stats_dir = args.data_dir / ".pipeline_stats"
    stats_dir.mkdir(parents=True, exist_ok=True)
    gen_stats = stats_dir / "generate.json"
    ver_stats = stats_dir / "verify.json"
    trans_stats = stats_dir / "translate.json"
    for p in (gen_stats, ver_stats, trans_stats):
        p.unlink(missing_ok=True)

    if budgets["generate"] > 0:
        run([
            sys.executable, str(ROOT / "scripts/generate.py"),
            "--plan", str(args.plan),
            "--out", str(args.generated),
            "--batch", str(args.batch_gen),
            "--max-calls", str(budgets["generate"]),
            "--stats", str(gen_stats),
        ], "generate", log_path)

    if budgets["verify"] > 0:
        run([
            sys.executable, str(ROOT / "scripts/verify.py"),
            "--input", str(args.generated),
            "--out", str(args.verification),
            "--model", args.model,
            "--batch", str(args.batch_verify),
            "--runs", str(args.runs),
            "--max-calls", str(budgets["verify"]),
            "--stats", str(ver_stats),
        ], "verify", log_path)

    if budgets["translate"] > 0:
        run([
            sys.executable, str(ROOT / "scripts/translate.py"),
            "--input", str(args.generated),
            "--output", str(args.bilingual),
            "--to", "as",
            "--model", args.model,
            "--batch", str(args.batch_translate),
            "--max-calls", str(budgets["translate"]),
            "--stats", str(trans_stats),
        ], "translate", log_path)

    used = 0
    quota = False
    for path in (gen_stats, ver_stats, trans_stats):
        stats = read_stats(path)
        used += int(stats.get("calls", 0) or 0)
        quota = quota or bool(stats.get("quota_exhausted"))
    if used == 0:
        log("no API calls made; check logs above", log_path)
        return "idle"

    state["used"] = min(int(state["limit"]), int(state["used"]) + used)
    state["cycles"] = int(state.get("cycles", 0)) + 1
    state["last_used"] = used
    if quota:
        state["used"] = int(state["limit"])
    save_state(args.state, state)
    write_status(args.status_file, state, pending(args), True, args.mode_label)

    if args.build_every_cycle:
        build_and_index(args, log_path)
    log(f"cycle done: used {used}, total {state['used']}/{state['limit']}", log_path)
    return "quota" if quota else "worked"


def sleep_until_reset(log_path: Path) -> None:
    reset = next_reset()
    seconds = max(60, int((reset - now_pacific()).total_seconds()) + 120)
    log(f"sleeping {seconds / 3600:.2f}h until {reset.isoformat()}", log_path)
    time.sleep(seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=ROOT / "data/plan.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--generated", type=Path, default=ROOT / "data/generated.jsonl")
    parser.add_argument("--verification", type=Path, default=ROOT / "data/verification.jsonl")
    parser.add_argument("--bilingual", type=Path, default=ROOT / "data/bilingual.jsonl")
    parser.add_argument("--final", type=Path, default=ROOT / "data/assam_history.json")
    parser.add_argument("--state", type=Path, default=ROOT / "data/pipeline_state.json")
    parser.add_argument("--status-file", type=Path, default=ROOT / "data/pipeline_status.json")
    parser.add_argument("--log", type=Path, default=ROOT / "data/pipeline.log")
    parser.add_argument("--daily-requests", type=int, default=500)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--batch-gen", type=int, default=25)
    parser.add_argument("--batch-verify", type=int, default=20)
    parser.add_argument("--batch-translate", type=int, default=15)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--chunk", type=int, default=500)
    parser.add_argument("--gen-share", type=float, default=0.2)
    parser.add_argument("--verify-share", type=float, default=0.4)
    parser.add_argument("--translate-share", type=float, default=0.4)
    parser.add_argument("--once", action="store_true", help="run until quota/work is done, then exit")
    parser.add_argument("--loop", action="store_true", help="run forever, sleeping until reset when done")
    parser.add_argument("--max-cycles", type=int, default=0)
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--build-every-cycle", action="store_true",
                        help="rebuild dashboard data after every cycle (slower)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    load_env()

    state = load_state(args.state, args.daily_requests)
    reset_if_new_day(state)
    args.mode_label = "loop" if args.loop else "once"

    if not args.dry_run:
        write_status(args.status_file, state, pending(args), True, args.mode_label)
        atexit.register(lambda: write_status(
            args.status_file, state, pending(args), False, args.mode_label))

    if args.dry_run:
        info = pending(args)
        remaining = max(0, args.daily_requests - int(state["used"]))
        shares = {
            "generate": args.gen_share if info["gen_pending"] > 0 else 0,
            "verify": args.verify_share if info["verify_pending"] > 0 else 0,
            "translate": args.translate_share if info["translate_pending"] > 0 else 0,
        }
        print(json.dumps({
            "date": state["date"], "used": state["used"], "limit": state["limit"],
            "remaining": remaining, "pending": info, "budgets": allocate(remaining, shares),
            "next_reset": next_reset().isoformat(),
        }, indent=2))
        return 0

    if not os.environ.get("GEMINI_API_KEY"):
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    cycles = 0
    while True:
        if reset_if_new_day(state):
            log("new Pacific day: quota reset", args.log)
            save_state(args.state, state)

        remaining = max(0, int(state["limit"]) - int(state["used"]))
        if remaining <= 0:
            if args.loop:
                sleep_until_reset(args.log)
                state["used"] = 0
                state["cycles"] = 0
                state["date"] = pacific_date()
                save_state(args.state, state)
                continue
            log("daily quota reached; exiting (use --loop to wait for reset)", args.log)
            build_and_index(args, args.log)
            return 0

        status = run_cycle(args, state, args.log)
        cycles += 1
        if args.max_cycles and cycles >= args.max_cycles:
            build_and_index(args, args.log)
            return 0

        if status == "quota":
            build_and_index(args, args.log)
            if args.loop:
                sleep_until_reset(args.log)
                state["used"] = 0
                state["cycles"] = 0
                state["date"] = pacific_date()
                save_state(args.state, state)
                continue
            return 0

        if status == "idle":
            build_and_index(args, args.log)
            if args.loop:
                sleep_until_reset(args.log)
                state["used"] = 0
                state["cycles"] = 0
                state["date"] = pacific_date()
                save_state(args.state, state)
                continue
            return 0

        if not args.loop:
            continue


if __name__ == "__main__":
    sys.exit(main())
