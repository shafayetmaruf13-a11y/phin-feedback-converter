"""PHIN answer-code tables (spec section 5.6).

Edit this file to change how answers map to PHIN codes; the conversion logic
in convert.py does not need to change.

Keys are answers *after* normalisation: lower case, straight apostrophes,
no trailing comma or full stop, single spaces. Codes are strings because
every output cell is written as text. A blank answer always becomes
BLANK_CODE; any answer not listed is an error.
"""

BLANK_CODE = "0"  # No Patient Response

# Scale A: recommend (C_Q1)
RECOMMEND = {
    "extremely likely": "1",
    "likely": "2",
    "neither likely nor unlikely": "3",
    "unlikely": "4",
    "extremely unlikely": "5",
    "don't know": "6",
}

# Scale B: definitely (C_Q2-C_Q5 and S_Q2)
DEFINITELY = {
    "yes, definitely": "1",
    "yes, to some extent": "2",
    "no": "3",
}

# S_Q3: someone to talk to about worries and fears
WORRIES = {
    "yes, definitely": "1",
    "yes, to some extent": "2",
    "no": "3",
    "i had no worries or fears": "4",
}

# S_Q4: enough privacy
PRIVACY = {
    "yes, always": "1",
    "yes, sometimes": "2",
    "no": "3",
}

# S_Q5: medication side effects explained
MEDICATION = {
    "yes, completely": "1",
    "yes, to some extent": "2",
    "no": "3",
    "i did not need an explanation": "4",
}

# S_Q6: told who to contact after leaving
CONTACT = {
    "yes": "1",
    "no": "2",
    "don't know": "3",
    "can't remember": "4",
}

# S_Q7: treated with respect and dignity
RESPECT = {
    "yes, always": "1",
    "yes, sometimes": "2",
    "no": "3",
}

# S_Q8: overall experience
EXPERIENCE = {
    "very good": "1",
    "good": "2",
    "neither good nor poor": "3",
    "poor": "4",
    "very poor": "5",
    "don't know": "6",
}

# (Set 2 column, Set 1 key, answer table)
CONSULTANT_QUESTIONS = (
    ("C_Q1", "C1", RECOMMEND),
    ("C_Q2", "C2", DEFINITELY),
    ("C_Q3", "C3", DEFINITELY),
    ("C_Q4", "C4", DEFINITELY),
    ("C_Q5", "C5", DEFINITELY),
)

# S_Q1 is not here: PHIN does not accept it for discharges from 01-Apr-2020,
# so its value comes from settings and the Set 1 S1 answer is ignored.
SITE_QUESTIONS = (
    ("S_Q2", "S2", DEFINITELY),
    ("S_Q3", "S3", WORRIES),
    ("S_Q4", "S4", PRIVACY),
    ("S_Q5", "S5", MEDICATION),
    ("S_Q6", "S6", CONTACT),
    ("S_Q7", "S7", RESPECT),
    ("S_Q8", "S8", EXPERIENCE),
)

# Columns with no question defined; filled from settings.unused_question_output.
UNUSED_COLUMNS = tuple(f"C_Q{n}" for n in range(6, 13)) + tuple(f"S_Q{n}" for n in range(9, 13))
