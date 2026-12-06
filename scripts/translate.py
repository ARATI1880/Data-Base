#!/usr/bin/env python3
"""Translate generated questions into another language (default: Assamese).

Reads a JSONL of records that already contain English, adds the target
language to question/options/explanation while keeping option order and
answer_index unchanged. Resumable: records already present in the output are
skipped.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Example:
    python scripts/translate.py --input data/generated.jsonl \
        --output data/bilingual.jsonl --to as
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
    "You are a professional translator working on Assam history exam material. "
    "Translate faithfully: keep names, dates and facts unchanged, and keep the "
    "order of the options identical. Return ONLY valid JSON."
)

PROMPT = """Translate this Assam history multiple-choice question into {lang_name}.

Rules:
- Keep the meaning, names, dates and the ORDER of the four options exactly.
- Do not change which option is correct.
- The translated explanation must be at least {min_words} words.
- Output only JSON: {{"question":"...","options":["...","...","...","..."],"explanation":"..."}}

Question: {question}
Options: {options}
Explanation: {explanation}"""


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def valid_translation(obj: dict) -> bool:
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
        and words(exp) >= MIN_EXPLANATION_WORDS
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/bilingual.jsonl"))
    parser.add_argument("--to", default="as", choices=["as", "hi", "en"])
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--sleep", type=float, default=0.5)
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    lang = args.to

    done = {r["id"] for r in load_jsonl(args.output) if lang in r.get("question", {})}
    source = load_jsonl(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    translated = skipped = failed = 0
    with args.output.open("a", encoding="utf-8") as fh:
        for rec in source:
            if lang in rec.get("question", {}) or rec["id"] in done:
                skipped += 1
                continue

            en = rec["question"]["en"]
            prompt = PROMPT.format(
                lang_name=LANG_NAMES[lang], min_words=MIN_EXPLANATION_WORDS + 5,
                question=en,
                options=json.dumps(rec["options"]["en"], ensure_ascii=False),
                explanation=rec["explanation"]["en"],
            )

            result = None
            for attempt in range(1, 4):
                try:
                    resp = client.models.generate_content(
                        model=args.model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM,
                            response_mime_type="application/json",
                            temperature=0.3,
                        ),
                    )
                    obj = json.loads(resp.text)
                    if valid_translation(obj):
                        result = obj
                        break
                    raise ValueError("invalid translation")
                except Exception as exc:  # noqa: BLE001
                    print(f"  [retry {attempt}/3] {rec['id']}: {exc}")
                    time.sleep(2 * attempt)

            if result is None:
                failed += 1
                continue

            rec["question"][lang] = str(result["question"]).strip()
            rec["options"][lang] = [str(o).strip() for o in result["options"]]
            rec["explanation"][lang] = str(result["explanation"]).strip()
            rec["languages"] = sorted(set(rec.get("languages", [])) | {lang})
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            translated += 1
            fh.flush()
            if translated % 20 == 0:
                print(f"  translated {translated}, failed {failed}")
            time.sleep(args.sleep)

    print(f"\nDone. translated {translated}, skipped {skipped}, failed {failed}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
