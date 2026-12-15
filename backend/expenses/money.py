"""All money arithmetic. Nothing else in the codebase rounds or divides money.

The rounding rule (DECISIONS.md D7) is largest remainder:
  1. Work out each share exactly, then round it towards zero to the paisa.
  2. Hand out the leftover paise one at a time, largest discarded fraction first.
  3. Ties go to the payer first, then by user id ascending.
So shares always add up to the total exactly, none is more than one paisa from
its exact value, and the same inputs always give the same output.
"""

from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
HUNDRED = Decimal('100')


class SplitError(ValueError):
    """A split that can't be applied. The message is shown to the user."""


def has_at_most_two_decimals(value):
    return Decimal(value) == Decimal(value).quantize(CENT)


def round_half_up(value):
    """Round to the paisa, halves away from zero (e.g. 899.995 -> 900.00)."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(total, weights, payer_id=None):
    """Divide `total` among the keys of `weights` in proportion to their weights.

    `total` is a Decimal with at most 2 decimals and may be negative (a refund).
    `weights` maps a key (a user id) to a non-negative weight; the sum must be > 0.
    Returns {key: Decimal} whose values add up to `total` exactly.
    """
    total = Decimal(total)
    if not has_at_most_two_decimals(total):
        raise SplitError(f"{total} has more than 2 decimal places.")
    if not weights:
        raise SplitError("Choose at least one person.")
    weights = {key: Fraction(Decimal(weight)) for key, weight in weights.items()}
    if any(weight < 0 for weight in weights.values()):
        raise SplitError("Weights can't be negative.")
    weight_sum = sum(weights.values())
    if weight_sum <= 0:
        raise SplitError("The weights must add up to more than zero.")

    sign = -1 if total < 0 else 1
    paise = abs(int(total * 100))

    floors, fractions = {}, {}
    for key, weight in weights.items():
        exact = paise * weight / weight_sum
        floors[key] = exact.numerator // exact.denominator
        fractions[key] = exact - floors[key]

    leftover = paise - sum(floors.values())
    order = sorted(weights, key=lambda key: (-fractions[key], key != payer_id, key))
    for key in order[:leftover]:
        floors[key] += 1

    return {key: (Decimal(sign * floors[key]) / 100).quantize(CENT) for key in weights}


def compute_owed(split_type, total, entries, payer_id=None):
    """What each participant owes for one expense.

    `entries` is an ordered list of (user_id, value). `value` is what the user
    typed: an amount for EXACT, a percentage for PERCENTAGE, a share count for
    SHARES, and ignored for EQUAL. Returns {user_id: Decimal} adding up to `total`.
    """
    total = Decimal(total)
    if not entries:
        raise SplitError("Choose at least one person to split with.")
    user_ids = [user_id for user_id, _ in entries]
    if len(set(user_ids)) != len(user_ids):
        raise SplitError("Each person can appear only once in a split.")

    if split_type == 'EQUAL':
        return allocate(total, {user_id: 1 for user_id in user_ids}, payer_id)

    values = {}
    for user_id, value in entries:
        if value is None or value == '':
            raise SplitError(f"Enter a value for every person in a {split_type.lower()} split.")
        value = Decimal(value)
        if value < 0:
            raise SplitError("Split values can't be negative.")
        values[user_id] = value

    if split_type == 'EXACT':
        if any(not has_at_most_two_decimals(value) for value in values.values()):
            raise SplitError("Exact amounts can have at most 2 decimal places.")
        if total < 0:
            raise SplitError("Use an equal, percentage or shares split for a refund.")
        entered = sum(values.values(), ZERO)
        if entered != total:
            raise SplitError(f"The amounts add up to {entered}, not the total of {total}.")
        return {user_id: value.quantize(CENT) for user_id, value in values.items()}

    if split_type == 'PERCENTAGE':
        entered = sum(values.values(), Decimal('0'))
        if entered != HUNDRED:
            raise SplitError(f"The percentages add up to {entered.normalize():f}%, not 100%.")
        return allocate(total, values, payer_id)

    if split_type == 'SHARES':
        if sum(values.values()) <= 0:
            raise SplitError("The shares must add up to more than zero.")
        return allocate(total, values, payer_id)

    raise SplitError(f"Unknown split type '{split_type}'.")


def to_base(amount, fx_rate):
    """Convert an amount to the base currency: amount × rate, rounded half-up once."""
    return round_half_up(Decimal(amount) * Decimal(fx_rate))


def convert_parts(amount, fx_rate, parts, payer_id=None):
    """Convert the parts of an amount to the base currency so they still add up.

    The total is converted once, then divided in proportion to the original parts
    with allocate(). `parts` maps user id -> amount in the original currency and
    must add up to `amount`, with every part on the same side of zero as `amount`.
    """
    base_total = to_base(amount, fx_rate)
    if not parts:
        return {}
    if Decimal(amount) == 0:
        return {key: ZERO for key in parts}
    weights = {key: abs(Decimal(value)) for key, value in parts.items()}
    if sum(weights.values()) == 0:
        return {key: ZERO for key in parts}
    return allocate(base_total, weights, payer_id)
