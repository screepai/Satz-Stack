"""The expressive channels Gemini may suggest; speech and model appearance stay locally owned."""
import math

PARAMETERS = {
    "AngleX": (-12, 12), "AngleY": (-8, 8), "AngleZ": (-8, 8),
    "ParamBrowLY": (-0.2, 0.5), "ParamBrowRY": (-0.2, 0.5), "ParamMouthForm": (-0.4, 0.75),
    "EyeSmile": (0, 0.6), "BrowInnerUp": (0, 0.5),
    "PositionX": (-6, 6), "PositionY": (-4, 4), "PositionZ": (-6, 6), "LeanInput": (-12, 8),
    **{key: (-0.2, 0.2) for key in ("Param59", "Param60", "Param61", "Param62", "Param36", "Param39", "Param41", "Param42", "Param43")},
}
GESTURES = ("none", "nod", "shake")
MOTIONS = ("auto", "none", "raise_hand", "point", "wave")
SCHEMA = {
    "type": "OBJECT",
    "description": "Compose Live2D face, body and arm poses. Param59-62 offset the raised arm/hand; Param36/39/41-43 offset the pointing arm. Arm offsets apply only with the corresponding motion. Mouth opening, blinking, clothes and physics are app-owned.",
    "properties": {
        "parameters": {"type": "OBJECT", "properties": {
            key: {"type": "NUMBER", "minimum": lo, "maximum": hi} for key, (lo, hi) in PARAMETERS.items()}},
        "gesture": {"type": "STRING", "enum": list(GESTURES)},
        "motion": {"type": "STRING", "enum": list(MOTIONS), "description": "Choose a hand/arm motion independently of the head gesture. auto follows mood; none rests the arms."},
        "energy": {"type": "NUMBER", "minimum": 0, "maximum": 1,
                   "description": "Speech-driven movement strength; usually 0.2 to 0.5."},
    },
}


def validate(value):
    if value is None:
        return None
    if not isinstance(value, dict) or value.keys() - {"parameters", "gesture", "motion", "energy"}:
        raise ValueError("invalid animation")
    params = value.get("parameters", {})
    if not isinstance(params, dict) or params.keys() - PARAMETERS.keys():
        raise ValueError("unknown avatar parameter")
    for key, number in {**params, **({"energy": value["energy"]} if "energy" in value else {})}.items():
        lo, hi = PARAMETERS.get(key, (0, 1))
        if type(number) not in (int, float) or not math.isfinite(number) or not lo <= number <= hi:
            raise ValueError("avatar parameter out of range")
    if value.get("gesture", "none") not in GESTURES:
        raise ValueError("unknown avatar gesture")
    if value.get("motion", "auto") not in MOTIONS:
        raise ValueError("unknown avatar motion")
    return {"parameters": dict(params), "gesture": value.get("gesture", "none"), "energy": value.get("energy", 0.35),
            **({"motion": value["motion"]} if "motion" in value else {})}
