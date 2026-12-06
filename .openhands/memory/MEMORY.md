# Project Memory

## Assam History Question Bank (greenfield, /workspace/project)
- Goal locked: **20,000 unique MCQs**, each in **English + Assamese** (hi slot supported). 4 options, answer, explanation >=35 words per language. User speaks Hinglish.
- Bilingual-nested record: question/options/explanation keyed by "en","as","hi"; `languages` array; shared answer_index; optional `verified` bool.
- Pipeline: generate.py (English, plan quotas) -> verify.py (independent re-solve x2, shuffled, pass/fail/uncertain) -> translate.py (Assamese) -> build.py (merge, --require-pass gate) -> validate.py -> export.py (csv/sqlite/jsonl).
- Accuracy stance: automation cannot guarantee 100%; layers = independent verify + build gate + expert review of fails/uncertain + 1-2% sample.
- data/plan.json: 7 topics/36 subtopics, 20000 total; languages ["en","as"].
- Cost 20k: gen ~3M out tokens; +verify (2 runs) and +translate ~6M more. Flash ~$16-30, Flash-Lite ~$3-6, Pro ~$65-130.
- Open: source books, API key, run generation.
