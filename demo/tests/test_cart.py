"""Tests for the existing total() behaviour of shopcart.cart.

These cover only what total() already does. The discount behaviour
(apply_discount + discount_code) is added by the demo agent, together
with its own tests, in both sessions.
"""

from shopcart.cart import total


def test_total_empty_cart():
    assert total([]) == 0


def test_total_single_item():
    assert total([{"price_cents": 500, "qty": 2}]) == 1000


def test_total_multiple_items():
    items = [
        {"price_cents": 250, "qty": 3},
        {"price_cents": 1000, "qty": 1},
        {"price_cents": 99, "qty": 4},
    ]
    assert total(items) == 750 + 1000 + 396
