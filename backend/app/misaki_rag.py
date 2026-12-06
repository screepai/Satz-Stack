"""Hybrid teaching retrieval with bounded, separate keyword recall of learner messages."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import grammar_cards

logger = logging.getLogger(__name__)
DEFAULT_LIBRARY = Path(__file__).resolve().parents[1] / "data/misaki_library.json"
STARTER_LIBRARY = Path(__file__).resolve().parents[1] / "content/misaki_library.json"
AUTHORED_NOTES = Path(__file__).resolve().parents[1] / "content/misaki_notes.json"
MAX_CHUNKS = 5000
MAX_CHARS = 1200
MAX_LIBRARY_BYTES = 10_000_000
# German articles and prepositions are learning targets, including English lookalikes such as 'an'/'in'.
STOP = frozenset("a the i you me my is are was be to of on for and or it this that how what when why please explain about can do we with use help minh ban toi la va cua cho khi nao tai sao hay gi mot cac nhung nay voi duoc co khong thi o".split())


_UMLAUT_MAP = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "đ": "d"})
_DIGRAPH_RE = re.compile(r"(ae|oe|ue)")


def _strip_accents(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.replace("đ", "d").replace("ß", "ss"))
    return "".join(c for c in value if not unicodedata.combining(c))


def tokens(text):
    lowered = text.casefold()
    out: list[str] = []
    for raw in re.findall(r"[^\W_]+", lowered):
        plain = _strip_accents(raw)
        if len(plain) <= 1 or plain in STOP:
            continue
        out.append(plain)
        # Fold German umlauts (ä/ö/ü <-> ae/oe/ue) so "Nebensätze" matches "nebensaetze" & vice versa.
        expanded = _strip_accents(raw.translate(_UMLAUT_MAP))
        if expanded != plain and len(expanded) > 1 and expanded not in STOP:
            out.append(expanded)
        elif len(plain) >= 5 and _DIGRAPH_RE.search(plain):
            collapsed = _DIGRAPH_RE.sub(lambda m: m.group(1)[0], plain)
            if collapsed != plain and collapsed not in STOP:
                out.append(collapsed)
        # Light German plural/inflection stemming for long grammar terms (e.g. Präpositionen -> Präposition).
        for variant in (plain, expanded):
            if len(variant) >= 7 and variant.endswith("en"):
                stem = variant[:-2]
                if len(stem) >= 5 and stem not in STOP and stem not in (plain, expanded):
                    out.append(stem)
    return out


@lru_cache(maxsize=4096)
def _doc_counts(title: str, text: str) -> tuple[tuple[str, int], ...]:
    title_tokens = tokens(title)
    # Boost title/grammar-key tokens (2x) so direct topic queries outrank incidental mentions.
    return tuple(Counter(title_tokens + title_tokens + tokens(text)).items())


def rank(query, documents, limit):
    """BM25; empty/no-overlap queries retrieve nothing, never arbitrary fallback chunks."""
    wanted = set(tokens(query))
    if not wanted or not documents:
        return []
    counts = [dict(_doc_counts(doc["title"], doc["text"])) for doc in documents]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / len(counts) or 1
    frequencies = Counter(word for count in counts for word in wanted & count.keys())
    scored = []
    for index, (doc, count, length) in enumerate(zip(documents, counts, lengths)):
        score = 0
        for word in wanted & count.keys():
            inverse = math.log(1 + (len(documents) - frequencies[word] + 0.5) / (frequencies[word] + 0.5))
            score += inverse * count[word] * 2.2 / (count[word] + 1.2 * (0.25 + 0.75 * length / average))
        if score:
            scored.append((score, -index, doc))
    return [doc for _, _, doc in sorted(scored, key=lambda item: item[:2], reverse=True)[:limit]]


@lru_cache(maxsize=2)
def lessons(lang):
    result = []
    for key, card in grammar_cards.CARDS.items():
        parts = [
            card["rule"][lang],
            card["pattern"],
            *[example["de"] + " — " + example[lang] for example in card["examples"]],
            card["mistake"]["note"][lang],
        ]
        if isinstance(card.get("compare_vi"), dict) and card["compare_vi"].get(lang):
            prefix = "Vietnamese comparison: " if lang == "en" else "So với tiếng Việt: "
            parts.append(prefix + card["compare_vi"][lang])
        text = "\n".join(parts)
        # Search both language titles even when the explanation language changes.
        result.append({"kind": "lesson", "source": key,
                       "title": card["title"][lang], "text": text[:MAX_CHARS],
                       "search_title": " ".join(card["title"].values()) + " " + key.replace("_", " ")})
    return result


def validate_library(data):
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("chunks"), list):
        raise ValueError("invalid library format")
    if len(data["chunks"]) > MAX_CHUNKS:
        raise ValueError("library has too many chunks")
    for chunk in data["chunks"]:
        if not isinstance(chunk, dict) or set(chunk) != {"kind", "source", "title", "text", "page"}:
            raise ValueError("invalid library chunk")
        if chunk["kind"] != "document":
            raise ValueError("invalid library kind")
        for field, cap in (("source", 200), ("title", 200), ("text", MAX_CHARS)):
            if not isinstance(chunk[field], str) or not 0 < len(chunk[field].strip()) <= cap:
                raise ValueError("invalid library text")
        if chunk["page"] is not None and (type(chunk["page"]) is not int or chunk["page"] < 1):
            raise ValueError("invalid library page")
    return data["chunks"]


@lru_cache(maxsize=2)
def _library(path, modified, size):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_LIBRARY_BYTES + 1)
        if len(raw) > MAX_LIBRARY_BYTES:
            raise ValueError("library is too large")
        return validate_library(json.loads(raw))
    except (OSError, ValueError, TypeError):
        logger.warning("Misaki library unavailable or invalid; using authored lessons")
        return []


def _read_library(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return []
    except OSError:
        logger.warning("Misaki library unavailable; using authored lessons")
        return []
    return _library(str(path), stat.st_mtime_ns, stat.st_size)


def library():
    path = Path(os.getenv("SYNTAX_STACK_MISAKI_LIBRARY") or DEFAULT_LIBRARY)
    return _read_library(STARTER_LIBRARY) + _read_library(path)


def authored_notes():
    return _read_library(AUTHORED_NOTES)


def verified_drills(lang):
    from . import reinforce_store
    out = []
    for item in reinforce_store.load_promoted_drills_yaml():
        tip = item["tip_en"] if lang == "en" else item["tip_vi"]
        contrast = f"Wrong: {item['contrast_wrong']} -> Right: {item['sentence']}" if item.get("contrast_wrong") else item["sentence"]
        card = grammar_cards.CARDS.get(item["grammar"])
        card_titles = " ".join(card["title"].values()) if card else item["grammar"].replace("_", " ")
        out.append({
            "kind": "verified_drill",
            "source": f"verified_drill:{item['id']}",
            "title": f"{card_titles} ({item['grammar'].replace('_', ' ')}) contrast drill",
            "text": f"{contrast}\n{tip}"[:MAX_CHARS],
        })
    return out


def documents(lang):
    cards = [{**doc, "title": doc["search_title"]} for doc in lessons(lang)]
    return cards + verified_drills(lang) + authored_notes() + library()


def recall_memory(query, memory=()):
    """Bounded, zero-HTTP keyword recall of earlier learner messages."""
    if not memory:
        return []
    personal = [{"kind": "memory", "source": "learner", "title": "Earlier learner message", "text": text}
                for text in memory]
    personal.reverse()
    recalled = rank(query, personal, 2)
    recall_question = re.search(r"\b(remember|earlier|previously|last time|nho|truoc|lan truoc)\b",
                                " ".join(tokens(query)))
    if not recalled and recall_question:
        recalled = personal[:2]
    return recalled


def retrieve(query, lang, memory=(), *, client=None, limit=4):
    corpus = documents(lang)
    pool = max(limit * 3, 12)
    lexical = rank(query, corpus, pool)
    from .misaki_embeddings import search, document_key
    semantic = search(query, corpus, client, limit=pool) if tokens(query) else []
    # Reciprocal-rank fusion retains exact grammar matches while admitting paraphrases.
    scores, candidates = {}, {}
    for matches in (lexical, semantic):
        for index, doc in enumerate(matches):
            key = document_key(doc)
            candidates[key] = doc
            scores[key] = scores.get(key, 0) + 1 / (60 + index + 1)
    found = [candidates[key] for key in sorted(scores, key=lambda key: -scores[key])[:limit]]
    titles = {doc["source"]: doc["title"] for doc in lessons(lang)}
    found = [{k: v for k, v in doc.items() if k != "search_title"} for doc in found]
    for doc in found:
        if doc["kind"] == "lesson":
            doc["title"] = titles[doc["source"]]
    # Memory is ranked separately so a learner's statement never competes as a grammar authority.
    return found + recall_memory(query, memory)


def retrieve_for_feedback(context, cards, lang, client=None):
    """Search by server evidence and grammar summaries, without borrowing chat memory or hidden goals."""
    # A specific exercise request (e.g. Dativ) takes priority over its broad topic (cases/prepositions).
    idea = context.get("idea")
    if isinstance(idea, str) and (specific := retrieve(idea[:200], lang, client=client)):
        return specific
    terms = [card["key"].replace("_", " ") + " " + card["title"] for card in cards]
    topics = {"variables": "Artikel noun gender", "conditions": "Kasus case prepositions",
              "loops": "Konjugation verbs", "functions": "Wortstellung word order"}
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"grammar", "error_group", "prep", "conjunction"} and isinstance(item, str):
                    terms.append(item[:80].replace("_", " "))
                elif key in {"topic", "focus_topic"} and isinstance(item, str) and item in topics:
                    terms.append(topics[item])
                elif key == "idea" and isinstance(item, str):
                    terms.append(item[:200])
                elif key not in {"goal", "solution", "target", "retrieved_context", "memory"}:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(context)
    query = " ".join(dict.fromkeys(terms))[:1200]
    return retrieve(query, lang, client=client) if query else []
