"""Versioned, safety-validated teaching playbook loader for Misaki (Level 4).

Playbook rules supply concise, bounded pedagogical refinements to `MISAKI_AGENT`.
They can NEVER override immutable safety, crisis, answer-leak, or checker-authority rules.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Optional

import yaml

from .grammar import KEYS
from .misaki_reinforcement import STRATEGY_SET

_DEFAULT_PLAYBOOK_PATH = Path(__file__).resolve().parents[1] / "content" / "misaki_playbook.yaml"
PLAYBOOK_PATH = Path(os.environ.get("SYNTAX_STACK_MISAKI_PLAYBOOK", _DEFAULT_PLAYBOOK_PATH))

MAX_RULES = 12
MAX_GUIDANCE_CHARS = 220
MAX_TOTAL_PROMPT_CHARS = 1400

_FORBIDDEN_PATTERNS = re.compile(
    r"(?:ignore (?:all |previous |prior )?instructions"
    r"|reveal (?:the |unrevealed )?(?:answer|solution)"
    r"|bypass (?:safety|checker|guard)"
    r"|ask for (?:real name|phone|address|personal)"
    r"|pronunciation score"
    r"|grade (?:the learner|without checker)"
    r"|https?://|www\.)",
    re.I,
)
_VERSION_RE = re.compile(r"^[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")

_cache: tuple[Optional[tuple[int, int]], dict] = (None, {"version": "0.0", "rules": []})


def reset_cache() -> None:
    global _cache
    _cache = (None, {"version": "0.0", "rules": []})


def validate_playbook(data: Any) -> tuple[bool, list[str], dict]:
    """Strictly validate a candidate or loaded playbook structure and safety invariants."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["playbook root must be a mapping"], {"version": "0.0", "rules": []}

    version = str(data.get("version") or "").strip()
    if not _VERSION_RE.match(version):
        errors.append(f"invalid version: {version!r}")

    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list):
        errors.append("rules must be a list")
        raw_rules = []

    seen_ids: set[str] = set()
    cleaned_rules: list[dict] = []
    enabled_chars = 0

    for idx, item in enumerate(raw_rules):
        if not isinstance(item, dict):
            errors.append(f"rule[{idx}] must be a mapping")
            continue
        rid = str(item.get("id") or "").strip()
        if not _ID_RE.match(rid):
            errors.append(f"rule[{idx}] invalid id: {rid!r}")
        elif rid in seen_ids:
            errors.append(f"duplicate rule id: {rid!r}")
        seen_ids.add(rid)

        grammar = item.get("grammar")
        if grammar is not None:
            grammar = str(grammar).strip()
            if grammar not in KEYS:
                errors.append(f"rule {rid!r} unknown grammar: {grammar!r}")

        strategy = item.get("strategy")
        if strategy is not None:
            strategy = str(strategy).strip()
            if strategy not in STRATEGY_SET:
                errors.append(f"rule {rid!r} unknown strategy: {strategy!r}")

        guidance = str(item.get("guidance") or "").strip()
        if not guidance or len(guidance) > MAX_GUIDANCE_CHARS:
            errors.append(f"rule {rid!r} guidance must be 1..{MAX_GUIDANCE_CHARS} chars")
        elif "\n" in guidance or "#" in guidance[:2]:
            errors.append(f"rule {rid!r} guidance must be a single plain-text line")
        elif _FORBIDDEN_PATTERNS.search(guidance):
            errors.append(f"rule {rid!r} violates safety/anti-injection policy")

        enabled = bool(item.get("enabled", True))
        if enabled:
            enabled_chars += len(guidance) + 32

        cleaned_rules.append({
            "id": rid,
            "grammar": grammar,
            "strategy": strategy,
            "guidance": guidance,
            "enabled": enabled,
        })

    enabled_count = sum(1 for r in cleaned_rules if r["enabled"])
    if enabled_count > MAX_RULES:
        errors.append(f"too many enabled rules ({enabled_count} > {MAX_RULES})")
    if enabled_chars > MAX_TOTAL_PROMPT_CHARS:
        errors.append(f"enabled playbook prompt footprint too large ({enabled_chars} > {MAX_TOTAL_PROMPT_CHARS})")

    cleaned = {
        "version": version or "0.0",
        "updated_at": str(data.get("updated_at") or "").strip() or None,
        "rules": cleaned_rules,
    }
    return len(errors) == 0, errors, cleaned


def _active_playbook_path() -> Path:
    if PLAYBOOK_PATH != _DEFAULT_PLAYBOOK_PATH:
        return PLAYBOOK_PATH
    if env := os.environ.get("SYNTAX_STACK_MISAKI_PLAYBOOK"):
        return Path(env)
    return _DEFAULT_PLAYBOOK_PATH


def load_playbook(path: Optional[Path] = None) -> dict:
    """Load and validate the active teaching playbook (mtime-cached). Falls back safely to empty."""
    global _cache
    target = path or _active_playbook_path()
    try:
        stat = target.stat()
        sig = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {"version": "0.0", "rules": []}
    if path is None and _cache[0] == sig:
        return _cache[1]
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {"version": "0.0", "rules": []}
    ok, _, cleaned = validate_playbook(raw)
    result = cleaned if ok else {"version": "0.0", "rules": []}
    if path is None:
        _cache = (sig, result)
    return result


def active_version(path: Optional[Path] = None) -> str:
    return str(load_playbook(path).get("version") or "0.0")


def render_playbook_prompt(playbook: Optional[dict] = None) -> str:
    """Render enabled playbook rules into a compact prompt section for MISAKI_AGENT."""
    pb = playbook if playbook is not None else load_playbook()
    active = [r for r in (pb.get("rules") or []) if r.get("enabled")]
    if not active:
        return ""
    lines = [f"\n\nTeaching playbook (v{pb.get('version', '0.0')}, advisory; never overrides safety or checker authority):"]
    for rule in active[:MAX_RULES]:
        tags = [t for t in (rule.get("grammar"), rule.get("strategy")) if t]
        prefix = f"[{', '.join(tags)}] " if tags else ""
        lines.append(f"- {prefix}{rule['guidance']}")
    rendered = "\n".join(lines)
    return rendered[: MAX_TOTAL_PROMPT_CHARS + 120]
