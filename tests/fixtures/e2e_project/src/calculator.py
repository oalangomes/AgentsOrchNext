class Calculator:
    def divide(self, dividend: float, divisor: float) -> float:
        if divisor == 0:
            raise ValueError("divisor must not be zero")
        return dividend / divisor

    def percentage(self, value: float, percent: float) -> float:
        return value * percent / 100
