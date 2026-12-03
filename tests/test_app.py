import json
import os
import time
from datetime import datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app import create_app, purge_expired
from phin import settings as settings_store
from tests.conftest import BASE_SETTINGS, TODAY
from tests.fixtures.make_fixtures import DEFAULT_HEADERS, WORKED_EXAMPLE, make_workbook, sample_rows


@pytest.fixture
def settings_path(tmp_path):
    path = tmp_path / "settings.json"
    settings_store.save_settings(dict(BASE_SETTINGS), path)
    return path


@pytest.fixture
def app(tmp_path, settings_path):
    return create_app({
        "TESTING": True,
        "SETTINGS_PATH": settings_path,
        "OUTPUT_DIR": tmp_path / "out",
        "TODAY": TODAY,
    })


@pytest.fixture
def client(app):
    return app.test_client()


def upload(client, buffer, filename="export.xlsx", **fields):
    return client.post("/convert", data={"file": (buffer, filename), **fields}, content_type="multipart/form-data")


def token_from(page):
    marker = "/download/"
    start = page.index(marker) + len(marker)
    return page[start:start + 32]


# ---------------------------------------------------------------------- pages

def test_index_page(client):
    response = client.get("/")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert 'type="file"' in page and 'accept=".xlsx' in page
    assert "Settings incomplete" not in page


def test_index_warns_when_settings_missing(client, settings_path):
    data = json.loads(settings_path.read_text())
    data["admincat"] = ""
    settings_path.write_text(json.dumps(data))
    page = client.get("/").get_data(as_text=True)
    assert "Settings incomplete" in page
    assert "ADMINCAT" in page
    assert 'href="/settings"' in page


def test_optional_fixed_values_can_be_empty(client, settings_path):
    data = json.loads(settings_path.read_text())
    data["version"] = ""
    data["test_submission_flag"] = ""
    data["collection"] = ""
    data["deleted_flag"] = ""
    settings_path.write_text(json.dumps(data))
    assert "Settings incomplete" not in client.get("/").get_data(as_text=True)
    page = upload(client, make_workbook([WORKED_EXAMPLE])).get_data(as_text=True)
    assert "No Excel file was made" not in page
    workbook = load_workbook(BytesIO(client.get(f"/download/{token_from(page)}").data))
    header = [c.value for c in workbook["PHIN_SUBMISSION"][1]]
    row = [c.value for c in workbook["PHIN_SUBMISSION"][2]]
    assert row[header.index("VERSION")] is None
    assert row[header.index("TEST_SUBMISSION_FLAG")] is None
    assert row[header.index("COLLECTION")] is None
    assert row[header.index("DELETED_FLAG")] is None
    assert header.index("COLLECTION") == 32  # column AG


# ------------------------------------------------------------- upload checks

@pytest.mark.parametrize("filename", ["export.csv", "export.xls", "export.txt", "export"])
def test_non_xlsx_upload_rejected(client, filename):
    response = upload(client, BytesIO(b"a,b,c"), filename)
    assert response.status_code == 400
    assert "Only Excel .xlsx files can be converted" in response.get_data(as_text=True)


def test_corrupt_xlsx_rejected(client):
    response = upload(client, BytesIO(b"not really excel"), "export.xlsx")
    assert response.status_code == 400
    assert "could not be opened as an Excel .xlsx workbook" in response.get_data(as_text=True)


def test_no_file_chosen(client):
    response = client.post("/convert", data={}, content_type="multipart/form-data")
    assert response.status_code == 400
    assert "Please choose a file" in response.get_data(as_text=True)


def test_missing_columns_listed_with_found_headers(client):
    columns = [key for key in DEFAULT_HEADERS if key not in ("surgeon", "timestamp")]
    response = upload(client, make_workbook([WORKED_EXAMPLE], columns=columns))
    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "missing these required columns: Timestamp, Surgeon" in page
    assert "132PATIENT ID" in page


def test_file_too_large(tmp_path, settings_path):
    small = create_app({"TESTING": True, "SETTINGS_PATH": settings_path, "OUTPUT_DIR": tmp_path / "out",
                        "MAX_CONTENT_LENGTH": 1024})
    response = upload(small.test_client(), BytesIO(b"x" * 4096))
    assert response.status_code == 413
    assert "larger than 10 MB" in response.get_data(as_text=True)


# --------------------------------------------------------- convert + download

def test_full_conversion_and_download(client, tmp_path):
    response = upload(client, make_workbook(sample_rows()))
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Errors found" in page
    assert "Include rows with errors (not recommended)" in page
    assert "Duplicate response" in page
    for private in ("12345", "QZ", "Invented comment"):
        assert private not in page

    token = token_from(page)
    download = client.get(f"/download/{token}")
    assert download.status_code == 200
    assert "PHIN_feedback_2026-10-12.xlsx" in download.headers["Content-Disposition"]
    workbook = load_workbook(BytesIO(download.data))
    assert workbook.sheetnames == ["PHIN_SUBMISSION", "ISSUES", "SUMMARY"]
    assert workbook["PHIN_SUBMISSION"].max_row == 5

    # Deleted after download
    assert client.get(f"/download/{token}").status_code == 404
    assert not (tmp_path / "out" / token).exists()


def test_download_with_errors_included(client):
    page = upload(client, make_workbook(sample_rows())).get_data(as_text=True)
    download = client.get(f"/download/{token_from(page)}?include_errors=1")
    assert load_workbook(BytesIO(download.data))["PHIN_SUBMISSION"].max_row == 9


def test_clean_file_shows_success(client):
    page = upload(client, make_workbook([WORKED_EXAMPLE])).get_data(as_text=True)
    assert "Success" in page
    assert "No issues found" in page
    assert "Include rows with errors" not in page


def test_download_blocked_when_settings_missing(client, settings_path, tmp_path):
    data = json.loads(settings_path.read_text())
    data["provider_identifier"] = ""
    data["q_completed_codes"]["site_only"] = ""
    settings_path.write_text(json.dumps(data))
    page = upload(client, make_workbook([WORKED_EXAMPLE])).get_data(as_text=True)
    assert "No Excel file was made" in page
    assert str(settings_path) in page
    assert "PHIN_PROVIDER_IDENTIFIER" in page
    assert "Site questionnaire only" in page
    assert "/download/" not in page
    assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())


def test_issue_list_capped_at_200(client):
    rows = [dict(WORKED_EXAMPLE, patient_id=str(n), surgeon="Nobody Known") for n in range(250)]
    page = upload(client, make_workbook(rows)).get_data(as_text=True)
    assert page.count("not in Settings") == 200 + 1  # 200 rows plus one grouped line
    assert "<td>250</td>" in page
    assert "50 more are listed in the ISSUES sheet" in page


@pytest.mark.parametrize("token", ["0" * 32, "../../etc/passwd", "ABCDEF" * 6, "short"])
def test_unknown_or_bad_token_404(client, token):
    assert client.get(f"/download/{token}").status_code == 404


def test_purge_expired_outputs(tmp_path):
    out = tmp_path / "out"
    (out / "old").mkdir(parents=True)
    (out / "new").mkdir()
    old_time = time.time() - 31 * 60
    os.utime(out / "old", (old_time, old_time))
    purge_expired(out)
    assert not (out / "old").exists()
    assert (out / "new").exists()


# ------------------------------------------------------------------- settings

def settings_form(**overrides):
    form = {
        "provider_identifier": "P0001", "collection": "COL1", "deleted_flag": "N",
        "test_submission_flag": "N", "version": "V1", "admincat": "PP",
        "s_q1_output": "", "unused_question_output": "", "id_prefix": "SC", "id_hash_length": "16",
        "set1_date_format": "DD/MM/YYYY",
        "q_completed_both": "1", "q_completed_consultant_only": "2", "q_completed_site_only": "3",
        "site_name": ["Example Clinic Cardiff"], "site_value": ["S0001"],
        "surgeon_name": ["Jordan Testwell"], "surgeon_value": ["7000001"],
    }
    form.update(overrides)
    return form


def test_settings_page_hides_secret(client):
    page = client.get("/settings").get_data(as_text=True)
    assert "Jordan Testwell" in page and "7000001" in page
    assert BASE_SETTINGS["id_secret"] not in page


def test_settings_save(client, settings_path):
    response = client.post("/settings", data=settings_form(
        version="V2",
        site_name_new="Example Clinic Swansea", site_value_new="S0002",
        surgeon_name_new="Ms Invented Surgeon", surgeon_value_new="1234567",
    ), follow_redirects=True)
    assert response.status_code == 200
    assert "Settings saved" in response.get_data(as_text=True)
    saved = json.loads(settings_path.read_text())
    assert saved["version"] == "V2"
    assert saved["sites"] == {"Example Clinic Cardiff": "S0001", "Example Clinic Swansea": "S0002"}
    assert saved["surgeons"]["Ms Invented Surgeon"] == "1234567"
    assert saved["id_secret"] == BASE_SETTINGS["id_secret"]
    assert saved["id_hash_length"] == 16


def test_settings_delete_rows(client, settings_path):
    client.post("/settings", data=settings_form(site_delete="0", surgeon_delete="0"))
    saved = json.loads(settings_path.read_text())
    assert saved["sites"] == {}
    assert saved["surgeons"] == {}


@pytest.mark.parametrize("gmc", ["123456", "12345678", "C1234567", "abcdefg", ""])
def test_settings_rejects_bad_gmc(client, settings_path, gmc):
    before = settings_path.read_text()
    response = client.post("/settings", data=settings_form(surgeon_name_new="Dr New Person", surgeon_value_new=gmc))
    assert response.status_code == 400
    assert "must be exactly 7 digits" in response.get_data(as_text=True)
    assert settings_path.read_text() == before


def test_settings_rejects_duplicate_surgeon(client):
    response = client.post("/settings", data=settings_form(surgeon_name_new="Mr. Jordan Testwell", surgeon_value_new="1111111"))
    assert response.status_code == 400
    assert "listed more than once" in response.get_data(as_text=True)


def test_settings_rejects_bad_hash_length(client):
    response = client.post("/settings", data=settings_form(id_hash_length="4"))
    assert response.status_code == 400


def test_first_run_creates_settings_with_secret(tmp_path):
    path = tmp_path / "config" / "settings.json"
    loaded = settings_store.load_settings(path)
    assert path.exists()
    assert len(loaded["id_secret"]) == 32
    assert loaded["id_prefix"] == "SC"
    assert loaded["surgeons"] == {"Jordan Testwell": "7000001"}
    assert settings_store.load_settings(path)["id_secret"] == loaded["id_secret"]
    assert not list(path.parent.glob("*.tmp"))


def test_settings_rejects_site_without_id(client, settings_path):
    before = settings_path.read_text()
    response = client.post("/settings", data=settings_form(site_name_new="Invented Clinic", site_value_new=""))
    assert "needs a PHIN site ID" in response.get_data(as_text=True)
    assert settings_path.read_text() == before


def test_settings_adds_many_sites_and_surgeons_at_once(client, settings_path):
    client.post("/settings", data=settings_form(
        site_name_new=["Clinic A", "", "Clinic B", "Clinic C"],
        site_value_new=["S0010", "", "S0011", "S0012"],
        surgeon_name_new=["Surgeon One", "Surgeon Two", "", ""],
        surgeon_value_new=["1000001", "1000002", "", ""],
    ))
    saved = json.loads(settings_path.read_text())
    assert list(saved["sites"]) == ["Example Clinic Cardiff", "Clinic A", "Clinic B", "Clinic C"]
    assert saved["surgeons"] == {"Jordan Testwell": "7000001", "Surgeon One": "1000001", "Surgeon Two": "1000002"}


def test_settings_page_shows_five_blank_rows(client):
    page = client.get("/settings").get_data(as_text=True)
    assert page.count('name="site_name_new"') == 5
    assert page.count('name="surgeon_name_new"') == 5


def test_more_blank_rows_keeps_typing_and_does_not_save(client, settings_path):
    before = settings_path.read_text()
    response = client.post("/settings", data=settings_form(
        action="more_rows", blank_rows="5", version="TYPED",
        site_name_new=["Typed Clinic"], site_value_new=["S0099"],
    ))
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert settings_path.read_text() == before
    assert "not saved until you press Save settings" in page
    assert 'value="Typed Clinic"' in page and 'value="TYPED"' in page
    assert page.count('name="site_name_new"') == 10
    assert page.count('name="surgeon_name_new"') == 10


def test_settings_date_format_saved(client, settings_path):
    client.post("/settings", data=settings_form(set1_date_format="MM/DD/YYYY"))
    assert json.loads(settings_path.read_text())["set1_date_format"] == "MM/DD/YYYY"
    page = client.get("/").get_data(as_text=True)
    assert 'value="MM/DD/YYYY" checked' in page


def test_settings_rejects_unknown_date_format(client, settings_path):
    before = settings_path.read_text()
    response = client.post("/settings", data=settings_form(set1_date_format="DD.MM.YY"))
    assert response.status_code == 400
    assert settings_path.read_text() == before


def test_settings_page_shows_date_format_choices(client):
    page = client.get("/settings").get_data(as_text=True)
    for key in ("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"):
        assert f'value="{key}"' in page
    assert 'value="DD/MM/YYYY" checked' in page


def test_results_page_states_date_format(client):
    page = upload(client, make_workbook([WORKED_EXAMPLE])).get_data(as_text=True)
    assert "Timestamps read as <strong>DD/MM/YYYY</strong>" in page


def test_upload_page_offers_date_formats_with_settings_default(client):
    page = client.get("/").get_data(as_text=True)
    for key in ("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"):
        assert f'name="date_format" value="{key}"' in page
    assert 'value="DD/MM/YYYY" checked' in page
    assert page.count(" checked") == 1


def test_date_format_chosen_on_upload_is_used(client, settings_path):
    rows = [dict(WORKED_EXAMPLE, timestamp="07/01/2026 14:32:05")]
    page = upload(client, make_workbook(rows), date_format="MM/DD/YYYY").get_data(as_text=True)
    assert "Success" in page
    assert "Timestamps read as <strong>MM/DD/YYYY</strong>" in page
    download = client.get(f"/download/{token_from(page)}")
    workbook = load_workbook(BytesIO(download.data))
    assert workbook["PHIN_SUBMISSION"]["E2"].value == "2026-07-01"
    summary = dict(workbook["SUMMARY"].iter_rows(values_only=True))
    assert summary["Set 1 date format"] == "MM/DD/YYYY"
    # The choice applies to this upload only; the saved default is unchanged.
    assert json.loads(settings_path.read_text())["set1_date_format"] == "DD/MM/YYYY"


def test_wrong_date_format_choice_gives_errors(client):
    page = upload(client, make_workbook([WORKED_EXAMPLE]), date_format="YYYY-MM-DD").get_data(as_text=True)
    assert "does not match the declared date format YYYY-MM-DD" in page


def test_invalid_date_format_rejected(client):
    response = upload(client, make_workbook([WORKED_EXAMPLE]), date_format="DD.MM.YY")
    assert response.status_code == 400
    assert "Choose the date format used in the file" in response.get_data(as_text=True)


def test_date_format_choice_kept_after_upload_error(client):
    page = upload(client, BytesIO(b"x"), "export.csv", date_format="YYYY-MM-DD").get_data(as_text=True)
    assert 'value="YYYY-MM-DD" checked' in page


# ------------------------------------------------------------ robustness

def test_dates_mixed_cells_swapped_back(client):
    # A month-first export opened in UK Excel: 7/11 became a date cell 7 Nov,
    # 7/13 stayed text.
    rows = [dict(WORKED_EXAMPLE, patient_id="1", timestamp=datetime(2026, 11, 7, 9, 0)),
            dict(WORKED_EXAMPLE, patient_id="2", timestamp="7/13/2026 10:00:00")]
    page = upload(client, make_workbook(rows), date_format="MM/DD/YYYY").get_data(as_text=True)
    assert "swapped back" in page
    assert "11 Jul 2026 to 13 Jul 2026" in page
    workbook = load_workbook(BytesIO(client.get(f"/download/{token_from(page)}").data))
    dates = sorted(r[4] for r in workbook["PHIN_SUBMISSION"].iter_rows(min_row=2, values_only=True))
    assert dates == ["2026-07-11", "2026-07-13"]
    summary = {k: v for k, v in workbook["SUMMARY"].iter_rows(values_only=True) if not k.endswith(": dates")}
    assert summary["Earliest date"] == "2026-07-11"
    assert summary["Latest date"] == "2026-07-13"


def test_wrong_date_format_is_pointed_out(client):
    rows = [dict(WORKED_EXAMPLE, patient_id="2", timestamp="7/13/2026 10:00:00")]
    page = upload(client, make_workbook(rows), date_format="DD/MM/YYYY").get_data(as_text=True)
    assert "probably written MM/DD/YYYY" in page


def test_used_download_shows_friendly_page(client):
    page = upload(client, make_workbook([WORKED_EXAMPLE])).get_data(as_text=True)
    token = token_from(page)
    assert client.get(f"/download/{token}").status_code == 200
    again = client.get(f"/download/{token}")
    assert again.status_code == 404
    assert "already been downloaded or has expired" in again.get_data(as_text=True)


def test_foreign_host_rejected(client):
    assert client.get("/", headers={"Host": "evil.example:5000"}).status_code == 400
    assert client.get("/", headers={"Host": "127.0.0.1:5000"}).status_code == 200


def test_cross_site_post_blocked(client, settings_path):
    before = settings_path.read_text()
    response = client.post("/settings", data={"provider_identifier": "HACKED"},
                           headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert settings_path.read_text() == before
    page = upload(client, make_workbook([WORKED_EXAMPLE]), date_format="DD/MM/YYYY")
    assert page.status_code == 200  # no Origin header: allowed
    same = client.post("/convert", data={"file": (make_workbook([WORKED_EXAMPLE]), "e.xlsx"), "date_format": "DD/MM/YYYY"},
                       content_type="multipart/form-data", headers={"Origin": "http://localhost"})
    assert same.status_code == 200


def test_damaged_settings_file_explained(client, settings_path):
    settings_path.write_text("{ not json", encoding="utf-8")
    response = client.get("/")
    assert response.status_code == 500
    page = response.get_data(as_text=True)
    assert "damaged or not valid JSON" in page
    assert settings_path.read_text(encoding="utf-8") == "{ not json"  # left alone


def test_settings_file_with_bom_loads(client, settings_path):
    settings_path.write_bytes(b"\xef\xbb\xbf" + settings_path.read_bytes())
    assert client.get("/").status_code == 200
