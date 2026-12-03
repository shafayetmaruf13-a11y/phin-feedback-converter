"""Set 1 header matching (spec section 3.1).

Headers in the real export contain line breaks, stray characters and, in
older exports, a "132" prefix on PATIENT ID, so columns are matched by rule
rather than by exact text.
"""

import re
import unicodedata
from dataclasses import dataclass

_QUOTES_RE = re.compile("[\"'`‘’“”]")

# (internal key, how to compare, normalised text). Checked in this order;
# each header is assigned to at most one key.
_RULES = (
    ("timestamp", "equals", "timestamp"),
    ("patient_id", "endswith", "patient id"),
    ("location", "contains", "clinic location"),
    ("free_text", "contains", "further feedback below"),
    ("procedure", "startswith", "procedure"),
    *((f"C{n}", "startswith", f"c{n}.") for n in range(1, 6)),
    *((f"S{n}", "startswith", f"s{n}.") for n in range(1, 9)),
    ("surgeon", "equals", "surgeon"),
    ("initials", "startswith", "patient init"),
    ("callback", "contains", "speak with a member"),
)
_S7_FALLBACK = "respect and dignity"

REQUIRED_KEYS = (
    "timestamp", "patient_id", "location", "surgeon",
    "C1", "C2", "C3", "C4", "C5",
    "S2", "S3", "S4", "S5", "S6", "S7", "S8",
)

# The only Set 1 columns the converter reads. Free text, procedure, initials,
# the call-back question and S1 are matched but never read from the file.
CONVERSION_KEYS = REQUIRED_KEYS

LABELS = {
    "timestamp": "Timestamp",
    "patient_id": "PATIENT ID",
    "location": "Clinic location",
    "surgeon": "Surgeon",
}


def label(key):
    """Human-readable name for an internal key, e.g. 'PATIENT ID' or 'C3'."""
    return LABELS.get(key, key)


def normalise_header(text):
    """Lower case, single spaces, no quote marks, trimmed."""
    if text is None:
        return ""
    text = unicodedata.normalize("NFKC", str(text)).replace("﻿", "")
    text = _QUOTES_RE.sub("", text.lower())
    return " ".join(text.split())


def _matches(header, how, text):
    if how == "equals":
        return header == text
    if how == "endswith":
        return header.endswith(text)
    if how == "startswith":
        return header.startswith(text)
    return text in header


@dataclass
class HeaderMatch:
    columns: dict  # internal key -> 0-based column index
    missing: list  # labels of required keys that were not found


def match_headers(headers):
    """Map internal keys to column positions in a Set 1 header row."""
    normalised = [normalise_header(h) for h in headers]
    columns = {}
    used = set()

    def find(how, text):
        for index, header in enumerate(normalised):
            if index not in used and header and _matches(header, how, text):
                return index
        return None

    for key, how, text in _RULES:
        index = find(how, text)
        if index is not None:
            columns[key] = index
            used.add(index)

    if "S7" not in columns:
        index = find("contains", _S7_FALLBACK)
        if index is not None:
            columns["S7"] = index
            used.add(index)

    missing = [label(key) for key in REQUIRED_KEYS if key not in columns]
    return HeaderMatch(columns=columns, missing=missing)
