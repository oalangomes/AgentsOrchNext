from decimal import Decimal

from agentsorch.discounts import Customer, Product, calculate_discount_amount, calculate_discount_rate


def test_gold_customer_with_12_months_gets_discount_for_non_promotional_product() -> None:
    customer = Customer(tier="GOLD", relationship_months=12)
    product = Product(promotional=False)

    assert calculate_discount_rate(customer, product) == Decimal("0.075")
    assert calculate_discount_amount(Decimal("100.00"), customer, product) == Decimal("7.50")


def test_gold_customer_with_less_than_12_months_does_not_get_discount() -> None:
    customer = Customer(tier="GOLD", relationship_months=11)
    product = Product(promotional=False)

    assert calculate_discount_rate(customer, product) == Decimal("0.00")
    assert calculate_discount_amount(Decimal("100.00"), customer, product) == Decimal("0.00")


def test_promotional_product_does_not_receive_gold_discount() -> None:
    customer = Customer(tier="GOLD", relationship_months=24)
    product = Product(promotional=True)

    assert calculate_discount_rate(customer, product) == Decimal("0.00")
    assert calculate_discount_amount(Decimal("100.00"), customer, product) == Decimal("0.00")
