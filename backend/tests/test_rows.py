from copy import deepcopy
import pytest
from app import rows as R, hints

LEVELS = [f"d{i}" for i in range(1,20)]
def run(client,lid,rows):
    return client.post(f"/api/rows/levels/{lid}/run",json={"rows":rows})
def canon(lid):
    return R.canonical_rows(R.get_level(lid))
def swap(lid,old,new):
    board=canon(lid)
    for row in board:
        for token in row["tokens"]:
            if token["id"] == old:
                token["id"]=new
    return board

def test_levels_listing(client):
    listing=client.get("/api/rows/levels").json()
    assert [l["id"] for l in listing] == LEVELS
    assert set(listing[0]) == {"id","order","kind","title","concept","rows","cols"}
    assert all(l["kind"] == "satz" for l in listing)

@pytest.mark.parametrize("lid",LEVELS)
def test_get_level_never_leaks(client,lid):
    response=client.get(f"/api/rows/levels/{lid}")
    assert response.status_code == 200
    for word in ("solution","is_distractor","required_constructs","group_hints","hints","canonical"):
        assert word not in response.text
    j=response.json()
    for legacy in ("expected_output","twist_output","predictions","indent_cols"):
        assert legacy not in j
    assert len({t["id"] for t in j["tokens"]}) == len(j["tokens"])

def test_get_level_404(client):
    for lid in ("r1","d99"):
        assert client.get(f"/api/rows/levels/{lid}").status_code == 404
        assert run(client,lid,[]).status_code == 404

@pytest.mark.parametrize("lid",LEVELS)
def test_level_content_matches_spec(client,lid):
    lv=R.get_level(lid)
    assert lv["kind"] == "satz" and len(lv["sentences"]) == lv["rows"]
    assert sum(t["is_distractor"] for t in lv["tokens"]) == 3
    for row in lv["solution"]:
        assert sum(lv["_tokens"][t]["w"] for t in row["tokens"]) <= lv["cols"]

@pytest.mark.parametrize("lid",LEVELS)
def test_canonical_solution_passes(client,lid):
    r=run(client,lid,canon(lid))
    assert r.status_code == 200
    j=r.json()
    assert j["passed"] and j["error_group"] is None and j["row"] is None
    assert j["unused_distractors"] == 3
    assert "actual_output" not in j and "expected_output" not in j

@pytest.mark.parametrize("lid",LEVELS)
def test_distractor_swap_fails(client,lid):
    lv=R.get_level(lid)
    board=R.practice_rows(lv)
    j=run(client,lid,board).json()
    expected=next(i for i,r in enumerate(lv["solution"]) if lv["practice"]["replace"] in r["tokens"])
    assert not j["passed"] and j["error_group"] and j["row"] == expected
    assert j["unused_distractors"] is None and j["message"]

@pytest.mark.parametrize("lid",LEVELS)
def test_trace_shows_sentence_phrases(client,lid):
    board=canon(lid)
    base=run(client,lid,board).json()
    response=client.post(f"/api/rows/levels/{lid}/run",json={"rows":board,"trace":True}).json()
    trace=response.pop("trace")
    assert response == base and not trace["truncated"]
    assert {s["row"] for s in trace["steps"]} == {0,1,2}
    assert all(s["scope"] is None and s["bindings"] and s["output"] == "" for s in trace["steps"])

def test_structural_payloads_rejected(client):
    lv=R.get_level("d1")
    board=canon("d1")
    cases=[]
    for change in ("unknown","reuse","negative","outside","overlap","verb_row"):
        b=deepcopy(board)
        if change == "unknown": b[0]["tokens"][0]["id"]="nope"
        if change == "reuse": b[0]["tokens"][0]["id"]=b[1]["tokens"][0]["id"]
        if change == "negative": b[0]["tokens"][0]["col"]=-1
        if change == "outside": b[0]["tokens"][0]["col"]=lv["cols"]
        if change == "overlap": b[0]["tokens"][1]["col"]=b[0]["tokens"][0]["col"]
        if change == "verb_row": b[0]["row"],b[1]["row"]=1,0
        cases.append(b)
    cases += [board+[board[0]], [{"row":99,"tokens":[]}]]
    for b in cases:
        assert run(client,"d1",b).status_code == 422,b
    assert client.post("/api/rows/levels/d1/run",json={"rows":"x"}).status_code == 422
    assert run(client,"d1",board).status_code == 200

def test_hints_general_and_per_group(client):
    lv=R.get_level("d1")
    for level in (1,2,3):
        j=client.get("/api/rows/levels/d1/hint",params={"level":level}).json()
        assert j == {"level":level,"text":lv["hints"][level-1],"source":"canned"}

def test_hint_groups_fall_back_to_generic(client):
    for g in hints.GENERIC_ROWS_HINTS:
        for lid in LEVELS:
            for level in (1,2,3):
                r=client.get(f"/api/rows/levels/{lid}/hint",params={"level":level,"error_group":g})
                assert r.status_code == 200 and r.json()["text"]

def test_hint_validation(client):
    for level in (0,4):
        assert client.get("/api/rows/levels/d1/hint",params={"level":level}).status_code == 422
    assert client.get("/api/rows/levels/d1/hint").status_code == 422
    assert client.get("/api/rows/levels/d1/hint",params={"level":1,"error_group":"nope"}).status_code == 422

def test_all_levels_have_three_hints_and_group_hints():
    for lid in LEVELS:
        lv=R.get_level(lid)
        assert len(lv["hints"]) == 3
        assert all(len(hs) == 3 for hs in lv.get("group_hints",{}).values())
