from phin.headers import REQUIRED_KEYS, match_headers, normalise_header
from tests.fixtures.make_fixtures import COLUMNS, DEFAULT_HEADERS


def headers_list(**changes):
    headers = {**DEFAULT_HEADERS, **changes}
    return [headers[key] for key in COLUMNS]


def test_normalise_header():
    assert normalise_header('  C3. Did your\nconsultant  "explain"\r\n ') == "c3. did your consultant explain"
    assert normalise_header("﻿Timestamp") == "timestamp"
    assert normalise_header(None) == ""


def test_messy_real_headers_all_match():
    headers = headers_list()
    match = match_headers(headers)
    assert match.missing == []
    for key in COLUMNS:
        assert headers[match.columns[key]] == DEFAULT_HEADERS[key], key


def test_132_patient_id_prefix():
    match = match_headers(headers_list(patient_id="132PATIENT ID"))
    assert COLUMNS[match.columns["patient_id"]] == "patient_id"


def test_current_patient_id_and_initials_spellings():
    headers = headers_list(patient_id="PATIENT ID", initials="PATIENT INITIALS")
    match = match_headers(headers)
    assert headers[match.columns["patient_id"]] == "PATIENT ID"
    assert headers[match.columns["initials"]] == "PATIENT INITIALS"


def test_line_break_inside_c3():
    headers = headers_list(C3="C3. Did your consultant explain\neverything to you in a way\r\nthat was easy to understand?")
    match = match_headers(headers)
    assert match.columns["C3"] == COLUMNS.index("C3")


def test_line_break_straight_after_label():
    match = match_headers(headers_list(C3="C3.\nDid your consultant explain everything?"))
    assert match.columns["C3"] == COLUMNS.index("C3")


def test_s7_without_label_uses_fallback():
    match = match_headers(headers_list())
    assert match.columns["S7"] == COLUMNS.index("S7")


def test_s7_label_preferred_over_fallback():
    headers = headers_list(S7="S7. Overall, did you feel you were treated with respect and dignity?")
    match = match_headers(headers)
    assert match.columns["S7"] == COLUMNS.index("S7")


def test_missing_columns_are_reported():
    headers = [h for key, h in DEFAULT_HEADERS.items() if key not in ("surgeon", "C4", "timestamp")]
    match = match_headers(headers)
    assert match.missing == ["Timestamp", "Surgeon", "C4"]


def test_optional_columns_not_required():
    optional = {"S1", "free_text", "procedure", "initials", "callback"}
    headers = [h for key, h in DEFAULT_HEADERS.items() if key not in optional]
    assert match_headers(headers).missing == []
    assert not optional & set(REQUIRED_KEYS)
