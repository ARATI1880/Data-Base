#!/usr/bin/env python3
"""Independently re-solve questions to catch wrong answer keys.

For every record the model is asked to pick the correct option WITHOUT being
shown the stored answer, twice: once in the original order and once with the
options shuffled. The stored answer must match every pick.

Status:
  pass       every pick equals the stored answer
  fail       no pick equals the stored answer (all agree on another option)
  uncertain  picks disagree with each other or with the stored answer
  error      the model returned nothing usable

Resumable: ids already in the output are skipped.

Requires: pip install google-genai
Env:      GEMINI_API_KEY

Example:
    python scripts/verify.py --input data/generated.jsonl \
        --out data/verification.jsonl --runs 2
"""
import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

SYSTEM = (
    "You are a strict exam answer-key checker for Assam history. "
    "Pick the single correct option. If you are unsure, lower your confidence. "
    "Return ONLY JSON."
)

PROMPT = """Question: {question}

Options:
0) {o0}
1) {o1}
2) {o2}
3) {o3}

Which option is correct? Return JSON: {{"answer_index": <0-3>, "confidence": <0-1>}}"""


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def ask(client, model: str, question: str, options: list[str]) -> tuple[int, float] | None:
    from google.genai import types

    prompt = PROMPT.format(
        question=question, o0=options[0], o1=options[1], o2=options[2], o3=options[3]
    )
    try:
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM,
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        obj = json.loads(resp.text)
        idx = int(obj["answer_index"])
        conf = float(obj.get("confidence", 0.5))
        if 0 <= idx <= 3:
            return idx, conf
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] {exc}")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/verification.jsonl"))
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--runs", type=int, default=2,
                        help="independent solves per question (>=2 recommended)")
    parser.add_argument("--sleep", type=float, default=0.3)
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: set GEMINI_API_KEY", file=sys.stderr)
        return 2

    from google import genai
    client = genai.Client(api_key=api_key)

    done = {r["id"] for r in load_jsonl(args.out)}
    records = load_jsonl(args.input)
    args.out.parent.mkdir(parents=True, exist_ok=True)

    counts = {"pass": 0, "fail": 0, "uncertain": 0, "error": 0}
    with args.out.open("a", encoding="utf-8") as fh:
        for rec in records:
            if rec["id"] in done:
                continue
            question = rec["question"]["en"]
            options = rec["options"]["en"]
            stored = rec["answer_index"]

            picks: list[int] = []
            confs: list[float] = []
            for run in range(args.runs):
                order = list(range(4))
                if run > 0:
                    random.shuffle(order)
                presented = [options[i] for i in order]
                res = ask(client, args.model, question, presented)
                if res is not None:
                    picks.append(order[res[0]])
                    confs.append(res[1])
                time.sleep(args.sleep)

            if not picks:
                status = "error"
            elif all(p == stored for p in picks):
                status = "pass"
            elif all(p != stored for p in picks) and len(set(picks)) == 1:
                status = "fail"
            else:
                status = "uncertain"

            counts[status] += 1
            fh.write(json.dumps({
                "id": rec["id"],
                "stored": stored,
                "picks": picks,
                "confidence": confs,
                "status": status,
            }) + "\n")
            fh.flush()
            if sum(counts.values()) % 50 == 0:
                print(f"  checked {sum(counts.values())}: {counts}")

    print(f"\nDone. {counts}")
    total = sum(counts.values())
    if total:
        print(f"pass rate: {counts['pass'] / total:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
