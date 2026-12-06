#!/usr/bin/env python3
"""Merge generated JSONL shards into one validated JSON file.

Drops invalid records, de-duplicates by id and question, sorts by id, and
prints stats (counts per topic, difficulty and language, average explanation
length).

Usage:
    python scripts/build.py --input data/generated.jsonl --output data/assam_history.json
    python scripts/build.py --input data/part-*.jsonl --output data/assam_history.json
"""
import argparse
import json
import sys
from collections import Counter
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/assam_history.json"))
    args = parser.parse_args()

    records: list[dict] = []
    seen_ids: set[str] = set()
    seen_q: set[str] = set()
    dropped = 0

    for path in args.input:
        for rec in load(path):
            if validate_record(rec):
                dropped += 1
                continue
            rid = rec["id"]
            key = norm(rec["question"])
            if rid in seen_ids or key in seen_q:
                dropped += 1
                continue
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
    if records:
        by_topic = Counter(r["topic"] for r in records)
        by_diff = Counter(r["difficulty"] for r in records)
        by_lang = Counter(r["language"] for r in records)
        avg_words = sum(words(r["explanation"]) for r in records) / len(records)
        print(f"avg explanation: {avg_words:.1f} words")
        print(f"difficulty: {dict(by_diff)}")
        print(f"language: {dict(by_lang)}")
        print("by topic:")
        for topic, count in by_topic.most_common():
            print(f"  {count:5d}  {topic}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
