from __future__ import annotations

from agentsorch.discounts import (
    apply_discount,
    discount_percentage,
    eligible_gold_discount,
    promotional_product,
)


def test_eligible_gold_discount_requires_twelve_months() -> None:
    customer = {"status": "GOLD", "relationship_months": 12}

    assert eligible_gold_discount(customer)


def test_eligible_gold_discount_rejects_less_than_twelve_months() -> None:
    customer = {"status": "GOLD", "relationship_months": 11}

    assert not eligible_gold_discount(customer)


def test_promotional_product_blocks_discount() -> None:
    product = {"promotional": True}

    assert promotional_product(product)
    assert discount_percentage({"status": "GOLD", "relationship_months": 24}, product) == 0.0


def test_discount_percentage_applies_seven_point_five_percent_for_gold_customers() -> None:
    customer = {"status": "GOLD", "relationship_months": 18}
    product = {"price": 100.0, "promotional": False}

    assert discount_percentage(customer, product) == 7.5


def test_apply_discount_returns_discounted_price_when_applicable() -> None:
    customer = {"status": "GOLD", "relationship_months": 18}
    product = {"price": 200.0, "promotional": False}

    result = apply_discount(customer, product)

    assert result["discount_percentage"] == 7.5
    assert result["discounted_price"] == 185.0


def test_apply_discount_returns_zero_for_non_gold() -> None:
    customer = {"status": "SILVER", "relationship_months": 24}
    product = {"price": 200.0, "promotional": False}

    result = apply_discount(customer, product)

    assert result["discount_percentage"] == 0.0
    assert "discounted_price" not in result


def test_promotional_product_blocks_discount_in_apply_discount() -> None:
    customer = {"status": "GOLD", "relationship_months": 12}
    product = {"price": 150.0, "promotional": True}

    result = apply_discount(customer, product)

    assert result["discount_percentage"] == 0.0
    assert "discounted_price" not in result


def test_eligible_gold_discount_accepts_string_months_and_case_insensitive_status() -> None:
    customer = {"status": "gold", "relationship_months": "12"}

    assert eligible_gold_discount(customer)
