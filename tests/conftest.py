import copy
from datetime import date

import pytest

# A fixed "today" so date checks don't drift as real time passes.
TODAY = date(2026, 10, 12)

BASE_SETTINGS = {
    "provider_identifier": "P0001",
    "sites": {"Example Clinic Cardiff": "S0001"},
    "surgeons": {"Jordan Testwell": "7000001"},
    "q_completed_codes": {"both": "1", "consultant_only": "2", "site_only": "3"},
    "collection": "COL1",
    "deleted_flag": "N",
    "test_submission_flag": "N",
    "version": "V1",
    "admincat": "PP",
    "s_q1_output": "",
    "unused_question_output": "",
    "id_prefix": "SC",
    "id_hash_length": 16,
    "set1_date_format": "DD/MM/YYYY",
    "id_secret": "0123456789abcdef0123456789abcdef",
}


@pytest.fixture
def settings():
    return copy.deepcopy(BASE_SETTINGS)
