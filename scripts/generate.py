#!/usr/bin/env python3
"""Generate Assam History MCQs with the Gemini API.

Writes JSON Lines so the run is resumable: already-written ids/questions are
skipped on restart. Every record is validated before it is written; invalid
records are dropped and counted.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Example:
    python scripts/generate.py \
        --topics data/topics.txt \
        --per-topic 40 \
        --out data/generated.jsonl
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from pathlib import Path

MIN_EXPLANATION_WORDS = 35

SYSTEM = (
    "You are an expert on the history of Assam, India, writing exam-style "
    "multiple-choice questions. Only use well-established historical facts. "
    "If you are unsure about a fact, do not invent it. Return ONLY valid JSON."
)

PROMPT = """Create {n} multiple-choice questions about: {topic}

Rules:
- Exactly 4 options, all distinct, only one correct.
- Question text must end with '?'.
- The explanation must be at least {min_words} words and must state why the
  correct option is right, with concrete names, dates or context.
- Do not repeat any question in this batch.
- Output language: {language}.

Return a JSON array. Each element:
{{
  "topic": "{topic}",
  "period": "Ancient|Medieval|Modern|Contemporary",
  "difficulty": "easy|medium|hard",
  "question": "...?",
  "options": ["...", "...", "...", "..."],
  "answer_index": 0,
  "explanation": "...",
  "source": "optional reference"
}}"""


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def qhash(question: str) -> str:
    return hashlib.sha1(norm(question).encode()).hexdigest()


def clean_record(raw: dict, topic: str, language: str) -> dict | None:
    try:
        options = [str(o).strip() for o in raw["options"]]
        answer = int(raw["answer_index"])
        question = str(raw["question"]).strip()
        explanation = str(raw["explanation"]).strip()
    except (KeyError, TypeError, ValueError):
        return None

    if len(options) != 4 or len(set(options)) != 4 or any(not o for o in options):
        return None
    if not 0 <= answer <= 3:
        return None
    if not question.endswith("?"):
        return None
    if words(explanation) < MIN_EXPLANATION_WORDS:
        return None

    period = raw.get("period", "Modern")
    if period not in {"Ancient", "Medieval", "Modern", "Contemporary"}:
        period = "Modern"
    difficulty = raw.get("difficulty", "medium")
    if difficulty not in {"easy", "medium", "hard"}:
        difficulty = "medium"

    return {
        "subject": "Assam History",
        "topic": topic,
        "period": period,
        "difficulty": difficulty,
        "language": language,
        "question": question,
        "options": options,
        "answer_index": answer,
        "explanation": explanation,
        "source": str(raw.get("source", "")).strip(),
    }


def load_seen(path: Path) -> tuple[set[str], set[str]]:
    ids: set[str] = set()
    hashes: set[str] = set()
    if not path.exists():
        return ids, hashes
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        ids.add(rec.get("id", ""))
        hashes.add(qhash(rec.get("question", "")))
    return ids, hashes


def next_id(seen_ids: set[str], start: int) -> str:
    n = start
    while True:
        rid = f"AS-HIS-{n:06d}"
        if rid not in seen_ids:
            return rid
        n += 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topics", type=Path, required=True,
                        help="text file, one topic per line")
    parser.add_argument("--per-topic", type=int, default=20,
                        help="questions to request per topic per batch")
    parser.add_argument("--batches", type=int, default=1,
                        help="how many generation rounds per topic")
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--language", default="en", choices=["en", "hi", "as"])
    parser.add_argument("--out", type=Path, default=Path("data/generated.jsonl"))
    parser.add_argument("--id-start", type=int, default=1)
    parser.add_argument("--sleep", type=float, default=1.0,
                        help="seconds between API calls")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    topics = [t.strip() for t in args.topics.read_text(encoding="utf-8").splitlines() if t.strip()]
    if not topics:
        print("ERROR: no topics found", file=sys.stderr)
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    seen_ids, seen_hashes = load_seen(args.out)
    print(f"resuming: {len(seen_ids)} ids already present")

    written = dropped = 0
    with args.out.open("a", encoding="utf-8") as fh:
        for topic in topics:
            for _ in range(args.batches):
                prompt = PROMPT.format(
                    n=args.per_topic, topic=topic,
                    min_words=MIN_EXPLANATION_WORDS + 5, language=args.language,
                )
                try:
                    resp = client.models.generate_content(
                        model=args.model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM,
                            response_mime_type="application/json",
                            temperature=0.9,
                        ),
                    )
                    batch = json.loads(resp.text)
                    if not isinstance(batch, list):
                        raise ValueError("response is not a JSON array")
                except Exception as exc:  # noqa: BLE001
                    print(f"[WARN] {topic}: {exc}")
                    time.sleep(args.sleep * 3)
                    continue

                for raw in batch:
                    rec = clean_record(raw, topic, args.language)
                    if rec is None:
                        dropped += 1
                        continue
                    h = qhash(rec["question"])
                    if h in seen_hashes:
                        dropped += 1
                        continue
                    rid = next_id(seen_ids, args.id_start)
                    rec = {"id": rid, **rec}
                    seen_ids.add(rid)
                    seen_hashes.add(h)
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                fh.flush()
                print(f"{topic}: +{written} total, {dropped} dropped")
                time.sleep(args.sleep)

    print(f"\nDone. wrote {written} new records, dropped {dropped}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
