from calculator import Calculator


def test_divide_returns_quotient() -> None:
    assert Calculator().divide(10, 2) == 5
