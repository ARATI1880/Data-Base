#!/usr/bin/env python3
"""Export the final question bank to CSV, SQLite and JSONL.

The JSON file in the repo is already portable; these formats make it easy to
drop into spreadsheets, mobile apps, or any SQL-backed project.

Usage:
    python scripts/export.py --input data/assam_history.json --outdir data/export
"""
import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path

LANGS = ("en", "as", "hi")


def load(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text[0] == "[":
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def flatten(rec: dict) -> dict:
    row = {
        "id": rec["id"],
        "subject": rec["subject"],
        "topic": rec["topic"],
        "subtopic": rec.get("subtopic", ""),
        "period": rec["period"],
        "difficulty": rec["difficulty"],
        "answer_index": rec["answer_index"],
        "source": rec.get("source", ""),
        "verified": rec.get("verified", False),
    }
    for lang in LANGS:
        if lang not in rec["question"]:
            continue
        row[f"question_{lang}"] = rec["question"][lang]
        for i, opt in enumerate(rec["options"][lang]):
            row[f"option_{chr(ord('a') + i)}_{lang}"] = opt
        row[f"answer_{lang}"] = rec["options"][lang][rec["answer_index"]]
        row[f"explanation_{lang}"] = rec["explanation"][lang]
    return row


def columns_for(records: list[dict]) -> list[str]:
    base = ["id", "subject", "topic", "subtopic", "period", "difficulty",
            "answer_index", "source", "verified"]
    cols = list(base)
    for lang in LANGS:
        if any(lang in r["question"] for r in records):
            cols.append(f"question_{lang}")
            cols.extend(f"option_{chr(ord('a') + i)}_{lang}" for i in range(4))
            cols.append(f"answer_{lang}")
            cols.append(f"explanation_{lang}")
    return cols


def write_csv(records: list[dict], path: Path) -> None:
    cols = columns_for(records)
    rows = [flatten(r) for r in records]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(records: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def write_sqlite(records: list[dict], path: Path) -> None:
    cols = columns_for(records)
    rows = [flatten(r) for r in records]
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        col_defs = ", ".join(
            f'"{c}" ' + ("INTEGER" if c in ("answer_index", "verified") else "TEXT")
            for c in cols
        )
        conn.execute(f"CREATE TABLE questions ({col_defs})")
        placeholders = ", ".join("?" for _ in cols)
        conn.executemany(
            f"INSERT INTO questions VALUES ({placeholders})",
            [[row.get(c) for c in cols] for row in rows],
        )
        conn.execute("CREATE INDEX idx_topic ON questions(topic)")
        conn.execute("CREATE INDEX idx_difficulty ON questions(difficulty)")
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/assam_history.json"))
    parser.add_argument("--outdir", type=Path, default=Path("data/export"))
    parser.add_argument("--formats", default="csv,sqlite,jsonl",
                        help="comma list of csv,sqlite,jsonl")
    args = parser.parse_args()

    records = load(args.input)
    if not records:
        print("ERROR: no records found", file=sys.stderr)
        return 1

    args.outdir.mkdir(parents=True, exist_ok=True)
    formats = {f.strip() for f in args.formats.split(",") if f.strip()}
    if "csv" in formats:
        write_csv(records, args.outdir / "questions.csv")
        print(f"csv     -> {args.outdir / 'questions.csv'}")
    if "jsonl" in formats:
        write_jsonl(records, args.outdir / "questions.jsonl")
        print(f"jsonl   -> {args.outdir / 'questions.jsonl'}")
    if "sqlite" in formats:
        write_sqlite(records, args.outdir / "questions.db")
        print(f"sqlite  -> {args.outdir / 'questions.db'}")
    print(f"exported {len(records)} records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
