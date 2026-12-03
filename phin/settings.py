"""Load and save config/settings.json (spec section 6)."""

import copy
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

from .convert import DATE_FORMATS, DEFAULT_DATE_FORMAT, normalise_location, normalise_name

if getattr(sys, "frozen", False):
    # Running as the packaged .exe: bundled files are unpacked to a temporary
    # folder, but settings must persist, so they live next to the .exe.
    RESOURCE_ROOT = Path(sys._MEIPASS)
    DATA_ROOT = Path(sys.executable).resolve().parent
else:
    RESOURCE_ROOT = DATA_ROOT = Path(__file__).resolve().parent.parent

PROJECT_ROOT = RESOURCE_ROOT  # templates, static files and the example settings
DEFAULT_PATH = DATA_ROOT / "config" / "settings.json"
EXAMPLE_PATH = RESOURCE_ROOT / "config" / "settings.example.json"

DEFAULTS = {
    "provider_identifier": "",
    "sites": {},
    "surgeons": {},
    "q_completed_codes": {"both": "", "consultant_only": "", "site_only": ""},
    "collection": "",
    "deleted_flag": "N",
    "test_submission_flag": "N",
    "version": "",
    "admincat": "",
    "s_q1_output": "",
    "unused_question_output": "",
    "id_prefix": "SC",
    "id_hash_length": 16,
    "set1_date_format": DEFAULT_DATE_FORMAT,
    "id_secret": "",
}

# (settings key, label, required before download)
FIXED_FIELDS = (
    ("provider_identifier", "PHIN_PROVIDER_IDENTIFIER", True),
    ("collection", "COLLECTION", False),
    ("deleted_flag", "DELETED_FLAG", False),
    ("test_submission_flag", "TEST_SUBMISSION_FLAG", False),
    ("version", "VERSION", False),
    ("admincat", "ADMINCAT", True),
    ("s_q1_output", "S_Q1 output", False),
    ("unused_question_output", "C_Q6–C_Q12 and S_Q9–S_Q12 output", False),
    ("id_prefix", "UNIQUE_FEEDBACK_ID prefix", False),
)

Q_COMPLETED_FIELDS = (
    ("both", "Both questionnaires answered"),
    ("consultant_only", "Consultant questionnaire only"),
    ("site_only", "Site questionnaire only"),
)

GMC_RE = re.compile(r"\d{7}")


class SettingsError(Exception):
    """settings.json exists but can't be used. The message is shown to the user."""


def _merge(data):
    merged = copy.deepcopy(DEFAULTS)
    merged.update(data)
    merged["q_completed_codes"] = {**DEFAULTS["q_completed_codes"], **(data.get("q_completed_codes") or {})}
    merged["sites"] = dict(merged.get("sites") or {})
    merged["surgeons"] = dict(merged.get("surgeons") or {})
    return merged


def load_settings(path=DEFAULT_PATH, example_path=EXAMPLE_PATH):
    """Load settings, creating the file from the example and generating
    the ID secret on first run."""
    path = Path(path)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError) as exc:
            raise SettingsError(
                f"The settings file {path} is damaged or not valid JSON, so the app can't use it. "
                "Replace it with a good copy (for example the settings.json you were given). "
                "Don't delete it unless you have a copy: it holds the ID secret.") from exc
        if not isinstance(data, dict):
            raise SettingsError(f"The settings file {path} doesn't contain settings. Replace it with a good copy.")
    elif Path(example_path).exists():
        data = json.loads(Path(example_path).read_text(encoding="utf-8"))
    else:
        data = {}
    settings = _merge(data)
    if not path.exists() or not settings["id_secret"]:
        if not settings["id_secret"]:
            settings["id_secret"] = secrets.token_hex(16)  # 32 characters
        save_settings(settings, path)
    return settings


def save_settings(settings, path=DEFAULT_PATH):
    """Write to a temporary file, then rename it over settings.json."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix="settings.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(settings, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def missing_required(settings):
    """Labels of settings that must be filled in before a download is allowed."""
    missing = [label for key, label, required in FIXED_FIELDS
               if required and not str(settings.get(key, "")).strip()]
    codes = settings.get("q_completed_codes", {})
    missing += [f"Q_COMPLETED code: {label}" for key, label in Q_COMPLETED_FIELDS
                if not str(codes.get(key, "")).strip()]
    return missing


def _table_rows(form, prefix):
    """(name, value) pairs from a settings table, minus deleted rows, plus filled-in add rows."""
    names = form.getlist(f"{prefix}_name")
    values = form.getlist(f"{prefix}_value")
    deleted = set(form.getlist(f"{prefix}_delete"))
    rows = [(name.strip(), value.strip())
            for index, (name, value) in enumerate(zip(names, values))
            if str(index) not in deleted]
    for new_name, new_value in zip(form.getlist(f"{prefix}_name_new"), form.getlist(f"{prefix}_value_new")):
        if new_name.strip() or new_value.strip():
            rows.append((new_name.strip(), new_value.strip()))
    return rows


def apply_form(form, current):
    """Build new settings from the settings page form.

    Returns (settings, site rows, surgeon rows, errors). Nothing is saved
    when errors is non-empty; the rows let the page redisplay what was typed.
    """
    new = copy.deepcopy(current)
    errors = []

    for key, _, _ in FIXED_FIELDS:
        new[key] = form.get(key, "").strip()
    new["q_completed_codes"] = {key: form.get(f"q_completed_{key}", "").strip()
                                for key, _ in Q_COMPLETED_FIELDS}

    date_format = form.get("set1_date_format", "").strip()
    if date_format in DATE_FORMATS:
        new["set1_date_format"] = date_format
    else:
        errors.append("Choose the date format used in the Set 1 export.")

    hash_length = form.get("id_hash_length", "").strip()
    if hash_length.isdigit() and 8 <= int(hash_length) <= 64:
        new["id_hash_length"] = int(hash_length)
    else:
        new["id_hash_length"] = hash_length
        errors.append("ID hash length must be a whole number from 8 to 64.")

    site_rows = _table_rows(form, "site")
    surgeon_rows = _table_rows(form, "surgeon")

    sites, seen = {}, set()
    for name, site_id in site_rows:
        if not name:
            errors.append(f"Site ID '{site_id}' has no location name.")
            continue
        if not site_id:
            errors.append(f"Location '{name}' needs a PHIN site ID.")
            continue
        if not normalise_location(name):
            errors.append(f"Location name '{name}' needs at least one letter or number.")
            continue
        if normalise_location(name) in seen:
            errors.append(f"Location '{name}' is listed more than once.")
            continue
        seen.add(normalise_location(name))
        sites[name] = site_id

    surgeons, seen = {}, set()
    for name, gmc in surgeon_rows:
        if not name:
            errors.append(f"GMC number '{gmc}' has no surgeon name.")
            continue
        if not GMC_RE.fullmatch(gmc):
            errors.append(f"GMC number for '{name}' must be exactly 7 digits (digits only, no 'C').")
            continue
        if normalise_name(name) in seen:
            errors.append(f"Surgeon '{name}' is listed more than once.")
            continue
        seen.add(normalise_name(name))
        surgeons[name] = gmc

    new["sites"] = sites
    new["surgeons"] = surgeons
    return new, site_rows, surgeon_rows, errors
