import pytest
from shop.pricing import add_tax, apply_discount, subtotal, total

CART = [(10.0, 2), (5.0, 1)]


def test_subtotal():
    assert subtotal(CART) == 25.0


def test_subtotal_empty():
    assert subtotal([]) == 0


def test_add_tax():
    assert add_tax(100, 0.1) == pytest.approx(110)


def test_add_tax_zero():
    assert add_tax(100, 0) == 100


def test_total_plain():
    assert total(CART) == 25.0


def test_total_with_tax():
    assert total(CART, tax=0.2) == 30.0


def test_discount_zero_percent():
    assert apply_discount(50, 0) == 50


def test_discount_rejects_negative():
    with pytest.raises(ValueError):
        apply_discount(50, -5)


def test_discount_ten_percent():
    assert apply_discount(100, 10) == pytest.approx(90)


def test_total_with_discount():
    assert total(CART, discount=20) == 20.0


def test_total_with_discount_and_tax():
    assert total(CART, discount=20, tax=0.5) == 30.0
