"""Independent reference for the golden import test. Imports nothing from the app.

Applies DECISIONS.md D7 (largest remainder; ties: payer first, then the order
members are listed: Aisha, Rohan, Priya, Meera, Dev, Sam) to the final reading
of every line of expenses_export.csv, and prints the JSON fixture:

    python expenses/tests/fixtures/make_golden_reference.py > expenses/tests/fixtures/golden_import.json
"""
import json
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

ORDER = ['Aisha', 'Rohan', 'Priya', 'Meera', 'Dev', 'Sam']
USD_INR = Decimal('86.50')
ARPM, ARPD, ARP, ARPS = ['Aisha', 'Rohan', 'Priya', 'Meera'], ['Aisha', 'Rohan', 'Priya', 'Dev'], ['Aisha', 'Rohan', 'Priya'], ['Aisha', 'Rohan', 'Priya', 'Sam']


def eq(names):
    return {n: 1 for n in names}


# line: (description, payer, amount, currency, weights or exact dict, kind)
LINES = {
    2: ('February rent', 'Aisha', '48000', 'INR', eq(ARPM)),
    3: ('Groceries BigBasket', 'Priya', '2340', 'INR', eq(ARPM)),
    4: ('Wifi bill Feb', 'Rohan', '1199', 'INR', eq(ARPM)),
    5: ('Dinner at Marina Bites', 'Dev', '3200', 'INR', eq(ARPD)),
    7: ('Electricity Feb', 'Aisha', '1200', 'INR', eq(ARPM)),
    8: ('Maid salary Feb', 'Meera', '3000', 'INR', eq(ARPM)),
    9: ('Movie night snacks', 'Priya', '640', 'INR', eq(ARP)),
    10: ('Cylinder refill', 'Rohan', '900.00', 'INR', eq(ARPM)),
    11: ('Groceries DMart', 'Priya', '1875', 'INR', eq(ARPM)),
    12: ('Aisha birthday cake', 'Rohan', '1500', 'INR', {'exact': {'Rohan': '700', 'Priya': '400', 'Meera': '400'}}),
    14: ('Rohan paid Aisha back', 'Rohan', '5000', 'INR', {'settlement_to': 'Aisha'}),
    15: ('Pizza Friday', 'Aisha', '1440', 'INR', {'Aisha': 30, 'Rohan': 30, 'Priya': 30, 'Meera': 20}),
    16: ('March rent', 'Aisha', '48000', 'INR', eq(ARPM)),
    17: ('Groceries BigBasket', 'Meera', '2810', 'INR', eq(ARPM)),
    18: ('Wifi bill Mar', 'Rohan', '1199', 'INR', eq(ARPM)),
    19: ('Goa flights', 'Aisha', '32400', 'INR', eq(ARPD)),
    20: ('Goa villa booking', 'Dev', '540', 'USD', eq(ARPD)),
    21: ('Beach shack lunch', 'Rohan', '84', 'USD', eq(ARPD)),
    22: ('Scooter rentals', 'Priya', '3600', 'INR', {'Aisha': 1, 'Rohan': 2, 'Priya': 1, 'Dev': 2}),
    23: ('Parasailing', 'Dev', '150', 'USD', {'Aisha': 1, 'Rohan': 1, 'Priya': 1, 'Dev': 2}),
    25: ('Thalassa dinner', 'Rohan', '2450', 'INR', eq(ARPD)),
    26: ('Parasailing refund', 'Dev', '-30', 'USD', {'Aisha': 1, 'Rohan': 1, 'Priya': 1, 'Dev': 2}),
    27: ('Airport cab', 'Rohan', '1100', 'INR', eq(ARPD)),
    28: ('Groceries DMart', 'Priya', '2105', 'INR', eq(ARPM)),
    29: ('Electricity Mar', 'Aisha', '1450', 'INR', eq(ARPM)),
    30: ('Maid salary Mar', 'Meera', '3000', 'INR', eq(ARPM)),
    32: ('Weekend brunch', 'Meera', '2200', 'INR', {'Aisha': 30, 'Rohan': 30, 'Priya': 30, 'Meera': 20}),
    33: ('Meera farewell dinner', 'Aisha', '4800', 'INR', eq(ARPM)),
    34: ('Deep cleaning service', 'Rohan', '2500', 'INR', eq(ARP)),
    35: ('April rent', 'Aisha', '48000', 'INR', {'Aisha': 2, 'Rohan': 1, 'Priya': 1}),
    36: ('Groceries BigBasket', 'Priya', '2640', 'INR', eq(ARP)),
    37: ('Wifi bill Apr', 'Rohan', '1199', 'INR', eq(ARP)),
    39: ('Housewarming drinks', 'Sam', '3100', 'INR', eq(ARPS)),
    40: ('Electricity Apr', 'Aisha', '1380', 'INR', eq(ARPS)),
    41: ('Groceries DMart', 'Sam', '1990', 'INR', eq(ARPS)),
    42: ('Furniture for common room', 'Aisha', '12000', 'INR', eq(ARPS)),
    43: ('Maid salary Apr', 'Priya', '3000', 'INR', eq(ARPS)),
}
SKIPPED = {
    6: 'Duplicate of line 5 (same dinner, same amount); line 5 has the notes',
    13: 'No payer recorded ("can\'t remember who paid"); left out until someone remembers',
    24: "Same dinner as line 25 with a different amount; kept line 25 (its notes say Aisha's entry is wrong)",
    31: 'Amount is 0',
    38: "Sam's deposit paid to Aisha privately; not a group expense",
}


def largest_remainder(total_paise, weights, payer):
    """total in paise (int, may be negative), weights {name: int/Fraction}."""
    sign = -1 if total_paise < 0 else 1
    total = abs(total_paise)
    wsum = sum(Fraction(w) for w in weights.values())
    exact = {n: Fraction(total) * Fraction(w) / wsum for n, w in weights.items()}
    floor = {n: int(e) for n, e in exact.items()}  # e >= 0, so int() floors
    left = total - sum(floor.values())
    order = sorted(weights, key=lambda n: (-(exact[n] - floor[n]), n != payer, ORDER.index(n)))
    for n in order[:left]:
        floor[n] += 1
    return {n: sign * v for n, v in floor.items()}


def paise(value):
    return int((Decimal(value) * 100).to_integral_value())


def to_base_paise(amount, rate):
    return paise((Decimal(amount) * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


nets = {n: 0 for n in ORDER}
table = []
for line, (desc, payer, amount, currency, split) in sorted(LINES.items()):
    rate = USD_INR if currency == 'USD' else Decimal('1')
    if 'settlement_to' in split:
        base = to_base_paise(amount, rate)
        effects = {payer: base, split['settlement_to']: -base}
    else:
        if 'exact' in split:
            owed = {n: paise(v) for n, v in split['exact'].items()}
        else:
            owed = largest_remainder(paise(amount), split, payer)
        paid = {payer: paise(amount)}
        people = set(owed) | {payer}
        base_total = to_base_paise(amount, rate)
        if rate == 1:
            base_owed, base_paid = owed, paid
        else:
            base_owed = largest_remainder(base_total, {n: abs(v) for n, v in owed.items()}, payer)
            base_paid = {payer: base_total}
        effects = {n: base_paid.get(n, 0) - base_owed.get(n, 0) for n in people}
    for n, v in effects.items():
        nets[n] += v
    table.append({
        'line': line, 'description': desc, 'amount': amount, 'currency': currency,
        'effect_inr': {n: f"{Decimal(effects[n]) / 100:.2f}" for n in ORDER if n in effects},
    })

assert sum(nets.values()) == 0
fixture = {
    'about': (
        'Reference balances for importing expenses_export.csv with the documented default for every '
        'anomaly (docs/import-anomalies.md). Worked out independently of the app code; see '
        'test_golden_import.py. Effects are paid minus owed, in INR; positive means owed money.'
    ),
    'assumptions': {
        'usd_to_inr': str(USD_INR),
        'memberships': {
            'Aisha': [['2026-01-01', None]], 'Rohan': [['2026-01-01', None]], 'Priya': [['2026-01-01', None]],
            'Meera': [['2026-01-01', '2026-03-29']],
            'Dev': [['2026-02-08', '2026-02-09'], ['2026-03-08', '2026-03-14']],
            'Sam': [['2026-04-08', None]],
        },
    },
    'decisions_without_a_default': {
        '13': 'reject', '23': "Charge Dev's friend Kabir's share to Dev", '24': 'reject', '25': 'Keep this row',
        '38': 'Leave it out of the group',
    },
    'skipped_lines': {str(k): v for k, v in SKIPPED.items()},
    'expected_net_inr': {n: f"{Decimal(v) / 100:.2f}" for n, v in nets.items()},
    'lines': table,
}
print(json.dumps(fixture, indent=2, ensure_ascii=False))
