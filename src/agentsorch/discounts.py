"""Simple discount rules for customer and product pricing."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

GOLD_DISCOUNT_RATE = Decimal("0.075")
CURRENCY_QUANTUM = Decimal("0.01")


@dataclass(frozen=True)
class Customer:
    tier: str
    relationship_months: int = 0


@dataclass(frozen=True)
class Product:
    promotional: bool = False


def calculate_discount_rate(customer: Customer, product: Product) -> Decimal:
    """Return the applicable discount rate for a customer/product pair."""
    if _is_eligible_for_gold_discount(customer, product):
        return GOLD_DISCOUNT_RATE
    return Decimal("0.00")


def calculate_discount_amount(base_amount: Decimal, customer: Customer, product: Product) -> Decimal:
    """Return the monetary discount amount for a given base price."""
    rate = calculate_discount_rate(customer, product)
    return (base_amount * rate).quantize(CURRENCY_QUANTUM, rounding=ROUND_HALF_UP)


def _is_eligible_for_gold_discount(customer: Customer, product: Product) -> bool:
    return (
        customer.tier.upper() == "GOLD"
        and customer.relationship_months >= 12
        and not product.promotional
    )


__all__ = [
    "Customer",
    "Product",
    "calculate_discount_amount",
    "calculate_discount_rate",
]
