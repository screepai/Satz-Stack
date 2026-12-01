"""Dev-only: cross-check every sentence we treat as correct against LanguageTool (de-DE).

Never ship this (not in requirements.txt / lock / Dockerfile). Standard library + PyYAML only.
Run from backend/:  python scripts/crosscheck_languagetool.py [--dry-run] [--limit N]
                    [--server URL] [--out PATH] [--disable RULE,RULE]
The public API allows 20 requests/minute, hence the 3.5 s pause between requests.
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_SERVER = "https://api.languagetool.org/v2/check"
MAX_BYTES = 18_000
PAUSE = 3.5
# Rules that fire only because of one-sentence-per-line input or our formatting.
DEFAULT_DISABLE = (
    "WHITESPACE_RULE,UPPERCASE_SENTENCE_START,GERMAN_WORD_REPEAT_BEGINNING_RULE,"
    "COMMA_PARENTHESIS_WHITESPACE,DE_UNPAIRED_BRACKETS,DOUBLE_PUNCTUATION"
)


def _end(s: str) -> str:
    s = " ".join(s.split())
    return s if s and s[-1] in ".!?" else s + "."


def _walk_targets(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "target" and isinstance(v, str):
                out.append(v)
            else:
                _walk_targets(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_targets(v, out)


def collect(root: Path = ROOT) -> dict[str, list[str]]:
    """Return {sentence: [source, ...]} with sources like puzzle:fill_blank, scene:d1, grammar:dativ:example."""
    found: dict[str, list[str]] = {}

    def add(text, source):
        if isinstance(text, str) and text.strip():
            srcs = found.setdefault(_end(text), [])
            if source not in srcs:
                srcs.append(source)

    db = root / "data" / "puzzles_de.sqlite"
    if db.exists():
        con = sqlite3.connect(db)
        try:
            for ptype, sol in con.execute(
                "SELECT type, solution_code FROM puzzles WHERE debug_only = 0 AND solution_code != ''"
            ):
                add(sol, f"puzzle:{ptype}")
        finally:
            con.close()
    for f in sorted((root / "content" / "levels").glob("d*.yaml")):
        targets: list[str] = []
        _walk_targets(yaml.safe_load(f.read_text(encoding="utf-8")), targets)
        for t in targets:
            add(t, f"scene:{f.stem}")
    for f in sorted((root / "content" / "grammar").glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for ex in data.get("examples") or []:
            add(ex.get("de"), f"grammar:{f.stem}:example")
            add(ex.get("alt"), f"grammar:{f.stem}:alt")
        add((data.get("mistake") or {}).get("right"), f"grammar:{f.stem}:right")
    return found


def kind(source: str) -> str:
    parts = source.split(":")
    return parts[0] if parts[0] != "grammar" else "grammar:" + parts[-1]


def make_batches(sentences: list[str], max_bytes: int = MAX_BYTES) -> list[list[str]]:
    """Split into batches whose newline-joined text stays under max_bytes (UTF-8)."""
    batches, cur, size = [], [], 0
    for s in sentences:
        n = len(s.encode("utf-8")) + 1
        if cur and size + n >= max_bytes:
            batches.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += n
    if cur:
        batches.append(cur)
    return batches


def map_matches(batch: list[str], matches: list[dict]) -> list[tuple[str, dict]]:
    """Map LanguageTool matches (offsets in the newline-joined batch, in characters) back to sentences."""
    starts, pos = [], 0
    for s in batch:
        starts.append(pos)
        pos += len(s) + 1
    out = []
    for m in matches:
        off = m["offset"]
        idx = max(i for i, st in enumerate(starts) if st <= off)
        out.append((batch[idx], m))
    return out


def check_batch(batch, server, disable):
    body = urllib.parse.urlencode(
        {"language": "de-DE", "text": "\n".join(batch), "disabledRules": disable}
    ).encode()
    req = urllib.request.Request(server, data=body, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("matches", [])


def esc(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def write_report(path: Path, total: int, findings: list[tuple[str, dict]], sources: dict[str, list[str]]):
    rows = []
    for sent, m in findings:
        reps = ", ".join(r["value"] for r in m.get("replacements", [])[:3])
        rows.append((m["rule"]["id"], sent, m.get("message", ""), reps))
    rows.sort(key=lambda r: (r[0], r[1]))
    by_rule = collections.Counter(r[0] for r in rows)
    by_kind = collections.Counter(kind(s) for sent, _ in findings for s in sources[sent])
    lines = ["# LanguageTool cross-check", "", f"Sentences checked: {total}. Matches: {len(rows)}.", "",
             "## By rule", ""]
    lines += [f"- {k}: {v}" for k, v in by_rule.most_common()]
    lines += ["", "## By source kind", ""]
    lines += [f"- {k}: {v}" for k, v in by_kind.most_common()]
    lines += ["", "| sentence | sources | rule id | message | suggested |", "|---|---|---|---|---|"]
    for rule, sent, msg, reps in rows:
        lines.append(f"| {esc(sent)} | {esc(', '.join(sources[sent]))} | {rule} | {esc(msg)} | {esc(reps)} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="LanguageTool cross-check of our German sentences")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--server", default=PUBLIC_SERVER)
    ap.add_argument("--out", default=str(ROOT / "data" / "review" / "languagetool_report.md"))
    ap.add_argument("--disable", default=DEFAULT_DISABLE, help="comma-separated rule ids (default: %(default)s)")
    a = ap.parse_args(argv)

    sources = collect()
    sentences = sorted(sources)
    if a.limit:
        sentences = sentences[: a.limit]
    counts = collections.Counter(kind(s) for sent in sentences for s in sources[sent])
    print(f"unique sentences: {len(sentences)}")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    batches = make_batches(sentences)
    print(f"batches: {len(batches)}")
    if a.dry_run:
        return 0

    findings = []
    for i, b in enumerate(batches):
        if i:
            time.sleep(PAUSE if a.server == PUBLIC_SERVER else 0)
        findings += map_matches(b, check_batch(b, a.server, a.disable))
        print(f"batch {i + 1}/{len(batches)} done, matches so far {len(findings)}", flush=True)
    write_report(Path(a.out), len(sentences), findings, sources)
    print(f"report: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
