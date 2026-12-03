"""Build Set 1 test workbooks with openpyxl. All data is invented.

Run directly to write tests/fixtures/sample_set1.xlsx for a manual
end-to-end test in the browser:

    python tests/fixtures/make_fixtures.py
"""

from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

# Messy headers modelled on the real export: "132" prefix on Patient ID,
# a line break inside C3, and S7 without its "S7." label.
DEFAULT_HEADERS = {
    "timestamp": "Timestamp",
    "patient_id": "132PATIENT ID",
    "location": "Which Clinic location did you have your procedure?",
    "C1": "C1. How likely are you to recommend your consultant to friends and family if they need similar care or treatment?",
    "C2": "C2. Did your consultant show you understanding when assessing your need for treatment?",
    "C3": "C3. Did your consultant explain everything to you\nin a way that was easy to understand?",
    "C4": "C4. Did you have sufficient time with your consultant during this visit or hospital stay?",
    "C5": "C5. Did you have confidence that your consultant would deliver the appropriate care for you?",
    "S1": "S1. How likely are you to recommend our hospital to friends and family?",
    "S2": "S2. Were you involved as much as you wanted to be in decisions about your care and treatment?",
    "S3": "S3. Did you find someone on the hospital staff to talk to about your worries and fears?",
    "S4": "S4. Were you given enough privacy when discussing your condition or treatment?",
    "S5": "S5. Did a member of staff tell you about medication side effects to watch for when you went home?",
    "S6": "S6. Did hospital staff tell you who to contact if you were worried about your condition or treatment after you left hospital?",
    "S7": "Overall, did you feel you were treated with respect and dignity while you were in the hospital?",
    "S8": "S8. Thinking about your stay in the hospital, overall, how was your experience of our service?",
    "free_text": "Please feel free to provide any further feedback below",
    "procedure": "Procedure - Treatment you've had today",
    "surgeon": "Surgeon",
    "initials": "PATIENT INITALS",
    "callback": "Would you like to speak with a member of our management team about your feedback?",
}
COLUMNS = tuple(DEFAULT_HEADERS)

WORKED_EXAMPLE = {
    "timestamp": "01/07/2026 14:32:05",
    "patient_id": "12345",
    "location": "Example Clinic Cardiff",
    "surgeon": "Mr Jordan Testwell",
    "C1": "Extremely likely",
    "C2": "Yes, definitely",
    "C3": "Yes, to some extent",
    "C4": "No",
    "C5": None,
    "S1": "Likely",
    "S2": "Yes, definitely",
    "S3": "I had no worries or fears",
    "S4": "Yes, sometimes",
    "S5": "I did not need an explanation",
    "S6": "Can’t remember",
    "S7": "Yes, always",
    "S8": "Very good",
    "free_text": "Invented comment: the staff were lovely",
    "procedure": "Invented procedure name",
    "initials": "QZ",
    "callback": "No",
}

ANSWER_KEYS = ("C1", "C2", "C3", "C4", "C5", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")


def row(**changes):
    """The worked example with some fields changed."""
    return {**WORKED_EXAMPLE, **changes}


def blank_answers(*keys):
    return {key: None for key in (keys or ANSWER_KEYS)}


def sample_rows():
    """A mix of valid, warning and error rows (Set 1 rows 2 to 12)."""
    consultant_only = blank_answers("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")
    site_only = blank_answers("C1", "C2", "C3", "C4", "C5")
    return [
        row(),                                                                   # 2 valid
        row(patient_id="23456", timestamp=datetime(2026, 7, 2, 9, 15),
            surgeon="Mr. Jordan  Testwell", **consultant_only),                    # 3 valid, consultant only
        row(patient_id="34567", timestamp="01/12/2024", **site_only),            # 4 warning: old date
        row(patient_id="45678", surgeon="Dr Invented Person"),                   # 5 error: unknown surgeon
        row(patient_id="56789", C3="Maybe"),                                     # 6 error: bad answer
        row(patient_id="67890", **blank_answers()),                              # 7 error: empty response
        row(),                                                                   # 8 error: duplicate of row 2
        row(patient_id=None),                                                    # 9 error: blank patient ID
        row(patient_id="78901", timestamp="01/01/2027 10:00"),                   # 10 error: future date
        row(patient_id="89012", location="Invented Clinic Swansea"),             # 11 error: unknown location
        row(patient_id="90123", S4="Yes, sometimes,", C1="Don’t know"),     # 12 valid: messy answers
    ]


def make_workbook(rows, headers=None, columns=COLUMNS):
    """Return a Set 1 workbook as BytesIO."""
    headers = {**DEFAULT_HEADERS, **(headers or {})}
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Form responses 1"
    sheet.append([headers[key] for key in columns])
    for data in rows:
        sheet.append([data.get(key) for key in columns])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


def main():
    target = Path(__file__).with_name("sample_set1.xlsx")
    target.write_bytes(make_workbook(sample_rows()).getvalue())
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
