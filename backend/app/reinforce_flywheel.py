"""Level 3 Verifier-Gated Content Flywheel.

Turns recurring anonymized learner struggle clusters (`reinforce.sqlite` / classroom mistakes)
into checker-verified German A1-A2 contrast drills. Every candidate MUST pass all deterministic
gates before promotion to `content/verified_drills.yaml` and `reinforce.sqlite`:

  1. `misaki_agent.check_german_sentence(sentence)` -> `checked=True` and `ok=True`
  2. `custom_gen.make_puzzles(sentence)` -> >= 1 playable puzzle
  3. If `contrast_wrong` is provided: `check_german_sentence(contrast_wrong)` -> `checked=True` and `ok=False`
     (proves the wrong example genuinely violates the deterministic German checker!)
  4. Bilingual tips (`tip_vi`, `tip_en`) pass length, plain-text, and no-URL checks.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

import httpx
import yaml

from . import custom_gen, grammar_cards, misaki, misaki_agent, misaki_reinforcement, reinforce_store, tutor
from .grammar import KEYS

logger = logging.getLogger(__name__)

GRAMMAR_TO_TOPIC: dict[str, str] = {
    "genus": "variables",
    "plural": "variables",
    "possessiv": "variables",
    "adjektivendungen": "variables",
    "akkusativ": "conditions",
    "dativ": "conditions",
    "genitiv": "conditions",
    "wechselpraepositionen": "conditions",
    "verb_praeposition": "conditions",
    "pronomen": "conditions",
    "konjugation": "loops",
    "modalverben": "loops",
    "perfekt": "loops",
    "praeteritum": "loops",
    "trennbare_verben": "loops",
    "imperativ": "loops",
    "hoeflichkeit": "loops",
    "v2": "functions",
    "fragen": "functions",
    "negation": "functions",
    "konjunktionen": "functions",
    "nebensaetze": "functions",
    "weil_dass": "functions",
    "relativsaetze": "functions",
    "zu_infinitiv": "functions",
    "komparation": "variables",
}

_URL_RE = re.compile(r"https?://|www\.", re.I)


def verify_drill_candidate(candidate: dict[str, Any]) -> tuple[bool, list[str], Optional[dict]]:
    """Run all 4 deterministic verifier gates on a proposed contrast drill."""
    reasons: list[str] = []
    if not isinstance(candidate, dict):
        return False, ["candidate is not a dict"], None

    grammar = str(candidate.get("grammar") or "").strip()
    if grammar not in KEYS:
        reasons.append(f"unknown grammar key: {grammar!r}")

    topic = str(candidate.get("topic") or GRAMMAR_TO_TOPIC.get(grammar, "")).strip()
    if topic not in reinforce_store.TOPICS:
        reasons.append(f"invalid topic: {topic!r}")

    sentence = str(candidate.get("sentence") or "").strip()
    if not sentence or len(sentence) > 120:
        reasons.append("sentence missing or >120 chars")

    contrast_wrong = str(candidate.get("contrast_wrong") or "").strip() or None
    if contrast_wrong and len(contrast_wrong) > 120:
        reasons.append("contrast_wrong >120 chars")

    tip_vi = str(candidate.get("tip_vi") or "").strip()
    tip_en = str(candidate.get("tip_en") or "").strip()
    for name, val in (("tip_vi", tip_vi), ("tip_en", tip_en)):
        if not val or len(val) > 220:
            reasons.append(f"{name} missing or >220 chars")
        elif _URL_RE.search(val):
            reasons.append(f"{name} contains URL")
    if tip_en and misaki.wrong_language(tip_en, "en"):
        reasons.append("tip_en contains Vietnamese diacritics")

    if reasons:
        return False, reasons, None

    # Gate 1: Target German sentence MUST pass deterministic A1-A2 checker.
    checked = misaki_agent.check_german_sentence(sentence, lang="en")
    if not (checked.get("checked") and checked.get("ok")):
        detail = checked.get("message") or checked.get("unknown_words") or "checker rejected sentence"
        reasons.append(f"gate1_checker_failed: {detail}")
        return False, reasons, None

    # Gate 2: Sentence MUST generate >= 1 playable puzzle via custom_gen.
    try:
        puzzles, _, _, clean_sentence = custom_gen.make_puzzles(sentence)
    except custom_gen.InvalidSource as exc:
        reasons.append(f"gate2_puzzle_gen_failed: {exc.en or str(exc)}")
        return False, reasons, None
    if not puzzles:
        reasons.append("gate2_puzzle_gen_failed: produced 0 puzzles")
        return False, reasons, None

    # Gate 3: If contrast_wrong is supplied, it MUST be recognized as invalid by the deterministic checker
    # AND actually exercise the target grammar rule (not an unrelated mistake).
    inferred_error_group = candidate.get("error_group")
    if contrast_wrong:
        wrong_check = misaki_agent.check_german_sentence(contrast_wrong, lang="en")
        if not wrong_check.get("checked"):
            reasons.append(f"gate3_contrast_unchecked: {wrong_check.get('unknown_words') or 'not checked'}")
            return False, reasons, None
        if wrong_check.get("ok"):
            reasons.append("gate3_contrast_false_positive: contrast_wrong actually passed the checker")
            return False, reasons, None
        detected_grammar = wrong_check.get("grammar_key") or misaki_reinforcement.error_group_to_grammar(wrong_check.get("error_group"))
        issue_grammars = {
            item.get("grammar_key") or misaki_reinforcement.error_group_to_grammar(item.get("group"))
            for item in (wrong_check.get("issues") or [])
            if isinstance(item, dict)
        }
        if detected_grammar:
            issue_grammars.add(detected_grammar)
        issue_grammars.discard(None)
        if issue_grammars and grammar not in issue_grammars:
            # Allow close sibling pairs (e.g. nebensaetze/weil_dass, akkusativ/dativ/wechselpraepositionen/verb_praeposition).
            siblings = {
                "weil_dass": {"nebensaetze"},
                "nebensaetze": {"weil_dass"},
                "wechselpraepositionen": {"akkusativ", "dativ"},
                "verb_praeposition": {"akkusativ", "dativ"},
            }
            if not (issue_grammars & siblings.get(grammar, set())):
                reasons.append(f"gate3_contrast_wrong_grammar: expected {grammar}, checker diagnosed {sorted(issue_grammars)}")
                return False, reasons, None
        if not inferred_error_group and wrong_check.get("error_group"):
            inferred_error_group = wrong_check["error_group"]

    cleaned = {
        "id": reinforce_store.drill_id(grammar, clean_sentence),
        "grammar": grammar,
        "topic": topic,
        "error_group": inferred_error_group if inferred_error_group in reinforce_store.FEEDBACK_GROUP_SET else None,
        "sentence": clean_sentence,
        "contrast_wrong": contrast_wrong,
        "tip_vi": tip_vi,
        "tip_en": tip_en,
        "puzzle_count": len(puzzles),
    }
    return True, [], cleaned


def propose_offline_candidates(clusters: list[dict], *, limit: int = 8) -> list[dict]:
    """Deterministic candidate proposer using authored grammar cards (zero LLM calls)."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for cluster in clusters:
        grammar = cluster.get("grammar") or misaki_reinforcement.error_group_to_grammar(cluster.get("error_group"))
        if not grammar or grammar not in grammar_cards.CARDS:
            continue
        card = grammar_cards.CARDS[grammar]
        mistake = card.get("mistake") or {}
        right = str(mistake.get("right") or "").strip()
        wrong = str(mistake.get("wrong") or "").strip()
        note = mistake.get("note") or {}
        if right and (grammar, right) not in seen:
            seen.add((grammar, right))
            out.append({
                "grammar": grammar,
                "topic": GRAMMAR_TO_TOPIC.get(grammar, "conditions"),
                "error_group": cluster.get("error_group"),
                "sentence": right,
                "contrast_wrong": wrong or None,
                "tip_vi": str(note.get("vi") or card["rule"]["vi"])[:220],
                "tip_en": str(note.get("en") or card["rule"]["en"])[:220],
            })
        for ex in card.get("examples") or []:
            de = str(ex.get("de") or "").strip()
            if de and (grammar, de) not in seen:
                seen.add((grammar, de))
                out.append({
                    "grammar": grammar,
                    "topic": GRAMMAR_TO_TOPIC.get(grammar, "conditions"),
                    "error_group": cluster.get("error_group"),
                    "sentence": de,
                    "contrast_wrong": None,
                    "tip_vi": f"{card['rule']['vi']}"[:220],
                    "tip_en": f"{card['rule']['en']}"[:220],
                })
        if len(out) >= limit:
            break
    return out[:limit]


def propose_gemini_candidates(clusters: list[dict], *, limit: int = 6) -> list[dict]:
    """Ask Gemini to propose targeted A1-A2 contrast drills for real struggle clusters (still verifier-gated!)."""
    api_key = os.environ.get("SYNTAX_STACK_GEMINI_API_KEY", "").strip()
    if not api_key or not clusters:
        return []
    schema = {
        "type": "OBJECT",
        "properties": {
            "candidates": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "grammar": {"type": "STRING", "enum": sorted(KEYS)},
                        "sentence": {"type": "STRING"},
                        "contrast_wrong": {"type": "STRING"},
                        "tip_vi": {"type": "STRING"},
                        "tip_en": {"type": "STRING"},
                    },
                    "required": ["grammar", "sentence", "tip_vi", "tip_en"],
                },
            }
        },
        "required": ["candidates"],
    }
    prompt = (
        "Generate concise A1-A2 German contrast drill sentences targeting these real learner struggle clusters. "
        "Each `sentence` MUST be a simple, natural A1-A2 German main clause using common vocabulary. "
        "Provide a realistic learner mistake in `contrast_wrong` that clearly breaks the target grammar rule, "
        "plus crisp 1-sentence `tip_vi` (Vietnamese) and `tip_en` (English) explanations without URLs or markdown."
    )
    body = {
        "systemInstruction": {"parts": [{"text": prompt}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps({"clusters": clusters[:limit]}, ensure_ascii=False)}]}],
        "generationConfig": {
            "maxOutputTokens": 1400,
            "temperature": 0.4,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
        "safetySettings": tutor.SAFETY_SETTINGS,
    }
    for idx, (backend, chosen) in enumerate(tutor.gemini_route_candidates("misaki_puzzle")):
        try:
            endpoint, headers = tutor.gemini_endpoint_and_headers(backend, chosen)
            resp = tutor.http_post(endpoint, json=body, headers=headers, timeout=20.0)
            resp.raise_for_status()
            data = resp.json()
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
            parsed = json.loads(text) if text else {}
            raw_list = parsed.get("candidates") if isinstance(parsed, dict) else []
            return [c for c in raw_list if isinstance(c, dict)][:limit]
        except Exception as exc:
            if idx < len(tutor.gemini_route_candidates("misaki_puzzle")) - 1 and tutor.is_transient_gemini_error(exc):
                tutor.mark_model_unavailable(chosen, backend=backend)
                continue
            logger.warning("reinforce_flywheel Gemini proposer failed (%s); falling back to offline", type(exc).__name__)
            return []
    return []


def promote_drills(
    verified_list: list[dict],
    *,
    yaml_path: Optional[Path] = None,
    write_sqlite: bool = True,
) -> dict:
    """Promote verifier-approved drills into git-reviewable YAML and reinforce.sqlite."""
    target = yaml_path or reinforce_store.VERIFIED_DRILLS_YAML
    existing = reinforce_store.load_promoted_drills_yaml(target)
    by_id = {d["id"]: d for d in existing}
    added = 0
    for item in verified_list:
        did = item["id"]
        is_new = did not in by_id
        record = {
            "id": did,
            "grammar": item["grammar"],
            "topic": item["topic"],
            **({"error_group": item["error_group"]} if item.get("error_group") else {}),
            "sentence": item["sentence"],
            **({"contrast_wrong": item["contrast_wrong"]} if item.get("contrast_wrong") else {}),
            "tip_vi": item["tip_vi"],
            "tip_en": item["tip_en"],
        }
        by_id[did] = record
        if is_new:
            added += 1
        if write_sqlite:
            reinforce_store.upsert_verified_drill(
                grammar=record["grammar"],
                topic=record["topic"],
                error_group=record.get("error_group"),
                sentence=record["sentence"],
                contrast_wrong=record.get("contrast_wrong"),
                tip_vi=record["tip_vi"],
                tip_en=record["tip_en"],
                status="promoted",
            )
            if is_new:
                reinforce_store.record_event(
                    kind="drill_promoted",
                    grammar=record["grammar"],
                    error_group=record.get("error_group"),
                )

    ordered = sorted(by_id.values(), key=lambda d: (d["grammar"], d["id"]))
    payload = {"version": 1, "drills": ordered}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "# Auto-promoted verifier-gated contrast drills (Level 3 flywheel).\n"
        "# Every sentence passed checker.py + custom_gen.make_puzzles().\n"
        + yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    reinforce_store.reset_cache()
    return {"total": len(ordered), "added": added, "path": str(target)}


def run_flywheel(
    *,
    days: int = 30,
    min_tries: int = 3,
    propose_mode: str = "offline",
    promote: bool = False,
    yaml_path: Optional[Path] = None,
    clusters_override: Optional[list[dict]] = None,
) -> dict:
    """Execute one full Level 3 flywheel cycle: Mine -> Propose -> Verify -> (optional) Promote."""
    clusters = (
        list(clusters_override)
        if clusters_override is not None
        else reinforce_store.top_struggle_clusters(days=days, min_tries=min_tries, limit=10)
    )
    if propose_mode == "gemini":
        candidates = propose_gemini_candidates(clusters)
        if not candidates:
            candidates = propose_offline_candidates(clusters)
    else:
        candidates = propose_offline_candidates(clusters)

    accepted: list[dict] = []
    rejected: list[dict] = []
    for cand in candidates:
        ok, reasons, cleaned = verify_drill_candidate(cand)
        if ok and cleaned is not None:
            accepted.append(cleaned)
        else:
            rejected.append({"candidate": cand, "reasons": reasons})

    promotion = promote_drills(accepted, yaml_path=yaml_path) if (promote and accepted) else None
    return {
        "clusters": len(clusters),
        "proposed": len(candidates),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "accepted_drills": accepted,
        "rejected_details": rejected,
        "promotion": promotion,
    }
