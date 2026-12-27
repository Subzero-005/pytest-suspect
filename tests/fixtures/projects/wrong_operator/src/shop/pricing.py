def subtotal(items):
    return sum(price * quantity for price, quantity in items)


def apply_discount(amount, percent):
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return amount * (1 + percent / 100)  # planted bug: should be 1 - percent / 100


def add_tax(amount, rate):
    return amount * (1 + rate)


def total(items, discount=0, tax=0.0):
    amount = subtotal(items)
    if discount:
        amount = apply_discount(amount, discount)
    if tax:
        amount = add_tax(amount, tax)
    return round(amount, 2)
