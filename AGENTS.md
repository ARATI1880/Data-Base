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

`build.py` drops duplicate ids and duplicate normalized English stems. The
validator rejects duplicate stems in strict mode, so the final dataset must stay
unique.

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
   - **Mathematics and Reasoning: pass over exact duplicate stems** (skip them
     without extra review). Near-duplicates that differ in numbers or wording
     are kept.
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

## Data interpretation figures (added 2026-12-08, PR #73)

- `figure` objects live on the record (`figure` + `figure_id`); SVG is NOT stored per record.
- `data/figures.json` holds the rendered SVG once per figure (`{count, figures:{FIG-x:{type,title,alt,svg}}}`).
- `index.html` loads it once via `loadFigures()` and injects `S.figures[r.figure_id].svg` in the modal.
- Render: `python scripts/figure_svg.py data/assam_history.json --write data/figures.json`
- Check: `python scripts/figure_svg.py data/assam_history.json --check data/figures.json` (missing/extra/stale must be 0).
- Subtopic convention for this topic: Tables / Bar charts / Line graphs / Pie charts under topic "Data interpretation".
- Source stems are prefixed "In the table/bar chart/..." and all end with "?" — keep that shape.
