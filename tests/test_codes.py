import pytest

from phin import codes
from phin.convert import answer_code, normalise_answer

TABLES = {
    "RECOMMEND": codes.RECOMMEND,
    "DEFINITELY": codes.DEFINITELY,
    "WORRIES": codes.WORRIES,
    "PRIVACY": codes.PRIVACY,
    "MEDICATION": codes.MEDICATION,
    "CONTACT": codes.CONTACT,
    "RESPECT": codes.RESPECT,
    "EXPERIENCE": codes.EXPERIENCE,
}

# Exactly the tables in spec section 5.6, so an accidental edit is caught.
EXPECTED = {
    "RECOMMEND": {"Extremely likely": "1", "Likely": "2", "Neither likely nor unlikely": "3",
                  "Unlikely": "4", "Extremely unlikely": "5", "Don't know": "6"},
    "DEFINITELY": {"Yes, definitely": "1", "Yes, to some extent": "2", "No": "3"},
    "WORRIES": {"Yes, definitely": "1", "Yes, to some extent": "2", "No": "3",
                "I had no worries or fears": "4"},
    "PRIVACY": {"Yes, always": "1", "Yes, sometimes": "2", "No": "3"},
    "MEDICATION": {"Yes, completely": "1", "Yes, to some extent": "2", "No": "3",
                   "I did not need an explanation": "4"},
    "CONTACT": {"Yes": "1", "No": "2", "Don't know": "3", "Can't remember": "4"},
    "RESPECT": {"Yes, always": "1", "Yes, sometimes": "2", "No": "3"},
    "EXPERIENCE": {"Very good": "1", "Good": "2", "Neither good nor poor": "3", "Poor": "4",
                   "Very poor": "5", "Don't know": "6"},
}

CASES = [(name, answer, code) for name, table in EXPECTED.items() for answer, code in table.items()]


def variants(answer):
    """The ways the same answer turns up in real exports."""
    curly = answer.replace("'", "’")
    return [
        answer,
        answer.upper(),
        f"  {answer}  ",
        curly,
        answer + ",",
        answer + ".",
        curly + ",",
        answer.replace(" ", "  "),
    ]


def test_tables_match_spec():
    for name, expected in EXPECTED.items():
        assert TABLES[name] == {normalise_answer(k): v for k, v in expected.items()}, name


@pytest.mark.parametrize("name,answer,code", CASES)
def test_every_answer_code(name, answer, code):
    for variant in variants(answer):
        assert answer_code(TABLES[name], variant) == code, repr(variant)


def test_curly_apostrophe_and_trailing_comma_examples():
    assert answer_code(codes.RECOMMEND, "Don’t know") == "6"
    assert answer_code(codes.EXPERIENCE, "Don‘t know") == "6"
    assert answer_code(codes.PRIVACY, "Yes, sometimes,") == "2"
    assert answer_code(codes.CONTACT, "Can’t remember.") == "4"


@pytest.mark.parametrize("table", TABLES.values())
@pytest.mark.parametrize("blank", [None, "", "   ", "\n"])
def test_blank_answer_is_zero(table, blank):
    assert answer_code(table, blank) == "0"


@pytest.mark.parametrize("answer", ["Maybe", "Yes definitely", "Very", "Definitely", "1"])
def test_unknown_answer_is_not_an_option(answer):
    assert answer_code(codes.DEFINITELY, answer) is None


def test_answer_from_wrong_scale_is_not_an_option():
    assert answer_code(codes.DEFINITELY, "Yes, always") is None
    assert answer_code(codes.PRIVACY, "Yes, definitely") is None


def test_question_mapping():
    assert [(c, k) for c, k, _ in codes.CONSULTANT_QUESTIONS] == [
        ("C_Q1", "C1"), ("C_Q2", "C2"), ("C_Q3", "C3"), ("C_Q4", "C4"), ("C_Q5", "C5")]
    assert codes.CONSULTANT_QUESTIONS[0][2] is codes.RECOMMEND
    assert all(t is codes.DEFINITELY for _, _, t in codes.CONSULTANT_QUESTIONS[1:])
    assert [(c, k) for c, k, _ in codes.SITE_QUESTIONS] == [(f"S_Q{n}", f"S{n}") for n in range(2, 9)]
    assert codes.UNUSED_COLUMNS == tuple(f"C_Q{n}" for n in range(6, 13)) + tuple(f"S_Q{n}" for n in range(9, 13))
