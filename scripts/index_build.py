#!/usr/bin/env python3
"""Build a scalable, sharded index for the dashboard.

Outputs:
  data/config.json            chunk size, search buckets, optional base URLs
  data/manifest.json          counts + subject/topic tree + page map (small)
  data/chunks/page-XXXXX.json sharded questions (CHUNK per file)
  data/search/bXXX.json       token -> page numbers, split into buckets

Records are sorted by subject/topic/subtopic/subsubtopic/id so every category
occupies a contiguous range. The dashboard reads the manifest for counts and
fetches only the pages and search buckets it needs.

For very large datasets the chunks/search files can live on external storage
(Hugging Face, Cloudflare R2, S3). Pass --base-url and --search-base-url.
"""
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

CHUNK = 500
STOP = {
    "the", "and", "of", "in", "to", "a", "an", "is", "was", "were", "by", "for",
    "on", "at", "as", "with", "from", "that", "this", "which", "who", "what",
    "when", "where", "it", "its", "his", "her", "their", "are", "be", "been",
    "has", "had", "have", "not", "or", "but", "if", "then", "than", "into",
    "during", "after", "before", "between", "under", "over", "also", "all",
    "any", "can", "could", "did", "do", "does", "how", "more", "most", "no",
    "only", "other", "some", "such", "these", "those", "up", "out", "about",
    "against", "because", "while", "through", "both", "each", "few", "own",
    "same", "so", "too", "very", "will", "would", "should", "may", "might",
    "must", "one", "two", "আৰু", "এই", "সেই", "এটা", "হৈছে", "আছিল", "কৰা",
}


def words(text: str) -> int:
    return len((text or "").split())


def tokens(text: str):
    for raw in re.split(r"[\s\u200c\u200d]+", (text or "").lower()):
        t = raw.strip(".,;:!?()[]{}\"'“”‘’—–-/\\|<>*#%&+=~`^")
        if len(t) >= 2 and t not in STOP:
            yield t


def bucket_of(token: str, buckets: int) -> int:
    h = 5381
    for ch in token:
        h = ((h * 33) + ord(ch)) & 0xFFFFFFFF
    return h % buckets


def record_text(r: dict) -> str:
    parts = [r.get("subject", ""), r.get("topic", ""), r.get("subtopic", ""), r.get("subsubtopic", "")]
    for lang in ("en", "as", "hi"):
        q = r.get("question", {})
        o = r.get("options", {})
        e = r.get("explanation", {})
        if isinstance(q, dict):
            parts.append(q.get(lang, ""))
            parts.extend(o.get(lang, []) or [])
            parts.append(e.get(lang, ""))
    return " ".join(str(p) for p in parts if p)


def load_records(path: Path) -> list:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def build(records: list, outdir: Path, chunk_size: int, make_search: bool,
          buckets: int, base_url: str, search_base_url: str) -> dict:
    records.sort(key=lambda r: (
        r.get("subject", ""), r.get("topic", ""), r.get("subtopic", "") or "",
        r.get("subsubtopic", "") or "", r.get("id", ""),
    ))
    chunks_dir = outdir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for old in chunks_dir.glob("page-*.json"):
        old.unlink()

    total_pages = math.ceil(len(records) / chunk_size)
    for i in range(total_pages):
        part = records[i * chunk_size:(i + 1) * chunk_size]
        (chunks_dir / f"page-{i:05d}.json").write_text(
            json.dumps(part, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )

    subjects = {}
    for idx, r in enumerate(records):
        page = idx // chunk_size
        subject = r.get("subject") or "Uncategorised"
        topic = r.get("topic") or "Uncategorised"
        sub = r.get("subtopic") or ""
        subsub = r.get("subsubtopic") or ""
        verified = 1 if r.get("verified") else 0

        sn = subjects.setdefault(subject, {
            "name": subject, "count": 0, "verified": 0, "first_page": page,
            "first_index": idx, "topics": {},
        })
        sn["count"] += 1
        sn["verified"] += verified
        tn = sn["topics"].setdefault(topic, {
            "name": topic, "count": 0, "verified": 0, "first_page": page,
            "first_index": idx, "subtopics": {},
        })
        tn["count"] += 1
        tn["verified"] += verified
        if sub:
            st = tn["subtopics"].setdefault(sub, {
                "name": sub, "count": 0, "verified": 0, "first_page": page,
                "first_index": idx, "subsubtopics": {},
            })
            st["count"] += 1
            st["verified"] += verified
            if subsub:
                ss = st["subsubtopics"].setdefault(subsub, {
                    "name": subsub, "count": 0, "verified": 0, "first_page": page,
                    "first_index": idx,
                })
                ss["count"] += 1
                ss["verified"] += verified

    subject_list = []
    for sn in subjects.values():
        topics = []
        for tn in sn["topics"].values():
            subs = []
            for st in tn["subtopics"].values():
                st["subsubtopics"] = sorted(st["subsubtopics"].values(), key=lambda x: x["name"])
                subs.append(st)
            tn["subtopics"] = sorted(subs, key=lambda x: x["name"])
            topics.append(tn)
        sn["topics"] = sorted(topics, key=lambda x: x["name"])
        subject_list.append(sn)
    subject_list.sort(key=lambda x: x["name"])

    health = {
        "unverified": sum(1 for r in records if not r.get("verified")),
        "missing_as": sum(1 for r in records if not (r.get("question") or {}).get("as")),
        "short_exp": sum(
            1 for r in records
            if any(words((r.get("explanation") or {}).get(l, "")) < 35 for l in ("en", "as"))
        ),
        "bad_answer": sum(
            1 for r in records
            if not (isinstance(r.get("answer_index"), int) and 0 <= r["answer_index"] <= 3)
        ),
    }
    dup = Counter((r.get("question") or {}).get("en", "").strip().lower() for r in records)
    health["dup"] = sum(
        1 for r in records
        if dup[(r.get("question") or {}).get("en", "").strip().lower()] > 1
    )
    dup_ids = [
        r.get("id") for r in records
        if dup[(r.get("question") or {}).get("en", "").strip().lower()] > 1
    ]

    langs = sorted({l for r in records for l in (r.get("question") or {})})
    vals = [
        words((r.get("explanation") or {}).get(l, ""))
        for r in records for l in ("en", "as")
        if (r.get("explanation") or {}).get(l)
    ]
    avg_words = round(sum(vals) / len(vals), 1) if vals else 0.0

    topic_count = sum(len(s["topics"]) for s in subject_list)
    subtopic_count = sum(len(t["subtopics"]) for s in subject_list for t in s["topics"])

    manifest = {
        "version": 2,
        "updated": datetime.now(timezone.utc).isoformat(),
        "total": len(records),
        "verified": sum(1 for r in records if r.get("verified")),
        "chunk_size": chunk_size,
        "total_pages": total_pages,
        "languages": langs,
        "counts": {
            "difficulty": dict(Counter(r.get("difficulty", "") for r in records)),
            "language": {l: sum(1 for r in records if l in (r.get("question") or {})) for l in langs},
            "period": dict(Counter(r.get("period", "") for r in records)),
        },
        "health": health,
        "avg_words": avg_words,
        "subjects_count": len(subject_list),
        "topics": topic_count,
        "subtopics": subtopic_count,
        "subjects": subject_list,
        "duplicate_ids": dup_ids,
        "search": {"buckets": buckets, "dir": "search"} if make_search else None,
    }

    if make_search:
        index = defaultdict(set)
        for idx, r in enumerate(records):
            page = idx // chunk_size
            for tok in set(tokens(record_text(r))):
                index[tok].add(page)
        search_dir = outdir / "search"
        search_dir.mkdir(parents=True, exist_ok=True)
        for old in search_dir.glob("b*.json"):
            old.unlink()
        groups = defaultdict(dict)
        for tok, pages in index.items():
            groups[bucket_of(tok, buckets)][tok] = sorted(pages)
        for b, payload in groups.items():
            (search_dir / f"b{b:03d}.json").write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
            )

    config_path = outdir / "config.json"
    existing = {}
    if config_path.exists():
        try:
            existing = json.loads(config_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    config = {
        "chunk_size": chunk_size,
        "search_buckets": buckets,
        "base_url": base_url if base_url is not None else existing.get("base_url", ""),
        "search_base_url": search_base_url if search_base_url is not None else existing.get("search_base_url", ""),
    }
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (outdir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/assam_history.json")
    parser.add_argument("--outdir", default="data")
    parser.add_argument("--chunk", type=int, default=CHUNK)
    parser.add_argument("--buckets", type=int, default=0,
                        help="search buckets (0 = auto from size, max 256)")
    parser.add_argument("--base-url", default=None, help="CDN/base URL for chunks")
    parser.add_argument("--search-base-url", default=None, help="CDN/base URL for search buckets")
    parser.add_argument("--no-search-index", action="store_true")
    args = parser.parse_args()

    records = load_records(Path(args.input))
    if not records:
        print("No records found")
        return 1
    make_search = not args.no_search_index
    buckets = args.buckets or (max(1, min(256, math.ceil(len(records) / 2000))) if make_search else 1)
    manifest = build(records, Path(args.outdir), args.chunk, make_search, buckets,
                     args.base_url, args.search_base_url)
    print(f"records    {manifest['total']}")
    print(f"pages      {manifest['total_pages']} (chunk {manifest['chunk_size']})")
    print(f"subjects   {manifest['subjects_count']} | topics {manifest['topics']} | subtopics {manifest['subtopics']}")
    print(f"manifest   -> {Path(args.outdir) / 'manifest.json'}")
    if make_search:
        print(f"search     -> {Path(args.outdir) / 'search'} ({buckets} buckets)")
    print(f"config     -> {Path(args.outdir) / 'config.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
