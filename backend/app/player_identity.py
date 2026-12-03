"""Text and device identity rules shared by ranked play and classrooms."""
import hashlib
import re
import unicodedata

from . import bank, nicknames
from .i18n import tr

MAX_NICKNAME = 20
_DEVICE_ID = re.compile(r"[0-9a-f]{32}")


class PlayerInputError(bank.BankError):
    status = 422


def secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def device_hash(value: str | None) -> str | None:
    return secret_hash(value) if isinstance(value, str) and _DEVICE_ID.fullmatch(value) else None


def clean_text(text: str, limit: int, labels: tuple[str, str], *, required: bool) -> str:
    vi, en = labels
    text = (text or "").strip()
    if any(unicodedata.category(ch).startswith("C") for ch in text):
        raise PlayerInputError(tr(f"{vi} không được chứa ký tự điều khiển.", f"{en} must not contain control characters."))
    if required and not text:
        raise PlayerInputError(tr(f"{vi} không được để trống.", f"{en} must not be empty."))
    if len(text) > limit:
        raise PlayerInputError(tr(f"{vi} tối đa {limit} ký tự.", f"{en} can be at most {limit} characters."))
    return text


def generated_player(nickname: str, device_id: str) -> tuple[str, str]:
    nickname = clean_text(nickname, MAX_NICKNAME, ("Biệt danh", "Nickname"), required=True)
    if not nicknames.is_generated(nickname):
        raise PlayerInputError(tr("Hãy dùng tên được tạo ngẫu nhiên.", "Please use the randomly generated name."))
    hashed = device_hash(device_id)
    if hashed is None:
        raise PlayerInputError(tr("Mã thiết bị không hợp lệ.", "That device id is not valid."))
    return unicodedata.normalize("NFC", nickname), hashed
