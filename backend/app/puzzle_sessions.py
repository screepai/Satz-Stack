"""Resolve the scope of puzzle requests shared by selection, answers, and hints."""
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from . import bank, custom, pvp, ranked, rooms, tournament
from .i18n import tr


@dataclass(frozen=True)
class PlayContext:
    mode: Literal["practice", "room", "match", "ranked", "tournament"]
    identifier: str | None = None
    token: str | None = None
    scored: bool = False  # Competitive credentials always retain scored answer restrictions.
    run_id: str | None = None      # tournament only: the room race run (identifier/token stay the room and player)
    run_token: str | None = None

    @property
    def in_room(self) -> bool:
        """Classroom play: answers are logged for the teacher's dashboard (a tournament attempt is too)."""
        return self.mode in ("room", "tournament")

    @property
    def complete(self) -> bool:
        return bool(self.identifier and self.token)

    def serve_room(self, exclude_ids):
        if self.mode == "room":
            return rooms.serve_puzzle(self.identifier, self.token, exclude_ids)
        return None

    def serve_scored(self, *, kind, topic, tier, template_id, bug):
        if self.mode == "match":
            return pvp.serve_puzzle(self.identifier, self.token, kind=kind, bug=bug,
                                    topic=topic, template_id=template_id)
        if self.mode == "ranked":
            return ranked.serve_puzzle(self.identifier, self.token, kind=kind, topic=topic,
                                      tier=tier, template_id=template_id)
        if self.mode == "tournament":
            return ranked.serve_puzzle(self.run_id, self.run_token, kind=kind, topic=topic,
                                      tier=tier, template_id=template_id)
        return None

    def real_id(self, puzzle_id: str, *, answered_only: bool = False) -> str:
        """The bank id for ``puzzle_id``: an alias a scored serve handed out resolves only with the credentials of
        that run or match; any other id passes unchanged. 404 for an alias these credentials did not receive."""
        if not ranked.is_alias(puzzle_id):
            return puzzle_id
        real = None
        if self.mode == "match":
            real = pvp.resolve_alias(self.identifier, self.token, puzzle_id, answered_only=answered_only)
        elif self.mode == "ranked":
            real = ranked.resolve_alias(self.identifier, self.token, puzzle_id, answered_only=answered_only)
        elif self.mode == "tournament":
            real = ranked.resolve_alias(self.run_id, self.run_token, puzzle_id, answered_only=answered_only)
        if real is None:
            raise bank.NotFound(tr("Không tìm thấy câu đố này.", "This puzzle was not found."))
        return real

    def has_answered(self, puzzle_id: str) -> bool:
        """Whether ``puzzle_id`` has already been answered in this scored run or match."""
        if self.mode == "match":
            return pvp.has_answered(self.identifier, self.token, puzzle_id)
        if self.mode == "ranked":
            return ranked.has_answered(self.identifier, self.token, puzzle_id)
        if self.mode == "tournament":
            return ranked.has_answered(self.run_id, self.run_token, puzzle_id)
        return True

    def puzzle(self, puzzle_id):
        if custom.is_custom_id(puzzle_id):
            room_row = (rooms.get_room_puzzle(self.identifier, self.token, puzzle_id)
                        if self.mode == "room" and self.complete else None)
            return (room_row, True) if room_row is not None else (custom.get_puzzle(puzzle_id), False)
        return bank.get_puzzle(puzzle_id), self.in_room and self.complete

    def record_answer(self, row, option_id, result, *, classroom, left=None):
        if self.mode == "tournament" and not custom.is_custom_id(row["id"]):  # recorded by ranked first: after the round's deadline the answer is refused
            ranked.record_answer(self.run_id, self.run_token, row["id"], result["correct"], left)
        if classroom:
            rooms.log_answer(self.identifier, self.token, row, option_id, result)
            result.pop("review_focus", None)
        elif self.complete and not custom.is_custom_id(row["id"]):
            if self.mode == "match":
                pvp.record_answer(self.identifier, self.token, row["id"], result["correct"])
            elif self.mode == "ranked":
                ranked.record_answer(self.identifier, self.token, row["id"], result["correct"], left)

    def record_hint(self, puzzle_id, level):
        if self.complete and not custom.is_custom_id(puzzle_id):
            if self.mode == "match":
                pvp.record_hint(self.identifier, self.token, puzzle_id, level)
            elif self.mode == "ranked":
                ranked.record_hint(self.identifier, self.token, puzzle_id, level)
            elif self.mode == "tournament":
                ranked.record_hint(self.run_id, self.run_token, puzzle_id, level)


class PlayCredentials(BaseModel):
    """Wire fields are flat for existing clients. Normal requests carry a single scope."""
    room: str | None = Field(default=None, max_length=16)
    player_token: str | None = Field(default=None, max_length=64)
    match_id: str | None = Field(default=None, max_length=32)
    match_token: str | None = Field(default=None, max_length=64)
    run_id: str | None = Field(default=None, max_length=32)
    run_token: str | None = Field(default=None, max_length=64)

    def resolve(self) -> PlayContext:
        scored = bool(self.match_id or self.match_token or self.run_id or self.run_token)
        if self.room or self.player_token:
            if self.run_id and self.run_token and tournament.owns_run(self.room, self.player_token, self.run_id):
                return PlayContext("tournament", self.room, self.player_token, scored=True,
                                   run_id=self.run_id, run_token=self.run_token)
            return PlayContext("room", self.room, self.player_token, scored=scored)
        if self.match_id and self.match_token:
            return PlayContext("match", self.match_id, self.match_token, scored=True)
        if self.run_id or self.run_token:
            return PlayContext("ranked", self.run_id, self.run_token, scored=True)
        if self.match_id or self.match_token:
            return PlayContext("match", self.match_id, self.match_token, scored=True)
        return PlayContext("practice")

    def has_scope_fields(self) -> bool:
        return any(getattr(self, field) is not None for field in PlayCredentials.model_fields)
