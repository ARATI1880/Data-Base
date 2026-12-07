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
| Model | `gemini-3.5-flash-lite` |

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
scripts/verify.py             batched independent re-solve to catch wrong keys
scripts/translate.py          batched Assamese translation (resumable)
scripts/build.py              merge shards -> validated JSON + stats
scripts/validate.py           rule checker (per language)
scripts/export.py             export to CSV / SQLite / JSONL
scripts/pipeline.py           quota-aware daily pipeline
scripts/run_daily.sh          one-shot wrapper for cron / GitHub Actions
scripts/github-actions-daily.yml   workflow template (copy to .github/workflows/)
scripts/server.py             local dashboard server + automation API
scripts/doctor.py             readiness check (key, deps, plan, API)
data/pipeline_status.json     last pipeline status for the dashboard
data/sample.json              two valid bilingual records
```

## Daily automation (quota-aware)

`scripts/pipeline.py` runs **generate -> verify -> translate -> build -> index**
and tracks API calls in `data/pipeline_state.json` against a daily limit.

- `--once` runs until the daily budget is used (for cron / GitHub Actions).
- `--loop` keeps running: when the quota is exhausted it sleeps until the next
  Pacific-midnight reset and starts again.
- Each stage gets a share of the budget (default 20% generate, 40% verify,
  40% translate). Every stage is batched: 25 questions per generation request,
  20 per verification request, 15 per translation request.
- Everything is resumable: JSONL files are appended, so a crash or restart
  continues where it stopped.

```bash
# show the plan without calling the API
python scripts/pipeline.py --dry-run

# one day, stop at 500 requests
python scripts/pipeline.py --once --daily-requests 500

# always-on machine: work, sleep until reset, repeat
python scripts/pipeline.py --loop --daily-requests 500
```

### Cron

```cron
15 13 * * * cd /path/to/Data-Base && bash scripts/run_daily.sh >> data/cron.log 2>&1
```

13:15 IST = 00:15 Pacific, just after the quota reset.

### GitHub Actions

`scripts/github-actions-daily.yml` runs every day at 08:15 UTC (13:45 IST),
runs the pipeline, commits the new data and pushes.

To enable it, copy the file to `.github/workflows/daily.yml` (GitHub UI or a
token with `workflow` scope), then add `GEMINI_API_KEY` under
Settings -> Secrets and variables -> Actions.

GitHub pauses scheduled workflows after 60 days without repository activity.

## Automation panel (start / stop / live status)

The dashboard sidebar has an **Automation** panel. On GitHub Pages it is
read-only and shows the last committed `data/pipeline_status.json`. To start
and stop the pipeline and see live logs, run the local server:

```bash
python scripts/server.py
# open http://127.0.0.1:8000
```

The panel shows today's used/limit, pending generation, verified and translated
counts, running/idle/error state, the last error, and the last log lines.

- **Start** runs `pipeline.py --once` (one day of work, then stops).
- **Stop** terminates the running pipeline.
- **Check** runs the readiness checks and prints PASS/FAIL in the log box.
- The page polls `/api/status` every 5 seconds.

### Readiness check

Before pressing Start, check that the system is ready:

```bash
python scripts/doctor.py          # config checks, no API call
python scripts/doctor.py --api    # also validates the key with one tiny request
```

Example output when the key is missing:

```
PASS  Python 3.10+: 3.13.15
PASS  google-genai: installed
FAIL  GEMINI_API_KEY: missing — add it to .env or export it, then restart
PASS  data/plan.json: 20,000 target · 7 topics · 36 subtopics
PASS  data/config.json: chunk 500 · buckets 1
PASS  data/ writable: yes

Not ready: GEMINI_API_KEY
```

`server.py` and `pipeline.py` load `.env` automatically. So the simplest fix is:

```bash
cp .env.example .env
# edit .env and set GEMINI_API_KEY=...
python scripts/server.py
```

API endpoints:

```
GET  /api/status
GET  /api/health
POST /api/start   {"mode":"once"|"loop","daily_requests":500}
POST /api/stop
```

The server binds to `127.0.0.1` by default and has **no authentication**. Do not
expose it publicly. For a remote machine, use a reverse proxy with auth, or use
cron / GitHub Actions instead.

## Dashboard (data manager preview)

`index.html` is a self-contained, responsive dashboard (no build step).

- KPI cards: questions, verified, languages, topics, subtopics, avg words
- Charts: by topic, difficulty, language coverage
- Search + filters: topic, subtopic, difficulty, language, verified, flagged, bookmarked
- Language switch: English / Assamese / Both
- Question detail modal with both languages and the correct option highlighted
- Data health: unverified, missing Assamese, short explanations, duplicates, bad answer index
- Flag / bookmark (saved in the browser), copy JSON
- Export the current view to JSON / JSONL / CSV
- Live tracking: polls `data/stats.json` every 10s and reloads when the build changes
- Works offline via **Open data** (choose any JSON/JSONL file)

```bash
python -m http.server 8000
# open http://localhost:8000
```

GitHub Pages: Settings -> Pages -> Deploy from branch -> `master` / root.
The dashboard then lives at `https://<user>.github.io/Data-Base/`.

## Scale architecture (up to 5,000,000 questions)

The dashboard never loads the whole dataset. `scripts/index_build.py` writes:

```
data/config.json           chunk size, search buckets, optional CDN base URLs
data/manifest.json         counts + subject tree + page map (KB-sized)
data/chunks/page-*.json    500 questions per shard
data/search/b*.json        token -> page numbers, split into buckets
```

Hierarchy: `subject` -> `topic` -> `subtopic` -> `subsubtopic`. Records are sorted
by that hierarchy, so every node maps to a contiguous page range. The dashboard
loads the manifest, then only the chunk(s) it needs.

Search uses hashed buckets (`djb2 % N`), so a query downloads only the few
buckets for its words. At 50,000 questions: manifest ~20 KB, each chunk ~750 KB,
and the whole search index ~800 KB across 25 buckets.

```bash
python scripts/build.py --input data/generated.jsonl --output data/assam_history.json ...
python scripts/index_build.py --input data/assam_history.json --outdir data --chunk 500
```

### 5 million questions: storage

At ~0.8-1.2 KB per bilingual record, 5M records are ~4-6 GB.

- GitHub keeps individual files under 100 MB (chunks are ~0.5 MB, fine), but a
  repository is only recommended up to ~1 GB and may reject very large pushes.
- Recommended for 5M: keep code + manifest on GitHub Pages, host `chunks/` and
  `search/` on Hugging Face Datasets, Cloudflare R2 or S3, then set:

```bash
python scripts/index_build.py --input data/assam_history.json --outdir data \
  --base-url https://cdn.example.com/assam \
  --search-base-url https://cdn.example.com/assam
```

`data/config.json` stores those URLs; the dashboard fetches chunks/search from
there while `manifest.json` stays local.

- Alternative: Git LFS (paid beyond 1 GB) or split by subject into separate repos.
- Chunks are 500 records; 5M = 10,000 files. Use `--chunk 2000` to cut file count.
- A global search scans at most 60 pages (30,000 questions) per query; **Scan more**
  extends it.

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

# 3. independently re-solve each question to catch wrong answer keys
python scripts/verify.py --input data/generated.jsonl \
    --out data/verification.jsonl --runs 2

# 4. translate to Assamese (resumable)
python scripts/translate.py --input data/generated.jsonl \
    --output data/bilingual.jsonl --to as

# 5. merge + validate, keeping only verified answers
python scripts/build.py --input data/bilingual.jsonl \
    --output data/assam_history.json --require en as \
    --verification data/verification.jsonl --require-pass

# 6. optional strict check
python scripts/validate.py data/assam_history.json --require en as --strict

# 7. export for other projects
python scripts/export.py --input data/assam_history.json --outdir data/export
```

Split work across runs or machines by writing `data/part-01.jsonl`, ... and
passing them all to `build.py` with a glob.

## Accuracy (no wrong answers)

Automated generation alone cannot guarantee zero wrong answers, especially on
regional history. The pipeline reduces errors in layers:

1. **Independent re-solve** (`verify.py`): the model answers each question
   without seeing the stored key, twice, once with shuffled options. The stored
   answer must match every pick, otherwise the record is `fail` or `uncertain`.
2. **Build gate** (`build.py --require-pass`): only `pass` records enter the
   final JSON; `verified: true` is set on them.
3. **Expert review**: a human checks all `fail`/`uncertain` records and a
   random 1–2% of the rest. This is the only step that can approach 100%.

Keep `data/verification.jsonl` in the repo as an audit trail.

## Export to any project

The final JSON is already portable. `export.py` also produces:

| Format | File | Use |
|---|---|---|
| JSON | `assam_history.json` | any app, direct import |
| JSONL | `questions.jsonl` | streaming / fine-tuning |
| CSV | `questions.csv` | Excel, Google Sheets, no-code tools |
| SQLite | `questions.db` | mobile apps, SQL queries |

```bash
python scripts/export.py --input data/assam_history.json --outdir data/export
```

SQLite table `questions` has `question_en/as`, `option_a..d_en/as`,
`answer_en/as`, `explanation_en/as`, plus `topic`, `difficulty`, `verified`.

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

## Subjects

The database now accepts five subjects, each with its own stable ID prefix:

| Subject | ID prefix | Period values |
| --- | --- | --- |
| Assam History | `AS-HIS` | Ancient / Medieval / Modern / Contemporary |
| GK | `GK` | General |
| Mathematics | `MATH` | General |
| English | `ENG` | General |
| Reasoning | `REAS` | General |

Per-subject topic plans live in `data/plan.json` under `subjects`. Existing
Assam History records and IDs remain valid. The validator checks that each
record's `subject` matches the prefix of its `id`.

## Languages

Uploads may be in **Assamese, Hindi, Bengali or English**, but every stored
record is normalised to **English + Assamese** (`en`, `as`). Hindi and Bengali
are source languages only; they are translated before saving.
