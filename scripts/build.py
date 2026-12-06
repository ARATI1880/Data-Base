#!/usr/bin/env python3
"""Merge generated JSONL shards into one validated JSON file.

Drops invalid records, de-duplicates by id and English question, attaches the
verification status (if a verification file is given), sorts by id, and prints
stats.

Usage:
    python scripts/build.py --input data/bilingual.jsonl \
        --output data/assam_history.json --require en as \
        --verification data/verification.jsonl --require-pass
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import norm, validate_record, words  # noqa: E402


def load(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text[0] == "[":
        data = json.loads(text)
        return data if isinstance(data, list) else []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def load_status(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    return {r["id"]: r["status"] for r in load(path) if "id" in r}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/assam_history.json"))
    parser.add_argument("--require", nargs="*", default=["en"],
                        help="languages every kept record must contain")
    parser.add_argument("--verification", type=Path, default=None,
                        help="verification.jsonl from verify.py")
    parser.add_argument("--require-pass", action="store_true",
                        help="keep only records whose verification status is 'pass'")
    args = parser.parse_args()

    require = tuple(args.require)
    status = load_status(args.verification)
    records: list[dict] = []
    seen_ids: set[str] = set()
    seen_q: set[str] = set()
    dropped = 0

    for path in args.input:
        for rec in load(path):
            if validate_record(rec, require):
                dropped += 1
                continue
            st = status.get(rec["id"])
            if args.require_pass and st != "pass":
                dropped += 1
                continue
            rid = rec["id"]
            key = norm(rec["question"]["en"])
            if rid in seen_ids or key in seen_q:
                dropped += 1
                continue
            if st is not None:
                rec["verified"] = st == "pass"
            seen_ids.add(rid)
            seen_q.add(key)
            records.append(rec)

    records.sort(key=lambda r: r["id"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"wrote {len(records)} records to {args.output} ({dropped} dropped)")
    if not records:
        return 0

    print(f"difficulty: {dict(Counter(r['difficulty'] for r in records))}")
    if status:
        verified = sum(1 for r in records if r.get("verified"))
        print(f"verified: {verified}/{len(records)}")
    for lang in sorted({l for r in records for l in r["question"]}):
        have = sum(1 for r in records if lang in r["question"])
        avg = sum(words(r["explanation"][lang]) for r in records if lang in r["explanation"]) / max(have, 1)
        print(f"{lang}: {have}/{len(records)} records, avg explanation {avg:.1f} words")
    print("by topic:")
    for topic, count in Counter(r["topic"] for r in records).most_common():
        print(f"  {count:5d}  {topic}")

    stats = {
        "total": len(records),
        "verified": sum(1 for r in records if r.get("verified")),
        "updated": datetime.now(timezone.utc).isoformat(),
        "by_topic": dict(Counter(r["topic"] for r in records)),
        "by_difficulty": dict(Counter(r["difficulty"] for r in records)),
        "by_language": {
            lang: sum(1 for r in records if lang in r["question"])
            for lang in sorted({l for r in records for l in r["question"]})
        },
    }
    stats_path = args.output.parent / "stats.json"
    stats_path.write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"stats   -> {stats_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
