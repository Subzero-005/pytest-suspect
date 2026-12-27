import pytest
from dates.calendar import day_of_year, days_in_month, days_in_year, is_leap


def test_leap_2024():
    assert is_leap(2024)


def test_not_leap_2023():
    assert not is_leap(2023)


def test_leap_2000():
    assert is_leap(2000)


def test_not_leap_1900():
    assert not is_leap(1900)


def test_not_leap_1800():
    assert not is_leap(1800)


def test_days_in_month_april():
    assert days_in_month(2023, 4) == 30


def test_days_in_month_bad():
    with pytest.raises(ValueError):
        days_in_month(2023, 13)


def test_feb_leap():
    assert days_in_month(2024, 2) == 29


def test_feb_1800():
    assert days_in_month(1800, 2) == 28


def test_day_of_year_march():
    assert day_of_year(2023, 3, 1) == 60


def test_days_in_year_2100():
    assert days_in_year(2100) == 365
