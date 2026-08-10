from __future__ import annotations

from typing import Any


def eligible_gold_discount(customer: dict[str, Any]) -> bool:
    """Return True when the customer is GOLD and has at least 12 months of relationship."""
    return (
        str(customer.get("status", "")).strip().upper() == "GOLD"
        and int(customer.get("relationship_months", 0)) >= 12
    )


def promotional_product(product: dict[str, Any]) -> bool:
    """Return True when the product is marked as promotional."""
    return bool(product.get("promotional", False))


def discount_percentage(customer: dict[str, Any], product: dict[str, Any]) -> float:
    """Calculate the applicable discount percentage."""
    if not eligible_gold_discount(customer):
        return 0.0
    if promotional_product(product):
        return 0.0
    return 7.5


def apply_discount(customer: dict[str, Any], product: dict[str, Any]) -> dict[str, Any]:
    """Return product data augmented with discount calculation results."""
    discount = discount_percentage(customer, product)
    result = {**product, "discount_percentage": discount}
    if discount > 0:
        try:
            price = float(product.get("price", 0.0))
        except (TypeError, ValueError):
            price = 0.0
        result["discounted_price"] = round(price * (1 - discount / 100), 2)
    return result
