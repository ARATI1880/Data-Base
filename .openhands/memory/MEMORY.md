# Project Memory

## Assam History Question Bank (greenfield, /workspace/project)
- Goal locked at **20,000 MCQs**, 4 options, answer, explanation >=35 words. User speaks Hinglish.
- Allocation in data/plan.json: 7 topics / 36 subtopics (Ahom 6000, Modern/British 4000, Freedom 2600, Ancient Kamarupa 2400, Other medieval 2000, Post-independence 1600, Art/culture 1400).
- Record fields: id (AS-HIS-NNNNNN), subject, topic, subtopic, period, difficulty, language, question, options[4], answer_index (0-based), explanation, source.
- Scripts: generate.py (plan-driven, resumable, quota-enforcing, --dry-run), build.py (merge+validate+stats), validate.py (rules).
- Cost for 20k (~3M out/2M in tokens): Flash-Lite ~$1.5, Flash ~$8, Pro ~$33 one pass; verify pass ~2x. ~800 calls at 25/call.
- Decisions still open: language (en/hi/as, default en), source books, run paid generation.
