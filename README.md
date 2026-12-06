# Assam History Question Bank

Target: **20,000 validated Assam history MCQs**. Each record has 4 options, one
correct answer, and an explanation of at least 35 words.

## Locked decisions

| Item | Value |
|---|---|
| Total questions | **20,000** |
| Allocation | `data/plan.json` (7 topics, 36 subtopics) |
| Explanation | minimum 35 words (generator asks for 40+) |
| Language | `en` (change `language` in plan to `hi` or `as`) |
| Model | `gemini-2.5-flash` (change in plan) |

## What you need

| Item | Why | Cost |
|---|---|---|
| Google account + **Gemini API key** (aistudio.google.com) | Generate + verify | ~$8–20 for 20k |
| **GitHub** account | Version control, releases | Free |
| Python 3.10+ | Runs the scripts | Free |
| **Source material** (Assam State Archives, SCERT/NCERT, standard history books) | Facts must be grounded | Free–₹ |
| **Subject expert** | Review a random 1–2% sample | Optional, advised |

## Cost and time for 20,000

One question is roughly 150 output tokens, so 20k ≈ **3M output + 2M input**.

| Model | Input /1M | Output /1M | One pass | With verify pass |
|---|---|---|---|---|
| Gemini 2.5 Flash-Lite | $0.10 | $0.40 | ~$1.5 | ~$3 |
| Gemini 2.5 Flash | $0.30 | $2.50 | ~$8 | ~$18 |
| Gemini 2.5 Pro | $1.25 | $10.00 | ~$33 | ~$80 |

Batch API is ~50% cheaper (async). Time: 20,000 / 25 per call = **800 calls**;
at 10 requests/minute that is ~80 minutes plus retries. Live prices:
<https://ai.google.dev/pricing>

## Repo layout

```
schema/question.schema.json   JSON Schema for one record
data/plan.json                20,000 target + per-topic quotas
scripts/generate.py           plan-driven, resumable Gemini generator
scripts/build.py              merge shards -> validated JSON + stats
scripts/validate.py           rule checker for JSON / JSONL
data/sample.json              two valid example records
```

## Record format

```json
{
  "id": "AS-HIS-000001",
  "subject": "Assam History",
  "topic": "Ahom Kingdom",
  "subtopic": "Foundation by Sukaphaa and early expansion",
  "period": "Medieval",
  "difficulty": "easy",
  "language": "en",
  "question": "Who founded the Ahom kingdom in 1228 CE?",
  "options": ["Sukaphaa", "Rudra Singha", "Gadadhar Singha", "Pratap Singha"],
  "answer_index": 0,
  "explanation": "At least 35 words explaining why the answer is correct...",
  "source": "Ahom Buranji tradition"
}
```

## Usage

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY=...

# 1. inspect the 20k quota split (no API call)
python scripts/generate.py --plan data/plan.json --dry-run

# 2. generate (resumable: re-run to continue, stops at 20,000)
python scripts/generate.py --plan data/plan.json --out data/generated.jsonl

# 3. merge + validate into the final JSON
python scripts/build.py --input data/generated.jsonl --output data/assam_history.json

# 4. optional strict check
python scripts/validate.py data/assam_history.json --strict
```

To split work across runs or machines, write separate files
(`data/part-01.jsonl`, ...) and pass them all to `build.py` with a glob.

## Topic allocation (20,000)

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

1. Ground each subtopic in reliable sources and keep a fact sheet.
2. Generate with `generate.py`, validate every record automatically.
3. Dedup: exact here; add embedding-based near-duplicate check if needed.
4. Expert review of a random 1–2% sample; fix systematic errors.
5. Build final JSON, tag a GitHub release, optionally push to Hugging Face.
6. Optional: load into SQLite/Postgres and build a quiz app.

## Licensing

Do not copy text from copyrighted guidebooks. Use facts (not wording) from
public-domain or licensed sources, and keep the source for each question.
