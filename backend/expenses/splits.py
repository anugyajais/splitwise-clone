"""Split calculation for manually entered expenses.

Pure functions with no database access, so they can be tested directly.
Phase 1 replaces the rounding here with the largest-remainder rule
(DECISIONS.md D7, BUILD_PLAN 1.2). Until then, EQUAL, PERCENTAGE and SHARE
splits round each share to 2 decimals and may miss the total by a few paise.
"""
from decimal import Decimal

TWO_PLACES = Decimal('0.01')
HUNDRED = Decimal('100')


class SplitError(ValueError):
    """The split inputs are inconsistent with the expense."""


def _require(entries, field, label):
    values = []
    for entry in entries:
        value = entry.get(field)
        if value is None:
            raise SplitError(f"Every participant needs {label} for this split type.")
        values.append(Decimal(value))
    return values


def compute_split_amounts(split_type, total, entries):
    """Return the owed amount for each entry, in the same order.

    `entries` are dicts with an optional `owed_amount`, `percentage` or `share`
    depending on `split_type`. Raises SplitError when the inputs don't add up.
    """
    total = Decimal(total)
    if not entries:
        raise SplitError("Add at least one participant.")

    if split_type == 'EQUAL':
        each = (total / len(entries)).quantize(TWO_PLACES)
        return [each] * len(entries)

    if split_type == 'UNEQUAL':
        amounts = _require(entries, 'owed_amount', 'an amount')
        if sum(amounts) != total:
            raise SplitError(
                f"Exact amounts add up to {sum(amounts)}, not the total of {total}."
            )
        return amounts

    if split_type == 'PERCENTAGE':
        percentages = _require(entries, 'percentage', 'a percentage')
        if sum(percentages) != HUNDRED:
            raise SplitError(f"Percentages add up to {sum(percentages)}, not 100.")
        return [(p / HUNDRED * total).quantize(TWO_PLACES) for p in percentages]

    if split_type == 'SHARE':
        shares = _require(entries, 'share', 'a number of shares')
        total_shares = sum(shares)
        if total_shares <= 0:
            raise SplitError("The total number of shares must be more than 0.")
        return [(s / total_shares * total).quantize(TWO_PLACES) for s in shares]

    raise SplitError(f"Unknown split type: {split_type}.")
