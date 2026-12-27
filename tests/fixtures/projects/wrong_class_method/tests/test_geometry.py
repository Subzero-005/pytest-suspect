import math

import pytest
from shapes.geometry import Circle, Rectangle, Square, total_perimeter


def test_rectangle_area():
    assert Rectangle(2, 3).area() == 6


def test_rectangle_perimeter():
    assert Rectangle(2, 3).perimeter() == 10


def test_square_area():
    assert Square(4).area() == 16


def test_square_perimeter():
    assert Square(4).perimeter() == 16


def test_circle_area():
    assert Circle(2).area() == pytest.approx(4 * math.pi)


def test_unit_circle_perimeter():
    assert Circle(1).perimeter() == pytest.approx(2 * math.pi)


def test_circle_perimeter():
    assert Circle(3).perimeter() == pytest.approx(6 * math.pi)


def test_describe_square():
    assert Square(1).describe() == "square: area=1.00 perimeter=4.00"


def test_describe_circle():
    assert Circle(2).describe() == "circle: area=12.57 perimeter=12.57"


def test_total_perimeter_rectangles():
    assert total_perimeter([Rectangle(1, 1), Square(2)]) == 12


def test_total_perimeter_mixed():
    assert total_perimeter([Square(1), Circle(2)]) == pytest.approx(4 + 4 * math.pi)
