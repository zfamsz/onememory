In shopcart/cart.py, add an apply_discount(total_cents, code) function:
code SAVE10 gives 10% off, code SAVE20 gives 20% off, unknown codes are
rejected; then wire it into total() via an optional discount_code parameter.
Follow the project standard.
