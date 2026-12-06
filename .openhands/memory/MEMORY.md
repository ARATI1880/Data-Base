# Project Memory

## Assam History Question Bank (greenfield, /workspace/project)
- Goal locked: **20,000 unique MCQs**, each in **English + Assamese** (hi slot also supported). 4 options, answer, explanation >=35 words per language. User speaks Hinglish.
- Record is bilingual-nested: question/options/explanation are objects keyed by "en","as","hi"; `languages` array lists present ones; answer_index shared across languages.
- Pipeline: generate.py (English, plan-driven/resumable) -> translate.py (adds Assamese) -> build.py (merge+validate+stats) -> validate.py.
- data/plan.json: 7 topics / 36 subtopics, total 20000 (Ahom 6000, Modern/British 4000, Freedom 2600, Ancient 2400, Other medieval 2000, Post-independence 1600, Art 1400); languages ["en","as"].
- Cost for 20k: gen ~3M out tokens; gen+translate ~6M. Flash ~$16, Flash-Lite ~$3, Pro ~$65. ~800 calls each pass.
- Open: source books, API key, run generation. Schema requires en; --require en as enforces bilingual.
