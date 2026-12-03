from datetime import datetime
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from phin.convert import OUTPUT_COLUMNS, convert_rows
from phin.excel_io import ISSUE_COLUMNS, MissingColumnsError, Set1Error, read_set1, write_set2
from tests.conftest import TODAY
from tests.fixtures.make_fixtures import DEFAULT_HEADERS, WORKED_EXAMPLE, make_workbook, row, sample_rows

EXPECTED_COLUMNS = """
PHIN_PROVIDER_IDENTIFIER PHIN_SITE_IDENTIFIER CONSULT Q_COMPLETED C_Q_COMPLETED_DATE C_Q_RECEIVED_DATE
C_Q1 C_Q2 C_Q3 C_Q4 C_Q5 C_Q6 C_Q7 C_Q8 C_Q9 C_Q10 C_Q11 C_Q12 S_Q_COMPLETED_DATE S_Q_RECEIVED_DATE
S_Q1 S_Q2 S_Q3 S_Q4 S_Q5 S_Q6 S_Q7 S_Q8 S_Q9 S_Q10 S_Q11 S_Q12
COLLECTION DELETED_FLAG TEST_SUBMISSION_FLAG VERSION ADMINCAT UNIQUE_FEEDBACK_ID
""".split()

PRIVATE_VALUES = ("12345", "23456", "34567", "45678", "56789", "67890", "78901", "89012", "90123",
                  "QZ", "Invented comment", "Invented procedure")


def build_output(settings, rows=None, include_errors=False):
    records = read_set1(make_workbook(rows or sample_rows()))
    result = convert_rows(records, settings, today=TODAY)
    workbook = load_workbook(write_set2(result, include_errors=include_errors, now=datetime(2026, 10, 12, 9, 30),
                                    date_format="DD/MM/YYYY"))
    return result, workbook


# ---------------------------------------------------------------------- reading

def test_read_set1_keeps_only_needed_columns():
    records = read_set1(make_workbook([WORKED_EXAMPLE]))
    assert len(records) == 1
    row_number, record = records[0]
    assert row_number == 2
    assert record["patient_id"] == "12345"
    for private in ("free_text", "initials", "procedure", "callback", "S1"):
        assert private not in record


def test_read_set1_skips_empty_rows_and_keeps_row_numbers():
    buffer = make_workbook([WORKED_EXAMPLE, {}, {"free_text": "   "}, row(patient_id="2")])
    records = read_set1(buffer)
    assert [n for n, _ in records] == [2, 5]


def test_read_set1_datetime_cell():
    records = read_set1(make_workbook([row(timestamp=datetime(2026, 7, 1, 14, 32, 5))]))
    assert records[0][1]["timestamp"] == datetime(2026, 7, 1, 14, 32, 5)


def test_read_set1_reports_missing_columns():
    columns = [key for key in DEFAULT_HEADERS if key not in ("surgeon", "S8")]
    with pytest.raises(MissingColumnsError) as info:
        read_set1(make_workbook([WORKED_EXAMPLE], columns=columns))
    assert info.value.missing == ["Surgeon", "S8"]
    assert "Timestamp" in info.value.found
    assert "Surgeon" in str(info.value)


def test_read_set1_rejects_non_excel():
    with pytest.raises(Set1Error):
        read_set1(BytesIO(b"this is not a spreadsheet"))


def test_read_set1_rejects_empty_sheet():
    buffer = BytesIO()
    Workbook().save(buffer)
    buffer.seek(0)
    with pytest.raises(Set1Error):
        read_set1(buffer)


def test_read_set1_uses_first_worksheet():
    workbook = load_workbook(make_workbook([WORKED_EXAMPLE]))
    workbook.create_sheet("Other").append(["nothing", "useful"])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    assert len(read_set1(buffer)) == 1


# ---------------------------------------------------------------------- writing

def test_output_has_three_sheets(settings):
    _, workbook = build_output(settings)
    assert workbook.sheetnames == ["PHIN_SUBMISSION", "ISSUES", "SUMMARY"]


def test_submission_has_exact_38_columns_in_order(settings):
    _, workbook = build_output(settings)
    header = [cell.value for cell in workbook["PHIN_SUBMISSION"][1]]
    assert header == EXPECTED_COLUMNS == list(OUTPUT_COLUMNS)
    assert len(header) == 38


def test_every_submission_cell_is_text(settings):
    _, workbook = build_output(settings)
    sheet = workbook["PHIN_SUBMISSION"]
    assert sheet.max_column == 38
    for cells in sheet.iter_rows():
        for cell in cells:
            assert cell.number_format == "@", cell.coordinate
            assert cell.value is None or isinstance(cell.value, str), cell.coordinate
            if cell.value is not None:
                assert cell.data_type in ("s", "inlineStr"), cell.coordinate


def test_header_bold_and_frozen(settings):
    _, workbook = build_output(settings)
    sheet = workbook["PHIN_SUBMISSION"]
    assert all(cell.font.bold for cell in sheet[1])
    assert not any(cell.font.bold for cell in sheet[2])
    assert sheet.freeze_panes == "A2"


def test_dates_stay_as_text(settings):
    _, workbook = build_output(settings, rows=[WORKED_EXAMPLE])
    sheet = workbook["PHIN_SUBMISSION"]
    column = EXPECTED_COLUMNS.index("C_Q_COMPLETED_DATE") + 1
    assert sheet.cell(row=2, column=column).value == "2026-07-01"


def test_no_patient_data_anywhere_in_output(settings):
    _, workbook = build_output(settings, include_errors=True)
    for sheet in workbook.worksheets:
        for cells in sheet.iter_rows(values_only=True):
            for value in cells:
                text = "" if value is None else str(value)
                for private in PRIVATE_VALUES:
                    assert private not in text, (sheet.title, private)


def test_rows_with_errors_excluded_and_listed_in_issues(settings):
    result, workbook = build_output(settings)
    submission = workbook["PHIN_SUBMISSION"]
    assert submission.max_row - 1 == 4  # rows 2, 3, 4 and 12 in sample_rows()

    issues = list(workbook["ISSUES"].iter_rows(values_only=True))
    assert list(issues[0]) == list(ISSUE_COLUMNS)
    rows_with_errors = {r[0] for r in issues[1:] if r[2] == "Error"}
    assert rows_with_errors == {5, 6, 7, 8, 9, 10, 11}
    assert any(r[0] == 4 and r[2] == "Warning" for r in issues[1:])


def test_include_errors_adds_rows_but_not_always_excluded_ones(settings):
    _, workbook = build_output(settings, include_errors=True)
    # Adds rows 5, 6, 10, 11; empty response (7), duplicate (8) and blank ID (9) stay out.
    assert workbook["PHIN_SUBMISSION"].max_row - 1 == 8


def test_summary_sheet(settings):
    result, workbook = build_output(settings)
    summary = {k: v for k, v in workbook["SUMMARY"].iter_rows(values_only=True)}
    assert summary["Rows read"] == 11
    assert summary["Rows exported"] == 4
    assert summary["Rows excluded"] == 7
    assert summary["Errors"] == result.error_count
    assert summary["Warnings"] == result.warning_count
    assert summary["Conversion date"] == "2026-10-12"
    assert summary["Conversion time"] == "09:30:00"
    assert summary["Set 1 date format"] == "DD/MM/YYYY"
    assert summary["App version"]


def test_formula_like_answer_written_as_text(settings):
    # Converted directly: saving it into a Set 1 fixture would make it a real formula.
    result = convert_rows([(2, row(C3='=HYPERLINK("x")'))], settings, today=TODAY)
    workbook = load_workbook(write_set2(result))
    values = [r[4] for r in workbook["ISSUES"].iter_rows(min_row=2, values_only=True)]
    assert values == ['=HYPERLINK("x")']
    assert workbook["ISSUES"]["E2"].data_type == "s"


def test_excel_told_not_to_flag_numbers_stored_as_text(settings):
    import zipfile
    result = convert_rows(read_set1(make_workbook(sample_rows())), settings, today=TODAY)
    data = write_set2(result).getvalue()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        sheets = [name for name in archive.namelist() if name.startswith("xl/worksheets/sheet")]
        assert len(sheets) == 3
        for name in sheets:
            xml = archive.read(name)
            assert xml.count(b"<ignoredErrors>") == 1
            assert xml.rstrip().endswith(b"</ignoredErrors></worksheet>")
    assert load_workbook(BytesIO(data)).sheetnames == ["PHIN_SUBMISSION", "ISSUES", "SUMMARY"]


def test_date_columns_wide_enough_to_show_whole_date(settings):
    sheet = build_output(settings)[1]["PHIN_SUBMISSION"]
    for letter in ("E", "F", "S", "T"):  # the four date columns
        assert sheet[f"{letter}1"].value.endswith("_DATE")
        assert sheet.column_dimensions[letter].width >= len("2026-07-01") + 2


def test_every_set2_date_is_yyyy_mm_dd_without_exception(settings):
    """Whatever shape the Set 1 timestamp takes, Set 2 dates are only ever YYYY-MM-DD."""
    import re
    from datetime import date
    strict = re.compile(r"\d{4}-\d{2}-\d{2}")
    shapes = [datetime(2026, 7, 1, 14, 32, 5), date(2026, 7, 2), "03/07/2026", "4/7/2026 09:05",
              "05-07-2026 14:32:05", "2026-07-06", "2026-7-7 08:00", "08/07/2026 2:32:05 PM",
              datetime(2026, 7, 9), "  10/07/2026  "]
    rows = [dict(WORKED_EXAMPLE, patient_id=str(n), timestamp=value) for n, value in enumerate(shapes)]
    for date_format in ("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"):
        records = read_set1(make_workbook(rows))
        result = convert_rows(records, dict(settings, set1_date_format=date_format), today=TODAY)
        workbook = load_workbook(write_set2(result, include_errors=True, now=datetime(2026, 10, 12, 9, 30),
                                            date_format=date_format))
        sheet = workbook["PHIN_SUBMISSION"]
        header = [cell.value for cell in sheet[1]]
        dates = [row[header.index(column)] for row in sheet.iter_rows(min_row=2, values_only=True)
                 for column in ("C_Q_COMPLETED_DATE", "C_Q_RECEIVED_DATE", "S_Q_COMPLETED_DATE", "S_Q_RECEIVED_DATE")]
        assert dates and all(value is None or strict.fullmatch(value) for value in dates), (date_format, dates)
        assert any(value for value in dates)
        summary = dict(workbook["SUMMARY"].iter_rows(values_only=True))
        for item in ("Earliest date", "Latest date", "Conversion date"):
            assert strict.fullmatch(summary[item]), (item, summary[item])


def test_read_set1_survives_wrong_sheet_size_in_file():
    import re, zipfile
    raw = make_workbook([WORKED_EXAMPLE]).getvalue()
    source, out = zipfile.ZipFile(BytesIO(raw)), BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1"', data)
            target.writestr(item, data)
    records = read_set1(BytesIO(out.getvalue()))
    assert records[0][1]["surgeon"] == WORKED_EXAMPLE["surgeon"]
    assert records[0][1]["S8"] == WORKED_EXAMPLE["S8"]


def test_read_set1_rejects_headers_without_responses():
    with pytest.raises(Set1Error, match="no responses"):
        read_set1(make_workbook([]))
