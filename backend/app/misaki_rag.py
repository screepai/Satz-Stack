"""Bounded lexical retrieval over authored lessons, an owner library and request-local memory."""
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
MAX_CHUNKS = 5000
MAX_CHARS = 1200
MAX_LIBRARY_BYTES = 10_000_000
# German articles and prepositions are learning targets, including English lookalikes such as 'an'/'in'.
STOP = frozenset("a the i you me my is are was be to of on for and or it this that how what when why please explain about can do we with use help minh ban toi la va cua cho khi nao tai sao hay gi mot cac nhung nay voi duoc co khong thi o".split())


def tokens(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return [word for word in re.findall(r"[^\W_]+", text) if len(word) > 1 and word not in STOP]


def rank(query, documents, limit):
    """BM25; empty/no-overlap queries retrieve nothing, never arbitrary fallback chunks."""
    wanted = set(tokens(query))
    if not wanted or not documents:
        return []
    counts = [Counter(tokens(doc["title"] + " " + doc["text"])) for doc in documents]
    average = sum(map(lambda count: sum(count.values()), counts)) / len(counts) or 1
    frequencies = Counter(word for count in counts for word in wanted & count.keys())
    scored = []
    for index, (doc, count) in enumerate(zip(documents, counts)):
        score = 0
        length = sum(count.values())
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
        text = "\n".join([card["rule"][lang], card["pattern"],
                          *[example["de"] + " — " + example[lang] for example in card["examples"]],
                          card["mistake"]["note"][lang]])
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


def retrieve(query, lang, memory=()):
    # shortcut: lexical matching, add multilingual embeddings if paraphrase recall becomes insufficient.
    cards = [{**doc, "title": doc["search_title"]} for doc in lessons(lang)]
    found = rank(query, cards + library(), 4)
    titles = {doc["source"]: doc["title"] for doc in lessons(lang)}
    found = [{k: v for k, v in doc.items() if k != "search_title"} for doc in found]
    for doc in found:
        if doc["kind"] == "lesson":
            doc["title"] = titles[doc["source"]]
    # Memory is ranked separately so a learner's statement never competes as a grammar authority.
    personal = [{"kind": "memory", "source": "learner", "title": "Earlier learner message", "text": text}
                for text in memory]
    personal.reverse()
    recalled = rank(query, personal, 2)
    recall_question = re.search(r"\b(remember|earlier|previously|last time|nho|truoc|lan truoc)\b",
                                " ".join(tokens(query)))
    if not recalled and recall_question:
        recalled = personal[:2]
    return found + recalled
