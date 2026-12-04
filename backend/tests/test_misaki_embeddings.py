import json
import sqlite3

import httpx
import pytest

from app import misaki_embeddings as embed, misaki_rag as rag, tutor
from scripts.index_misaki_library import build


def vector(axis=0):
    value = [0.0] * embed.DIMENSIONS
    value[axis] = 1.0
    return value


@pytest.fixture
def index(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    path = tmp_path / "teaching.sqlite"
    monkeypatch.setattr(embed, "index_path", lambda: path)
    docs = [{"kind": "lesson", "source": "dativ", "title": "Dative", "text": "Mit requires Dativ.", "page": None},
            {"kind": "lesson", "source": "genus", "title": "Noun gender", "text": "Der die das.", "page": None}]
    monkeypatch.setattr(rag, "documents", lambda lang: docs)
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith(":batchEmbedContents"):
            result = {"embeddings": [{"values": vector(0 if "Dative" in item["content"]["parts"][0]["text"] else 1)}
                                     for item in kwargs["json"]["requests"]]}
        else:
            result = {"embedding": {"values": vector()}}
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    monkeypatch.setattr(embed.httpx, "post", post)
    assert build(path, request=post) == 2
    calls.clear()
    return path, docs, calls, post


def test_semantic_search_finds_a_paraphrase_without_keyword_overlap(index):
    _, docs, calls, _ = index
    query = "Who receives the present?"
    assert rag.rank(query, docs, 4) == []
    assert rag.retrieve(query, "en")[0]["source"] == "dativ"
    assert len(calls) == 1
    payload = calls[0][1]["json"]
    assert payload["outputDimensionality"] == 768 and "taskType" not in payload
    assert payload["content"]["parts"][0]["text"].startswith("task: search result | query:")


def test_queries_are_ephemeral_cached_and_quota_bounded(index, caplog):
    path, _, calls, _ = index
    query = "recipient of an object"
    rag.retrieve(query, "en", client="one")
    rag.retrieve(query, "en", client="two")
    assert len(calls) == 1 and tutor.stats()["calls_today"] == 1
    assert query.encode() not in path.read_bytes() and query not in caplog.text
    with sqlite3.connect(path) as con:
        assert {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")} == {"metadata", "embeddings"}


def test_index_is_content_addressed_so_stale_notes_cannot_be_retrieved(index):
    _, docs, calls, _ = index
    for doc in docs:
        doc["text"] += " Changed by the teacher."
    assert embed.search("recipient", docs) == [] and not calls


def test_absent_index_or_zero_quota_keeps_keyword_search(index, monkeypatch):
    path, _, calls, _ = index
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "0")
    assert rag.retrieve("Dativ", "en")[0]["source"] == "dativ" and not calls
    monkeypatch.setattr(embed, "index_path", lambda: path.with_name("missing.sqlite"))
    assert rag.retrieve("Dativ", "en")[0]["source"] == "dativ" and not calls


def test_embedding_outage_keeps_keyword_fallback_and_cools_down(index, monkeypatch):
    _, _, calls, _ = index
    def failed(*args, **kwargs):
        calls.append(args)
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(embed.httpx, "post", failed)
    assert rag.retrieve("Dativ", "en")[0]["source"] == "dativ"
    assert rag.retrieve("another question", "en") == []
    assert len(calls) == 1


def test_failed_rebuild_never_replaces_the_existing_index(index, monkeypatch):
    path, docs, _, _ = index
    before = path.read_bytes()
    docs[0]["text"] += " new content"
    def bad(url, **kwargs):
        return httpx.Response(200, json={"embeddings": [{"values": [1, 2]}]}, request=httpx.Request("POST", url))
    with pytest.raises(ValueError):
        build(path, request=bad)
    assert path.read_bytes() == before


def test_successful_rebuild_replaces_an_index_that_has_already_been_read(index):
    path, docs, _, post = index
    assert len(embed.vectors()) == 2
    old = embed.document_key(docs[0])
    docs[0]["text"] += " New teaching note."
    assert build(path, request=post) == 2
    updated = embed.vectors()
    assert old not in updated and embed.document_key(docs[0]) in updated


def test_indexer_refuses_player_databases_before_making_requests(tmp_path, monkeypatch):
    path = tmp_path / "player.sqlite"
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE players (id TEXT)")
    def unexpected(*args, **kwargs):
        pytest.fail("must not call provider")
    with pytest.raises((sqlite3.Error, ValueError)):
        build(path, request=unexpected)
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT name FROM sqlite_master").fetchone()[0] == "players"


@pytest.mark.parametrize("bad", [[0] * embed.DIMENSIONS, [float("nan")] * embed.DIMENSIONS,
                               [True] * embed.DIMENSIONS, [10 ** 1000] * embed.DIMENSIONS, [1, 2]])
def test_bad_vectors_are_rejected(bad):
    with pytest.raises(ValueError):
        embed.normalized(bad)
