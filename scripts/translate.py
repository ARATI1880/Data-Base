#!/usr/bin/env python3
"""Batch-translate questions into another language (default: Assamese).

Reads a JSONL of records that already contain English, adds the target
language to question/options/explanation while keeping option order and
answer_index unchanged. Batching keeps quota use low: one request translates
up to --batch questions instead of one request per question.

Resumable: records already present in the output are skipped.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Examples:
    python scripts/translate.py --input data/generated.jsonl --dry-run
    python scripts/translate.py --input data/generated.jsonl \
        --output data/bilingual.jsonl --to as --batch 15 --max-calls 100
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

MIN_EXPLANATION_WORDS = 35
LANG_NAMES = {"as": "Assamese", "hi": "Hindi", "en": "English"}

SYSTEM = (
    "You are a professional translator working on exam material. Translate "
    "faithfully: keep names, dates and facts unchanged, and keep the order of "
    "the options identical. Return ONLY a JSON array."
)

PROMPT = """Translate each multiple-choice question into {lang_name}.

Rules for every item:
- Keep the meaning, names, dates and the ORDER of the four options exactly.
- Do not change which option is correct.
- The translated question must end with '?'.
- The translated explanation must be at least {min_words} words.

Return a JSON array with exactly one object per item:
[{{"id": "<id>", "question": "...", "options": ["...","...","...","..."], "explanation": "..."}}]

Items:
{items}"""


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def valid_translation(obj: dict, min_words: int) -> bool:
    try:
        q = str(obj["question"]).strip()
        opts = [str(o).strip() for o in obj["options"]]
        exp = str(obj["explanation"]).strip()
    except (KeyError, TypeError):
        return False
    return (
        q.endswith("?")
        and len(opts) == 4
        and len(set(opts)) == 4
        and all(opts)
        and words(exp) >= min_words
    )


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
        for key in ("results", "translations", "data", "items"):
            if isinstance(obj.get(key), list):
                return [x for x in obj[key] if isinstance(x, dict)]
    return []


def ask_batch(client, model: str, lang_name: str, records: list[dict]):
    from google.genai import types
    from gemini_retry import generate_json

    items = []
    for rec in records:
        items.append({
            "id": rec["id"],
            "question": rec["question"]["en"],
            "options": rec["options"]["en"],
            "explanation": rec["explanation"]["en"],
        })
    prompt = PROMPT.format(
        lang_name=lang_name,
        min_words=MIN_EXPLANATION_WORDS + 5,
        items=json.dumps(items, ensure_ascii=False, indent=1),
    )
    obj = generate_json(
        client, model, prompt,
        types.GenerateContentConfig(
            system_instruction=SYSTEM,
            response_mime_type="application/json",
            temperature=0.3,
        ),
    )
    return parse_items(obj)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/bilingual.jsonl"))
    parser.add_argument("--to", default="as", choices=["as", "hi", "en"])
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--batch", type=int, default=15,
                        help="questions translated per API call")
    parser.add_argument("--sleep", type=float, default=0.5)
    parser.add_argument("--max-calls", type=int, default=0,
                        help="stop after N API calls (0 = no limit)")
    parser.add_argument("--limit", type=int, default=0,
                        help="max questions to process this run (0 = all)")
    parser.add_argument("--stats", type=Path, default=None,
                        help="write JSON run stats here")
    parser.add_argument("--dry-run", action="store_true",
                        help="print pending counts without calling the API")
    args = parser.parse_args()

    lang = args.to
    source = load_jsonl(args.input)
    done = {r["id"] for r in load_jsonl(args.output) if lang in r.get("question", {})}
    pending = [r for r in source if r.get("id") not in done and lang not in r.get("question", {})]
    if args.limit:
        pending = pending[:args.limit]

    if args.dry_run:
        calls = (len(pending) + args.batch - 1) // args.batch
        print(f"records {len(source)} | translated {len(done)} | pending {len(pending)}")
        print(f"batches {calls} = ~{calls} calls")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    from gemini_retry import QuotaExhausted

    client = genai.Client(api_key=api_key)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    translated = failed = skipped = 0
    calls = 0
    quota_exhausted = False

    with args.output.open("a", encoding="utf-8") as fh:
        for start in range(0, len(pending), args.batch):
            if args.max_calls and calls >= args.max_calls:
                break
            chunk = pending[start:start + args.batch]
            calls += 1
            try:
                items = ask_batch(client, args.model, LANG_NAMES[lang], chunk)
            except QuotaExhausted:
                quota_exhausted = True
                print("  daily quota exhausted, stopping")
                break
            except Exception as exc:  # noqa: BLE001
                print(f"  [warn] batch {start // args.batch + 1}: {str(exc)[:90]}")
                items = []

            by_id = {str(x.get("id")): x for x in items}
            for rec in chunk:
                item = by_id.get(rec["id"])
                if not item or not valid_translation(item, MIN_EXPLANATION_WORDS):
                    failed += 1
                    continue
                rec["question"][lang] = str(item["question"]).strip()
                rec["options"][lang] = [str(o).strip() for o in item["options"]]
                rec["explanation"][lang] = str(item["explanation"]).strip()
                rec["languages"] = sorted(set(rec.get("languages", [])) | {lang})
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                translated += 1
            fh.flush()
            print(f"  batch {start // args.batch + 1}: +{translated} | failed {failed} | calls {calls}")
            time.sleep(args.sleep)

    print(f"\nDone. translated {translated}, failed {failed}, skipped {skipped}, calls {calls}")

    if args.stats:
        args.stats.parent.mkdir(parents=True, exist_ok=True)
        args.stats.write_text(json.dumps({
            "calls": calls,
            "translated": translated,
            "failed": failed,
            "quota_exhausted": quota_exhausted,
        }) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
