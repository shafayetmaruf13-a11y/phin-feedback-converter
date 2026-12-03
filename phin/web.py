"""Entry points for the browser version (runs inside Pyodide).

Everything happens in memory in the user's browser: nothing is saved to
disk and nothing is sent anywhere. The page (web/app.js) calls these
functions and passes plain values; results come back as JSON text, and the
Excel files as bytes.
"""

import json
from datetime import date, datetime
from io import BytesIO

from . import APP_VERSION
from .convert import DATE_FORMATS, ERROR, convert_rows
from .excel_io import MissingColumnsError, Set1Error, read_set1, write_set2
from .settings import _merge, missing_required

ISSUES_SHOWN = 200

# The last conversion's files, kept only until the next conversion or until the page closes.
_outputs = {}


class WebSettingsError(ValueError):
    """The settings file can't be used; the message is shown on the page."""


def parse_settings(text):
    """Validated settings from the text of a settings.json file."""
    try:
        data = json.loads(text.lstrip("﻿"))
    except ValueError as exc:
        raise WebSettingsError("This isn't a valid settings.json file. Ask for a fresh copy.") from exc
    if not isinstance(data, dict) or "sites" not in data or "surgeons" not in data:
        raise WebSettingsError("This file doesn't contain PHIN converter settings. Ask for the right settings.json.")
    settings = _merge(data)
    if not str(settings.get("id_secret", "")).strip():
        raise WebSettingsError("This settings.json has no ID secret, so feedback IDs wouldn't match the clinic's. "
                               "Ask for the clinic's settings.json.")
    if settings["set1_date_format"] not in DATE_FORMATS:
        settings["set1_date_format"] = next(iter(DATE_FORMATS))
    return settings


def check_settings(text):
    """JSON summary of a settings file, or {"error": message}. Never includes the secret."""
    try:
        settings = parse_settings(text)
    except WebSettingsError as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps({
        "sites": len(settings["sites"]),
        "surgeons": len(settings["surgeons"]),
        "missing": missing_required(settings),
        "date_format": settings["set1_date_format"],
    })


def date_formats():
    """JSON list of [key, description] for the upload form."""
    return json.dumps([[key, description] for key, (description, *_rest) in DATE_FORMATS.items()])


def convert(xlsx_bytes, settings_text, date_format, today_iso=""):
    """Convert one Set 1 workbook. Returns JSON describing the result.

    On a problem with the file: {"error": message, "found_headers": [...]}.
    """
    _outputs.clear()
    if date_format not in DATE_FORMATS:
        return json.dumps({"error": "Choose the date format used in the file."})
    settings = parse_settings(settings_text)
    if hasattr(xlsx_bytes, "to_bytes"):  # a JavaScript Uint8Array passed in by Pyodide
        xlsx_bytes = xlsx_bytes.to_bytes()
    data = BytesIO(bytes(xlsx_bytes))
    try:
        records = read_set1(data)
    except MissingColumnsError as exc:
        return json.dumps({"error": str(exc), "found_headers": list(exc.found)})
    except Set1Error as exc:
        return json.dumps({"error": str(exc)})
    except Exception:  # damaged or not really an .xlsx
        return json.dumps({"error": "This file could not be opened as an Excel .xlsx workbook. "
                                    "Save the export as .xlsx and try again."})
    finally:
        data.close()

    today = date.fromisoformat(today_iso) if today_iso else date.today()
    missing = missing_required(settings)
    result = convert_rows(records, {**settings, "set1_date_format": date_format}, today=today)
    del records

    filename = f"PHIN_feedback_{today.isoformat()}.xlsx"
    if not missing:
        now = datetime.now()
        _outputs["clean"] = write_set2(result, include_errors=False, now=now, date_format=date_format).getvalue()
        _outputs["all"] = write_set2(result, include_errors=True, now=now, date_format=date_format).getvalue()
        _outputs["filename"] = filename

    exported = len(result.exported_rows())
    return json.dumps({
        "rows_read": result.rows_read,
        "exported": exported,
        "excluded": result.rows_read - exported,
        "errors": result.error_count,
        "warnings": result.warning_count,
        "includable": len(result.exported_rows(include_errors=True)) - exported,
        "issues": [[i.row, i.field, i.severity == ERROR, i.problem] for i in result.issues[:ISSUES_SHOWN]],
        "more_issues": max(0, len(result.issues) - ISSUES_SHOWN),
        "groups": [[severity == ERROR, field, group, count] for severity, field, group, count in result.issue_groups()],
        "notices": [[severity == ERROR, message] for severity, message in result.notices],
        "first_date": result.first_date.strftime("%d %b %Y") if result.first_date else "",
        "last_date": result.last_date.strftime("%d %b %Y") if result.last_date else "",
        "missing": missing,
        "filename": filename if not missing else "",
        "date_format": date_format,
        "version": APP_VERSION,
    })


def output(include_errors=False):
    """Bytes of the last conversion's Set 2 file (with or without error rows)."""
    return _outputs.get("all" if include_errors else "clean", b"")


def clear():
    """Forget the last conversion's files."""
    _outputs.clear()
