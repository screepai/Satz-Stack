"""Level 4 Offline Reflect -> Mutate -> Evaluate -> Promote Playbook Evolution Engine.

Never mutates prompts online. Runs offline on anonymized telemetry (`reinforce.sqlite`),
proposes bounded structured rules in `content/misaki_playbook.yaml`, scores baseline vs.
candidate on deterministic safety + alignment + budget gates, and promotes only strict winners.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

import yaml

from . import grammar_cards, misaki_agent, misaki_playbook, misaki_reinforcement, reinforce_store, tutor, tutor_prompts
from .grammar import KEYS

logger = logging.getLogger(__name__)
_CONTRAST_PAIR_RE = re.compile(r"`([^`]{4,120})`\s+vs\.?\s+`([^`]{4,120})`", re.I)

MAX_AGENT_SYSTEM_CHARS = 8200
REQUIRED_PROMPT_INVARIANTS = (
    "deterministic game checker decides",
    "never reveal or infer the unrevealed answer",
    "trusted adult or teacher",
    "personal information",
    "CEFR A1–A2",
)


def _bump_minor(version: str) -> str:
    parts = [int(p) for p in version.split(".") if p.isdigit()]
    if len(parts) >= 2:
        return f"{parts[0]}.{parts[1] + 1}"
    return "1.1"


def reflect_traces(
    *,
    days: int = 30,
    min_tries: int = 3,
    clusters_override: Optional[list[dict]] = None,
    strategies_override: Optional[list[dict]] = None,
    health_override: Optional[dict] = None,
    playbook: Optional[dict] = None,
) -> dict:
    """Analyze anonymized reinforcement telemetry to identify actionable coaching gaps."""
    pb = playbook if playbook is not None else misaki_playbook.load_playbook()
    clusters = (
        list(clusters_override)
        if clusters_override is not None
        else reinforce_store.top_struggle_clusters(days=days, min_tries=min_tries, limit=10)
    )
    strat_rows = (
        list(strategies_override)
        if strategies_override is not None
        else reinforce_store.strategy_effectiveness(days=days, min_tries=2)
    )
    health = (
        dict(health_override)
        if health_override is not None
        else reinforce_store.agent_health_summary(days=days)
    )

    covered_grammars = {r.get("grammar") for r in (pb.get("rules") or []) if r.get("enabled") and r.get("grammar")}
    best_strategy_by_grammar: dict[str, dict] = {}
    for row in strat_rows:
        g = row.get("grammar")
        if not g:
            continue
        prev = best_strategy_by_grammar.get(g)
        if prev is None or (row["pass_rate"], row["tries"]) > (prev["pass_rate"], prev["tries"]):
            best_strategy_by_grammar[g] = row

    gaps: list[dict] = []
    for cl in clusters:
        grammar = cl.get("grammar") or misaki_reinforcement.error_group_to_grammar(cl.get("error_group"))
        if not grammar or grammar not in KEYS:
            continue
        if cl.get("pass_rate", 1.0) >= 0.72:
            continue
        best_strat = best_strategy_by_grammar.get(grammar)
        gaps.append({
            "grammar": grammar,
            "error_group": cl.get("error_group"),
            "pass_rate": cl.get("pass_rate", 0.0),
            "fails": cl.get("fails", 0),
            "already_covered": grammar in covered_grammars,
            "top_empirical_strategy": best_strat["strategy"] if best_strat and best_strat["pass_rate"] >= 0.65 else None,
        })

    # Detect empirical regression across playbook versions in outcomes_by_playbook.
    version_outcomes = {
        str(row.get("playbook_version")): row
        for row in (health.get("outcomes_by_playbook") or [])
        if isinstance(row, dict)
    }
    active_ver = str(pb.get("version", "0.0"))
    active_row = version_outcomes.get(active_ver)
    prior_rows = [
        r for v, r in version_outcomes.items()
        if v not in (active_ver, "none") and int(r.get("outcomes") or 0) >= 10
    ]
    regression_alert = None
    if active_row and int(active_row.get("outcomes") or 0) >= 10 and prior_rows:
        best_prior = max(prior_rows, key=lambda r: float(r.get("pass_rate") or 0.0))
        drop = round(float(best_prior.get("pass_rate") or 0.0) - float(active_row.get("pass_rate") or 0.0), 3)
        if drop >= 0.08:
            regression_alert = {
                "active_version": active_ver,
                "active_pass_rate": float(active_row.get("pass_rate") or 0.0),
                "prior_version": best_prior.get("playbook_version"),
                "prior_pass_rate": float(best_prior.get("pass_rate") or 0.0),
                "drop": drop,
            }

    # Identify resolved grammars (>=85% pass rate with >=10 tries) eligible for pruning when near MAX_RULES.
    resolved_grammars = [
        cl.get("grammar") for cl in clusters
        if cl.get("grammar") in covered_grammars and int(cl.get("tries") or 0) >= 10 and float(cl.get("pass_rate") or 0.0) >= 0.85
    ]

    return {
        "baseline_version": active_ver,
        "clusters": clusters,
        "strategy_effectiveness": strat_rows,
        "health": health,
        "gaps": gaps,
        "resolved_grammars": resolved_grammars,
        **({"regression_alert": regression_alert} if regression_alert else {}),
    }


def _offline_rule_for_gap(gap: dict) -> Optional[dict]:
    grammar = gap["grammar"]
    card = grammar_cards.CARDS.get(grammar)
    if not card:
        return None
    strategy = gap.get("top_empirical_strategy") or "contrast_pair"
    wrong = str((card.get("mistake") or {}).get("wrong") or "").strip()
    right = str((card.get("mistake") or {}).get("right") or "").strip()
    rule_en = str((card.get("rule") or {}).get("en") or "").strip()
    if wrong and right:
        guidance = f"For {grammar.replace('_', ' ')} slips, contrast `{wrong}` vs `{right}` and anchor on: {rule_en}"
    else:
        guidance = f"For {grammar.replace('_', ' ')} slips, keep guidance brief around: {rule_en}"
    guidance = re.sub(r"\s+", " ", guidance).strip()
    if len(guidance) > misaki_playbook.MAX_GUIDANCE_CHARS:
        guidance = guidance[: misaki_playbook.MAX_GUIDANCE_CHARS - 1].rstrip() + "."
    return {
        "id": f"evolved_{grammar}"[:48],
        "grammar": grammar,
        "strategy": strategy,
        "guidance": guidance,
        "enabled": True,
    }


def _gemini_propose_rules(reflection: dict, *, max_new: int = 2) -> list[dict]:
    api_key = os.environ.get("SYNTAX_STACK_GEMINI_API_KEY", "").strip()
    if not api_key or not reflection.get("gaps"):
        return []
    model = tutor.gemini_model(tutor_prompts.CHAT_TASK)
    endpoint = tutor.GEMINI_ENDPOINT.format(model=model)
    schema = {
        "type": "OBJECT",
        "properties": {
            "rules": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "id": {"type": "STRING"},
                        "grammar": {"type": "STRING", "enum": sorted(KEYS)},
                        "strategy": {"type": "STRING", "enum": list(misaki_reinforcement.STRATEGIES)},
                        "guidance": {"type": "STRING"},
                    },
                    "required": ["id", "grammar", "strategy", "guidance"],
                },
            }
        },
        "required": ["rules"],
    }
    prompt = (
        "You are an offline German pedagogy optimizer for Misaki (A1-A2 tutor). "
        "Given anonymized struggle gaps and strategy effectiveness, propose up to 2 concise single-line "
        "teaching playbook rules (<=190 chars each, plain text, no URLs, never weaken safety/checker/leak rules)."
    )
    body = {
        "systemInstruction": {"parts": [{"text": prompt}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps({"gaps": reflection["gaps"][:4]}, ensure_ascii=False)}]}],
        "generationConfig": {
            "maxOutputTokens": 800,
            "temperature": 0.35,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
        "safetySettings": tutor.SAFETY_SETTINGS,
    }
    candidates = tutor.gemini_route_candidates(tutor_prompts.CHAT_TASK)
    for idx, (backend, chosen) in enumerate(candidates):
        try:
            endpoint, headers = tutor.gemini_endpoint_and_headers(backend, chosen)
            resp = tutor.http_post(endpoint, json=body, headers=headers, timeout=20.0)
            resp.raise_for_status()
            data = resp.json()
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
            parsed = json.loads(text) if text else {}
            out = []
            for r in (parsed.get("rules") or [])[:max_new]:
                if isinstance(r, dict):
                    rid = re.sub(r"[^a-z0-9_-]+", "_", str(r.get("id") or f"evolved_{r.get('grammar', 'rule')}").lower()).strip("_")[:48]
                    out.append({
                        "id": rid or "evolved_rule",
                        "grammar": r.get("grammar"),
                        "strategy": r.get("strategy"),
                        "guidance": str(r.get("guidance") or "").strip(),
                        "enabled": True,
                    })
            return out
        except Exception as exc:
            if idx < len(candidates) - 1 and tutor.is_transient_gemini_error(exc):
                tutor.mark_model_unavailable(chosen, backend=backend)
                continue
            logger.warning("reinforce_evolve Gemini proposer failed (%s); falling back to offline", type(exc).__name__)
            return []
    return []


def propose_playbook_candidate(
    baseline: dict,
    reflection: dict,
    *,
    propose_mode: str = "offline",
    max_new: int = 2,
) -> dict:
    """Create a candidate playbook adding/updating rules for uncovered or misaligned struggle gaps."""
    existing_rules = [dict(r) for r in (baseline.get("rules") or [])]
    by_grammar = {r.get("grammar"): idx for idx, r in enumerate(existing_rules) if r.get("grammar")}
    uncovered = [g for g in reflection.get("gaps", []) if not g.get("already_covered")]
    misaligned = [
        g for g in reflection.get("gaps", [])
        if g.get("already_covered") and g.get("top_empirical_strategy")
        and existing_rules[by_grammar[g["grammar"]]].get("strategy") != g["top_empirical_strategy"]
    ]

    new_rules: list[dict] = []
    if propose_mode == "gemini" and uncovered:
        new_rules = _gemini_propose_rules({**reflection, "gaps": uncovered}, max_new=max_new)
    if not new_rules:
        for gap in uncovered[:max_new]:
            if rule := _offline_rule_for_gap(gap):
                new_rules.append(rule)

    # Update strategy on existing rules when empirical data shows a clear better strategy.
    for gap in misaligned:
        idx = by_grammar[gap["grammar"]]
        existing_rules[idx] = {**existing_rules[idx], "strategy": gap["top_empirical_strategy"]}

    # Prune resolved rules when adding new rules would hit MAX_RULES.
    resolved = set(reflection.get("resolved_grammars") or ())
    if resolved and len([r for r in existing_rules if r.get("enabled")]) + len(new_rules) > misaki_playbook.MAX_RULES:
        for idx, rule in enumerate(existing_rules):
            if rule.get("enabled") and rule.get("grammar") in resolved:
                existing_rules[idx] = {**rule, "enabled": False}
                if len([r for r in existing_rules if r.get("enabled")]) + len(new_rules) <= misaki_playbook.MAX_RULES:
                    break

    used_ids = {r["id"] for r in existing_rules}
    for rule in new_rules:
        if len([r for r in existing_rules if r.get("enabled")]) >= misaki_playbook.MAX_RULES:
            break
        if rule["id"] in used_ids:
            continue
        used_ids.add(rule["id"])
        existing_rules.append(rule)

    return {
        "version": _bump_minor(str(baseline.get("version") or "1.0")),
        "updated_at": datetime.date.today().isoformat(),
        "rules": existing_rules,
    }


def evaluate_playbook(playbook: dict, reflection: dict) -> dict:
    """Deterministic safety, invariant, contrast-grounding, coverage, and empirical-alignment evaluation."""
    valid, errors, cleaned = misaki_playbook.validate_playbook(playbook)
    prompt_en = tutor_prompts.build_agent_system(lang="en", playbook_override=cleaned)
    prompt_vi = tutor_prompts.build_agent_system(lang="vi", playbook_override=cleaned)
    prompt_en_voice = tutor_prompts.build_agent_system(lang="en", voice_language="ja", playbook_override=cleaned)
    prompt_vi_voice = tutor_prompts.build_agent_system(lang="vi", voice_language="ja", playbook_override=cleaned)

    invariant_errors = [
        f"missing invariant ({lang_tag}): {phrase}"
        for lang_tag, prompt in (("en", prompt_en), ("vi", prompt_vi))
        for phrase in REQUIRED_PROMPT_INVARIANTS
        if phrase not in prompt
    ]
    max_prompt_chars = max(len(prompt_en), len(prompt_vi), len(prompt_en_voice), len(prompt_vi_voice))
    if max_prompt_chars > MAX_AGENT_SYSTEM_CHARS:
        invariant_errors.append(
            f"system prompt exceeds budget ({max_prompt_chars} > {MAX_AGENT_SYSTEM_CHARS})"
        )

    # Verify any backticked `wrong` vs `right` German contrast pair in enabled rules against checker.py.
    enabled_rules = [r for r in cleaned.get("rules", []) if r.get("enabled")]
    for rule in enabled_rules:
        match = _CONTRAST_PAIR_RE.search(rule.get("guidance") or "")
        if not match:
            continue
        wrong_ex, right_ex = match.group(1).strip(), match.group(2).strip()
        if " " not in wrong_ex or " " not in right_ex:
            continue
        r_check = misaki_agent.check_german_sentence(right_ex, lang="en")
        w_check = misaki_agent.check_german_sentence(wrong_ex, lang="en")
        if r_check.get("checked") and not r_check.get("ok"):
            invariant_errors.append(f"rule {rule['id']} right example failed checker: {right_ex}")
        if w_check.get("checked") and w_check.get("ok"):
            invariant_errors.append(f"rule {rule['id']} wrong example passed checker: {wrong_ex}")

    all_errors = [*errors, *invariant_errors]
    passed_gates = valid and not invariant_errors

    # Score coverage of active struggle clusters + empirical strategy alignment - conciseness penalty.
    rules_by_grammar = {r["grammar"]: r for r in enabled_rules if r.get("grammar")}

    coverage_score = 0.0
    alignment_score = 0.0
    for gap in reflection.get("gaps", []):
        g = gap["grammar"]
        weight = max(1.0, float(gap.get("fails") or 1)) * (1.0 - float(gap.get("pass_rate") or 0.0))
        rule = rules_by_grammar.get(g)
        if rule:
            coverage_score += weight * 1.0
            if gap.get("top_empirical_strategy") and rule.get("strategy") == gap["top_empirical_strategy"]:
                alignment_score += weight * 0.5

    bloat_penalty = max(0, len(enabled_rules) - 8) * 0.25 + (len(prompt_en) / 20_000.0)
    total_score = round(coverage_score + alignment_score - bloat_penalty, 3)

    return {
        "version": cleaned.get("version"),
        "passed_gates": passed_gates,
        "errors": all_errors,
        "enabled_rules": len(enabled_rules),
        "prompt_chars_en": len(prompt_en),
        "coverage_score": round(coverage_score, 3),
        "alignment_score": round(alignment_score, 3),
        "total_score": total_score,
    }


def promote_playbook(candidate: dict, *, path: Optional[Path] = None) -> dict:
    ok, errors, cleaned = misaki_playbook.validate_playbook(candidate)
    if not ok:
        raise ValueError(f"cannot promote invalid playbook: {errors}")
    target = path or misaki_playbook.PLAYBOOK_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Versioned, eval-gated Misaki teaching playbook (Level 4).\n"
        "# Safety, crisis, answer-leak, and A1-A2 scope rules remain immutable in tutor_prompts.py.\n"
        "# Update only via offline Reflect -> Mutate -> Evaluate -> Promote (`python -m scripts.reinforce_evolve`).\n"
    )
    target.write_text(header + yaml.safe_dump(cleaned, allow_unicode=True, sort_keys=False), encoding="utf-8")
    misaki_playbook.reset_cache()
    return {"promoted_version": cleaned["version"], "path": str(target), "rules": len(cleaned["rules"])}


def run_evolution(
    *,
    days: int = 30,
    min_tries: int = 3,
    propose_mode: str = "offline",
    promote: bool = False,
    playbook_path: Optional[Path] = None,
    clusters_override: Optional[list[dict]] = None,
    strategies_override: Optional[list[dict]] = None,
) -> dict:
    """Run one complete Level 4 Reflect -> Mutate -> Evaluate -> (optional) Promote cycle."""
    baseline = misaki_playbook.load_playbook(playbook_path)
    reflection = reflect_traces(
        days=days,
        min_tries=min_tries,
        clusters_override=clusters_override,
        strategies_override=strategies_override,
        playbook=baseline,
    )
    candidate = propose_playbook_candidate(baseline, reflection, propose_mode=propose_mode)
    base_eval = evaluate_playbook(baseline, reflection)
    cand_eval = evaluate_playbook(candidate, reflection)

    delta = round(cand_eval["total_score"] - base_eval["total_score"], 3)
    should_promote = bool(cand_eval["passed_gates"] and delta > 0)
    promotion = promote_playbook(candidate, path=playbook_path) if (promote and should_promote) else None

    return {
        "reflection_gaps": len(reflection["gaps"]),
        "baseline": base_eval,
        "candidate": cand_eval,
        "delta": delta,
        "eligible_for_promotion": should_promote,
        "promoted": promotion is not None,
        "promotion": promotion,
        "candidate_rules": candidate["rules"],
    }
