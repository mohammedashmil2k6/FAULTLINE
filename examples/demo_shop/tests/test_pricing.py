"""Tests for the demo shop pricing module."""

import pytest

from demo_shop.pricing import apply_discount, bulk_tier_discount


def test_apply_discount_single_application() -> None:
    assert apply_discount(100.0, 0.2) == 80.0


def test_apply_discount_rejects_invalid_rate() -> None:
    with pytest.raises(ValueError):
        apply_discount(100.0, -0.1)


def test_bulk_tier_boundary() -> None:
    assert bulk_tier_discount(10, 10.0) == 90.0
    assert bulk_tier_discount(9, 10.0) == 90.0
