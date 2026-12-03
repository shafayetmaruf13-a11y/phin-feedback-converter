"""Row conversion and validation (spec section 5).

Input records are (Set 1 row number, {internal key: cell value}) pairs as
produced by excel_io.read_set1. Nothing here touches files or the web layer.
"""

import calendar
import difflib
import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime

from . import codes
from .headers import label

OUTPUT_COLUMNS = (
    "PHIN_PROVIDER_IDENTIFIER",
    "PHIN_SITE_IDENTIFIER",
    "CONSULT",
    "Q_COMPLETED",
    "C_Q_COMPLETED_DATE",
    "C_Q_RECEIVED_DATE",
    *(f"C_Q{n}" for n in range(1, 13)),
    "S_Q_COMPLETED_DATE",
    "S_Q_RECEIVED_DATE",
    *(f"S_Q{n}" for n in range(1, 13)),
    "COLLECTION",
    "DELETED_FLAG",
    "TEST_SUBMISSION_FLAG",
    "VERSION",
    "ADMINCAT",
    "UNIQUE_FEEDBACK_ID",
)

DATE_COLUMNS = ("C_Q_COMPLETED_DATE", "C_Q_RECEIVED_DATE", "S_Q_COMPLETED_DATE", "S_Q_RECEIVED_DATE")

# Set 2 column -> settings key (section 5.1)
FIXED_COLUMNS = {
    "PHIN_PROVIDER_IDENTIFIER": "provider_identifier",
    "COLLECTION": "collection",
    "DELETED_FLAG": "deleted_flag",
    "TEST_SUBMISSION_FLAG": "test_submission_flag",
    "VERSION": "version",
    "ADMINCAT": "admincat",
}

ERROR = "Error"
WARNING = "Warning"

OLD_DATE_MONTHS = 18
# Unmatched answers longer than this are treated as written comments and
# never copied into the output (the longest PHIN option is 29 characters).
COMMENT_LENGTH = 40
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "professor"}
GMC_RE = re.compile(r"\d{7}")
# Every date in Set 2 is written exactly like this, with no exceptions: 2026-07-01.
SET2_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
CONSULT_RE = re.compile(r"C\d{7}")

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_TIME = r"(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:\s?[AaPp]\.?[Mm]\.?)?)?"

# The declared format of text timestamps in Set 1 (settings.set1_date_format).
# Each entry: (description, pattern, group numbers of day, month, year).
# A time of HH:MM or HH:MM:SS may follow the date and is dropped.
DATE_FORMATS = {
    "DD/MM/YYYY": ("Day first (UK), e.g. 01/07/2026 14:32:05. Also accepts 01-07-2026 and 2026-07-01.",
                   re.compile(r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})" + _TIME), (1, 3, 4)),
    "MM/DD/YYYY": ("Month first (US), e.g. 07/01/2026 14:32:05. Also accepts 07-01-2026 and 2026-07-01.",
                   re.compile(r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})" + _TIME), (3, 1, 4)),
    "YYYY-MM-DD": ("Year first (ISO), e.g. 2026-07-01 14:32:05.",
                   re.compile(r"(\d{4})(-)(\d{1,2})-(\d{1,2})" + _TIME), (4, 3, 1)),
}
DEFAULT_DATE_FORMAT = "DD/MM/YYYY"


@dataclass
class Issue:
    row: int
    field: str
    severity: str
    problem: str
    value: str = ""
    # Wording used to group similar problems on the results page; defaults
    # to problem. Row-specific details (such as the exact date) are left out.
    group: str = ""

    def __post_init__(self):
        self.group = self.group or self.problem


@dataclass
class ConvertedRow:
    row_number: int
    values: dict
    has_error: bool = False
    # Empty responses, blank Patient IDs and duplicates are never exported,
    # even when the user chooses to include rows with errors.
    always_excluded: bool = False


@dataclass
class ConversionResult:
    rows_read: int
    rows: list
    issues: list
    notices: list = field(default_factory=list)  # (ERROR or WARNING, message) about how dates were read
    first_date: date = None
    last_date: date = None

    def issue_groups(self):
        """[(severity, field, group wording, row count)], errors first, most rows first."""
        counts = Counter((issue.severity, issue.field, issue.group) for issue in self.issues)
        return sorted(((s, f, g, n) for (s, f, g), n in counts.items()),
                      key=lambda item: (item[0] != ERROR, -item[3], item[1], item[2]))

    def exported_rows(self, include_errors=False):
        return [
            row for row in self.rows
            if not row.always_excluded and (include_errors or not row.has_error)
        ]

    @property
    def error_count(self):
        return sum(1 for issue in self.issues if issue.severity == ERROR)

    @property
    def warning_count(self):
        return sum(1 for issue in self.issues if issue.severity == WARNING)


# ---------------------------------------------------------------- text helpers

def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return unicodedata.normalize("NFKC", str(value))


def normalise_answer(value):
    """Lower case, straight quotes, single spaces, no trailing comma or full stop."""
    text = " ".join(_text(value).translate(_QUOTES).lower().split())
    return text.rstrip(",.").rstrip()


def normalise_location(value):
    """'Example Clinic - Edinburgh.' -> 'example clinic edinburgh'."""
    text = _text(value).translate(_QUOTES).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def find_site(sites, location):
    """Settings name (normalised) that a Set 1 location refers to, or None.

    An exact match wins. Otherwise a Settings name that appears as whole
    words inside the location counts, so 'Example Clinic Edinburgh' finds
    'Edinburgh'. If several names appear, the longest is used only when it
    contains all the others; anything else is ambiguous and gives None.
    """
    key = normalise_location(location)
    if key in sites:
        return key
    padded = f" {key} "
    hits = sorted((name for name in sites if name and f" {name} " in padded), key=len, reverse=True)
    if hits and all(f" {other} " in f" {hits[0]} " for other in hits[1:]):
        return hits[0]
    return None


def closest_name(candidates, wanted, cutoff=0.8):
    """Original-spelling candidate most like wanted (both compared normalised), or None.

    Compares against every run of words in wanted with the same length as the
    candidate, so a typo inside 'Example Clinic Edinbrugh' is still found.
    """
    best, best_score = None, cutoff
    words = wanted.split()
    for normalised, original in candidates.items():
        size = len(normalised.split()) or 1
        pieces = {" ".join(words[i:i + size]) for i in range(max(len(words) - size + 1, 1))}
        score = max(difflib.SequenceMatcher(None, normalised, piece).ratio() for piece in pieces)
        if score >= best_score:
            best, best_score = original, score
    return best


def normalise_name(value):
    """'Mr. Jordan  Testwell' -> 'jordan testwell'."""
    tokens = _text(value).translate(_QUOTES).lower().split()
    while tokens and tokens[0].rstrip(".") in TITLES:
        tokens.pop(0)
    return " ".join(re.sub(r"[^\w\s]", "", " ".join(tokens)).split())


def answer_code(table, value):
    """PHIN code for an answer: BLANK_CODE if blank, None if not an option."""
    answer = normalise_answer(value)
    if not answer:
        return codes.BLANK_CODE
    return table.get(answer)


# --------------------------------------------------------------- date helpers

def parse_timestamp(value, date_format=DEFAULT_DATE_FORMAT):
    """Return the date part of a timestamp cell, or None if it can't be read.

    Excel date cells are always accepted. Text must match the declared
    date_format (a DATE_FORMATS key), or be year first (2026-07-01), which
    can't be misread; nothing else is guessed. Runs of spaces or tabs count
    as one space.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = " ".join(_text(value).split())
    for name in dict.fromkeys((date_format, "YYYY-MM-DD")):
        _, pattern, (day_at, month_at, year_at) = DATE_FORMATS[name]
        match = pattern.fullmatch(text)
        if match:
            break
    else:
        return None
    day, month, year = int(match[day_at]), int(match[month_at]), int(match[year_at])
    hour, minute, second = (int(part) if part else 0 for part in (match[5], match[6], match[7]))
    try:
        return datetime(year, month, day, hour, minute, second).date()
    except ValueError:
        return None


def format_set2_date(day):
    """The only way a date is written into Set 2: YYYY-MM-DD with hyphens."""
    return f"{day.year:04d}-{day.month:02d}-{day.day:02d}"


def swap_day_month(day):
    """Undo Excel reading a month-first date as day-first: 2026-11-07 -> 2026-07-11.

    Returns None if the day is over 12, as it can't have been a month.
    """
    if day.day > 12:
        return None
    return date(day.year, day.day, day.month)


def check_timestamps(records, date_format):
    """Look at the whole Timestamp column before converting.

    Returns (swap_excel_dates, notices), notices being (severity, message).

    The tell-tale sign of a month-first export opened in day-first Excel is a
    column of real date cells (the dates Excel could read day first, with day
    and month swapped) plus slash or dash text dates whose second number is
    over 12 (the ones it couldn't, such as 7/13/2026), and no other kind of
    text date. Only then, and only when the person declared MM/DD/YYYY, are
    the date cells swapped back. Any other mix is left exactly as it is, with
    a warning. If text dates don't match the declared format but do all match
    another one, say so.
    """
    values = [record.get("timestamp") for _, record in records]
    cells = sum(1 for value in values if isinstance(value, (datetime, date)))
    texts = [" ".join(_text(value).split()) for value in values
             if not isinstance(value, (datetime, date)) and _text(value).strip()]
    slash_pattern = DATE_FORMATS["DD/MM/YYYY"][1]
    second_numbers = [int(match[3]) for match in map(slash_pattern.fullmatch, texts) if match]
    excel_signature = bool(cells and texts and len(second_numbers) == len(texts)
                           and all(number > 12 for number in second_numbers))
    notices = []
    swap = excel_signature and date_format == "MM/DD/YYYY"
    if cells and texts and not swap:
        notices.append((WARNING,
            f"This file mixes text dates with {cells} Excel date cell{'s' if cells != 1 else ''}. The date cells were "
            "used exactly as stored. If the file was opened and saved in Excel, check the date range below."))
    if swap:
        notices.append((WARNING,
            f"This file mixes text dates with {cells} Excel date cell{'s' if cells != 1 else ''}. That happens when "
            "a month-first export is opened in Excel set to UK dates: Excel swaps day and month in every date it "
            f"can. Those {cells} date cell{'s were' if cells != 1 else ' was'} swapped back to month first, as you "
            "declared MM/DD/YYYY. Check the date range below looks right."))
    failing = [text for text in texts if parse_timestamp(text, date_format) is None]
    if failing:
        for other in DATE_FORMATS:
            if other != date_format and all(parse_timestamp(text, other) for text in failing):
                notices.append((ERROR,
                    f"{len(failing)} text date{'s' if len(failing) != 1 else ''} don't match {date_format} but "
                    f"do match {other}. This file is probably written {other}, so the dates in this download are "
                    f"probably wrong. Convert it again and choose {other}."))
                break
    return swap, notices


def timestamp_text(value):
    """The original timestamp as text, used in UNIQUE_FEEDBACK_ID."""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return _text(value).strip()


def months_before(day, months):
    total = day.year * 12 + (day.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def make_unique_id(secret, patient_id, ts_text, prefix, hash_length=16):
    raw = f"{secret}|{patient_id}|{ts_text}"
    return prefix + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:hash_length].upper()


# ------------------------------------------------------------------ conversion

class _Context:
    """Settings prepared once per conversion."""

    def __init__(self, settings, today):
        self.settings = settings
        self.today = today
        self.oldest = months_before(today, OLD_DATE_MONTHS)
        self.sites = {normalise_location(k): _text(v).strip() for k, v in settings.get("sites", {}).items()}
        self.site_names = {normalise_location(k): " ".join(_text(k).split()) for k in settings.get("sites", {})}
        self.surgeons = {normalise_name(k): _text(v).strip() for k, v in settings.get("surgeons", {}).items()}
        self.surgeon_names = {normalise_name(k): " ".join(_text(k).split()) for k in settings.get("surgeons", {})}
        self.q_codes = settings.get("q_completed_codes", {})
        self.hash_length = int(settings.get("id_hash_length", 16) or 16)
        self.date_format = settings.get("set1_date_format") or DEFAULT_DATE_FORMAT
        if self.date_format not in DATE_FORMATS:
            raise ValueError(f"Unknown Set 1 date format {self.date_format!r}")
        self.swap_excel_dates = False


def _convert_row(row_number, record, ctx):
    settings = ctx.settings
    values = {column: "" for column in OUTPUT_COLUMNS}
    issues = []
    always_excluded = False

    def flag(key, severity, problem, value=None, group=""):
        issues.append(Issue(row_number, label(key), severity, problem, _text(value).strip(), group))

    for column, key in FIXED_COLUMNS.items():
        values[column] = _text(settings.get(key, "")).strip()

    # 5.2 Site
    location = record.get("location")
    if not _text(location).strip():
        flag("location", ERROR, "Clinic location is blank")
    else:
        shown = " ".join(_text(location).split())
        match = find_site(ctx.sites, location)
        if match is not None and ctx.sites[match]:
            values["PHIN_SITE_IDENTIFIER"] = ctx.sites[match]
        elif match is not None:
            flag("location", ERROR, f"Clinic location '{ctx.site_names[match]}' is in Settings but its PHIN site ID "
                                    "is empty — add it in Settings.", location)
        else:
            problem = f"Clinic location '{shown}' has no PHIN site ID — add it in Settings."
            near = closest_name(ctx.site_names, normalise_location(location))
            if near:
                problem += f" Settings has '{near}': check the spelling in Settings and in the survey."
            flag("location", ERROR, problem, location)

    # 5.3 Consultant
    surgeon = record.get("surgeon")
    if not _text(surgeon).strip():
        flag("surgeon", ERROR, "Surgeon is blank")
    else:
        shown = " ".join(_text(surgeon).split())
        gmc = ctx.surgeons.get(normalise_name(surgeon))
        if gmc is None:
            problem = f"Surgeon '{shown}' not in Settings — add their GMC number."
            near = closest_name(ctx.surgeon_names, normalise_name(surgeon), cutoff=0.85)
            if near:
                problem += f" Settings has '{near}': check the spelling in Settings and in the survey."
            flag("surgeon", ERROR, problem, surgeon)
        elif not GMC_RE.fullmatch(gmc) or not CONSULT_RE.fullmatch("C" + gmc):
            flag("surgeon", ERROR, f"GMC number for surgeon '{shown}' in Settings is not exactly 7 digits.", surgeon)
        else:
            values["CONSULT"] = "C" + gmc

    # 5.4 Dates
    raw_timestamp = record.get("timestamp")
    when = parse_timestamp(raw_timestamp, ctx.date_format)
    if when is not None and ctx.swap_excel_dates and isinstance(raw_timestamp, (datetime, date)):
        when = swap_day_month(when)
        if when is None:
            flag("timestamp", ERROR,
                 f"Excel date cell '{timestamp_text(raw_timestamp)}' can't be swapped back to {ctx.date_format} "
                 "(its day is over 12). Check this row's date in the original export.",
                 timestamp_text(raw_timestamp), group="Excel date cell can't be swapped back")
    elif when is None:
        if timestamp_text(raw_timestamp):
            flag("timestamp", ERROR,
                 f"Timestamp '{timestamp_text(raw_timestamp)}' does not match the declared date format "
                 f"{ctx.date_format} (or is not a real date)",
                 timestamp_text(raw_timestamp),
                 group=f"Timestamp does not match the declared date format {ctx.date_format}")
        else:
            flag("timestamp", ERROR, "Timestamp is missing")
    if when is not None and not SET2_DATE_RE.fullmatch(format_set2_date(when)):
        flag("timestamp", ERROR, "Date can't be written as YYYY-MM-DD", timestamp_text(raw_timestamp))
        when = None
    if when is not None:
        for column in DATE_COLUMNS:
            values[column] = format_set2_date(when)
        if when > ctx.today:
            flag("timestamp", ERROR, f"Date {format_set2_date(when)} is in the future", timestamp_text(raw_timestamp),
                 group="Date is in the future")
        elif when < ctx.oldest:
            flag("timestamp", WARNING, f"Date {format_set2_date(when)} is more than {OLD_DATE_MONTHS} months old",
                 timestamp_text(raw_timestamp), group=f"Date is more than {OLD_DATE_MONTHS} months old")

    # 5.6 Answer codes
    for column, key, table in codes.CONSULTANT_QUESTIONS + codes.SITE_QUESTIONS:
        raw = record.get(key)
        code = answer_code(table, raw)
        if code is None:
            shown = " ".join(_text(raw).split())
            if len(shown) > COMMENT_LENGTH:
                # A patient's written comment, not an option: PHIN must never
                # receive verbatim comments, so it isn't copied anywhere.
                flag(key, ERROR, f"Answer to {key} is a written comment ({len(shown)} characters), not a PHIN "
                                 "option. Not copied here, for privacy.", None,
                     group=f"Answer to {key} is a written comment, not a PHIN option")
            else:
                flag(key, ERROR, f"Answer '{shown}' to {key} is not a PHIN option", raw)
        else:
            values[column] = code
    values["S_Q1"] = _text(settings.get("s_q1_output", "")).strip()
    for column in codes.UNUSED_COLUMNS:
        values[column] = _text(settings.get("unused_question_output", "")).strip()

    # 5.5 Q_COMPLETED
    consultant = any(normalise_answer(record.get(key)) for _, key, _ in codes.CONSULTANT_QUESTIONS)
    site = any(normalise_answer(record.get(key)) for _, key, _ in codes.SITE_QUESTIONS)
    if consultant and site:
        values["Q_COMPLETED"] = _text(ctx.q_codes.get("both", "")).strip()
    elif consultant:
        values["Q_COMPLETED"] = _text(ctx.q_codes.get("consultant_only", "")).strip()
    elif site:
        values["Q_COMPLETED"] = _text(ctx.q_codes.get("site_only", "")).strip()
    else:
        issues.append(Issue(row_number, "Answers", ERROR, "Empty response"))
        always_excluded = True

    # 5.7 UNIQUE_FEEDBACK_ID
    patient_id = _text(record.get("patient_id")).strip()
    if not patient_id:
        flag("patient_id", ERROR, "PATIENT ID is blank, so no UNIQUE_FEEDBACK_ID can be made")
        always_excluded = True
    else:
        values["UNIQUE_FEEDBACK_ID"] = make_unique_id(
            settings.get("id_secret", ""), patient_id, timestamp_text(raw_timestamp),
            _text(settings.get("id_prefix", "")).strip(), ctx.hash_length,
        )

    row = ConvertedRow(
        row_number=row_number,
        values=values,
        has_error=any(issue.severity == ERROR for issue in issues),
        always_excluded=always_excluded,
    )
    return row, issues


def convert_rows(records, settings, today=None):
    """Convert Set 1 records to Set 2 rows and collect every problem found."""
    ctx = _Context(settings, today or date.today())
    ctx.swap_excel_dates, notices = check_timestamps(records, ctx.date_format)
    rows = []
    issues = []
    first_seen = {}  # UNIQUE_FEEDBACK_ID -> first row with it
    warned = set()  # IDs whose first row already has a duplicate warning

    for row_number, record in records:
        row, row_issues = _convert_row(row_number, record, ctx)
        issues.extend(row_issues)
        rows.append(row)

        unique_id = row.values["UNIQUE_FEEDBACK_ID"]
        if not unique_id:
            continue
        first = first_seen.setdefault(unique_id, row)
        if first is row:
            continue
        # The first row is kept, so it gets a warning rather than an error
        # (any error would exclude it); every later copy is excluded.
        issues.append(Issue(row_number, "UNIQUE_FEEDBACK_ID", ERROR,
                            f"Duplicate response — same as Set 1 row {first.row_number}; excluded",
                            group="Duplicate response — later copy excluded"))
        row.has_error = True
        row.always_excluded = True
        if unique_id not in warned:
            issues.append(Issue(first.row_number, "UNIQUE_FEEDBACK_ID", WARNING,
                                f"Duplicate response — Set 1 row {row_number} is the same response; this row was kept",
                                group="Duplicate response — first copy kept"))
            warned.add(unique_id)

    issues.sort(key=lambda issue: issue.row)  # stable: keeps per-row order
    dates = [row.values["C_Q_COMPLETED_DATE"] for row in rows if row.values["C_Q_COMPLETED_DATE"]]
    return ConversionResult(
        rows_read=len(records), rows=rows, issues=issues, notices=notices,
        first_date=date.fromisoformat(min(dates)) if dates else None,
        last_date=date.fromisoformat(max(dates)) if dates else None,
    )
