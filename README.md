# Assam History Question Bank

Goal: a validated JSON question bank of Assam history MCQs. Each record has 4
options, one correct answer, and an explanation of at least 35 words.

## What you actually need

| Item | Why | Cost |
|---|---|---|
| Google account + **Gemini API key** (AI Studio) or Vertex AI with billing | Generates and verifies questions | See cost table below |
| **GitHub** account | Version control, issues, releases, CI | Free |
| Python 3.10+ | Runs the scripts | Free |
| **Source material** (books, Assam State Archives, NCERT/SCERT, peer-reviewed papers) | Facts must come from somewhere; the model alone will hallucinate | Free–₹ |
| **Subject expert** (Assam history teacher) | Reviews a sample for accuracy | Optional, strongly advised |
| **Hugging Face** account (optional) | Host the final 200 MB+ dataset | Free |
| Budget for 2–3 passes | Generate, then verify, then dedup | See below |

### Reality check on "5 lakh"

Assam history has roughly **5,000–20,000 distinct verifiable facts**. Getting to
500,000 unique questions means ~25–100 variations per fact (who/what/when,
assertion–reason, negative, match-the-following). That is possible, but:

- Pure LLM generation will **duplicate and hallucinate**. Plan for a verification
  pass and embedding-based dedup.
- 500,000 records × ~400 bytes ≈ **200 MB**. GitHub blocks files over 100 MB, so
  split into shards (`part-0001.jsonl` ...) or use Git LFS / Hugging Face.
- A realistic path: **20k–50k gold questions** first, then template-based
  augmentation to reach 500k.

### Cost estimate (one full pass, ~75M output tokens)

| Model | Input /1M | Output /1M | Rough cost |
|---|---|---|---|
| Gemini 2.5 Flash-Lite | $0.10 | $0.40 | ~$35 |
| Gemini 2.5 Flash | $0.30 | $2.50 | ~$200 |
| Gemini 2.5 Pro | $1.25 | $10.00 | ~$800 |

Batch API is ~50% cheaper but async. Add 2–3× for verification and retries.
Check current prices at <https://ai.google.dev/pricing>.

## Repo layout

```
schema/question.schema.json   JSON Schema for one record
scripts/generate.py           Gemini generator (resumable, validated)
scripts/validate.py           Rule checker for JSON / JSONL
data/sample.json              Two valid example records
data/topics.txt               Starter topic list
```

## Record format

```json
{
  "id": "AS-HIS-000001",
  "subject": "Assam History",
  "topic": "Treaty of Yandabo",
  "period": "Modern",
  "difficulty": "easy",
  "language": "en",
  "question": "In which year was the Treaty of Yandabo signed?",
  "options": ["1824", "1826", "1828", "1830"],
  "answer_index": 1,
  "explanation": "At least 35 words explaining why the answer is correct...",
  "source": "Treaty of Yandabo, 1826"
}
```

## Usage

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add your GEMINI_API_KEY
export GEMINI_API_KEY=...

# validate the samples
python scripts/validate.py data/sample.json

# generate (resumable: re-run to continue)
python scripts/generate.py --topics data/topics.txt --per-topic 40 \
    --batches 5 --out data/generated.jsonl

# validate generated output
python scripts/validate.py data/generated.jsonl --strict
```

## Roadmap

1. Build a fact sheet per topic from reliable sources (cite each fact).
2. Generate questions grounded on the fact sheet, not on the model's memory.
3. Validate + dedup (validator here, embeddings for near-duplicates).
4. Expert review of a random 1–2% sample; fix systematic errors.
5. Shard into ≤50 MB files, tag a GitHub release, optionally push to Hugging Face.
6. Optional: load into SQLite/Postgres and build a quiz app on top.

## Licensing

Do not copy text from copyrighted guidebooks. Use facts (not wording) from
public-domain or licensed sources, and record the source for each question.
