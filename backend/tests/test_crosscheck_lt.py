import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "crosscheck_lt", Path(__file__).resolve().parent.parent / "scripts" / "crosscheck_languagetool.py"
)
lt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lt)


def test_batches_stay_under_limit_and_keep_order():
    sents = [f"Satz {i} mit Umlaut ä." for i in range(200)]
    batches = lt.make_batches(sents, max_bytes=500)
    assert len(batches) > 1
    assert [s for b in batches for s in b] == sents
    assert all(len("\n".join(b).encode("utf-8")) < 500 for b in batches)


def test_offsets_map_to_sentences():
    batch = ["Ich gehe.", "Äh, ja.", "Wir essen."]
    # offsets in the newline-joined text: 0, 10, 18
    matches = [{"offset": 4, "rule": {"id": "A"}}, {"offset": 10, "rule": {"id": "B"}},
               {"offset": 20, "rule": {"id": "C"}}]
    got = [(s, m["rule"]["id"]) for s, m in lt.map_matches(batch, matches)]
    assert got == [("Ich gehe.", "A"), ("Äh, ja.", "B"), ("Wir essen.", "C")]


def test_report(tmp_path):
    src = {"Ich gehe.": ["scene:d1", "puzzle:parsons"]}
    m = {"offset": 0, "rule": {"id": "X"}, "message": "a|b", "replacements": [{"value": "Ich ging."}]}
    out = tmp_path / "r.md"
    lt.write_report(out, 1, [("Ich gehe.", m)], src)
    text = out.read_text(encoding="utf-8")
    assert "- X: 1" in text and "- scene: 1" in text and "a\\|b" in text
