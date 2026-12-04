"""Semantic Live2D stage directions for Misaki; the browser maps them to rig-verified poses."""
from __future__ import annotations

import math
from typing import Any, Optional

POSES = (
    "default",
    "curious",
    "encourage",
    "celebrate",
    "explain",
    "gentle",
    "lean_in",
    "greet",
    "shrug",
    "professor",
    "playful",
    "surprised",
)
GESTURES = ("none", "nod", "shake", "tilt")
MOTIONS = ("auto", "none", "raise_hand", "point", "wave")
DEFAULT_ENERGY = 0.35

ALLOWED_KEYS = frozenset({"pose", "gesture", "motion", "energy"})

SCHEMA = {
    "type": "OBJECT",
    "description": (
        "Optional expressive stage direction for Misaki's Live2D avatar. "
        "Choose high-level intent; the client maps it safely to rig parameters and speech motion."
    ),
    "properties": {
        "pose": {
            "type": "STRING",
            "enum": list(POSES),
            "description": "Overall posture and facial nuance (curious, encourage, celebrate, explain, professor, playful, surprised, gentle, lean_in, greet, shrug, default).",
        },
        "gesture": {
            "type": "STRING",
            "enum": list(GESTURES),
            "description": "Short head gesture: nod (encourage/confirm), shake (gentle correction), tilt (curious/listening), none.",
        },
        "motion": {
            "type": "STRING",
            "enum": list(MOTIONS),
            "description": "Arm pose: wave (greeting), point (explaining a rule), raise_hand (encouraging/celebrating), none (rest), auto (follow mood).",
        },
        "energy": {
            "type": "NUMBER",
            "minimum": 0,
            "maximum": 1,
            "description": "Expressive movement intensity, usually 0.25 to 0.6.",
        },
    },
}


def _finite_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def validate(value: Any) -> Optional[dict]:
    """Strict validation used by unit tests and strict callers; raises ``ValueError`` on invalid input."""
    if value is None:
        return None
    if not isinstance(value, dict) or value.keys() - ALLOWED_KEYS:
        raise ValueError("invalid animation")
    pose = value.get("pose", "default")
    if not isinstance(pose, str) or pose not in POSES:
        raise ValueError("unknown avatar pose")
    gesture = value.get("gesture", "none")
    if not isinstance(gesture, str) or gesture not in GESTURES:
        raise ValueError("unknown avatar gesture")
    motion = value.get("motion", "auto")
    if not isinstance(motion, str) or motion not in MOTIONS:
        raise ValueError("unknown avatar motion")
    energy = value.get("energy", DEFAULT_ENERGY)
    if not _finite_number(energy) or not 0 <= energy <= 1:
        raise ValueError("avatar energy out of range")
    return {
        "pose": pose,
        "gesture": gesture,
        "motion": motion,
        "energy": round(float(energy), 3),
    }


def sanitize(value: Any) -> Optional[dict]:
    """Non-fatal sanitization for live model replies: clamps/drops bad fields so good tutoring text is never discarded."""
    if not isinstance(value, dict):
        return None
    pose = value.get("pose")
    pose = pose.strip().lower() if isinstance(pose, str) else "default"
    if pose not in POSES:
        pose = "default"
    gesture = value.get("gesture")
    gesture = gesture.strip().lower() if isinstance(gesture, str) else "none"
    if gesture not in GESTURES:
        gesture = "none"
    motion = value.get("motion")
    motion = motion.strip().lower() if isinstance(motion, str) else "auto"
    if motion not in MOTIONS:
        motion = "auto"
    raw_energy = value.get("energy")
    if _finite_number(raw_energy):
        energy = round(max(0.0, min(1.0, float(raw_energy))), 3)
    else:
        energy = DEFAULT_ENERGY
    if pose == "default" and gesture == "none" and motion == "auto" and "energy" not in value:
        return None
    return {"pose": pose, "gesture": gesture, "motion": motion, "energy": energy}
