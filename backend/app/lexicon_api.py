"""Read-only A1-A2 German dictionary catalog & on-demand German audio tickets backed by lexicon.py."""
from __future__ import annotations

from functools import lru_cache
from typing import Any, Optional

from . import lexicon, misaki_agent, misaki_voice


def _pronounce_text(entry: dict[str, Any]) -> str:
    kind = entry["kind"]
    word = entry["word"]
    if kind == "noun":
        article = entry.get("article") or "der"
        plural = entry.get("plural")
        if plural and not entry.get("plural_only"):
            return f"{article} {word}, die {plural}"
        return f"{article} {word}"
    if kind == "verb":
        pres = (entry.get("present") or {}).get("er/sie/es")
        perf = entry.get("perfekt")
        parts = [word]
        if pres:
            parts.append(f"er {pres}")
        if perf:
            parts.append(perf)
        return ", ".join(parts)
    if kind == "adjective" and entry.get("comparative") and entry.get("superlative"):
        return f"{word}, {entry['comparative']}, am {entry['superlative']}en"
    if kind == "contraction" and entry.get("expansion"):
        return f"{word}: {entry['expansion'].replace(' + ', ' ')}"
    return word


@lru_cache(maxsize=1)
def _build_catalog() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    lex = lexicon.load_lexicon()
    items: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    # Pre-index inflected forms per lemma so client search matches Bücher, fährt, gefahren, besser, etc.
    noun_inflections: dict[str, set[str]] = {}
    for surface, mappings in lex.noun_forms.items():
        for noun_obj, _ in mappings:
            if surface != noun_obj.lemma:
                noun_inflections.setdefault(noun_obj.lemma, set()).add(surface)

    verb_inflections: dict[str, set[str]] = {}
    for surface, lemmas in lex.verb_forms.items():
        for lem in lemmas:
            if surface != lem:
                verb_inflections.setdefault(lem, set()).add(surface)

    adj_inflections: dict[str, set[str]] = {}
    for surface, mappings in lex.adjective_forms.items():
        for adj_obj, _ in mappings:
            if surface != adj_obj.lemma:
                adj_inflections.setdefault(adj_obj.lemma, set()).add(surface)

    def add(entry: dict[str, Any], *, forms: Optional[set[str]] = None) -> None:
        clean = {k: v for k, v in entry.items() if k != "pronounce" and v not in (None, "", [])}
        eid = f"{clean['kind']}:{clean['word'].casefold()}"
        clean["id"] = eid
        if forms:
            clean["forms"] = sorted(forms)[:10]
        items.append(clean)
        by_id[eid] = clean

    for lemma in sorted(lex.nouns, key=str.casefold):
        noun = lex.nouns[lemma]
        card = misaki_agent._noun_card(noun)
        if noun.dative_plural and noun.dative_plural != noun.plural:
            card["dative_plural"] = noun.dative_plural
        add(card, forms=noun_inflections.get(lemma))

    for lemma in sorted(lex.verbs, key=str.casefold):
        row = lex.verbs[lemma]
        card = misaki_agent._verb_card(lemma, row)
        vforms = set(verb_inflections.get(lemma, ()))
        if isinstance(row.get("participle"), str):
            vforms.add(row["participle"])
        add(card, forms=vforms)

    for lemma in sorted(lex.adjectives, key=str.casefold):
        adj = lex.adjectives[lemma]
        add({
            "kind": "adjective",
            "word": adj.lemma,
            "comparative": adj.comparative,
            "superlative": adj.superlative,
            "level": adj.level,
            "vi": adj.vi,
            "en": adj.en,
        }, forms=adj_inflections.get(lemma))

    for word in sorted(lex.prepositions, key=str.casefold):
        row = lex.prepositions[word]
        add({
            "kind": "preposition",
            "word": word,
            "case": row["case"],
            "vi": row.get("vi", ""),
            "en": row.get("en", ""),
        })

    for word in sorted(lex.contractions, key=str.casefold):
        row = lex.contractions[word]
        add({
            "kind": "contraction",
            "word": word,
            "expansion": f"{row['prep']} + {row['article']}",
            "case": lex.prepositions[row["prep"]]["case"],
        })

    for word in sorted(lex.conjunctions, key=str.casefold):
        row = lex.conjunctions[word]
        add({
            "kind": "conjunction",
            "word": word,
            "vi": row.get("vi", ""),
            "en": row.get("en", ""),
        })

    for word in sorted(lex.adverbs, key=str.casefold):
        row = lex.adverbs[word]
        add({
            "kind": "adverb",
            "word": word,
            "vi": row.get("vi", ""),
            "en": row.get("en", ""),
        })

    for word in sorted(lex.numbers, key=lambda w: (lex.numbers[w].get("value", 0), w)):
        row = lex.numbers[word]
        add({
            "kind": "number",
            "word": word,
            "value": row["value"],
            "vi": row.get("vi", ""),
            "en": row.get("en", ""),
        })

    for key in sorted(lex.phrases):
        row = lex.phrases[key]
        add({
            "kind": "phrase",
            "word": row["form"],
            "role": row["role"],
            "vi": row.get("vi", ""),
            "en": row.get("en", ""),
        })

    counts: dict[str, int] = {}
    for item in items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1

    payload = {
        "version": 1,
        "total": len(items),
        "counts": counts,
        "items": items,
    }
    return payload, by_id


def catalog() -> dict[str, Any]:
    return _build_catalog()[0]


def audio_ticket(entry_id: str) -> Optional[dict[str, Any]]:
    """Issue a signed 4-hour German voice ticket for one lexicon entry, or None if voice is unavailable.
    Raises KeyError when entry_id is not in the lexicon."""
    _, by_id = _build_catalog()
    entry = by_id.get(entry_id.strip().casefold())
    if entry is None:
        raise KeyError(entry_id)
    pronounce = _pronounce_text(entry)
    return misaki_voice.issue(pronounce, "de")
