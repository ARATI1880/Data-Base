#!/usr/bin/env python3
"""Generate Assam History MCQs with the Gemini API, driven by a plan file.

The plan (data/plan.json) sets the total target and a per-topic quota split
across subtopics. Generation is resumable: existing records in the output
JSONL are counted, so re-running continues where it stopped and stops once
every quota is met.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Examples:
    python scripts/generate.py --plan data/plan.json --dry-run
    python scripts/generate.py --plan data/plan.json --out data/generated.jsonl
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

MIN_EXPLANATION_WORDS = 35
PERIODS = {"Ancient", "Medieval", "Modern", "Contemporary"}
DIFFICULTIES = {"easy", "medium", "hard"}

SYSTEM = (
    "You are an expert on the history of Assam, India, writing exam-style "
    "multiple-choice questions. Only use well-established historical facts. "
    "If you are unsure about a fact, do not invent it. Return ONLY valid JSON."
)

PROMPT = """Create {n} multiple-choice questions about: {subtopic}
Broad topic: {topic} (period: {period})

Rules:
- Exactly 4 options, all distinct, only one correct.
- The question must end with '?'.
- The explanation must be at least {min_words} words and must say why the
  correct option is right, with concrete names, dates or context.
- Mix difficulty: roughly 40% easy, 40% medium, 20% hard.
- Do not repeat any question in this batch.
- Output language: {language}.

Return a JSON array. Each element:
{{
  "question": "...?",
  "options": ["...", "...", "...", "..."],
  "answer_index": 0,
  "explanation": "...",
  "difficulty": "easy|medium|hard",
  "source": "optional reference"
}}"""


def words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def qhash(question: str) -> str:
    return hashlib.sha1(norm(question).encode()).hexdigest()


def clean_record(raw: dict, topic: str, subtopic: str, period: str,
                 language: str) -> dict | None:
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

    difficulty = raw.get("difficulty", "medium")
    if difficulty not in DIFFICULTIES:
        difficulty = "medium"

    return {
        "subject": "Assam History",
        "topic": topic,
        "subtopic": subtopic,
        "period": period if period in PERIODS else "Modern",
        "difficulty": difficulty,
        "languages": [language],
        "question": {language: question},
        "options": {language: options},
        "answer_index": answer,
        "explanation": {language: explanation},
        "source": str(raw.get("source", "")).strip(),
    }


def key_of(rec: dict) -> str:
    return f"{rec.get('topic', '')}||{rec.get('subtopic', '')}"


def load_seen(path: Path) -> tuple[set[str], set[str], dict[str, int]]:
    ids: set[str] = set()
    hashes: set[str] = set()
    counts: dict[str, int] = {}
    if not path.exists():
        return ids, hashes, counts
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        ids.add(rec.get("id", ""))
        q = rec.get("question", "")
        if isinstance(q, dict):
            q = q.get("en", "") or next(iter(q.values()), "")
        hashes.add(qhash(str(q)))
        k = key_of(rec)
        counts[k] = counts.get(k, 0) + 1
    return ids, hashes, counts


def next_id(seen_ids: set[str]) -> str:
    n = 1
    while True:
        rid = f"AS-HIS-{n:06d}"
        if rid not in seen_ids:
            return rid
        n += 1


def distribute(total: int, n: int) -> list[int]:
    base, rem = divmod(total, n)
    return [base + (1 if i < rem else 0) for i in range(n)]


def write_stats(path: Path | None, calls: int, written: int, dropped: int,
                quota_exhausted: bool = False) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "calls": calls,
        "written": written,
        "dropped": dropped,
        "quota_exhausted": quota_exhausted,
    }) + "\n", encoding="utf-8")


def call_model(client, model: str, prompt: str, attempts: int = 6) -> list | None:
    from google.genai import types
    from gemini_retry import generate_json

    try:
        batch = generate_json(
            client, model, prompt,
            types.GenerateContentConfig(
                system_instruction=SYSTEM,
                response_mime_type="application/json",
                temperature=0.9,
            ),
            attempts=attempts,
        )
        return batch if isinstance(batch, list) else None
    except Exception as exc:  # noqa: BLE001
        from gemini_retry import QuotaExhausted
        if isinstance(exc, QuotaExhausted):
            raise
        print(f"  [skip] {str(exc)[:90]}")
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("data/plan.json"))
    parser.add_argument("--out", type=Path, default=Path("data/generated.jsonl"))
    parser.add_argument("--batch", type=int, default=25,
                        help="questions requested per API call")
    parser.add_argument("--sleep", type=float, default=1.0)
    parser.add_argument("--max-calls", type=int, default=0,
                        help="stop after N API calls (0 = no limit)")
    parser.add_argument("--stats", type=Path, default=None,
                        help="write JSON run stats here")
    parser.add_argument("--dry-run", action="store_true",
                        help="print quotas and exit without calling the API")
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    language = plan.get("language", "en")
    model = plan.get("model", "gemini-2.5-flash")
    min_words = plan.get("min_explanation_words", MIN_EXPLANATION_WORDS)
    topics = plan["topics"]

    quotas: list[tuple[str, str, str, int]] = []
    for t in topics:
        subs = t["subtopics"]
        for sub, q in zip(subs, distribute(t["target"], len(subs))):
            quotas.append((t["topic"], sub, t["period"], q))

    total_target = sum(q for *_, q in quotas)
    print(f"plan: {total_target} questions across {len(topics)} topics "
          f"({len(quotas)} subtopics), model={model}, language={language}")

    if args.dry_run:
        for topic, sub, period, q in quotas:
            print(f"  {q:5d}  {topic} / {sub} [{period}]")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    client = genai.Client(api_key=api_key)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    seen_ids, seen_hashes, counts = load_seen(args.out)
    done = sum(counts.values())
    print(f"resuming: {done} records already present")

    from gemini_retry import QuotaExhausted

    calls = 0
    written = dropped = 0
    quota_exhausted = False
    with args.out.open("a", encoding="utf-8") as fh:
        for topic, sub, period, quota in quotas:
            need = quota - counts.get(f"{topic}||{sub}", 0)
            while need > 0:
                if args.max_calls and calls >= args.max_calls:
                    print(f"reached --max-calls={args.max_calls}, stopping")
                    fh.flush()
                    write_stats(args.stats, calls, written, dropped, quota_exhausted)
                    print(f"\nDone. wrote {written}, dropped {dropped}.")
                    return 0

                n = min(args.batch, need)
                prompt = PROMPT.format(
                    n=n, topic=topic, subtopic=sub, period=period,
                    min_words=min_words + 5, language=language,
                )
                calls += 1
                try:
                    batch = call_model(client, model, prompt)
                except QuotaExhausted:
                    print("  daily quota exhausted, stopping")
                    quota_exhausted = True
                    break
                if batch is None:
                    print(f"  [skip] {sub}: no response")
                    time.sleep(args.sleep * 3)
                    continue

                accepted = 0
                for raw in batch:
                    rec = clean_record(raw, topic, sub, period, language)
                    if rec is None:
                        dropped += 1
                        continue
                    h = qhash(rec["question"][language])
                    if h in seen_hashes:
                        dropped += 1
                        continue
                    rid = next_id(seen_ids)
                    rec = {"id": rid, **rec}
                    seen_ids.add(rid)
                    seen_hashes.add(h)
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written += 1
                    accepted += 1
                    need -= 1
                    if need <= 0:
                        break
                fh.flush()
                print(f"  {topic} / {sub}: +{accepted} (need {max(need, 0)}) "
                      f"| total {done + written}")
                time.sleep(args.sleep)
            if quota_exhausted:
                break

    write_stats(args.stats, calls, written, dropped, quota_exhausted)
    print(f"\nDone. wrote {written}, dropped {dropped}, calls {calls}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
