"""Read Set 1 and write Set 2 workbooks with openpyxl (spec sections 3 and 4)."""

import zipfile
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from . import APP_AUTHOR, APP_NAME, APP_VERSION
from .convert import OUTPUT_COLUMNS, format_set2_date
from .headers import CONVERSION_KEYS, match_headers

ISSUE_COLUMNS = ("Set 1 row", "Field", "Severity", "Problem", "Value found")
TEXT_FORMAT = "@"
IGNORE_NUMBER_AS_TEXT = b'<ignoredErrors><ignoredError sqref="A1:XFD1048576" numberStoredAsText="1"/></ignoredErrors>'


class Set1Error(Exception):
    """The upload can't be converted. The message is shown to the user."""


class MissingColumnsError(Set1Error):
    def __init__(self, missing, found):
        self.missing = missing
        self.found = found
        super().__init__("The file is missing these required columns: " + ", ".join(missing) + ".")


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def read_set1(stream):
    """Read the first worksheet of a Set 1 export.

    Returns a list of (Set 1 row number, {internal key: value}). Only the
    columns the converter needs are kept; free text, initials, procedure and
    the call-back answer are never read into memory.
    """
    try:
        workbook = load_workbook(stream, read_only=True, data_only=True)
    except Exception as exc:
        raise Set1Error("The file could not be opened as an Excel .xlsx workbook.") from exc
    try:
        if not workbook.worksheets:
            raise Set1Error("The workbook has no worksheets.")
        sheet = workbook.worksheets[0]
        # Some exporters record a wrong sheet size, which makes read-only
        # mode skip columns; work the size out from the data instead.
        sheet.reset_dimensions()
        rows = sheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if header_row is None or all(_blank(cell) for cell in header_row):
            raise Set1Error("The first worksheet has no header row.")
        headers = ["" if cell is None else str(cell) for cell in header_row]
        match = match_headers(headers)
        if match.missing:
            raise MissingColumnsError(match.missing, [h for h in headers if h.strip()])

        wanted = {key: index for key, index in match.columns.items() if key in CONVERSION_KEYS}
        records = []
        for row_number, row in enumerate(rows, start=2):
            if all(_blank(cell) for cell in row):
                continue
            records.append((row_number, {
                key: row[index] if index < len(row) else None for key, index in wanted.items()
            }))
        if not records:
            raise Set1Error("The first worksheet has the column headers but no responses below them.")
        return records
    finally:
        workbook.close()


def _append_text_row(sheet, values, number_format=None):
    sheet.append([None if value == "" else value for value in values])
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"  # never let a leading "=" become a formula
        if number_format:
            cell.number_format = number_format


def write_set2(result, include_errors=False, now=None, date_format=""):
    """Build the output workbook and return it as a BytesIO."""
    bold = Font(bold=True)
    workbook = Workbook()
    workbook.properties.creator = APP_AUTHOR
    workbook.properties.title = "PHIN patient feedback submission"
    workbook.properties.description = f"Made with {APP_NAME} {APP_VERSION}"

    submission = workbook.active
    submission.title = "PHIN_SUBMISSION"
    exported = result.exported_rows(include_errors)
    _append_text_row(submission, OUTPUT_COLUMNS, TEXT_FORMAT)
    for row in exported:
        _append_text_row(submission, (str(row.values[column]) for column in OUTPUT_COLUMNS), TEXT_FORMAT)
    for cell in submission[1]:
        cell.font = bold
    submission.freeze_panes = "A2"
    # Wide enough that values such as 2026-07-01 show in full instead of "2026-07-0".
    for index, column in enumerate(OUTPUT_COLUMNS, start=1):
        longest = max([len(column)] + [len(str(row.values[column])) for row in exported])
        submission.column_dimensions[get_column_letter(index)].width = min(longest + 2, 40)

    issues = workbook.create_sheet("ISSUES")
    _append_text_row(issues, ISSUE_COLUMNS)
    for issue in result.issues:
        _append_text_row(issues, (issue.row, issue.field, issue.severity, issue.problem, issue.value))
    for cell in issues[1]:
        cell.font = bold
    issues.freeze_panes = "A2"
    for letter, width in zip("ABCDE", (10, 20, 10, 70, 30)):
        issues.column_dimensions[letter].width = width

    summary = workbook.create_sheet("SUMMARY")
    # Dates are YYYY-MM-DD everywhere in Set 2, so the time gets its own row.
    conversion_date = format_set2_date(now) if now else ""
    conversion_time = now.strftime("%H:%M:%S") if now else ""
    for item in (
        ("Item", "Value"),
        ("Rows read", result.rows_read),
        ("Rows exported", len(exported)),
        ("Rows excluded", result.rows_read - len(exported)),
        ("Errors", result.error_count),
        ("Warnings", result.warning_count),
        ("Rows with errors included", "Yes" if include_errors else "No"),
        ("Set 1 date format", date_format),
        ("Earliest date", format_set2_date(result.first_date) if result.first_date else ""),
        ("Latest date", format_set2_date(result.last_date) if result.last_date else ""),
        ("Conversion date", conversion_date),
        ("Conversion time", conversion_time),
        ("App version", APP_VERSION),
        *((f"{severity}: dates", notice) for severity, notice in result.notices),
    ):
        _append_text_row(summary, item)
    for cell in summary[1]:
        cell.font = bold
    summary.column_dimensions["A"].width = 28
    summary.column_dimensions["B"].width = 60

    buffer = BytesIO()
    workbook.save(buffer)
    return BytesIO(_ignore_number_as_text(buffer.getvalue()))


def _ignore_number_as_text(xlsx):
    """Stop Excel flagging every cell with a green 'number stored as text' triangle.

    Every cell is text on purpose (spec 4.3). Excel's setting for this,
    <ignoredErrors>, isn't written by openpyxl, so it is added to each
    worksheet's XML here. These sheets have nothing that must come after it.
    """
    source = zipfile.ZipFile(BytesIO(xlsx))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet") and item.filename.endswith(".xml"):
                data = data.replace(b"</worksheet>", IGNORE_NUMBER_AS_TEXT + b"</worksheet>", 1)
            target.writestr(item, data)
    return out.getvalue()
