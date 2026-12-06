# Assam History Question Bank (English + Assamese)

Target: **20,000 unique MCQs**, each available in **English and Assamese**.
Every record has 4 options, one correct answer, and an explanation of at least
35 words per language.

## Locked decisions

| Item | Value |
|---|---|
| Unique questions | **20,000** |
| Languages | **en + as** (Hindi slot also supported) |
| Allocation | `data/plan.json` (7 topics, 36 subtopics) |
| Explanation | minimum 35 words per language |
| Model | `gemini-2.5-flash` |

## How two languages work

1. Generate in **English** first — facts are more reliable and easier to check.
2. **Translate** each record to Assamese with `translate.py`, keeping option
   order and `answer_index` unchanged.
3. Store both in one record, keyed by language:

```json
{
  "id": "AS-HIS-000002",
  "subject": "Assam History",
  "topic": "Ahom Kingdom",
  "subtopic": "Foundation by Sukaphaa and early expansion",
  "period": "Medieval",
  "difficulty": "easy",
  "languages": ["en", "as"],
  "question": {
    "en": "Who founded the Ahom kingdom in 1228 CE?",
    "as": "১২২৮ খ্ৰীষ্টাব্দত আহোম ৰাজ্যৰ প্ৰতিষ্ঠা কোনে কৰিছিল?"
  },
  "options": {
    "en": ["Sukaphaa", "Rudra Singha", "Gadadhar Singha", "Pratap Singha"],
    "as": ["চুকাফা", "ৰুদ্ৰ সিংহ", "গদাধৰ সিংহ", "প্ৰতাপ সিংহ"]
  },
  "answer_index": 0,
  "explanation": { "en": "...", "as": "..." },
  "source": "Ahom Buranji tradition"
}
```

## Repo layout

```
schema/question.schema.json   bilingual JSON Schema
data/plan.json                20,000 target + quotas + languages
scripts/generate.py           English generation (plan-driven, resumable)
scripts/translate.py          add Assamese (resumable)
scripts/build.py              merge shards -> validated JSON + stats
scripts/validate.py           rule checker (per language)
data/sample.json              two valid bilingual records
```

## Cost and time for 20,000

English generation: ~3M output + 2M input tokens. Assamese translation adds
roughly another 3M output. Total ~6M output.

| Model | One pass (gen) | Gen + translate |
|---|---|---|
| Gemini 2.5 Flash-Lite | ~$1.5 | ~$3 |
| Gemini 2.5 Flash | ~$8 | ~$16 |
| Gemini 2.5 Pro | ~$33 | ~$65 |

~800 generation calls + ~800 translation calls at 25 per call. Live prices:
<https://ai.google.dev/pricing>

## Usage

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY=...

# 1. check the 20k quota split (no API call)
python scripts/generate.py --plan data/plan.json --dry-run

# 2. generate English (resumable, stops at 20,000)
python scripts/generate.py --plan data/plan.json --out data/generated.jsonl

# 3. translate to Assamese (resumable)
python scripts/translate.py --input data/generated.jsonl \
    --output data/bilingual.jsonl --to as

# 4. merge + validate into the final JSON
python scripts/build.py --input data/bilingual.jsonl \
    --output data/assam_history.json --require en as

# 5. optional strict check
python scripts/validate.py data/assam_history.json --require en as --strict
```

Split work across runs or machines by writing `data/part-01.jsonl`, ... and
passing them all to `build.py` with a glob.

## Topic allocation (20,000 unique questions)

| Topic | Questions |
|---|---|
| Ahom Kingdom | 6,000 |
| Modern Assam and British Rule | 4,000 |
| Freedom Movement in Assam | 2,600 |
| Ancient Kamarupa | 2,400 |
| Other Medieval Kingdoms | 2,000 |
| Post-Independence Assam | 1,600 |
| Art, Culture and Religion | 1,400 |
| **Total** | **20,000** |

## Roadmap

1. Ground each subtopic in reliable sources; keep a fact sheet.
2. Generate English, validate every record automatically.
3. Translate to Assamese; validate length and option order.
4. Expert review of a random 1–2% sample in both languages.
5. Build final JSON, tag a GitHub release, optionally push to Hugging Face.
6. Optional: SQLite/Postgres + quiz app with a language switch.

## Licensing

Do not copy text from copyrighted guidebooks. Use facts (not wording) from
public-domain or licensed sources, and keep the source for each question.
