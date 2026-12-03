from datetime import date, datetime

import pytest

from phin.convert import (
    ERROR, OUTPUT_COLUMNS, WARNING, convert_rows, make_unique_id, months_before,
    DATE_FORMATS, DEFAULT_DATE_FORMAT, normalise_name, parse_timestamp,
)
from tests.conftest import TODAY
from tests.fixtures.make_fixtures import WORKED_EXAMPLE, blank_answers, row

BLANK_COLUMNS = [f"C_Q{n}" for n in range(6, 13)] + ["S_Q1"] + [f"S_Q{n}" for n in range(9, 13)]


def convert(rows, settings, today=TODAY):
    return convert_rows([(n, r) for n, r in enumerate(rows, start=2)], settings, today=today)


def only_row(rows, settings):
    result = convert(rows, settings)
    assert len(result.rows) == 1
    return result.rows[0], result


def problems(result, severity=None):
    return [i.problem for i in result.issues if severity is None or i.severity == severity]


# ------------------------------------------------------------- worked example

def test_worked_example(settings):
    converted, result = only_row([WORKED_EXAMPLE], settings)
    values = converted.values
    assert result.issues == []
    assert not converted.has_error

    assert values["PHIN_PROVIDER_IDENTIFIER"] == "P0001"
    assert values["PHIN_SITE_IDENTIFIER"] == "S0001"
    assert values["CONSULT"] == "C7000001"
    assert values["Q_COMPLETED"] == "1"
    for column in ("C_Q_COMPLETED_DATE", "C_Q_RECEIVED_DATE", "S_Q_COMPLETED_DATE", "S_Q_RECEIVED_DATE"):
        assert values[column] == "2026-07-01"
    assert [values[f"C_Q{n}"] for n in range(1, 6)] == ["1", "1", "2", "3", "0"]
    assert [values[f"S_Q{n}"] for n in range(2, 9)] == ["1", "4", "2", "4", "4", "1", "1"]
    for column in BLANK_COLUMNS:
        assert values[column] == "", column
    assert values["COLLECTION"] == "COL1"
    assert values["DELETED_FLAG"] == "N"
    assert values["TEST_SUBMISSION_FLAG"] == "N"
    assert values["VERSION"] == "V1"
    assert values["ADMINCAT"] == "PP"
    assert set(values) == set(OUTPUT_COLUMNS)
    assert len(OUTPUT_COLUMNS) == 38


# ---------------------------------------------------------------------- dates

def test_text_and_datetime_timestamps_give_same_date(settings):
    result = convert([row(timestamp="01/07/2026 14:32:05"),
                      row(patient_id="2", timestamp=datetime(2026, 7, 1, 14, 32, 5))], settings)
    assert [r.values["C_Q_COMPLETED_DATE"] for r in result.rows] == ["2026-07-01", "2026-07-01"]
    assert result.issues == []


# Every declared format, with the text forms it accepts for 1 July 2026.
ACCEPTED = {
    "DD/MM/YYYY": ["01/07/2026", "01/07/2026 14:32", "01/07/2026 14:32:05", "1/7/2026 9:05",
                   "01-07-2026", "01-07-2026 14:32:05", "  01/07/2026  "],
    "MM/DD/YYYY": ["07/01/2026", "07/01/2026 14:32", "07/01/2026 14:32:05", "7/1/2026 9:05", "07-01-2026"],
    "YYYY-MM-DD": ["2026-07-01", "2026-07-01 14:32", "2026-07-01 14:32:05", "2026-07-01T14:32:05",
                   "2026-7-1"],
}


@pytest.mark.parametrize("date_format,text", [(f, t) for f, texts in ACCEPTED.items() for t in texts])
def test_parse_timestamp_declared_formats(date_format, text):
    assert parse_timestamp(text, date_format) == date(2026, 7, 1)


def test_default_format_is_day_first():
    assert DEFAULT_DATE_FORMAT == "DD/MM/YYYY"
    assert parse_timestamp("01/07/2026 14:32:05") == date(2026, 7, 1)


@pytest.mark.parametrize("date_format,text", [
    ("DD/MM/YYYY", "07/31/2026"),      # US-style date: month 31 doesn't exist
    ("MM/DD/YYYY", "31/07/2026"),      # UK-style date under US format
    ("YYYY-MM-DD", "01/07/2026"),
    ("DD/MM/YYYY", "2026/07/01"),      # year first only with hyphens
    ("YYYY-MM-DD", "2026/07/01"),
])
def test_parse_timestamp_rejects_other_formats(date_format, text):
    assert parse_timestamp(text, date_format) is None


@pytest.mark.parametrize("date_format", ["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"])
def test_year_first_text_accepted_whatever_the_declared_format(date_format):
    # Spec 5.4: YYYY-MM-DD can't be misread, so it is always accepted.
    assert parse_timestamp("2026-07-01", date_format) == date(2026, 7, 1)
    assert parse_timestamp("2026-07-01 14:32:05", date_format) == date(2026, 7, 1)


def test_extra_spaces_and_tabs_between_date_and_time():
    assert parse_timestamp("01/07/2026  14:32:05") == date(2026, 7, 1)
    assert parse_timestamp("01/07/2026\t14:32") == date(2026, 7, 1)


def test_same_text_differs_by_declared_format():
    assert parse_timestamp("01/07/2026", "DD/MM/YYYY") == date(2026, 7, 1)
    assert parse_timestamp("01/07/2026", "MM/DD/YYYY") == date(2026, 1, 7)


@pytest.mark.parametrize("date_format", list(DATE_FORMATS))
def test_parse_timestamp_date_cells_ignore_declared_format(date_format):
    assert parse_timestamp(date(2026, 7, 1), date_format) == date(2026, 7, 1)
    assert parse_timestamp(datetime(2026, 7, 1, 14, 32), date_format) == date(2026, 7, 1)


@pytest.mark.parametrize("text", ["", None, "yesterday", "07/2026", "31/02/2026", "13/13/2026",
                                  "01/07-2026", "01/07/2026 25:00", "2026/07/01"])
def test_parse_timestamp_rejects_bad_values(text):
    assert parse_timestamp(text) is None


def test_declared_format_used_in_conversion(settings):
    settings["set1_date_format"] = "MM/DD/YYYY"
    converted, result = only_row([row(timestamp="07/01/2026 14:32:05")], settings)
    assert result.issues == []
    assert converted.values["C_Q_COMPLETED_DATE"] == "2026-07-01"


def test_text_not_in_declared_format_is_error(settings):
    settings["set1_date_format"] = "YYYY-MM-DD"
    converted, result = only_row([row(timestamp="01/07/2026 14:32:05")], settings)
    assert converted.has_error
    assert problems(result, ERROR) == [
        "Timestamp '01/07/2026 14:32:05' does not match the declared date format YYYY-MM-DD (or is not a real date)"]


def test_unknown_declared_format_rejected(settings):
    settings["set1_date_format"] = "DD.MM.YY"
    with pytest.raises(ValueError):
        convert([WORKED_EXAMPLE], settings)


def test_missing_timestamp_is_error(settings):
    converted, result = only_row([row(timestamp=None)], settings)
    assert converted.has_error
    assert problems(result, ERROR) == ["Timestamp is missing"]


def test_unreadable_timestamp_is_error(settings):
    converted, result = only_row([row(timestamp="sometime in July")], settings)
    assert converted.has_error
    assert problems(result, ERROR) == [
        "Timestamp 'sometime in July' does not match the declared date format DD/MM/YYYY (or is not a real date)"]


def test_future_date_is_error(settings):
    converted, result = only_row([row(timestamp="13/10/2026 08:00")], settings)
    assert converted.has_error
    assert problems(result, ERROR) == ["Date 2026-10-13 is in the future"]


def test_today_is_not_future(settings):
    converted, _ = only_row([row(timestamp="12/10/2026")], settings)
    assert not converted.has_error


def test_old_date_is_warning_and_still_exported(settings):
    converted, result = only_row([row(timestamp="11/04/2025")], settings)
    assert problems(result, WARNING) == ["Date 2025-04-11 is more than 18 months old"]
    assert not converted.has_error
    assert result.exported_rows() == [converted]


def test_date_exactly_18_months_old_is_fine(settings):
    _, result = only_row([row(timestamp="12/04/2025")], settings)
    assert result.issues == []


def test_months_before_clamps_day():
    assert months_before(date(2026, 8, 31), 18) == date(2025, 2, 28)


# ------------------------------------------------------------------ consultant

@pytest.mark.parametrize("name", ["Mr Jordan Testwell", "Mr. Jordan  Testwell", "jordan testwell",
                                  "Dr. Jordan Testwell", "Prof Jordan Testwell", "  MR JORDAN TESTWELL "])
def test_consult_name_matching(settings, name):
    converted, result = only_row([row(surgeon=name)], settings)
    assert converted.values["CONSULT"] == "C7000001"
    assert result.issues == []


def test_normalise_name():
    assert normalise_name("Mr. Jordan  Testwell") == "jordan testwell"
    assert normalise_name("Professor Dr. A. N. Other") == "a n other"


def test_unknown_surgeon_is_error(settings):
    converted, result = only_row([row(surgeon="Dr Jane Invented")], settings)
    assert converted.has_error
    assert converted.values["CONSULT"] == ""
    assert problems(result) == ["Surgeon 'Dr Jane Invented' not in Settings — add their GMC number."]


def test_blank_surgeon_is_error(settings):
    _, result = only_row([row(surgeon=None)], settings)
    assert problems(result, ERROR) == ["Surgeon is blank"]


@pytest.mark.parametrize("gmc", ["700000", "70000011", "C7000001", "ABCDEFG", ""])
def test_bad_gmc_in_settings_is_error(settings, gmc):
    settings["surgeons"] = {"Jordan Testwell": gmc}
    converted, result = only_row([WORKED_EXAMPLE], settings)
    assert converted.has_error
    assert converted.values["CONSULT"] == ""
    assert "not exactly 7 digits" in problems(result)[0]


# ----------------------------------------------------------------------- site

def test_location_matching_ignores_case_and_spaces(settings):
    converted, _ = only_row([row(location="  example  CLINIC cardiff ")], settings)
    assert converted.values["PHIN_SITE_IDENTIFIER"] == "S0001"


def test_unknown_location_is_error(settings):
    converted, result = only_row([row(location="Invented Clinic Swansea")], settings)
    assert converted.has_error
    assert problems(result) == ["Clinic location 'Invented Clinic Swansea' has no PHIN site ID — add it in Settings."]


def test_location_with_empty_site_id_is_error(settings):
    settings["sites"] = {"Example Clinic Cardiff": ""}
    converted, result = only_row([WORKED_EXAMPLE], settings)
    assert converted.has_error
    assert "PHIN site ID is empty" in problems(result)[0]


@pytest.mark.parametrize("location", ["Example Clinic Edinburgh", "Edinburgh", "  EDINBURGH clinic.",
                                      "Example Clinic - Edinburgh", "Example Clinic (Edinburgh)"])
def test_location_finds_settings_name_inside_longer_text(settings, location):
    settings["sites"] = {"Edinburgh": "S0008"}
    converted, result = only_row([row(location=location)], settings)
    assert converted.values["PHIN_SITE_IDENTIFIER"] == "S0008", problems(result)


def test_location_part_of_a_word_does_not_match(settings):
    settings["sites"] = {"Edinburgh": "S0008"}
    converted, _ = only_row([row(location="Edinburghshire")], settings)
    assert converted.values["PHIN_SITE_IDENTIFIER"] == ""


def test_location_naming_two_sites_is_error(settings):
    settings["sites"] = {"Edinburgh": "S0008", "Glasgow": "S0009"}
    converted, result = only_row([row(location="Edinburgh or Glasgow")], settings)
    assert converted.values["PHIN_SITE_IDENTIFIER"] == ""
    assert "has no PHIN site ID" in problems(result)[0]


def test_location_prefers_longest_settings_name(settings):
    settings["sites"] = {"Cardiff": "S0002", "Example Clinic Cardiff": "S0001"}
    for location, expected in (("Cardiff", "S0002"), ("Example Clinic Cardiff", "S0001"),
                               ("The Example Clinic Cardiff", "S0001")):
        converted, _ = only_row([row(location=location)], settings)
        assert converted.values["PHIN_SITE_IDENTIFIER"] == expected


@pytest.mark.parametrize("location", ["Edinbrugh", "Example Clinic Edinbrugh"])
def test_misspelt_location_suggests_settings_name(settings, location):
    settings["sites"] = {"Edinburgh": "S0008"}
    converted, result = only_row([row(location=location)], settings)
    assert converted.values["PHIN_SITE_IDENTIFIER"] == ""
    assert "Settings has 'Edinburgh'" in problems(result)[0]


def test_location_with_empty_site_id_says_so(settings):
    settings["sites"] = {"Edinburgh": ""}
    _, result = only_row([row(location="Example Clinic Edinburgh")], settings)
    assert problems(result) == ["Clinic location 'Edinburgh' is in Settings but its PHIN site ID is empty "
                                "— add it in Settings."]


def test_misspelt_surgeon_suggests_settings_name(settings):
    _, result = only_row([row(surgeon="Dr Jordan Testwel")], settings)
    assert "Settings has 'Jordan Testwell'" in problems(result)[0]


# -------------------------------------------------------------------- answers

def test_unknown_answer_is_error_with_blank_output(settings):
    converted, result = only_row([row(C3="Maybe")], settings)
    assert converted.has_error
    assert converted.values["C_Q3"] == ""
    assert problems(result) == ["Answer 'Maybe' to C3 is not a PHIN option"]
    assert result.issues[0].field == "C3"
    assert result.issues[0].value == "Maybe"


def test_blank_answers_become_zero(settings):
    converted, _ = only_row([row(C2=None, C4="  ", S3=None, S8="")], settings)
    assert [converted.values[c] for c in ("C_Q2", "C_Q4", "S_Q3", "S_Q8")] == ["0", "0", "0", "0"]


def test_messy_answers(settings):
    converted, result = only_row([row(C1="Don’t know", S4="Yes, sometimes,", S6="Don't know.")], settings)
    assert result.issues == []
    assert (converted.values["C_Q1"], converted.values["S_Q4"], converted.values["S_Q6"]) == ("6", "2", "3")


@pytest.mark.parametrize("s1", ["Extremely likely", "Likely", "Nonsense", None])
def test_s_q1_always_blank_whatever_s1_contains(settings, s1):
    converted, result = only_row([row(S1=s1)], settings)
    assert converted.values["S_Q1"] == ""
    assert result.issues == []


def test_s_q1_output_setting(settings):
    settings["s_q1_output"] = "0"
    converted, _ = only_row([row(S1="Extremely likely")], settings)
    assert converted.values["S_Q1"] == "0"


def test_unused_question_columns_always_blank(settings):
    converted, _ = only_row([WORKED_EXAMPLE], settings)
    for column in BLANK_COLUMNS:
        assert converted.values[column] == ""


def test_unused_question_output_setting(settings):
    settings["unused_question_output"] = "0"
    converted, _ = only_row([WORKED_EXAMPLE], settings)
    assert [converted.values[f"C_Q{n}"] for n in range(6, 13)] == ["0"] * 7
    assert [converted.values[f"S_Q{n}"] for n in range(9, 13)] == ["0"] * 4
    assert converted.values["S_Q1"] == ""


# ---------------------------------------------------------------- Q_COMPLETED

def test_q_completed_consultant_only(settings):
    converted, _ = only_row([row(**blank_answers("S2", "S3", "S4", "S5", "S6", "S7", "S8"))], settings)
    assert converted.values["Q_COMPLETED"] == "2"
    assert [converted.values[f"S_Q{n}"] for n in range(2, 9)] == ["0"] * 7


def test_q_completed_site_only(settings):
    converted, _ = only_row([row(**blank_answers("C1", "C2", "C3", "C4", "C5"))], settings)
    assert converted.values["Q_COMPLETED"] == "3"


def test_s1_alone_does_not_count_as_site_section(settings):
    rows = [row(**{**blank_answers(), "S1": "Likely"})]
    converted, result = only_row(rows, settings)
    assert problems(result) == ["Empty response"]


def test_empty_response_excluded_even_when_including_errors(settings):
    converted, result = only_row([row(**blank_answers())], settings)
    assert problems(result) == ["Empty response"]
    assert converted.always_excluded
    assert result.exported_rows(include_errors=True) == []


# --------------------------------------------------------- UNIQUE_FEEDBACK_ID

def test_unique_id_is_stable_across_runs(settings):
    first = convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    second = convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    assert first == second
    assert len(first) == 18
    assert first.startswith("SC")
    assert first[2:] == first[2:].upper()
    int(first[2:], 16)


def test_unique_id_matches_formula(settings):
    expected = make_unique_id(settings["id_secret"], "12345", "01/07/2026 14:32:05", "SC")
    assert convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"] == expected


def test_unique_id_differs_for_different_patients(settings):
    result = convert([row(), row(patient_id="99999")], settings)
    ids = [r.values["UNIQUE_FEEDBACK_ID"] for r in result.rows]
    assert ids[0] != ids[1]
    assert result.issues == []


def test_unique_id_does_not_contain_patient_id(settings):
    unique_id = convert([row(patient_id="12345")], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    assert "12345" not in unique_id


def test_unique_id_depends_on_secret(settings):
    first = convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    settings["id_secret"] = "f" * 32
    assert convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"] != first


def test_numeric_patient_id_same_as_text(settings):
    as_text = convert([row(patient_id="12345")], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    as_number = convert([row(patient_id=12345.0)], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    assert as_text == as_number


def test_duplicate_row_is_caught(settings):
    result = convert([row(), row(patient_id="55555"), row()], settings)
    first, other, duplicate = result.rows
    assert duplicate.has_error and duplicate.always_excluded
    assert not first.has_error
    assert result.exported_rows() == [first, other]
    assert result.exported_rows(include_errors=True) == [first, other]
    on_first = [i for i in result.issues if i.row == 2]
    on_dup = [i for i in result.issues if i.row == 4]
    assert [i.severity for i in on_first] == [WARNING]
    assert [i.severity for i in on_dup] == [ERROR]
    assert all(i.problem.startswith("Duplicate response") for i in on_first + on_dup)


def test_blank_patient_id_is_error_and_excluded(settings):
    converted, result = only_row([row(patient_id="  ")], settings)
    assert converted.has_error and converted.always_excluded
    assert result.issues[0].field == "PATIENT ID"
    assert result.exported_rows(include_errors=True) == []


def test_id_prefix_and_length_settings(settings):
    settings["id_prefix"] = "XY"
    settings["id_hash_length"] = 10
    unique_id = convert([WORKED_EXAMPLE], settings).rows[0].values["UNIQUE_FEEDBACK_ID"]
    assert unique_id.startswith("XY") and len(unique_id) == 12


# -------------------------------------------------------------- row inclusion

def test_rows_with_errors_excluded_and_listed(settings):
    result = convert([row(), row(patient_id="2", surgeon="Nobody"), row(patient_id="3", timestamp="01/01/2025")],
                     settings)
    good, bad, warned = result.rows
    assert result.exported_rows() == [good, warned]
    assert result.exported_rows(include_errors=True) == [good, bad, warned]
    assert [(i.row, i.severity) for i in result.issues] == [(3, ERROR), (4, WARNING)]
    assert (result.error_count, result.warning_count) == (1, 1)


def test_row_values_never_contain_excluded_set1_fields(settings):
    converted, _ = only_row([WORKED_EXAMPLE], settings)
    joined = "|".join(converted.values.values())
    for secret in ("12345", "QZ", "Invented comment", "Invented procedure"):
        assert secret not in joined


# ------------------------------------------------------ Excel-swapped dates

def mm_dd(settings):
    return dict(settings, set1_date_format="MM/DD/YYYY")


def test_mixed_column_swaps_date_cells_when_month_first(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 11, 7, 14, 0)),
            dict(WORKED_EXAMPLE, patient_id="2", timestamp="7/13/2026 14:00:00")]
    result = convert(rows, mm_dd(settings))
    assert [r.values["C_Q_COMPLETED_DATE"] for r in result.rows] == ["2026-07-11", "2026-07-13"]
    assert any("swapped back" in notice for _, notice in result.notices)
    assert (result.first_date, result.last_date) == (date(2026, 7, 11), date(2026, 7, 13))
    assert not any(r.has_error for r in result.rows)


def test_all_date_cells_are_trusted(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 7, 1, 14, 0))]
    result = convert(rows, mm_dd(settings))
    assert result.rows[0].values["C_Q_COMPLETED_DATE"] == "2026-07-01"
    assert result.notices == []


def test_day_first_mixed_column_not_swapped(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 7, 1, 14, 0)),
            dict(WORKED_EXAMPLE, patient_id="2", timestamp="13/07/2026 14:00:00")]
    result = convert(rows, settings)
    assert [r.values["C_Q_COMPLETED_DATE"] for r in result.rows] == ["2026-07-01", "2026-07-13"]
    assert [severity for severity, _ in result.notices] == [WARNING]  # told, but nothing changed


def test_no_swap_unless_exact_excel_pattern(settings):
    # Year-first text, or slash text with a second number of 12 or less, is not
    # what day-first Excel leaves behind, so the date cells are used as stored.
    for text in ("2026-07-13", "7/05/2026"):
        rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 7, 1)),
                dict(WORKED_EXAMPLE, patient_id="2", timestamp=text)]
        result = convert(rows, mm_dd(settings))
        assert result.rows[0].values["C_Q_COMPLETED_DATE"] == "2026-07-01", text
        assert not any("swapped back" in notice for _, notice in result.notices)


def test_unswappable_date_cell_is_error(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 7, 20)),
            dict(WORKED_EXAMPLE, patient_id="2", timestamp="7/13/2026")]
    result = convert(rows, mm_dd(settings))
    assert result.rows[0].has_error
    assert "can't be swapped back" in problems(result, ERROR)[0]


def test_hint_when_text_matches_another_format(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp="7/13/2026 14:00:00")]
    result = convert(rows, settings)  # declared DD/MM/YYYY
    assert result.rows[0].has_error
    assert (ERROR, ) == result.notices[0][:1] and "probably written MM/DD/YYYY" in result.notices[0][1]


def test_am_pm_times_accepted():
    assert parse_timestamp("01/07/2026 2:32:05 PM") == date(2026, 7, 1)
    assert parse_timestamp("7/1/2026 11:05 am", "MM/DD/YYYY") == date(2026, 7, 1)


def test_issue_groups_count_rows(settings):
    rows = [dict(WORKED_EXAMPLE, patient_id=str(n), surgeon="Dr Nobody") for n in range(3)]
    rows.append(dict(WORKED_EXAMPLE, patient_id="9", timestamp="31/12/2030"))
    groups = convert(rows, settings).issue_groups()
    assert groups[0] == (ERROR, "Surgeon", "Surgeon 'Dr Nobody' not in Settings — add their GMC number.", 3)
    assert (ERROR, "Timestamp", "Date is in the future", 1) in groups


def test_written_comment_in_answer_column_never_copied(settings):
    comment = "I was offered something yesterday and wanted more time to decide about it"
    converted, result = only_row([dict(WORKED_EXAMPLE, S2=comment)], settings)
    assert converted.has_error
    for issue in result.issues:
        assert "offered" not in issue.problem and "offered" not in issue.value and "offered" not in issue.group
    assert "written comment" in result.issues[0].problem


def test_short_unknown_answer_still_shown(settings):
    _, result = only_row([dict(WORKED_EXAMPLE, S5="N/A")], settings)
    assert result.issues[0].problem == "Answer 'N/A' to S5 is not a PHIN option"
