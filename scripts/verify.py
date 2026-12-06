#!/usr/bin/env python3
"""Batch-verify questions by re-solving them independently.

For every batch the model gets the questions WITHOUT the stored answer, twice:
once in the original option order and once with options shuffled. The stored
answer must match every pick.

Batching keeps quota use low: one request checks up to --batch questions per
run instead of one request per question.

Status:
  pass       every pick equals the stored answer
  fail       no pick equals the stored answer (all agree on another option)
  uncertain  picks disagree, or fewer picks than runs
  error      the model returned nothing usable

Resumable: ids already in the output are skipped.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Examples:
    python scripts/verify.py --input data/generated.jsonl --dry-run
    python scripts/verify.py --input data/generated.jsonl \
        --out data/verification.jsonl --batch 20 --runs 2 --max-calls 100
"""
import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

SYSTEM = (
    "You are a strict exam answer-key checker. Solve every question "
    "independently. Never assume an option is correct because of its position. "
    "Return ONLY a JSON array."
)

PROMPT = """Check these {n} multiple-choice questions. For each one pick the single correct option.

Return a JSON array with exactly one object per question:
[{{"id": "<question id>", "answer_index": <0-3>, "confidence": <0-1>}}]

Questions:
{items}"""


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def parse_items(obj) -> list[dict]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for key in ("results", "answers", "data", "items"):
            if isinstance(obj.get(key), list):
                return [x for x in obj[key] if isinstance(x, dict)]
    return []


def ask_batch(client, model: str, records: list[dict], orders: list[list[int]]):
    from google.genai import types
    from gemini_retry import generate_json

    items = []
    for rec, order in zip(records, orders):
        opts = [rec["options"]["en"][i] for i in order]
        items.append({"id": rec["id"], "question": rec["question"]["en"], "options": opts})
    prompt = PROMPT.format(n=len(items), items=json.dumps(items, ensure_ascii=False, indent=1))
    obj = generate_json(
        client, model, prompt,
        types.GenerateContentConfig(
            system_instruction=SYSTEM,
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )
    return parse_items(obj)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/verification.jsonl"))
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--batch", type=int, default=20,
                        help="questions checked per API call")
    parser.add_argument("--runs", type=int, default=2,
                        help="independent solves per batch (>=2 recommended)")
    parser.add_argument("--sleep", type=float, default=0.3)
    parser.add_argument("--max-calls", type=int, default=0,
                        help="stop after N API calls (0 = no limit)")
    parser.add_argument("--limit", type=int, default=0,
                        help="max questions to process this run (0 = all)")
    parser.add_argument("--stats", type=Path, default=None,
                        help="write JSON run stats here")
    parser.add_argument("--dry-run", action="store_true",
                        help="print pending counts without calling the API")
    args = parser.parse_args()

    records = load_jsonl(args.input)
    done = {r["id"] for r in load_jsonl(args.out)}
    pending = [r for r in records if r.get("id") not in done]
    if args.limit:
        pending = pending[:args.limit]

    if args.dry_run:
        calls = (len(pending) + args.batch - 1) // args.batch * max(args.runs, 1)
        print(f"records {len(records)} | verified {len(done)} | pending {len(pending)}")
        print(f"batches {((len(pending) + args.batch - 1) // args.batch)} x {args.runs} runs = ~{calls} calls")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    from gemini_retry import QuotaExhausted

    client = genai.Client(api_key=api_key)
    args.out.parent.mkdir(parents=True, exist_ok=True)

    counts = {"pass": 0, "fail": 0, "uncertain": 0, "error": 0}
    calls = 0
    quota_exhausted = False

    with args.out.open("a", encoding="utf-8") as fh:
        for start in range(0, len(pending), args.batch):
            if args.max_calls and calls >= args.max_calls:
                break
            chunk = pending[start:start + args.batch]
            picks: dict[str, list[int]] = {r["id"]: [] for r in chunk}
            confs: dict[str, list[float]] = {r["id"]: [] for r in chunk}

            for run in range(max(args.runs, 1)):
                if args.max_calls and calls >= args.max_calls:
                    break
                orders = []
                for _ in chunk:
                    order = list(range(4))
                    if run > 0:
                        random.shuffle(order)
                    orders.append(order)

                calls += 1
                try:
                    items = ask_batch(client, args.model, chunk, orders)
                except QuotaExhausted:
                    quota_exhausted = True
                    break
                except Exception as exc:  # noqa: BLE001
                    print(f"  [warn] batch {start // args.batch + 1}: {str(exc)[:90]}")
                    items = []

                by_id = {str(x.get("id")): x for x in items}
                for rec, order in zip(chunk, orders):
                    item = by_id.get(rec["id"])
                    if not item:
                        continue
                    try:
                        idx = int(item["answer_index"])
                        conf = float(item.get("confidence", 0.5))
                    except (KeyError, TypeError, ValueError):
                        continue
                    if 0 <= idx <= 3:
                        picks[rec["id"]].append(order[idx])
                        confs[rec["id"]].append(conf)
                time.sleep(args.sleep)

            if quota_exhausted:
                break

            for rec in chunk:
                p = picks[rec["id"]]
                stored = rec["answer_index"]
                if not p:
                    status = "error"
                elif len(p) < args.runs:
                    status = "uncertain"
                elif all(x == stored for x in p):
                    status = "pass"
                elif all(x != stored for x in p) and len(set(p)) == 1:
                    status = "fail"
                else:
                    status = "uncertain"
                counts[status] += 1
                fh.write(json.dumps({
                    "id": rec["id"],
                    "stored": stored,
                    "picks": p,
                    "confidence": confs[rec["id"]],
                    "status": status,
                }) + "\n")
            fh.flush()
            print(f"  batch {start // args.batch + 1}: {counts} | calls {calls}")
            if quota_exhausted:
                print("  daily quota exhausted, stopping")
                break

    print(f"\nDone. {counts} | calls {calls}")
    total = sum(counts.values())
    if total:
        print(f"pass rate: {counts['pass'] / total:.1%}")

    if args.stats:
        args.stats.parent.mkdir(parents=True, exist_ok=True)
        args.stats.write_text(json.dumps({
            "calls": calls,
            "counts": counts,
            "quota_exhausted": quota_exhausted,
        }) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
