"""Excel-friendly teacher exports of stored classroom facts."""
import csv
import io
from collections import Counter
from datetime import datetime

from fastapi.responses import Response

from . import rooms
from .i18n import tr


def _safe_cell(value):
    text = str(value) if value is not None else ""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def export(code: str, teacher_key: str | None, kind: str, topic_names: dict) -> Response:
    room, players, answers = rooms.teacher_snapshot(code, teacher_key)
    names = {p["id"]: p["nickname"] for p in players}
    if kind == "students":
        header = tr("Biệt danh|Trạng thái|Điểm|Số câu trả lời|Số câu đúng|Tỷ lệ đúng (%)|Số lỗi đã sửa|Lỗi thường gặp nhất",
                    "Nickname|Status|Score|Answers|Correct|Accuracy (%)|Bugs fixed|Most common mistake").split("|")
        counts = Counter(a["player_id"] for a in answers)
        correct = Counter(a["player_id"] for a in answers if a["correct"])
        mistakes = {p["id"]: Counter() for p in players}
        for a in answers:
            if not a["correct"] and a["player_id"] in mistakes:
                mistakes[a["player_id"]][a["mistake_key"] or "other"] += 1
        rows = []
        for p in sorted(players, key=lambda p: (-p["score"], p["nickname"].casefold())):
            pid = p["id"]
            common = sorted(mistakes[pid], key=lambda k: (-mistakes[pid][k], k))
            rows.append([p["nickname"], p["status"], p["score"], counts[pid], correct[pid],
                         round(100 * correct[pid] / counts[pid], 2) if counts[pid] else 0,
                         p["bugs_fixed"], rooms.mistake_label(common[0]) if common else ""])
        suffix = "hoc-sinh"
    else:
        header = tr("Thời gian|Biệt danh|Mã câu đố|Chủ đề|Loại|Bậc|Đúng|Lỗi",
                    "Time|Nickname|Puzzle ID|Topic|Type|Tier|Correct|Mistake").split("|")
        rows = [[datetime.fromtimestamp(a["ts"]).astimezone().isoformat(), names.get(a["player_id"], "?"),
                 a["puzzle_id"], topic_names.get(a["topic"], a["topic"]), a["type"], a["tier"],
                 a["correct"], "" if a["correct"] else rooms.mistake_label(a["mistake_key"])] for a in answers]
        suffix = "cau-tra-loi"
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    for row in [header, *rows]:
        writer.writerow([_safe_cell(cell) for cell in row])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="lop-{room["code"]}-{suffix}.csv"'})
