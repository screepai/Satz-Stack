"""The two Wort Rescue difficulties used by every mode."""
from typing import Literal

LEVELS = ("easy", "standard")
EASY, STANDARD = LEVELS
Level = Literal[LEVELS]
