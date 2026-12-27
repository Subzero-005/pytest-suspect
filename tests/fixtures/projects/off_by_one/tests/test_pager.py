import pytest
from pager.core import Paginator, clamp_page, page_count, page_slice


def test_page_count_exact():
    assert page_count(10, 5) == 2


def test_page_count_partial():
    assert page_count(11, 5) == 3


def test_page_count_rejects_zero():
    with pytest.raises(ValueError):
        page_count(3, 0)


def test_clamp_low():
    assert clamp_page(0, 10, 5) == 1


def test_clamp_high():
    assert clamp_page(9, 10, 5) == 2


def test_page_slice_empty():
    assert page_slice([], 1, 3) == []


def test_page_slice_first():
    assert page_slice(list(range(10)), 1, 3) == [0, 1, 2]


def test_page_slice_last():
    assert page_slice(list(range(10)), 4, 3) == [9]


def test_page_slice_middle():
    assert page_slice(list(range(10)), 3, 3) == [6, 7, 8]


def test_paginator_pages():
    assert Paginator(range(7), 3).pages() == 3


def test_paginator_page():
    assert Paginator(range(7), 3).page(2) == [3, 4, 5]
