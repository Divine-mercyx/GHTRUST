"""Sign-up is for adults: the date of birth on the BVN record must be 18 or more years ago."""

from datetime import date

import pytest

from app.core.errors import AppError
from app.modules.auth.service import _parse_dob, _require_adult

TODAY = date(2026, 12, 3)


@pytest.mark.parametrize(
    "text",
    ["2008-12-03", "03-Dec-2008", "03-DEC-2008", "03-12-2008", "03/12/2008", " 2008-12-03 "],
)
def test_bvn_date_formats_are_read(text):
    assert _parse_dob(text) == date(2008, 12, 3)


@pytest.mark.parametrize("text", [None, "", "unknown", "2008-13-40"])
def test_unreadable_dates_are_none(text):
    assert _parse_dob(text) is None


def test_18th_birthday_today_is_old_enough():
    _require_adult(date(2008, 12, 3), today=TODAY)


def test_a_day_short_of_18_is_refused():
    with pytest.raises(AppError) as err:
        _require_adult(date(2008, 12, 4), today=TODAY)
    assert err.value.code == "UNDERAGE"


def test_born_on_29_february_turns_18_on_1_march():
    with pytest.raises(AppError):
        _require_adult(date(2008, 2, 29), today=date(2026, 2, 28))
    _require_adult(date(2008, 2, 29), today=date(2026, 3, 1))


def test_no_date_of_birth_is_let_through():
    _require_adult(None, today=TODAY)
