# AGENTS.md

Repository memory for agents working on this question bank. Keep it current.

## What this repo is

AXOMEXAM DATABASE: a bilingual (English + Assamese) MCQ bank with a static
dashboard. `data/assam_history.json` is the source of truth; the dashboard reads
the sharded index (`data/manifest.json`, `data/chunks/`, `data/search/`).

## Data flow after any record change

```bash
python scripts/validate.py data/assam_history.json --require en as --strict
python scripts/build.py --input data/assam_history.json --output data/assam_history.json   # rewrites stats.json
python scripts/index_build.py --input data/assam_history.json --outdir data --chunk 500    # chunks, search, manifest, config
```

`build.py` drops duplicate ids and duplicate normalized English stems. When a
batch is allowed to keep duplicates (see policy below), write records directly
to `data/assam_history.json` and regenerate `stats.json` manually instead of
running `build.py`.

## Import workflow for an uploaded batch

1. Read the uploaded JSON. Map each question to `subject` / `topic` /
   `subtopic` from `data/taxonomy.json` (fall back to `data/plan.json`).
2. **Verify every answer before saving.** Never trust the answer key:
   - Mathematics: recompute the expression (units digit, arithmetic, etc.).
   - Reasoning: solve the puzzle/pattern independently.
   - GK: confirm the fact against a reliable source; drop or fix anything that
     does not check out.
   - Record `verified: true` only after the check passes.
3. Duplicate policy:
   - **Mathematics and Reasoning: duplicates are allowed to pass.** Do not
     filter a duplicate question stem out of these subjects.
   - **GK: duplicates must be verified and filtered out.** Remove exact and
     near-duplicate (same fact, reworded) questions.
   - Assam History and English: skip exact duplicate stems.
4. Assign ids by continuing the highest number for the subject prefix
   (`AS-HIS`, `GK`, `MATH`, `ENG`, `REAS`) with six digits.
5. Keep `en` + `as`. If the source is Hindi or Bengali, translate to `en` + `as`
   and keep the option order and `answer_index` unchanged.
6. Set `format` (`text` / `latex` / `mixed`) and keep `source` for the batch.
7. Commit the five data files, open a PR, and **merge it** (squash). Always
   merge after the checks pass; do not leave the PR open.
8. Do not commit the uploaded source JSON. It stays untracked, matching earlier
   batches.

## Record rules (enforced by `scripts/validate.py`)

- `id` = `<PREFIX>-NNNNNN`, subject must match the prefix.
- Question ends with `?`; exactly 4 unique options.
- `answer_index` is 0 to 3 and points at the same option in every language.
- Explanation is at least 35 words per language.
- `period`: Ancient / Medieval / Modern / Contemporary / General.
- `difficulty`: easy / medium / hard.
- Optional `format`, `diagram_svg` + `diagram_alt`.

## Files touched by a batch

`data/assam_history.json`, `data/chunks/page-*.json`, `data/manifest.json`,
`data/search/b*.json`, `data/stats.json`.

## Auth note

The environment `GITHUB_TOKEN` may be read-only for this repo. Pushing and
merging need the owner's token with write access; never commit a token or write
it into a tracked file.
