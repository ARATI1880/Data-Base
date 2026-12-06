#!/usr/bin/env python3
"""Validate Assam History Q&A files.

Accepts either a JSON array or JSON Lines (.jsonl). Checks the project rules:
4 unique options, answer_index in 0..3, explanation >= 35 words, no duplicate
ids or questions.

Usage:
    python scripts/validate.py data/sample.json
    python scripts/validate.py data/*.jsonl --strict
"""
import argparse
import json
import re
import sys
from pathlib import Path

MIN_EXPLANATION_WORDS = 35
REQUIRED = (
    "id",
    "subject",
    "topic",
    "period",
    "difficulty",
    "language",
    "question",
    "options",
    "answer_index",
    "explanation",
)
DIFFICULTIES = {"easy", "medium", "hard"}
PERIODS = {"Ancient", "Medieval", "Modern", "Contemporary"}
LANGUAGES = {"en", "hi", "as"}
ID_RE = re.compile(r"^AS-HIS-\d{6}$")


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def validate_record(rec: dict) -> list[str]:
    errors: list[str] = []
    for key in REQUIRED:
        if key not in rec:
            errors.append(f"missing '{key}'")
    if errors:
        return errors

    if not isinstance(rec["id"], str) or not ID_RE.match(rec["id"]):
        errors.append("id must match AS-HIS-NNNNNN")

    if rec["subject"] != "Assam History":
        errors.append("subject must be 'Assam History'")
    if rec["period"] not in PERIODS:
        errors.append(f"period must be one of {sorted(PERIODS)}")
    if rec["difficulty"] not in DIFFICULTIES:
        errors.append("difficulty must be easy/medium/hard")
    if rec["language"] not in LANGUAGES:
        errors.append("language must be en/hi/as")

    question = str(rec["question"]).strip()
    if not question.endswith("?"):
        errors.append("question must end with '?'")

    options = rec["options"]
    if not isinstance(options, list) or len(options) != 4:
        errors.append("options must be a list of exactly 4")
    else:
        cleaned = [str(o).strip() for o in options]
        if any(not o for o in cleaned):
            errors.append("options must be non-empty")
        if len(set(cleaned)) != 4:
            errors.append("options must be unique")

    answer = rec["answer_index"]
    if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer <= 3:
        errors.append("answer_index must be an integer 0..3")

    wc = words(str(rec["explanation"]))
    if wc < MIN_EXPLANATION_WORDS:
        errors.append(f"explanation has {wc} words (< {MIN_EXPLANATION_WORDS})")

    return errors


def load(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text[0] == "[":
        data = json.loads(text)
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a JSON array")
        return data
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit non-zero on any warning (e.g. duplicate questions)",
    )
    args = parser.parse_args()

    total = 0
    bad = 0
    seen_ids: dict[str, str] = {}
    seen_questions: dict[str, str] = {}

    for path in args.files:
        try:
            records = load(path)
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"[FAIL] {path}: {exc}")
            return 2

        for i, rec in enumerate(records):
            total += 1
            where = f"{path}[{i}]"
            errors = validate_record(rec)
            if errors:
                bad += 1
                print(f"[FAIL] {where} id={rec.get('id', '?')}")
                for err in errors:
                    print(f"       - {err}")
                continue

            rid = rec["id"]
            if rid in seen_ids:
                bad += 1
                print(f"[FAIL] {where} duplicate id {rid} (first at {seen_ids[rid]})")
            else:
                seen_ids[rid] = where

            key = norm(rec["question"])
            if key in seen_questions:
                msg = f"{where} duplicate question (first at {seen_questions[key]})"
                if args.strict:
                    bad += 1
                    print(f"[FAIL] {msg}")
                else:
                    print(f"[WARN] {msg}")
            else:
                seen_questions[key] = where

    print(f"\nChecked {total} records: {total - bad} ok, {bad} failed")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
