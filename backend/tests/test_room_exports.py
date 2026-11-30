import codecs
import csv
import io
from datetime import datetime

import pytest

from app import custom, room_exports, rooms
from .test_rooms import answer, correct_body, join, make_room, wrong_body


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(rooms, "DB_PATH", tmp_path / "rooms.sqlite")
    monkeypatch.setattr(custom, "DB_PATH", tmp_path / "custom.sqlite")
    rooms.reset_rate_limits()
    custom.reset_rate_limits()
    yield
    rooms.reset_rate_limits()
    custom.reset_rate_limits()


def export(client, room, kind, lang="vi", key=None):
    response = client.get(f"/api/rooms/{room['code']}/export/{kind}.csv",
                          headers={"X-Teacher-Key": key if key is not None else room["teacher_key"], "X-Lang": lang})
    return response


def parse(response):
    assert response.status_code == 200, response.text
    assert response.content.startswith(codecs.BOM_UTF8)
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    raw = response.content.decode("utf-8-sig")
    assert raw.endswith("\r\n")
    assert "\n" not in raw.replace("\r\n", "")
    return list(csv.reader(io.StringIO(raw, newline="")))


@pytest.mark.parametrize("kind", ["students", "answers"])
def test_auth_matches_summary_and_deleted_room(client, kind):
    room = make_room(client)
    path = f"/api/rooms/{room['code']}"
    for key in ("wrong", ""):
        assert export(client, room, kind, key=key).status_code == client.get(
            path + "/summary", headers={"X-Teacher-Key": key}).status_code == 403
    assert client.get(path + f"/export/{kind}.csv?teacher_key={room['teacher_key']}").status_code == 403
    assert client.get(f"/api/rooms/ZZZZZ/export/{kind}.csv").status_code == 404
    assert client.delete(path, headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 204
    assert export(client, room, kind).status_code == 404


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_both_exports_languages_counts_closed_room(client, all_rows, lang):
    room = make_room(client)
    student = join(client, room["code"], 'An, "Bình"')
    join(client, room["code"], "Zero")
    puzzle = next(p for p in all_rows if p["type"] == "fill_blank" and not p["debug_only"])
    assert answer(client, puzzle["id"], correct_body(puzzle), room, student["player_token"]).json()["correct"]
    for _ in range(2):
        assert not answer(client, puzzle["id"], wrong_body(puzzle), room, student["player_token"]).json()["correct"]
    assert client.post(f"/api/rooms/{room['code']}/progress", json={"player_token": student["player_token"],
                       "score": 100, "status": "crash", "bugs_fixed": 1}).status_code == 204
    client.post(f"/api/rooms/{room['code']}/close", headers={"X-Teacher-Key": room["teacher_key"]})
    students_response = export(client, room, "students", lang)
    students = parse(students_response)
    assert students_response.headers["content-disposition"] == f'attachment; filename="lop-{room["code"]}-hoc-sinh.csv"'
    assert students[0] == (["Nickname", "Status", "Score", "Answers", "Correct", "Accuracy (%)", "Bugs fixed", "Most common mistake"]
                           if lang == "en" else ["Biệt danh", "Trạng thái", "Điểm", "Số câu trả lời", "Số câu đúng", "Tỷ lệ đúng (%)", "Số lỗi đã sửa", "Lỗi thường gặp nhất"])
    assert students[1][:7] == ['An, "Bình"', "crash", "100", "3", "1", "33.33", "1"]
    assert students[2] == ["Zero", "playing", "0", "0", "0", "0", "0", ""]
    answers_response = export(client, room, "answers", lang)
    answers = parse(answers_response)
    assert answers_response.headers["content-disposition"] == f'attachment; filename="lop-{room["code"]}-cau-tra-loi.csv"'
    assert answers[0] == (["Time", "Nickname", "Puzzle ID", "Topic", "Type", "Tier", "Correct", "Mistake"] if lang == "en" else
                          ["Thời gian", "Biệt danh", "Mã câu đố", "Chủ đề", "Loại", "Bậc", "Đúng", "Lỗi"])
    assert len(answers) == 4
    assert datetime.fromisoformat(answers[1][0]).utcoffset() is not None
    from app.main import TOPIC_NAMES_EN, TOPIC_NAMES_VI
    topics = TOPIC_NAMES_EN if lang == "en" else TOPIC_NAMES_VI
    assert answers[1][1:] == ['An, "Bình"', puzzle["id"], topics[puzzle["topic"]], "fill_blank", str(puzzle["tier"]), "1", ""]
    wrong = next(o for o in puzzle["data"]["options"] if not o["correct"])
    expected = rooms.mistake_label(wrong.get("name") or "wrong_choice", lang)
    # The logged error group may vary by puzzle, but both exports use the same label.
    assert answers[2][-2] == "0" and answers[2][-1] == answers[3][-1] == students[1][-1]
    assert answers[2][-1] == expected
    assert student["player_id"] not in answers_response.text + students_response.text
    assert student["player_token"] not in answers_response.text + students_response.text


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_formula_guard_all_dangerous_prefixes(client, prefix):
    room = make_room(client)
    player = join(client, room["code"])
    # Older/imported rows can contain controls, even though the current join boundary rejects them.
    with rooms._connect() as con:
        con.execute("UPDATE players SET nickname = ? WHERE id = ?", (prefix + "SUM(1,2)", player["player_id"]))
    rooms.log_answer(room["code"], player["player_token"],
                     {"id": "safe", "template_id": "test_fill", "type": "fill_blank", "topic": "variables", "tier": 1,
                      "data": {"options": []}}, None, {"correct": True})
    for kind, index in (("students", 0), ("answers", 1)):
        response = export(client, room, kind)
        parsed = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))
        assert parsed[1][index] == "'" + prefix + "SUM(1,2)"
    assert room_exports._safe_cell("ordinary") == "ordinary"


def test_set_room_export_survives_source_deletion(client):
    made = client.post("/api/custom/sets", json={"text": "Wir rufen die Oma an."}).json()
    response = client.post("/api/rooms", json={"set_id": made["id"], "names": "free"})
    assert response.status_code == 200, response.text
    room = response.json()
    student = join(client, room["code"])
    puzzle = custom.get_puzzle(made["puzzles"][0]["id"])
    assert answer(client, puzzle["id"], correct_body(puzzle), room, student["player_token"]).json()["correct"]
    with custom._connect() as con:
        con.execute("DELETE FROM custom_sets")
    assert parse(export(client, room, "students"))[1][3:6] == ["1", "1", "100.0"]
    assert parse(export(client, room, "answers", "en"))[1][2] == puzzle["id"]
