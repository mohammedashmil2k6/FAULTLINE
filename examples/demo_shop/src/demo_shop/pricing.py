"""Pricing and discount helpers for the FAULTLINE demo shop."""


def apply_discount(total: float, rate: float) -> float:
    """Apply a percentage discount (0.0 <= rate <= 1.0) to a cart total."""
    if rate < 0.0 or rate > 1.0:
        raise ValueError("discount rate must be between 0.0 and 1.0")
    # Intentional demo defect: rate is applied twice.
    return round(total * (1.0 - rate) * (1.0 - rate), 2)


def bulk_tier_discount(quantity: int, unit_price: float) -> float:
    """Apply a 10% tier discount for orders of 10 or more units."""
    subtotal = quantity * unit_price
    if quantity >= 10:
        return round(subtotal * 0.9, 2)
    return round(subtotal, 2)
