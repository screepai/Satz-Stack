"""Bounded multi-step direct-Gemini agent for Misaki with local deterministic tools."""
from __future__ import annotations

import json
import logging
import os
import random
import re
import time
from typing import Any, Callable, Optional

from . import bank, checker, custom_gen, grammar_cards, i18n, lexicon, misaki_animation, misaki_rag, misaki_reinforcement, misaki_voice, reinforce_store, rows, tutor, tutor_prompts
from .difficulty import LEVELS, STANDARD
from .grammar import KEYS
from .misaki_limits import LIMITS
from .state_machine import StateMachine

AGENT_LOOP_MACHINE = StateMachine.define("misaki_agent_loop", {
    "working": ("working", "repairing", "done"),
    "repairing": ("done",),
    "done": (),
})

logger = logging.getLogger(__name__)

MAX_SENTENCE = LIMITS["sentence_chars"]
MAX_STEPS = 3
MAX_TOOLS_PER_STEP = 4
DEADLINE_SECONDS = 28.0
STEP_TIMEOUT = 14.0
PRIMARY_STEP_TIMEOUT = 9.0

TOPICS = ("variables", "conditions", "loops", "functions")
MOODS = ("neutral", "happy", "excited", "thinking", "worried", "sad", "shy", "dizzy")
ACTION_TYPES = (
    "rescue", "rows", "make_puzzle", "follow_up_puzzle", "repeat_offer",
    "open_grammar_card", "practice_tray", "article_drill", "skills", "pvp_training",
    "inline_puzzle", "stories",
)
ARTICLES = {"m": "der", "f": "die", "n": "das"}
_LEADING_ARTICLE = re.compile(
    r"^(?:der|die|das|den|dem|des|ein|eine|einen|einem|einer|eines|kein|keine|keinen|keinem|keiner|keines)\s+",
    re.I,
)
_VI_ONLY_RE = re.compile(r"[đăơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
_INLINE_PUZZLE_TYPES = ("fill_blank", "predict_output", "parsons", "find_bug", "transform", "reply")

AGENT_TOOLS = [
    {
        "name": "check_german",
        "description": (
            "Run the deterministic A1-A2 German grammar checker on a German sentence. "
            "Use this to verify a learner's German sentence in chat, roleplay, or speaking practice, "
            "or to double-check an example before explaining a rule. Never guess grammar when you can check."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "sentence": {"type": "STRING", "description": "A single German sentence (at most 140 characters)."},
            },
            "required": ["sentence"],
        },
    },
    {
        "name": "lookup_word",
        "description": (
            "Look up a German word (noun, verb, adjective, preposition, contraction, conjunction, adverb, or phrase) "
            "or an English/Vietnamese meaning in the authoritative A1-A2 lexicon. Returns exact gender, plural, "
            "conjugation, Perfekt auxiliary, verb preposition/case frames, and glosses. Also attaches a visual Word Card."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "word": {"type": "STRING", "description": "A German word, inflected form, or short gloss (at most 60 chars)."},
            },
            "required": ["word"],
        },
    },
    {
        "name": "pick_bank_puzzle",
        "description": (
            "Pick one verified puzzle from the 2,494-puzzle bank to embed as an interactive inline quick-drill "
            "right inside the chat (use action type='inline_puzzle' with the returned puzzle_id). "
            "Great when the learner wants to immediately test a rule without leaving chat."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "grammar": {"type": "STRING", "enum": sorted(KEYS), "description": "Optional grammar point key."},
                "topic": {"type": "STRING", "enum": list(TOPICS), "description": "Optional topic filter."},
                "focus_word": {"type": "STRING", "description": "Optional German word to target (e.g. mit, warten, weil)."},
            },
        },
    },
    {
        "name": "lookup_grammar",
        "description": "Read one authored bilingual A1-A2 grammar card (rule, pattern, examples, common mistake).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "key": {"type": "STRING", "enum": sorted(KEYS)},
            },
            "required": ["key"],
        },
    },
    {
        "name": "search_teaching_notes",
        "description": (
            "Search the bundled grammar lessons and Grimm Grammar / owner teaching library for explanations "
            "or document-specific questions. Only call when teaching references are needed."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Short topic, German word, or question to search (max 200 chars)."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "inspect_scenes",
        "description": "List unlocked Satz Rows scenes (d1-d19) with titles and topics so you only recommend playable scenes.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "topic": {"type": "STRING", "enum": list(TOPICS), "description": "Optional topic filter."},
            },
        },
    },
    {
        "name": "diagnose_habits",
        "description": (
            "Analyze the learner's reported mistake habits, recurring grammar misses, and due spaced reviews "
            "to produce a concrete, evidence-backed weak-spot diagnosis and 3-step micro study plan. "
            "Call when the learner asks why they keep making mistakes, what to focus on, or for a study plan."
        ),
    },
    {
        "name": "validate_puzzle_sentences",
        "description": "Check whether 1-4 German sentences are in the game lexicon and can generate valid puzzles.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "sentences": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Up to 4 simple German A1-A2 sentences.",
                },
            },
            "required": ["sentences"],
        },
    },
]

_ACTION_SCHEMA = {
    "type": "OBJECT",
    "description": (
        "Optional single game activity button or inline quick-drill shown under Misaki's message. "
        "Omit when just chatting or explaining. Include only the fields belonging to the chosen type."
    ),
    "properties": {
        "type": {"type": "STRING", "enum": list(ACTION_TYPES)},
        "mode": {"type": "STRING", "enum": ["rescue", "practice"], "description": "For type=rescue."},
        "level": {"type": "STRING", "enum": list(LEVELS), "description": "For type=rescue."},
        "focus_topic": {"type": "STRING", "enum": list(TOPICS), "description": "Optional topic for type=rescue."},
        "level_id": {"type": "STRING", "description": "Unlocked Satz Rows id (d1-d19) for type=rows."},
        "topic": {"type": "STRING", "enum": list(TOPICS), "description": "Required for type=make_puzzle."},
        "idea": {"type": "STRING", "description": "Short exercise idea (<=200 chars) for make_puzzle or follow_up_puzzle."},
        "from_mistakes": {"type": "BOOLEAN", "description": "For make_puzzle when learner.recent_mistakes is true."},
        "key": {"type": "STRING", "enum": sorted(KEYS), "description": "Required for type=open_grammar_card."},
        "misaki": {"type": "INTEGER", "minimum": 1, "maximum": 4, "description": "Bot difficulty 1-4 for type=pvp_training."},
        "puzzle_id": {"type": "STRING", "description": "Exact puzzle_id returned by pick_bank_puzzle for type=inline_puzzle."},
        "story_id": {"type": "STRING", "description": "Optional graded story id (e.g. a1_baeckerei, a2_umzug) for type=stories."},
    },
    "required": ["type"],
}


def respond_tool(*, allow_action: bool = True, include_speech: bool = False) -> dict:
    """Single compact completion tool used to end a Misaki agent turn."""
    props: dict[str, Any] = {
        "text": {"type": "STRING", "description": "Short learner-facing reply in lang (plain text, <=3 sentences, <=450 chars)."},
        "mood": {"type": "STRING", "enum": list(MOODS)},
        "animation": misaki_animation.SCHEMA,
        "strategy": {
            "type": "STRING",
            "enum": list(misaki_reinforcement.STRATEGIES),
            "description": "Optional teaching strategy used on this turn (for verifier-gated adaptation).",
        },
        "focus_grammar": {
            "type": "STRING",
            "enum": sorted(KEYS),
            "description": "Optional German grammar key taught or corrected on this turn.",
        },
    }
    if include_speech:
        props["speech_text"] = {
            "type": "STRING",
            "description": "Faithful spoken translation of text into context.voice_language.",
        }
    if allow_action:
        props["action"] = _ACTION_SCHEMA
    return {
        "name": "respond",
        "description": "Send the final reply to the learner (with optional Live2D stage direction and optional single game action).",
        "parameters": {
            "type": "OBJECT",
            "properties": props,
            "required": ["text", "mood"],
        },
    }


def _noun_card(noun: lexicon.Noun) -> dict:
    article = "die" if noun.plural_only else ARTICLES.get(noun.gender, "der")
    pronounce = f"{article} {noun.lemma}" + (f", die {noun.plural}" if noun.plural and not noun.plural_only else "")
    return {
        "kind": "noun",
        "word": noun.lemma,
        "article": article,
        "gender": "pl" if noun.plural_only else noun.gender,
        "plural": noun.plural,
        "genitive": noun.genitive[0] if noun.genitive else None,
        "mass": noun.mass,
        "plural_only": noun.plural_only,
        "vi": noun.vi,
        "en": noun.en,
        "pronounce": pronounce,
    }


def _format_frames(frames: list[dict]) -> list[str]:
    out = []
    for frame in frames[:4]:
        parts = []
        if frame.get("obj"):
            parts.append(f"+ {frame['obj'].upper()}")
        if frame.get("obj2"):
            parts.append(f"+ {frame['obj2'].upper()}")
        if frame.get("adjective"):
            parts.append("+ Adj")
        for pp in frame.get("pps", ()):
            if "prep" in pp:
                parts.append(f"{pp['prep']} + {pp['case'].upper()}")
            elif "role" in pp:
                parts.append(pp["role"])
        label = " ".join(parts) or "intransitive"
        if label not in out:
            out.append(label)
    return out


def _verb_card(lemma: str, row: dict) -> dict:
    pres = row["present"]
    particle = row.get("particle")
    suffix = f" {particle}" if particle else ""
    perfekt = f"{row['aux']} {row['participle']}" if row.get("participle") and row.get("aux") else None
    pronounce = f"{lemma}, er {pres[2]}{suffix}" + (f", {perfekt}" if perfekt else "")
    card: dict[str, Any] = {
        "kind": "verb",
        "word": lemma,
        "present": {
            "ich": pres[0] + suffix,
            "du": pres[1] + suffix,
            "er/sie/es": pres[2] + suffix,
            "wir": pres[3] + suffix,
            "ihr": pres[4] + suffix,
            "sie/Sie": pres[5] + suffix,
        },
        "perfekt": perfekt,
        "aux": row.get("aux"),
        "participle": row.get("participle"),
        "particle": particle,
        "modal": bool(row.get("modal")),
        "reflexive": row.get("reflexive"),
        "frames": _format_frames(row.get("frames", [])),
        "vi": row.get("vi", ""),
        "en": row.get("en", ""),
        "pronounce": pronounce,
    }
    if "past" in row:
        card["past_ich"] = row["past"][0] + suffix
    return card


def _lookup_word_tool(args: dict, *, lang: str) -> dict:
    raw = args.get("word")
    if not isinstance(raw, str) or not raw.strip() or len(raw.strip()) > 60:
        return {"found": False, "error": "word must be 1..60 characters"}
    lex = lexicon.load_lexicon()
    query = raw.strip().strip(".,!?;:\"'`()[]")
    bare = _LEADING_ARTICLE.sub("", query).strip() or query
    folded = bare.casefold()

    # 1. Nouns (exact, capitalised, ALL-CAPS, or inflected forms like Bücher / Tischen).
    cap = bare.capitalize()
    noun = lex.nouns.get(bare) or lex.nouns.get(bare[:1].upper() + bare[1:]) or lex.nouns.get(cap)
    if noun is None:
        forms = lex.noun_forms.get(bare) or lex.noun_forms.get(bare[:1].upper() + bare[1:]) or lex.noun_forms.get(cap)
        if forms:
            noun = forms[0][0]
    if noun is not None:
        return {"found": True, "entry": _noun_card(noun)}

    # 2. Verbs (lemma, present/past/imperative form, or past participle).
    verb_lemma = None
    if folded in lex.verbs:
        verb_lemma = folded
    elif folded in lex.verb_forms:
        verb_lemma = lex.verb_forms[folded][0]
    else:
        for lemma, row in lex.verbs.items():
            part = row.get("participle")
            if isinstance(part, str) and part.casefold() == folded:
                verb_lemma = lemma
                break
    if verb_lemma is not None:
        return {"found": True, "entry": _verb_card(verb_lemma, lex.verbs[verb_lemma])}

    # 3. Adjectives (lemma or inflected/comparative/superlative).
    adj = lex.adjectives.get(folded)
    if adj is None and folded in lex.adjective_forms:
        adj = lex.adjective_forms[folded][0][0]
    if adj is not None:
        return {
            "found": True,
            "entry": {
                "kind": "adjective",
                "word": adj.lemma,
                "comparative": adj.comparative,
                "superlative": adj.superlative,
                "level": adj.level,
                "vi": adj.vi,
                "en": adj.en,
                "pronounce": f"{adj.lemma}, {adj.comparative}, am {adj.superlative}en",
            },
        }

    # 4. Prepositions & contractions.
    if folded in lex.prepositions:
        row = lex.prepositions[folded]
        return {
            "found": True,
            "entry": {
                "kind": "preposition",
                "word": folded,
                "case": row["case"],
                "vi": row.get("vi", ""),
                "en": row.get("en", ""),
                "pronounce": folded,
            },
        }
    if folded in lex.contractions:
        row = lex.contractions[folded]
        return {
            "found": True,
            "entry": {
                "kind": "contraction",
                "word": folded,
                "expansion": f"{row['prep']} + {row['article']}",
                "case": lex.prepositions[row["prep"]]["case"],
                "pronounce": f"{folded}: {row['prep']} {row['article']}",
            },
        }

    # 5. Conjunctions, adverbs, fixed phrases, numbers.
    if folded in lex.conjunctions:
        row = lex.conjunctions[folded]
        return {
            "found": True,
            "entry": {
                "kind": "conjunction",
                "word": folded,
                "vi": row.get("vi", ""),
                "en": row.get("en", ""),
                "pronounce": folded,
            },
        }
    if folded in lex.adverbs:
        row = lex.adverbs[folded]
        return {
            "found": True,
            "entry": {
                "kind": "adverb",
                "word": folded,
                "vi": row.get("vi", ""),
                "en": row.get("en", ""),
                "pronounce": folded,
            },
        }
    if query.casefold() in lex.phrases:
        row = lex.phrases[query.casefold()]
        return {
            "found": True,
            "entry": {
                "kind": "phrase",
                "word": row["form"],
                "role": row["role"],
                "vi": row.get("vi", ""),
                "en": row.get("en", ""),
                "pronounce": row["form"],
            },
        }
    if folded in lex.numbers:
        row = lex.numbers[folded]
        return {
            "found": True,
            "entry": {
                "kind": "number",
                "word": folded,
                "value": row["value"],
                "vi": row.get("vi", ""),
                "en": row.get("en", ""),
                "pronounce": folded,
            },
        }

    # 6. Gloss lookup (if the learner searched by English or Vietnamese meaning).
    def _gloss_hit(en_text: str, vi_text: str) -> bool:
        if not folded:
            return False
        en_c, vi_c = (en_text or "").casefold(), (vi_text or "").casefold()
        if folded == en_c or folded == vi_c:
            return True
        if len(folded) >= 3:
            en_parts = [p.strip() for p in re.split(r"[,;/]", en_c) if p.strip()]
            vi_parts = [p.strip() for p in re.split(r"[,;/]", vi_c) if p.strip()]
            if folded in en_parts or folded in vi_parts:
                return True
            if f"to {folded}" in en_parts:
                return True
        return False

    matches = []
    for n in lex.nouns.values():
        if _gloss_hit(n.en, n.vi):
            matches.append(_noun_card(n))
            if len(matches) >= 3:
                break
    if len(matches) < 3:
        for lemma, row in lex.verbs.items():
            if _gloss_hit(row.get("en", ""), row.get("vi", "")):
                matches.append(_verb_card(lemma, row))
                if len(matches) >= 3:
                    break
    if len(matches) < 3:
        for a in lex.adjectives.values():
            if _gloss_hit(a.en, a.vi):
                matches.append({
                    "kind": "adjective", "word": a.lemma, "comparative": a.comparative,
                    "superlative": a.superlative, "level": a.level, "vi": a.vi, "en": a.en,
                    "pronounce": f"{a.lemma}, {a.comparative}, am {a.superlative}en",
                })
                if len(matches) >= 3:
                    break
    if len(matches) < 3:
        for word, row in lex.prepositions.items():
            if _gloss_hit(row.get("en", ""), row.get("vi", "")):
                matches.append({"kind": "preposition", "word": word, "case": row["case"],
                                "vi": row.get("vi", ""), "en": row.get("en", ""), "pronounce": word})
                if len(matches) >= 3:
                    break
    if len(matches) < 3:
        for word, row in lex.adverbs.items():
            if _gloss_hit(row.get("en", ""), row.get("vi", "")):
                matches.append({"kind": "adverb", "word": word,
                                "vi": row.get("vi", ""), "en": row.get("en", ""), "pronounce": word})
                if len(matches) >= 3:
                    break
    if len(matches) < 3:
        for word, row in lex.conjunctions.items():
            if _gloss_hit(row.get("en", ""), row.get("vi", "")):
                matches.append({"kind": "conjunction", "word": word,
                                "vi": row.get("vi", ""), "en": row.get("en", ""), "pronounce": word})
                if len(matches) >= 3:
                    break
    if len(matches) < 3:
        for row in lex.phrases.values():
            if _gloss_hit(row.get("en", ""), row.get("vi", "")):
                matches.append({"kind": "phrase", "word": row["form"], "role": row["role"],
                                "vi": row.get("vi", ""), "en": row.get("en", ""), "pronounce": row["form"]})
                if len(matches) >= 3:
                    break
    if matches:
        return {"found": True, "entry": matches[0], "related": matches[1:]}
    return {"found": False, "word": query, "note": "Not in the A1-A2 game lexicon."}


def _pick_bank_puzzle_tool(args: dict, *, lang: str) -> tuple[dict, Optional[dict]]:
    grammar = args.get("grammar") if args.get("grammar") in KEYS else None
    topic = args.get("topic") if args.get("topic") in TOPICS else None
    focus_word = args.get("focus_word")
    focus = focus_word.strip().casefold() if isinstance(focus_word, str) and focus_word.strip() else None
    try:
        con = bank._connect()
    except bank.BankError:
        return {"found": False, "error": "puzzle bank unavailable"}, None
    try:
        placeholders = ", ".join("?" for _ in _INLINE_PUZZLE_TYPES)
        clauses = ["debug_only = 0", f"type IN ({placeholders})"]
        params: list[Any] = list(_INLINE_PUZZLE_TYPES)
        if grammar:
            clauses.append("grammar = ?")
            params.append(grammar)
        if topic:
            clauses.append("topic = ?")
            params.append(topic)
        rows_found = con.execute(
            f"SELECT * FROM puzzles WHERE {' AND '.join(clauses)} LIMIT 120", tuple(params)
        ).fetchall()
    finally:
        con.close()
    if not rows_found:
        return {"found": False, "note": "No matching puzzle found; try broader filters."}, None
    candidates = [bank._row_to_dict(r) for r in rows_found]
    if focus:
        narrowed = [
            c for c in candidates
            if re.search(rf"(?<!\w){re.escape(focus)}(?!\w)", c["solution_code"], re.I)
        ]
        if narrowed:
            candidates = narrowed
    # Prefer snappy 1-tap inline types over multi-step types.
    inline_first = [c for c in candidates if c["type"] in ("fill_blank", "predict_output", "reply", "transform")]
    pool = inline_first or candidates
    picked = random.choice(pool)
    summary = {
        "found": True,
        "puzzle_id": picked["id"],
        "type": picked["type"],
        "topic": picked["topic"],
        "grammar": picked.get("grammar"),
        "prompt": i18n.pick(picked, "prompt", lang),
        "code_preview": picked["code"],
    }
    return summary, picked


def _error_highlight(sentence: str, tokens: list[str], result: Any) -> Optional[dict]:
    """Compute exact character span of the failing token/phrase for surgical UI highlighting."""
    if result.ok or not result.issues:
        return None
    tile = result.issues[0].tile
    if tile is None or not (0 <= tile < len(tokens)):
        return None
    span_tokens = [tokens[tile]]
    for phrase in result.phrases:
        if phrase.start <= tile < phrase.end:
            span_tokens = tokens[phrase.start:phrase.end]
            break
    span_text = " ".join(span_tokens).replace(" ,", ",").strip()
    if not span_text:
        return None
    # Locate the matching span in the original sentence (preserving exact punctuation/spacing).
    pattern = r"\s+".join(re.escape(part) for part in span_text.split())
    match = re.search(pattern, sentence, re.I)
    if not match:
        tok_match = re.search(re.escape(tokens[tile]), sentence, re.I)
        if not tok_match:
            return None
        match = tok_match
    return {"start": match.start(), "end": match.end(), "text": sentence[match.start():match.end()]}


def check_german_sentence(sentence: str, *, lang: str, unrevealed_review: bool = False) -> dict:
    """Run the deterministic A1-A2 checker on a single German sentence and return structured evidence."""
    if not isinstance(sentence, str) or not sentence.strip() or len(sentence.strip()) > MAX_SENTENCE:
        return {"sentence": str(sentence)[:MAX_SENTENCE], "checked": False, "ok": False, "error": f"sentence must be 1..{MAX_SENTENCE} characters"}
    clean = sentence.strip()
    tokens = checker.sentence_tokens(clean)
    if not tokens:
        return {"sentence": clean, "checked": False, "ok": False, "error": "empty sentence"}
    unknown: list[str] = []
    try:
        result = checker.check_sentence(tokens)
    except lexicon.LexiconError:
        for tok in tokens:
            word = tok.strip(",;:\"'„“”‚‘’»«()")
            if not word:
                continue
            try:
                checker.check_sentence([word])
            except lexicon.LexiconError:
                if word not in unknown:
                    unknown.append(word)
        return {
            "sentence": clean,
            "checked": False,
            "ok": False,
            "unknown_words": unknown[:10],
            "note": "Some words are outside the A1-A2 game lexicon; explain generally without claiming checker verification.",
        }
    phrases = [
        {
            "role": p.role,
            "text": " ".join(tokens[p.start:p.end]),
            "lemma": p.lemma,
            **({"case": p.case} if p.case else {}),
            **({"gender": p.gender} if p.gender else {}),
            **({"prep": p.prep} if p.prep else {}),
        }
        for p in result.phrases
    ]
    first_issue = result.issues[0] if result.issues else None
    grammar_key = grammar_cards.feedback_card(result.error_group, first_issue) if not result.ok else None
    highlight = _error_highlight(clean, tokens, result) if (not result.ok and not unrevealed_review) else None
    out: dict[str, Any] = {
        "sentence": clean,
        "checked": True,
        "ok": result.ok,
        "error_group": result.error_group,
        **({"grammar_key": grammar_key} if grammar_key else {}),
        **({"highlight": highlight} if highlight else {}),
        "message": result.message(lang, reveal=not unrevealed_review),
        "phrases": phrases,
    }
    if result.issues:
        out["issues"] = [
            {
                "group": issue.group,
                "message": issue.message(lang, reveal=not unrevealed_review),
                **({"grammar_key": gk} if (gk := grammar_cards.feedback_card(issue.group, issue)) else {}),
            }
            for issue in result.issues[:3]
        ]
    if unrevealed_review:
        out["reminder"] = "Unrevealed puzzle in session: guide with rules only, never disclose its solution."
    return out


def _looks_non_german_question(piece: str) -> bool:
    """Avoid attaching red unknown-word cards when a learner asks a Vietnamese/English meta-question in Clinic."""
    if _VI_ONLY_RE.search(piece):
        return True
    words = re.findall(r"[A-Za-zÄÖÜäöüß]+", piece.casefold())
    if not words:
        return True
    if words[0] in ("why", "how", "what", "when", "where", "can", "could", "please", "help", "explain", "hint"):
        return True
    return False


def check_sentences_batch(text: str, *, lang: str, unrevealed_review: bool = False, limit: int = LIMITS["sentence_checks"]) -> list[dict]:
    """Split 1-4 learner German sentences and check each deterministically."""
    if not isinstance(text, str) or not text.strip():
        return []
    masked = custom_gen._mask_internal_periods(text.strip())
    parts: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?\n]+", masked):
        piece = text.strip()[start:match.end()].strip()
        if piece:
            parts.append(piece)
        start = match.end()
    tail = text.strip()[start:].strip()
    if tail:
        parts.append(tail)
    checks = []
    for item in parts[:limit]:
        if _looks_non_german_question(item):
            continue
        if len(item) <= MAX_SENTENCE:
            checks.append(check_german_sentence(item, lang=lang, unrevealed_review=unrevealed_review))
        else:
            checks.append({
                "sentence": item[:MAX_SENTENCE],
                "checked": False,
                "ok": False,
                "message": i18n.tr(
                    "Câu hơi dài (>140 ký tự); hãy chia thành câu ngắn hơn để bộ kiểm tra chấm nhé.",
                    "This sentence is a bit long (>140 chars); split it into shorter sentences for checking.",
                ),
            })
    return checks


def _public_check_card(check: dict) -> dict:
    card: dict[str, Any] = {
        "sentence": check["sentence"],
        "checked": bool(check.get("checked")),
        "ok": bool(check.get("ok")),
    }
    if check.get("error_group"):
        card["error_group"] = check["error_group"]
    if check.get("grammar_key"):
        card["grammar_key"] = check["grammar_key"]
    if isinstance(check.get("highlight"), dict):
        card["highlight"] = check["highlight"]
    if check.get("message"):
        card["message"] = check["message"]
    if check.get("unknown_words"):
        card["unknown_words"] = check["unknown_words"]
    if card["checked"] and card["ok"]:
        if voice := misaki_voice.issue(card["sentence"], "de"):
            card["voice"] = voice
    return card


def _public_word_card(entry: dict) -> dict:
    card = {k: v for k, v in entry.items() if k != "pronounce" and v not in (None, "", [])}
    if pronounce := entry.get("pronounce"):
        card["_pronounce"] = pronounce
        if voice := misaki_voice.issue(pronounce, "de"):
            card["voice"] = voice
    return card


def _refresh_card_voices(reply: dict) -> dict:
    """Re-mint ephemeral 4h HMAC voice tickets on cached cards and strip internal helpers."""
    if not isinstance(reply, dict):
        return reply
    word_cards = reply.get("word_cards")
    if isinstance(word_cards, list):
        refreshed_words = []
        for card in word_cards:
            if not isinstance(card, dict):
                continue
            item = dict(card)
            pronounce = item.pop("_pronounce", None) or (item.get("voice") or {}).get("transcript")
            if pronounce and item.get("voice") is not None:
                if voice := misaki_voice.issue(pronounce, "de"):
                    item["voice"] = voice
            refreshed_words.append(item)
        reply = {**reply, "word_cards": refreshed_words}
    sentence_checks = reply.get("sentence_checks")
    if isinstance(sentence_checks, list):
        refreshed_checks = []
        for card in sentence_checks:
            if not isinstance(card, dict):
                continue
            item = dict(card)
            if item.get("checked") and item.get("ok") and item.get("sentence"):
                if voice := misaki_voice.issue(item["sentence"], "de"):
                    item["voice"] = voice
            refreshed_checks.append(item)
        reply = {**reply, "sentence_checks": refreshed_checks}
    return reply


def _check_german_tool(args: dict, *, lang: str, unrevealed_review: bool) -> dict:
    return check_german_sentence(args.get("sentence"), lang=lang, unrevealed_review=unrevealed_review)


def _lookup_grammar_tool(args: dict, *, lang: str) -> dict:
    key = args.get("key")
    if not isinstance(key, str) or key not in grammar_cards.CARDS:
        return {"found": False, "available_keys": sorted(KEYS)}
    card = grammar_cards.CARDS[key]
    out = {
        "found": True,
        "key": key,
        "title": card["title"][lang],
        "rule": card["rule"][lang],
        "pattern": card["pattern"],
        "examples": [{"de": ex["de"], lang: ex[lang]} for ex in card["examples"][:3]],
        "common_mistake": {
            "wrong": card["mistake"]["wrong"],
            "right": card["mistake"]["right"],
            "note": card["mistake"]["note"][lang],
        },
    }
    if isinstance(card.get("compare_vi"), dict) and card["compare_vi"].get(lang):
        out["compare_vi"] = card["compare_vi"][lang]
    return out


def _search_notes_tool(args: dict, *, lang: str, client: Optional[str]) -> dict:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return {"results": []}
    results = misaki_rag.retrieve(query.strip()[:200], lang, (), client=client, limit=4)
    return {
        "results": [
            {
                "kind": doc["kind"],
                "source": doc["source"],
                "title": doc["title"],
                **({"page": doc["page"]} if doc.get("page") is not None else {}),
                "text": doc["text"],
            }
            for doc in results
        ]
    }


def _inspect_scenes_tool(args: dict, *, lang: str, completed: Optional[list[str]]) -> dict:
    topic = args.get("topic")
    if topic not in TOPICS:
        topic = None
    done = set(completed or ())
    levels = rows.list_levels()
    all_unlocked = []
    for idx, lv in enumerate(levels):
        is_unlocked = (completed is None) or idx == 0 or (levels[idx - 1]["id"] in done)
        if not is_unlocked:
            continue
        title = lv.get("title_en") if lang == "en" and lv.get("title_en") else lv.get("title", lv["id"])
        all_unlocked.append({
            "id": lv["id"],
            "order": lv.get("order", idx + 1),
            "title": title,
            "topic": lv.get("concept"),
            "completed": lv["id"] in done,
        })
    filtered = [s for s in all_unlocked if not topic or s["topic"] == topic]
    next_playable = next((s for s in all_unlocked if not s["completed"]), all_unlocked[0] if all_unlocked else None)
    return {
        "unlocked_scenes": filtered[:12],
        "total_unlocked": len(all_unlocked),
        **({"next_playable": next_playable} if next_playable else {}),
    }


def _validate_sentences_tool(args: dict, *, lang: str) -> dict:
    items = args.get("sentences")
    if not isinstance(items, list):
        return {"results": [], "error": "sentences must be a list of strings"}
    results = []
    for raw in items[:LIMITS["sentence_checks"]]:
        if not isinstance(raw, str) or not raw.strip():
            results.append({"sentence": str(raw)[:80], "ok": False, "error": "empty"})
            continue
        text = raw.strip()[:120]
        try:
            puzzles, _, _, clean = custom_gen.make_puzzles(text)
            results.append({"sentence": clean, "ok": bool(puzzles), "puzzle_count": len(puzzles)})
        except custom_gen.InvalidSource as exc:
            results.append({"sentence": text, "ok": False, "error": exc.en if lang == "en" else str(exc)})
    return {"results": results}


def _diagnose_habits_tool(*, lang: str, learner: Optional[dict]) -> dict:
    from . import misaki_profile, rooms
    learner = learner or {}
    history = learner.get("reported_grammar_history") or []
    recurring = misaki_profile.patterns(history)
    enriched_recurring = []
    for item in recurring:
        key = item["grammar"]
        card = grammar_cards.CARDS.get(key)
        enriched_recurring.append({
            **item,
            **({"title": card["title"][lang], "rule": card["rule"][lang]} if card else {}),
        })
    raw_habits = learner.get("reported_mistake_habits") or []
    top_habits = [
        {
            "error_group": h["error_group"],
            "label": rooms.mistake_label(h["error_group"], lang),
            "count": h["count"],
            **({"topic": h["topic"]} if h.get("topic") else {}),
        }
        for h in sorted(raw_habits, key=lambda x: (-x["count"], x["error_group"]))[:5]
    ]
    raw_due = learner.get("reported_due_reviews") or []
    due_now = []
    for item in raw_due[:5]:
        if item.get("grammar") not in KEYS:
            continue
        focus = {k: v for k, v in item.items() if v}
        due_now.append({**focus, "label": bank.review_label(focus)})
    weak = list(learner.get("weak_topics") or [])
    profile = learner.get("reported_profile") or {}
    reinforce = learner.get("reinforcement") or {}
    regressed = list(reinforce.get("regressed_skills") or [])
    transfer_due = list(reinforce.get("transfer_due_skills") or [])

    plan = []
    if regressed:
        top_reg = regressed[0]
        reg_key = top_reg["grammar"]
        reg_card = grammar_cards.CARDS.get(reg_key)
        reg_title = reg_card["title"][lang] if reg_card else reg_key
        plan.append({"step": 1, "action": "inline_puzzle", "grammar": reg_key,
                     "reason": f"Regressed skill ({reg_title}): passed earlier, then slipped in a later check"})
        plan.append({"step": 2, "action": "open_grammar_card", "key": reg_key,
                     "reason": f"Quick rule refresher for {reg_title} using a fresh strategy"})
    elif enriched_recurring:
        top_g = enriched_recurring[0]
        plan.append({"step": 1, "action": "open_grammar_card", "key": top_g["grammar"],
                     "reason": f"Recurring misses ({top_g['misses']}/{top_g['attempts']}) on {top_g.get('title', top_g['grammar'])}"})
        plan.append({"step": 2, "action": "inline_puzzle", "grammar": top_g["grammar"],
                     "reason": "Immediate 1-question check on this rule"})
    elif transfer_due:
        top_td = transfer_due[0]
        td_key = top_td["grammar"]
        td_card = grammar_cards.CARDS.get(td_key)
        td_title = td_card["title"][lang] if td_card else td_key
        plan.append({"step": 1, "action": "practice_tray", "grammar": td_key,
                     "reason": f"Transfer check due for {td_title}: proved in puzzles, ready for free-write Clinic or Roleplay"})
    elif due_now:
        first_due = due_now[0]
        plan.append({"step": 1, "action": "inline_puzzle", "grammar": first_due["grammar"],
                     "reason": f"Due spaced review: {first_due['label']}"})
    elif profile.get("focus_grammar") in KEYS:
        plan.append({"step": 1, "action": "open_grammar_card", "key": profile["focus_grammar"],
                     "reason": "Matches learner's chosen grammar focus"})
    if learner.get("recent_mistakes") and weak:
        plan.append({"step": len(plan) + 1, "action": "make_puzzle", "topic": weak[0], "from_mistakes": True,
                     "reason": "Re-practice sentences from recent mistakes"})
    elif weak:
        plan.append({"step": len(plan) + 1, "action": "rescue", "mode": "practice", "focus_topic": weak[0],
                     "reason": f"Focused Wort Rescue on weak topic {weak[0]}"})
    if not plan:
        plan.append({"step": 1, "action": "rows", "reason": "No strong mistake cluster yet; start an unlocked Satz Rows scene"})

    out = {
        "note": "Derived from device-reported history (advisory, not independently verified grades).",
        "top_habits": top_habits,
        "recurring_grammar": enriched_recurring,
        "due_reviews": due_now,
        "weak_topics": weak,
        "profile_goal": profile.get("goal"),
        "recommended_plan": plan[:3],
    }
    if reinforce:
        out["reinforcement"] = reinforce
    return out


def execute_tool(name: str, args: Any, *, lang: str, client: Optional[str],
                 completed: Optional[list[str]], unrevealed_review: bool,
                 artifacts: Optional[dict] = None, learner: Optional[dict] = None) -> dict:
    """Execute one bounded local agent tool safely and record any structured UI cards."""
    safe_args = args if isinstance(args, dict) else {}
    try:
        if name == "check_german":
            result = _check_german_tool(safe_args, lang=lang, unrevealed_review=unrevealed_review)
            if artifacts is not None and not unrevealed_review and (result.get("checked") or result.get("unknown_words")):
                cards = artifacts.setdefault("sentence_checks", [])
                if len(cards) < 4 and all(c["sentence"] != result["sentence"] for c in cards):
                    cards.append(_public_check_card(result))
            return result
        if name == "lookup_word":
            result = _lookup_word_tool(safe_args, lang=lang)
            if artifacts is not None and result.get("found") and isinstance(result.get("entry"), dict):
                cards = artifacts.setdefault("word_cards", [])
                entry = result["entry"]
                if len(cards) < 2 and all(c.get("word") != entry.get("word") or c.get("kind") != entry.get("kind") for c in cards):
                    cards.append(_public_word_card(entry))
            return result
        if name == "pick_bank_puzzle":
            summary, picked = _pick_bank_puzzle_tool(safe_args, lang=lang)
            if artifacts is not None and picked is not None:
                artifacts.setdefault("picked_puzzles", {})[picked["id"]] = picked
            return summary
        if name == "lookup_grammar":
            return _lookup_grammar_tool(safe_args, lang=lang)
        if name == "search_teaching_notes":
            return _search_notes_tool(safe_args, lang=lang, client=client)
        if name == "inspect_scenes":
            return _inspect_scenes_tool(safe_args, lang=lang, completed=completed)
        if name == "diagnose_habits":
            return _diagnose_habits_tool(lang=lang, learner=learner)
        if name == "validate_puzzle_sentences":
            return _validate_sentences_tool(safe_args, lang=lang)
        return {"error": f"unknown tool: {name}"}
    except Exception as exc:
        logger.warning("Misaki agent tool %s failed (%s)", name, type(exc).__name__)
        return {"error": "tool execution failed"}


def build_contents(messages: list[dict], context_envelope: dict) -> list[dict]:
    """Convert chat history into native alternating Gemini user/model turns with compact context on the latest turn."""
    contents: list[dict] = []
    history = messages[:-1]
    # Gemini requires contents to start with a user turn; fold any leading greeting into context_envelope.
    leading_greeting = None
    start = 0
    while start < len(history) and history[start].get("role") != "user":
        leading_greeting = history[start].get("text")
        start += 1
    for msg in history[start:]:
        role = "user" if msg.get("role") == "user" else "model"
        text = str(msg.get("text") or "").strip()
        if not text:
            continue
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += "\n" + text
        else:
            contents.append({"role": role, "parts": [{"text": text}]})
    latest_text = str(messages[-1].get("text") or "").strip()
    compact_ctx = {k: v for k, v in context_envelope.items() if v not in (None, [], {}, "")}
    if leading_greeting and not contents:
        compact_ctx.setdefault("opening_greeting", leading_greeting)
    ctx_json = json.dumps(compact_ctx, ensure_ascii=False, separators=(",", ":"))
    user_turn = f"<context>{ctx_json}</context>\n{latest_text}"
    if contents and contents[-1]["role"] == "user":
        contents[-1]["parts"][0]["text"] += "\n" + user_turn
    else:
        contents.append({"role": "user", "parts": [{"text": user_turn}]})
    return contents


def _has_unrevealed_review(review: list[dict]) -> bool:
    return any(attempt.get("solution") is None for attempt in review)


def run_chat_agent(
    *,
    messages: list[dict],
    context_envelope: dict,
    lang: str,
    fallback: dict | Callable[[], dict],
    validate: Callable[[dict], dict],
    client: Optional[str],
    allow_action: bool,
    level: str = STANDARD,
    completed: Optional[list[str]] = None,
    review: list[dict] = (),
    voice_language: Optional[str] = None,
    initial_checks: Optional[list[dict]] = None,
    on_event: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Run the bounded multi-step Misaki agent on direct Gemini within one tutor slot and quota unit."""
    system = tutor_prompts.build_agent_system(lang=lang, voice_language=voice_language)
    respond_decl = respond_tool(allow_action=allow_action, include_speech=bool(voice_language))
    unrevealed = _has_unrevealed_review(review)
    # Build cache key payload from messages + context envelope + mode flags + playbook + unlock state.
    cache_context = {
        "messages": messages,
        "envelope": context_envelope,
        "allow_action": allow_action,
        "level": level,
        "voice_language": voice_language,
        "playbook_version": tutor_prompts.active_playbook_version(),
        "rows_completed": sorted(set(completed)) if completed is not None else None,
    }
    base_contents = build_contents(messages, context_envelope)

    initial_cards_emitted = False

    def _run_with_model(backend: str, model: str, deadline: float, t_start: float, *, has_fallback: bool) -> dict:
        nonlocal initial_cards_emitted
        contents = [
            {"role": turn["role"], "parts": [dict(part) for part in turn["parts"]]}
            for turn in base_contents
        ]
        artifacts: dict[str, Any] = {}
        if initial_checks:
            artifacts["sentence_checks"] = [_public_check_card(c) for c in initial_checks]
            if on_event is not None and not unrevealed and not initial_cards_emitted:
                initial_cards_emitted = True
                try:
                    on_event({"type": "cards", "sentence_checks": list(artifacts["sentence_checks"])})
                except Exception:
                    pass
        endpoint, headers = tutor.gemini_endpoint_and_headers(backend, model)
        thinking = "MINIMAL" if model == tutor_prompts.DEFAULT_MODEL else "LOW"
        step_cap = PRIMARY_STEP_TIMEOUT if has_fallback else STEP_TIMEOUT
        tools_used = 0
        steps_used = 0
        phase = "working"
        used_repair = False
        step = 0
        while phase == "repairing" or (phase == "working" and step < MAX_STEPS):
            remaining = deadline - time.monotonic()
            if remaining < 1.5:
                raise ValueError("Misaki agent deadline exceeded")
            final_step = phase == "repairing" or (step == MAX_STEPS - 1)
            decls = [respond_decl] if final_step else [*AGENT_TOOLS, respond_decl]
            fc_config: dict[str, Any] = {"mode": "ANY"}
            if final_step:
                fc_config["allowedFunctionNames"] = ["respond"]
            request_body = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": contents,
                "tools": [{"functionDeclarations": decls}],
                "toolConfig": {"functionCallingConfig": fc_config},
                "generationConfig": {
                    "maxOutputTokens": 1400,
                    "temperature": 0.6,
                    "thinkingConfig": {"thinkingLevel": thinking},
                },
                "safetySettings": tutor.SAFETY_SETTINGS,
            }
            response = tutor.http_post(
                endpoint,
                json=request_body,
                headers=headers,
                timeout=min(step_cap, remaining),
            )
            response.raise_for_status()
            data = response.json()
            if tutor._is_blocked(data):
                raise tutor.ProviderBlocked()
            candidates = data.get("candidates")
            first = candidates[0] if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict) else {}
            finish_reason = first.get("finishReason")
            if finish_reason == "MAX_TOKENS":
                raise ValueError("Misaki agent output truncated (MAX_TOKENS)")
            if finish_reason != "STOP":
                raise tutor.ProviderBlocked()
            model_content = first.get("content")
            raw_parts = model_content.get("parts") if isinstance(model_content, dict) else None
            if not isinstance(raw_parts, list):
                raise ValueError("Missing candidate parts")
            calls = [
                part["functionCall"]
                for part in raw_parts
                if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("functionCall"), dict)
            ]
            if not calls:
                raise tutor.ProviderBlocked()
            terminal = next(
                (call for call in calls if call.get("name") == "respond" or call.get("name") in tutor_prompts._CHAT_TOOL_FIELDS),
                None,
            )
            if terminal is not None:
                # Run any sibling non-terminal tools emitted alongside `respond` so cards/checks aren't dropped.
                seen_parallel: set[str] = set()
                sibling_responses: dict[int, dict] = {}  # id(call) -> functionResponse, for the repair turn
                for sibling in calls[:MAX_TOOLS_PER_STEP]:
                    if sibling is terminal:
                        continue
                    sname = sibling.get("name")
                    sargs = sibling.get("args")
                    if not isinstance(sname, str) or sname == "respond" or sname in tutor_prompts._CHAT_TOOL_FIELDS:
                        continue
                    sig = f"{sname}:{json.dumps(sargs, sort_keys=True, ensure_ascii=False) if isinstance(sargs, dict) else ''}"
                    if sig in seen_parallel:
                        sres = {"note": "duplicate call skipped"}
                    else:
                        seen_parallel.add(sig)
                        tools_used += 1
                        sres = execute_tool(
                            sname, sargs, lang=lang, client=client,
                            completed=completed, unrevealed_review=unrevealed,
                            artifacts=artifacts, learner=context_envelope.get("learner"),
                        )
                    sibling_responses[id(sibling)] = {"functionResponse": {"name": sname, "response": sres}}
                try:
                    reply = validate({"function_calls": [terminal]})
                except ValueError as val_exc:
                    if not used_repair and phase == "working" and terminal.get("name") == "respond" and (deadline - time.monotonic()) >= 3.0:
                        used_repair = True
                        phase = AGENT_LOOP_MACHINE.require_transition(phase, "repairing")
                        logger.info("misaki_agent validation repair triggered (%s)", val_exc)
                        contents.append({"role": "model", "parts": raw_parts})
                        repair_parts: list[dict] = []
                        for call in calls:
                            if call is terminal:
                                repair_parts.append({
                                    "functionResponse": {
                                        "name": "respond",
                                        "response": {
                                            "error": f"Validation failed: {val_exc}. Fix the arguments and call respond again.",
                                        },
                                    }
                                })
                            elif id(call) in sibling_responses:
                                repair_parts.append(sibling_responses[id(call)])
                            elif isinstance(call.get("name"), str):
                                repair_parts.append({
                                    "functionResponse": {"name": call["name"], "response": {"note": "skipped"}},
                                })
                        contents.append({"role": "user", "parts": repair_parts})
                        step += 1
                        continue
                    raise
                phase = AGENT_LOOP_MACHINE.require_transition(phase, "done")
                steps_used = step + 1
                logger.info("misaki_agent steps=%d tools=%d backend=%s model=%s", steps_used, tools_used, backend, model)
                if artifacts.get("word_cards"):
                    reply["word_cards"] = artifacts["word_cards"]
                if artifacts.get("sentence_checks"):
                    reply["sentence_checks"] = artifacts["sentence_checks"]
                reinforce_store.record_event(
                    kind="chat_turn",
                    mode=(context_envelope.get("activity") or {}).get("mode") or "chat",
                    grammar=reply.get("focus_grammar"),
                    strategy=reply.get("strategy"),
                    source="ai",
                    steps=steps_used,
                    tools=tools_used,
                    latency_ms=int((time.monotonic() - t_start) * 1000),
                    playbook_version=tutor_prompts.active_playbook_version(),
                )
                return reply
            if final_step:
                raise ValueError("Agent did not call respond on final step")
            # Preserve exact model content (including any thoughtSignature on Gemini 3.x parts).
            contents.append({"role": "model", "parts": raw_parts})
            tool_responses = []
            seen_calls: set[str] = set()
            prev_words = len(artifacts.get("word_cards") or ())
            prev_checks = len(artifacts.get("sentence_checks") or ())
            for call in calls[:MAX_TOOLS_PER_STEP]:
                name = call.get("name")
                args = call.get("args")
                if not isinstance(name, str):
                    continue
                sig = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False) if isinstance(args, dict) else ''}"
                if sig in seen_calls:
                    result = {"note": "duplicate call skipped"}
                else:
                    seen_calls.add(sig)
                    tools_used += 1
                    if on_event is not None:
                        try:
                            on_event({"type": "status", "tool": name})
                        except Exception:
                            pass
                    result = execute_tool(
                        name, args, lang=lang, client=client,
                        completed=completed, unrevealed_review=unrevealed,
                        artifacts=artifacts, learner=context_envelope.get("learner"),
                    )
                tool_responses.append({"functionResponse": {"name": name, "response": result}})
            # Gemini needs one functionResponse per functionCall in raw_parts, including the ones past the cap.
            for call in calls[MAX_TOOLS_PER_STEP:]:
                if isinstance(call.get("name"), str):
                    tool_responses.append({"functionResponse": {"name": call["name"], "response": {"note": "skipped"}}})
            if on_event is not None and not unrevealed:
                cur_words = artifacts.get("word_cards") or []
                cur_checks = artifacts.get("sentence_checks") or []
                if len(cur_words) > prev_words or len(cur_checks) > prev_checks:
                    card_evt: dict[str, Any] = {"type": "cards"}
                    if cur_words:
                        card_evt["word_cards"] = list(cur_words)
                    if cur_checks:
                        card_evt["sentence_checks"] = list(cur_checks)
                    try:
                        on_event(card_evt)
                    except Exception:
                        pass
            if not tool_responses:
                raise ValueError("No valid internal tool calls")
            contents.append({"role": "user", "parts": tool_responses})
            step += 1
        raise ValueError("Misaki agent exhausted steps")

    def ask(_url: str, _payload: str) -> dict:
        t_start = time.monotonic()
        deadline = t_start + DEADLINE_SECONDS
        candidates = tutor.gemini_route_candidates(tutor_prompts.CHAT_TASK)
        last_exc: Optional[Exception] = None
        for idx, (backend, model) in enumerate(candidates):
            has_fallback = idx < len(candidates) - 1
            try:
                return _run_with_model(backend, model, deadline, t_start, has_fallback=has_fallback)
            except Exception as exc:
                if has_fallback and tutor.is_transient_gemini_error(exc):
                    tutor.mark_model_unavailable(model, backend=backend)
                    nb, nm = candidates[idx + 1]
                    logger.warning("misaki_agent %s:%s unavailable (%s); falling back to %s:%s",
                                   backend, model, type(exc).__name__, nb, nm)
                    last_exc = exc
                    continue
                raise
        raise last_exc or ValueError("Misaki agent failed on all models")

    # Compute canned fallback lazily ONLY if _run actually falls back.
    sentinel = object()
    value, source = tutor._run(
        tutor_prompts.CHAT_TASK, cache_context, sentinel, client, lang, ask, cache=True
    )
    if value is sentinel:
        resolved = fallback() if callable(fallback) else fallback
        if initial_checks:
            resolved = {**resolved, "sentence_checks": [_public_check_card(c) for c in initial_checks]}
        reinforce_store.record_event(
            kind="chat_turn",
            mode=(context_envelope.get("activity") or {}).get("mode") or "chat",
            source="canned",
            fallback_reason="fallback",
            playbook_version=tutor_prompts.active_playbook_version(),
        )
        return {**resolved, "source": "canned"}
    return {**_refresh_card_voices(value), "source": source}
