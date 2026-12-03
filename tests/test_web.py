"""The browser entry point (phin/web.py), run here in normal Python. Invented data only."""

import json
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from phin import web
from phin.convert import OUTPUT_COLUMNS
from tests.conftest import BASE_SETTINGS, TODAY
from tests.fixtures.make_fixtures import WORKED_EXAMPLE, make_workbook, sample_rows

SETTINGS = json.dumps(BASE_SETTINGS)


def run(rows, settings=SETTINGS, date_format="DD/MM/YYYY"):
    return json.loads(web.convert(make_workbook(rows).getvalue(), settings, date_format, TODAY.isoformat()))


def test_worked_example_matches_spec():
    result = run([WORKED_EXAMPLE])
    assert (result["rows_read"], result["exported"], result["errors"]) == (1, 1, 0)
    assert result["filename"] == f"PHIN_feedback_{TODAY.isoformat()}.xlsx"
    sheet = load_workbook(BytesIO(bytes(web.output())))["PHIN_SUBMISSION"]
    assert [c.value for c in sheet[1]] == list(OUTPUT_COLUMNS)
    row = dict(zip(OUTPUT_COLUMNS, [c.value for c in sheet[2]]))
    assert [row[f"C_Q{n}"] for n in range(1, 6)] == ["1", "1", "2", "3", "0"]
    assert row["C_Q_COMPLETED_DATE"] == "2026-07-01"


def test_include_errors_file_has_more_rows():
    result = run(sample_rows())
    clean = load_workbook(BytesIO(bytes(web.output(False))))["PHIN_SUBMISSION"].max_row
    everything = load_workbook(BytesIO(bytes(web.output(True))))["PHIN_SUBMISSION"].max_row
    assert result["includable"] > 0 and everything == clean + result["includable"]
    assert result["groups"] and result["issues"]


def test_same_ids_as_desktop_for_same_settings():
    run([WORKED_EXAMPLE])
    first = load_workbook(BytesIO(bytes(web.output())))["PHIN_SUBMISSION"]["AL2"].value
    run([WORKED_EXAMPLE])
    assert load_workbook(BytesIO(bytes(web.output())))["PHIN_SUBMISSION"]["AL2"].value == first


def test_missing_settings_gives_no_file():
    settings = dict(BASE_SETTINGS, provider_identifier="")
    result = run([WORKED_EXAMPLE], json.dumps(settings))
    assert result["missing"] and result["filename"] == ""
    assert web.output() == b""


def test_missing_columns_listed():
    wb = Workbook(); wb.active.append(["Timestamp", "Something else"]); buffer = BytesIO(); wb.save(buffer)
    result = json.loads(web.convert(buffer.getvalue(), SETTINGS, "DD/MM/YYYY"))
    assert "missing these required columns" in result["error"]
    assert result["found_headers"] == ["Timestamp", "Something else"]


def test_damaged_file():
    result = json.loads(web.convert(b"not really excel", SETTINGS, "DD/MM/YYYY"))
    assert "could not be opened" in result["error"]


def test_bad_date_format():
    assert "date format" in json.loads(web.convert(b"", SETTINGS, "nonsense"))["error"]


@pytest.mark.parametrize("text, message", [
    ("not json", "valid settings.json"),
    ("[1, 2]", "doesn't contain"),
    (json.dumps(dict(BASE_SETTINGS, id_secret="")), "no ID secret"),
])
def test_bad_settings_files(text, message):
    assert message in json.loads(web.check_settings(text))["error"]


def test_settings_summary_never_includes_secret():
    text = web.check_settings("﻿" + SETTINGS)
    summary = json.loads(text)
    assert summary == {"sites": 1, "surgeons": 1, "missing": [], "date_format": "DD/MM/YYYY"}
    assert BASE_SETTINGS["id_secret"] not in text


def test_written_comment_never_returned():
    comment = "I was offered something yesterday and wanted more time to decide about it"
    result = web.convert(make_workbook([dict(WORKED_EXAMPLE, S2=comment)]).getvalue(), SETTINGS, "DD/MM/YYYY")
    assert "offered something" not in result


def test_date_formats_list():
    assert [key for key, _ in json.loads(web.date_formats())] == ["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"]


def test_new_settings_has_fresh_secret_and_is_usable():
    first, second = web.new_settings(), web.new_settings()
    assert json.loads(first)["id_secret"] != json.loads(second)["id_secret"]
    summary = json.loads(web.check_settings(first))
    assert (summary["sites"], summary["surgeons"]) == (0, 0) and summary["missing"]


def test_settings_form_never_includes_secret():
    form = web.settings_form(SETTINGS)
    assert BASE_SETTINGS["id_secret"] not in form
    data = json.loads(form)
    assert data["sites"] and data["surgeons"] and data["fixed"] and data["q_completed"]


def _form_from(settings_text, **changes):
    data = json.loads(web.settings_form(settings_text))
    values = {key: value for key, _label, _req, value in data["fixed"]}
    values.update({f"q_completed_{key}": value for key, _label, value in data["q_completed"]})
    values["id_hash_length"] = data["id_hash_length"]
    values["set1_date_format"] = data["date_format"]
    for kind in ("site", "surgeon"):
        rows = data[kind + "s"]
        values[kind + "_name"] = [name for name, _ in rows]
        values[kind + "_value"] = [value for _, value in rows]
    values.update(changes)
    return json.dumps(values)


def test_save_form_round_trip_keeps_secret():
    form = _form_from(SETTINGS, site_name=["Example Clinic Leeds"], site_value=["PHIN-123"])
    saved = json.loads(web.save_form(form, SETTINGS))
    settings = json.loads(saved["settings"])
    assert settings["sites"] == {"Example Clinic Leeds": "PHIN-123"}
    assert settings["id_secret"] == BASE_SETTINGS["id_secret"]
    assert settings["surgeons"] == BASE_SETTINGS["surgeons"]


def test_save_form_reports_errors():
    form = _form_from(SETTINGS, surgeon_name=["Jordan Testwell"], surgeon_value=["12"], site_name=["Somewhere"], site_value=[""])
    errors = json.loads(web.save_form(form, SETTINGS))["errors"]
    assert any("7 digits" in e for e in errors) and any("needs a PHIN site ID" in e for e in errors)


def test_fresh_settings_can_be_filled_in_and_converted():
    fresh = web.new_settings()
    filled = dict(json.loads(fresh), **{k: v for k, v in BASE_SETTINGS.items() if k != "id_secret"})
    form = _form_from(json.dumps(filled))
    saved = json.loads(web.save_form(form, fresh))["settings"]
    assert json.loads(saved)["id_secret"] == json.loads(fresh)["id_secret"]
    assert run([WORKED_EXAMPLE], saved)["exported"] == 1
