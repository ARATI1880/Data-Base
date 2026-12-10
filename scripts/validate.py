#!/usr/bin/env python3
"""Validate bilingual Assam History Q&A files.

Accepts a JSON array or JSON Lines. English is always required; any other
language present in a record must also pass the same rules (4 unique options,
answer_index in 0..3, explanation >= 35 words, question ends with '?').

Usage:
    python scripts/validate.py data/sample.json
    python scripts/validate.py data/bilingual.jsonl --require as --strict
"""
import argparse
import json
import re
import sys
from pathlib import Path

MIN_EXPLANATION_WORDS = 35
SUBJECTS = {
    "Assam History": "AS-HIS",
    "GK": "GK",
    "Mathematics": "MATH",
    "English": "ENG",
    "Reasoning": "REAS",
}
REQUIRED = (
    "id",
    "subject",
    "topic",
    "period",
    "difficulty",
    "languages",
    "question",
    "options",
    "answer_index",
    "explanation",
)
DIFFICULTIES = {"easy", "medium", "hard"}
PERIODS = {"Ancient", "Medieval", "Modern", "Contemporary", "General"}
LANGS = {"en", "as", "hi", "bn"}
ID_RE = re.compile(r"^(AS-HIS|GK|MATH|ENG|REAS)-[0-9]{6}$")


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


FIG_TYPES = {"table", "pie", "bar", "line"}


def validate_figure(fig: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(fig, dict):
        return ["figure must be an object"]
    if not isinstance(fig.get("id"), str) or not fig["id"].startswith("FIG-"):
        errors.append("figure.id must start with FIG-")
    kind = fig.get("type")
    if kind not in FIG_TYPES:
        errors.append("figure.type must be table/pie/bar/line")
        return errors
    for field in ("title", "alt"):
        block = fig.get(field)
        if not isinstance(block, dict) or not str(block.get("en", "")).strip():
            errors.append(f"figure.{field}.en is required")

    if kind == "table":
        spec = fig.get("table") or {}
        cols = spec.get("columns") or []
        rows = spec.get("rows") or []
        keys = [c.get("key") for c in cols]
        if len(keys) < 2 or any(not k for k in keys):
            errors.append("figure.table.columns needs at least two keyed columns")
        if not rows:
            errors.append("figure.table.rows is empty")
        for i, row in enumerate(rows):
            missing = [k for k in keys if k not in row]
            if missing:
                errors.append(f"figure.table.rows[{i}] missing {missing}")
            for k in keys:
                if k in row and not isinstance(row[k], (int, float, str)):
                    errors.append(f"figure.table.rows[{i}].{k} must be a number or string")
    elif kind == "pie":
        spec = fig.get("pie") or {}
        slices = spec.get("slices") or []
        total = spec.get("total")
        if len(slices) < 2:
            errors.append("figure.pie.slices needs at least two slices")
        values = [s.get("value") for s in slices]
        if any(not isinstance(v, (int, float)) for v in values):
            errors.append("figure.pie slice values must be numbers")
        elif not isinstance(total, (int, float)):
            errors.append("figure.pie.total is required")
        elif abs(sum(values) - total) > 0.01:
            errors.append(f"figure.pie slices sum to {sum(values)} but total is {total}")
        for i, sl in enumerate(slices):
            if not isinstance(sl.get("label"), dict) or not sl["label"].get("en"):
                errors.append(f"figure.pie.slices[{i}].label.en is required")
    else:
        spec = fig.get(kind) or {}
        axis = spec.get("categories") if kind == "bar" else spec.get("x")
        series = spec.get("series") or []
        if not axis:
            errors.append(f"figure.{kind} axis labels are required")
        if not series:
            errors.append(f"figure.{kind}.series is empty")
        for i, sr in enumerate(series):
            vals = sr.get("values") or []
            if axis and len(vals) != len(axis):
                errors.append(f"figure.{kind}.series[{i}] has {len(vals)} values for {len(axis)} axis points")
            if any(not isinstance(v, (int, float)) for v in vals):
                errors.append(f"figure.{kind}.series[{i}] values must be numbers")
            if not isinstance(sr.get("name"), dict) or not sr["name"].get("en"):
                errors.append(f"figure.{kind}.series[{i}].name.en is required")
    return errors


def validate_lang(rec: dict, lang: str) -> list[str]:
    errors: list[str] = []

    q = rec["question"].get(lang)
    if not isinstance(q, str) or not q.strip():
        errors.append(f"{lang}: missing question")
    elif not q.strip().endswith("?"):
        errors.append(f"{lang}: question must end with '?'")

    opts = rec["options"].get(lang)
    if not isinstance(opts, list) or len(opts) != 4:
        errors.append(f"{lang}: options must be a list of 4")
    else:
        cleaned = [str(o).strip() for o in opts]
        if any(not o for o in cleaned):
            errors.append(f"{lang}: empty option")
        if len(set(cleaned)) != 4:
            errors.append(f"{lang}: duplicate options")

    exp = rec["explanation"].get(lang)
    if not isinstance(exp, str) or not exp.strip():
        errors.append(f"{lang}: missing explanation")
    else:
        wc = words(exp)
        if wc < MIN_EXPLANATION_WORDS:
            errors.append(f"{lang}: explanation {wc} words (< {MIN_EXPLANATION_WORDS})")

    return errors


def validate_record(rec: dict, require: tuple[str, ...] = ("en",)) -> list[str]:
    errors: list[str] = []
    for key in REQUIRED:
        if key not in rec:
            errors.append(f"missing '{key}'")
    if errors:
        return errors

    subject = rec.get("subject")
    prefix = SUBJECTS.get(subject)
    if not prefix:
        errors.append(f"subject must be one of {sorted(SUBJECTS)}")
    elif not isinstance(rec["id"], str) or not ID_RE.match(rec["id"]):
        errors.append("id must match <PREFIX>-NNNNNN")
    elif not rec["id"].startswith(prefix + "-"):
        errors.append(f"id prefix must be {prefix}")
    if rec["period"] not in PERIODS:
        errors.append(f"period must be one of {sorted(PERIODS)}")
    if rec["difficulty"] not in DIFFICULTIES:
        errors.append("difficulty must be easy/medium/hard")

    fmt = rec.get("format", "text")
    if fmt not in {"text", "latex", "mixed"}:
        errors.append("format must be text/latex/mixed")
    fig = rec.get("figure")
    if fig is not None:
        errors.extend(validate_figure(fig))

    svg = rec.get("diagram_svg")
    if svg is not None:
        if not isinstance(svg, str) or not svg.strip().lower().startswith("<svg"):
            errors.append("diagram_svg must be an inline <svg> string")
        if not str(rec.get("diagram_alt", "")).strip():
            errors.append("diagram_alt is required when diagram_svg is present")

    langs = rec["languages"]
    if not isinstance(langs, list) or not langs or any(l not in LANGS for l in langs):
        errors.append("languages must be a non-empty list of en/as/hi")

    answer = rec["answer_index"]
    if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer <= 3:
        errors.append("answer_index must be an integer 0..3")

    for field in ("question", "options", "explanation"):
        if not isinstance(rec[field], dict):
            errors.append(f"{field} must be an object keyed by language")
    if errors:
        return errors

    if not (set(rec["question"]) == set(rec["options"]) == set(rec["explanation"])):
        errors.append("language keys differ across question/options/explanation")

    for lang in require:
        if lang not in rec["question"]:
            errors.append(f"required language '{lang}' missing")
        else:
            errors += validate_lang(rec, lang)

    for lang in rec["question"]:
        if lang not in LANGS:
            errors.append(f"unknown language '{lang}'")
        elif lang not in require:
            errors += validate_lang(rec, lang)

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
    parser.add_argument("--require", nargs="*", default=["en"],
                        help="languages every record must contain (default: en)")
    parser.add_argument("--strict", action="store_true",
                        help="exit non-zero on duplicate questions too")
    args = parser.parse_args()

    require = tuple(args.require)
    total = bad = 0
    seen_ids: dict[str, str] = {}
    seen_q: dict[str, str] = {}

    for path in args.files:
        try:
            records = load(path)
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"[FAIL] {path}: {exc}")
            return 2

        for i, rec in enumerate(records):
            total += 1
            where = f"{path}[{i}]"
            errors = validate_record(rec, require)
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

            key = norm(rec["question"]["en"])
            if key in seen_q:
                msg = f"{where} duplicate question (first at {seen_q[key]})"
                if args.strict:
                    bad += 1
                    print(f"[FAIL] {msg}")
                else:
                    print(f"[WARN] {msg}")
            else:
                seen_q[key] = where

    print(f"\nChecked {total} records: {total - bad} ok, {bad} failed")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
