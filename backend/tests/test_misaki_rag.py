"""Retrieval uses bounded, attributed sources and never shares learner memory between requests."""
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from app import misaki, misaki_rag as rag, tutor, tutor_prompts
from scripts import import_misaki_library as importer


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    path = tmp_path / "library.json"
    monkeypatch.setenv("SYNTAX_STACK_MISAKI_LIBRARY", str(path))
    monkeypatch.setattr(rag, "STARTER_LIBRARY", tmp_path / "absent-starter.json")
    rag._library.cache_clear()
    yield path
    rag._library.cache_clear()


def test_lessons_are_retrieved_in_the_explanation_language():
    en = rag.retrieve("Dativ", "en")
    vi = rag.retrieve("Dativ", "vi")
    assert any(doc["source"] == "dativ" and "Dative" in doc["title"] for doc in en)
    assert any(doc["source"] == "dativ" and "Tặng cách" in doc["title"] for doc in vi)
    assert rag.retrieve("zxqvplk", "en") == []
    assert rag.retrieve("the and how", "en") == []
    assert rag.tokens("động từ") == rag.tokens("dong tu")


def test_import_retrieval_reload_and_remove_document(tmp_path, library):
    source = tmp_path / "class-notes.md"
    source.write_text("Our class meets on Donnerstag. Bring the workbook.", encoding="utf-8")
    assert importer.main([str(source), "--out", str(library)]) == 0
    (doc,) = [d for d in rag.retrieve("Donnerstag workbook", "en") if d["kind"] == "document"]
    assert doc["source"] == "class-notes.md" and doc["page"] is None
    assert str(tmp_path) not in json.dumps(doc)
    assert any(d["kind"] == "document" for d in rag.retrieve("Donnerstag", "en"))
    source.write_text("New chapter: Schokolade and Kuchen.", encoding="utf-8")
    importer.main([str(source), "--out", str(library)])
    assert not [d for d in rag.retrieve("Donnerstag workbook", "en") if d["kind"] == "document"]
    assert any(d["kind"] == "document" for d in rag.retrieve("Schokolade", "en"))
    library.unlink()
    assert not [d for d in rag.retrieve("Schokolade", "en") if d["kind"] == "document"]


def test_failed_import_preserves_library_and_scan_fails(tmp_path, library):
    source = tmp_path / "notes.txt"
    source.write_text("Dative practice.", encoding="utf-8")
    importer.main([str(source), "--out", str(library)])
    before = library.read_bytes()
    source.write_text("   ", encoding="utf-8")
    with pytest.raises(SystemExit):
        importer.main([str(source), "--out", str(library)])
    assert library.read_bytes() == before
    source.write_text("Dative practice.", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        importer.build([source, source])


@pytest.mark.parametrize("raw", ["broken", '{"version": 1, "chunks": [null]}', '{"version": 1, "chunks": [{"kind": "memory"}]}'])
def test_bad_library_still_serves_lessons(library, raw):
    library.write_text(raw, encoding="utf-8")
    assert any(d["source"] == "dativ" for d in rag.retrieve("Dativ", "en"))


def test_chunking_is_bounded_overlaps_and_preserves_tail():
    text = " ".join(f"word{n}" for n in range(900))
    parts = list(importer.chunks(text))
    assert len(parts) > 1 and all(0 < len(p) <= rag.MAX_CHARS for p in parts)
    assert parts[-1].endswith("word899")
    assert set(parts[0].split()) & set(parts[1].split())
    assert "".join(importer.chunks("x" * 2500)) == "x" * 2500


def test_pdf_page_attribution_and_docx_import(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

    pdf = tmp_path / "lesson.pdf"
    writer = PdfWriter()
    for text in ("Dativ lesson on page one", "Akkusativ lesson on page two"):
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 30 200 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
    writer.write(pdf)
    data = importer.build([pdf])
    assert [(c["page"], c["source"]) for c in data["chunks"]] == [(1, "lesson.pdf"), (2, "lesson.pdf")]
    assert "Akkusativ" in data["chunks"][1]["text"]
    scan = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(scan)
    with pytest.raises(ValueError, match="OCR"):
        importer.build([scan])
    docx = tmp_path / "lesson.docx"
    with ZipFile(docx, "w") as archive:
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Perfekt lesson</w:t></w:r></w:p></w:body></w:document>')
    assert importer.build([docx])["chunks"][0]["text"] == "Perfekt lesson"


def test_memory_recall_is_request_local():
    memory = ["I struggle with Dativ", "My next exam is Monday"]
    found = rag.retrieve("Dativ", "en", memory)
    assert any(d["kind"] == "memory" and "struggle" in d["text"] for d in found)
    recalled = rag.retrieve("What did we discuss last time?", "en", memory)
    assert any(d["kind"] == "memory" and "Monday" in d["text"] for d in recalled)
    assert not any(d["kind"] == "memory" for d in rag.retrieve("Dativ", "en"))


def test_chat_sends_redacted_retrieval_and_reported_history(client, monkeypatch, tmp_path, library):
    source = tmp_path / "teacher-notes.txt"
    source.write_text("Dativ: helfen takes the dative case.", encoding="utf-8")
    importer.main([str(source), "--out", str(library)])
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    sent = []
    def request(url, payload, **kwargs):
        sent.append(json.loads(payload))
        return {"function_calls": [{"name": "reply", "args": {"text": "Let's review the dative.", "mood": "happy"}}]}
    monkeypatch.setattr(tutor, "request_tutor", request)
    response = client.post("/api/misaki/chat", headers={"X-Lang": "en"}, json={
        "messages": [{"role": "user", "text": "Dativ"}], "context": {
            "memory": ["My Dativ notes: learner@example.com +12345678901", "I want to die"],
            "grammar_history": [{"key": "dativ", "recent": [0, 1]}, {"key": "unknown", "recent": [0]}]}})
    assert response.json()["source"] == "ai"
    context = sent[0]["context"]
    assert any(d["kind"] == "lesson" and d["source"] == "dativ" for d in context["retrieved_context"])
    assert any(d["kind"] == "document" and d["source"] == "teacher-notes.txt" for d in context["retrieved_context"])
    assert any(d["kind"] == "memory" for d in context["retrieved_context"])
    assert "learner@example.com" not in json.dumps(context) and "+12345678901" not in json.dumps(context)
    assert "I want to die" not in json.dumps(context)
    assert context["learner"]["reported_grammar_history"] == [{"key": "dativ", "recent": [0, 1]}]
    client.post("/api/misaki/chat", headers={"X-Lang": "en"}, json={"messages": [{"role": "user", "text": "Dativ"}]})
    assert not any(d["kind"] == "memory" for d in sent[-1]["context"]["retrieved_context"])


def test_canned_and_safety_replies_skip_retrieval(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("retrieval should not run")
    monkeypatch.setattr(rag, "retrieve", unexpected)
    monkeypatch.setattr(tutor, "configured", lambda: False)
    assert misaki.chat([{"role": "user", "text": "Dativ"}], None, None)["source"] == "canned"
    monkeypatch.setattr(tutor, "configured", lambda: True)
    assert misaki.chat([{"role": "user", "text": "I want to die"}], None, None)["source"] == "safety"


@pytest.mark.parametrize("context", [
    {"memory": ["x"] * 49}, {"memory": ["x" * 501]}, {"memory": [""]},
    {"grammar_history": [{"key": "dativ", "recent": [2]}]},
    {"grammar_history": [{"key": "dativ", "recent": [0] * 11}]},
])
def test_context_limits(client, context):
    assert client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "hi"}], "context": context}).status_code == 422


def test_n8n_has_the_same_retrieval_rules():
    workflow = json.loads((Path(__file__).resolve().parents[2] / "deploy/n8n-tutor.json").read_text(encoding="utf-8"))
    js = next(node for node in workflow["nodes"] if node["name"] == "Build tutor request")["parameters"]["jsCode"]
    assert "const misakiChat = " + json.dumps(tutor_prompts.MISAKI_CHAT, ensure_ascii=False) + ";" in js


def bundled(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "content/misaki_library.json"
    monkeypatch.setattr(rag, "STARTER_LIBRARY", path)
    return json.loads(path.read_text(encoding="utf-8"))


def test_bundled_notes_are_valid_attributed_and_available_without_owner_import(monkeypatch):
    data = bundled(monkeypatch)
    notes = rag.validate_library(data)
    assert len(notes) == 20 and rag.library() == notes
    assert data["attribution"]["author"] and data["attribution"]["changes"]
    assert data["attribution"]["license"] == "CC BY 4.0"
    sources = {source["id"]: source["url"] for source in data["sources"]}
    assert len(sources) == 20
    for note in notes:
        assert sources[note["source"]].startswith("https://coerll.utexas.edu/gg/gr/")
        assert "EN:" in note["text"] and "VI:" in note["text"]
        assert "\ufffd" not in note["text"] and "[Input]" not in note["text"]


@pytest.mark.parametrize("query,expected", [
    ("halb acht", "gg-uhrzeit"),
    ("nicht müssen", "gg-modal"),
    ("im ins", "gg-wechsel"),
    ("ngày trong tuần", "gg-wochentage"),
    ("phan tu qua khu", "gg-partizip"),
    ("denn weil", "gg-coordination"),
    ("động từ tách", "gg-trennbar"),
    ("mạo từ bất định", "gg-artikel"),
    ("Dativ mit nach seit", "gg-dativ"),
    ("am ersten Mai", "gg-monate"),
])
def test_starter_retrieves_relevant_references_in_both_languages(monkeypatch, query, expected):
    bundled(monkeypatch)
    for lang in ("vi", "en"):
        assert expected in {doc["source"] for doc in rag.retrieve(query, lang)}


def test_owner_documents_supplement_the_starter_and_removal_keeps_it(monkeypatch, library, tmp_path):
    data = bundled(monkeypatch)
    source = tmp_path / "teacher-notes.txt"
    source.write_text("Class code is bibliothekXYZ.", encoding="utf-8")
    importer.main([str(source), "--out", str(library)])
    assert len(rag.library()) == len(data["chunks"]) + 1
    assert any(doc["source"] == "teacher-notes.txt" for doc in rag.retrieve("bibliothekXYZ", "en"))
    library.unlink()
    assert rag.library() == data["chunks"]
    library.write_text("broken", encoding="utf-8")
    assert rag.library() == data["chunks"]
