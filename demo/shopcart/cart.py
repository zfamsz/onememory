"""A tiny shopping cart module.

Amounts are integer cents. Deliberately plain: no validation and no
discount support yet. The demo agent adds that in both sessions.
"""


def total(items):
    """Return the total price of the given items, in integer cents.

    Each item is a dict with ``price_cents`` (int) and ``qty`` (int).
    """
    amount = 0
    for item in items:
        amount += item["price_cents"] * item["qty"]
    return amount
