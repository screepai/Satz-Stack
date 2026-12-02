import re

import pytest

from app.checker import check_sentence
from app.lexicon import LexiconError, load_lexicon


def tiles(sentence):
    # Fixed expressions are authored as one tile.
    sentence = re.sub(r"\b(nach|zu) Hause\b", lambda m: m[0].replace(" ", "_"), sentence, flags=re.I)
    return [word.replace("_", " ") for word in sentence.split()]


def check(sentence, goal=None):
    return check_sentence(tiles(sentence), goal)


PASS_SENTENCES = [
    "Ich warte auf den Bus .", "Heute warte ich auf den Bus", "Auf den Bus warte ich heute",
    "Ich gehe ins Kino", "Ich bin im Kino", "Ich bin in der Schule", "Ich gehe in die Schule",
    "Ich gehe nach Hause", "Ich bin zu Hause", "Ich fahre mit dem Zug in die Stadt",
    "Ich helfe dem Jungen", "Er hilft mir", "Ich spreche mit den Kindern über die Prüfung",
    "Ich gebe dem Kind ein Buch", "Das Buch gefällt mir", "Ich freue mich auf das Wochenende",
    "Ich rufe dich an", "Ich möchte ins Kino gehen", "Ich möchte einen Kaffee", "Ich trinke Kaffee",
    "Ich kaufe Äpfel", "Sie wartet auf den Bus", "Sie warten auf den Bus",
    "Wir warten mit unserem Freund auf den Bus", "Ich lege das Buch auf den Tisch", "Das Buch liegt auf dem Tisch",
]


@pytest.mark.parametrize("sentence", PASS_SENTENCES)
def test_passes(sentence):
    result = check(sentence)
    assert result.ok, result.to_dict("en")
    assert result.error_group is result.tile is result.expected is None
    assert result.issues == []


FRAMES = [(lemma, i, frame) for lemma, verb in load_lexicon().verbs.items()
          for i, frame in enumerate(verb["frames"] or [{}])]


@pytest.mark.parametrize("lemma,index,frame", FRAMES, ids=[f"{v}-{i}" for v, i, _ in FRAMES])
def test_every_verb_frame(lemma, index, frame):
    verb = load_lexicon().verbs[lemma]
    sentence = ["ich", verb["present"][0]]
    if verb.get("reflexive"):
        sentence.append("mich" if verb["reflexive"] == "akk" else "mir")
    for role in ("obj", "obj2"):
        if role in frame:
            sentence += ["den" if frame[role] == "akk" else "dem", "Mann"]
    for pp in frame.get("pps", []):
        if "role" in pp:
            sentence += ["in", "der" if pp["role"] == "place" else "die", "Schule"]
        else:
            sentence += [pp["prep"], "den" if pp["case"] == "akk" else "dem", "Mann"]
    if verb.get("particle"):
        sentence.append(verb["particle"])
    result = check_sentence(sentence)
    assert result.ok, (lemma, index, result.to_dict("en"))


ERRORS = [
    ("", "empty", None, None), (".", "empty", None, None),
    ("Ich warte den Bus", "missing_element", "auf", 2),
    ("Ich auf den Bus warte", "verb_position", None, 4),
    ("Ich rufe an dich", "verb_position", None, 2),
    ("Ich möchte gehen ins Kino", "verb_position", None, 2),
    ("Ich warte an den Bus", "wrong_preposition", "auf", 2),
    ("Ich warte auf dem Bus", "wrong_case", "den", 3),
    ("Ich helfe den Mann", "wrong_case", "dem", 2),
    ("Ich gehe im Kino", "wrong_case", "ins", 2),
    ("Ich bin ins Kino", "wrong_case", "im", 2),
    ("Ich freue mir auf das Wochenende", "wrong_case", "mich", 2),
    ("Ich warte mit den Kinder auf den Bus", "wrong_case", "Kindern", 4),
    ("Ich helfe dem Junge", "wrong_case", "Jungen", 3),
    ("Ich warte auf die Bus", "wrong_article", "den", 3),
    ("Du wartet auf den Bus", "wrong_conjugation", "wartest", 1),
    ("Ich möchte ins Kino gehe", "wrong_conjugation", "gehen", 4),
    ("Ich lese Buch", "missing_element", "das", 2),
    ("Ich freue auf das Wochenende", "missing_element", "mich", None),
    ("Warte auf den Bus", "missing_element", None, None),
]


@pytest.mark.parametrize("sentence,group,expected,tile", ERRORS)
def test_errors(sentence, group, expected, tile):
    result = check(sentence)
    assert not result.ok
    assert (result.error_group, result.expected, result.tile) == (group, expected, tile), result.to_dict("en")


WAIT_GOAL = {"subj": "ich", "verb": "warten", "pps": [{"prep": "auf", "noun": "Bus"}]}


@pytest.mark.parametrize("sentence", ["Heute warte ich auf den Bus", "Ich warte heute auf den Bus", "Auf den Bus warte ich heute"])
def test_goal_word_order(sentence):
    assert check(sentence, dict(WAIT_GOAL, adverbs=["heute"])).ok


def test_goal_missing_and_different_roles():
    result = check("Ich warte auf den Zug", WAIT_GOAL)
    assert result.error_group == "wrong_meaning" and result.tile == 2
    result = check("Ich warte", WAIT_GOAL)
    assert result.error_group == "missing_element"
    assert result.expected == "auf den Bus"
    assert check("Ich warte heute auf den Bus", WAIT_GOAL).ok


def test_goal_missing_particle():
    result = check("Ich rufe dich", {"subj": "ich", "verb": "anrufen", "obj": "dich"})
    assert result.error_group == "missing_element" and result.expected == "an"


def test_shared_separable_form_needs_goal_to_identify_missing_particle():
    assert check("Ich kaufe").ok
    result = check("Ich kaufe", {"verb": "einkaufen"})
    assert result.error_group == "missing_element" and result.expected == "ein"


@pytest.mark.parametrize("sentence", [
    "Ich warte mit meinem Freund auf den Bus", "Ich möchte dich anrufen",
    "Ich kann mich auf das Wochenende freuen", "Ich kann dich anrufen", "Ich möchte ihn sehen",
    "Ich möchte ein Buch kaufen", "Ich kaufe ein Buch", "Ich kaufe ein", "Ich komme mit dem Zug",
    "Ihr wartet auf den Bus", "Ich helfe ihr", "Ihr Freund wartet auf den Bus", "Ich helfe Ihren Kindern",
    "Ich helfe eurem Freund", "Ich sehe eure Kinder", "Ich helfe keinen Kindern", "Ich sehe keine Kinder",
    "Ich helfe keinem Kind", "Ich sehe keinen Mann", "Ich lese unser Buch", "Ich lese dein Buch",
    "Ich lese sein Buch", "Ich lese ihr Buch", "Ich warte an dem Tisch", "Ich bin bei der Oma",
    "Ich gehe zur Schule", "Ich gehe mit dem Mann", "Ich warte für den Mann", "Ich sehe sie",
    "ICH WARTE AUF DEN Bus", "ICH GEHE NACH HAUSE",
])
def test_closed_classes_and_ambiguous_forms(sentence):
    result = check(sentence)
    assert result.ok, result.to_dict("en")


def test_modal_noun_homograph_and_missing_goal_infinitive():
    assert check("Ich möchte Essen", {"verb": "möchten", "obj": {"noun": "Essen"}}).ok
    result = check("Ich möchte", {"modal": "möchten", "verb": "gehen"})
    assert result.error_group == "missing_element" and result.expected == "gehen"


def test_multiple_issues_are_kept_primary_first():
    result = check("Ich warte auf dem Bus mit den Kinder")
    assert [(i.group, i.tile, i.expected) for i in result.issues] == [
        ("wrong_case", 3, "den"), ("wrong_case", 7, "Kindern"),
    ]


def test_goal_hint_uses_frame_object_case():
    result = check("Ich helfe", {"obj": {"noun": "Mann"}})
    assert result.error_group == "missing_element" and result.expected == "dem Mann"


def test_formal_and_third_person_goal_readings():
    assert check("Sie warten", {"subj": "Sie"}).ok
    assert check("Sie wartet", {"subj": "Sie"}).error_group == "wrong_meaning"
    assert check("Ich sehe Sie", {"obj": "Sie"}).ok
    assert check("Ich sehe sie", {"obj": "Sie"}).error_group == "wrong_meaning"


@pytest.mark.parametrize("sentence,goal,group", [
    ("Ich lese ein Buch", {"subj": "ich", "verb": "lesen", "obj": {"noun": "Buch", "det": "indef"}}, None),
    ("Ich lese das Buch", {"obj": {"noun": "Buch", "det": "indef"}}, "wrong_meaning"),
    ("Ich lese", {"obj": {"noun": "Buch", "det": "def"}}, "missing_element"),
    ("Ich gebe dem Kind ein Buch", {"obj": {"noun": "Kind"}, "obj2": {"noun": "Buch"}}, None),
    ("Ich möchte ins Kino gehen", {"verb": "gehen", "modal": "möchten"}, None),
    ("Ich gehe nach Hause", {"pps": [{"phrase": "nach Hause"}]}, None),
    ("Ich bin zu Hause", {"pps": [{"phrase": "nach Hause"}]}, "wrong_meaning"),
    ("Ich warte heute", {"adverbs": ["morgen"]}, "missing_element"),
    ("Der Mann wartet", {"subj": {"noun": "Mann", "det": "def"}}, None),
    ("Ich warte", {"subj": "du"}, "wrong_meaning"),
])
def test_goal_roles(sentence, goal, group):
    result = check(sentence, goal)
    assert result.error_group == group, result.to_dict("en")


@pytest.mark.parametrize("sentence", ["Ich warte Quatsch", "Ich trinke kaffee", "Ich lese buch", "Ich . warte"])
def test_unknown_tiles(sentence):
    with pytest.raises(LexiconError, match="Unknown tile"):
        check(sentence)


@pytest.mark.parametrize("sentence", PASS_SENTENCES + [e[0] for e in ERRORS] + ["Ich warte auf den Zug"])
def test_messages_and_determinism(sentence):
    result = check(sentence, WAIT_GOAL if sentence == "Ich warte auf den Zug" else None)
    assert result.to_dict() == check(sentence, WAIT_GOAL if sentence == "Ich warte auf den Zug" else None).to_dict()
    for lang in ("vi", "en"):
        assert result.message(lang)
        assert not re.search(r"\{[^}]*\}", result.message(lang))
        for issue in result.issues:
            assert issue.message(lang) and not re.search(r"\{[^}]*\}", issue.message(lang))


def test_phrases_and_serialization():
    result = check("Ich warte auf den Bus .")
    assert [(p.start, p.end, p.role, p.lemma, p.case, p.gender, p.number, p.prep) for p in result.phrases] == [
        (0, 1, "subject", "ich", "nom", None, "sg", None),
        (1, 2, "verb", "warten", None, None, None, None),
        (2, 5, "pp", "Bus", "akk", "m", "sg", "auf"),
    ]
    assert set(result.to_dict()) == {"passed", "error_group", "tile", "expected", "message", "issues", "phrases"}
    failure = check("Ich helfe den Mann").to_dict()
    assert set(failure["issues"][0]) == {"group", "tile", "expected", "message"}


@pytest.mark.parametrize("sentence,tile,got", [
    ("Ich gehe ins die Schule", 3, "die"),
    ("Ich warte auf den den Bus", 3, "den"),
    ("Ich helfe dem Mann den Bus", 4, "den Bus"),
    ("Ich warte auf auf den Bus", 2, "auf"),
])
def test_extra_tile_is_extra_word(sentence, tile, got):
    result = check(sentence)
    assert (result.error_group, result.tile) == ("extra_word", tile)
    assert f"'{got}'" in result.message("vi") and f"'{got}'" in result.message("en")


def test_repeated_possessive_pronoun_is_not_an_extra_word():
    assert check("Ich gebe ihr ihr Buch").ok


def test_goal_preposition_selects_the_verb_frame():
    goal = {"subj": "ich", "verb": "freuen", "pps": [{"prep": "auf", "noun": "Wochenende"}]}
    result = check("Ich freue mich auf dem Wochenende", goal)
    assert (result.error_group, result.expected) == ("wrong_case", "das")
    assert check("Ich freue mich auf das Wochenende", goal).ok


@pytest.mark.parametrize("sentence", ["Sie liebt ihr Mann", "Ich warte für meine Mutter"])
def test_ambiguous_sentences_without_goal_stay_accepted(sentence):
    assert check(sentence).ok


def test_goal_selects_subject_position_for_possessive_case():
    goal = {"subj": "sie", "verb": "lieben", "obj": {"noun": "Mann", "det": "poss"}}
    result = check("Sie liebt ihr Mann", goal)
    assert (result.error_group, result.expected, result.tile) == ("wrong_case", "ihren", 2)
    assert check("Sie liebt ihren Mann", goal).ok
    assert check("Ihren Mann liebt sie", goal).ok
    assert check("Sie liebt ihr Mann", {"subj": {"noun": "Mann", "det": "poss"},
                                        "verb": "lieben", "obj": "sie"}).ok


def test_goal_requires_fixed_preposition_instead_of_adjunct():
    result = check("Ich warte für den Bus", WAIT_GOAL)
    assert (result.error_group, result.expected, result.tile) == ("wrong_preposition", "auf", 2)
    assert check("Ich warte auf den Bus", WAIT_GOAL).ok
    assert check("Auf den Bus warte ich", WAIT_GOAL).ok
