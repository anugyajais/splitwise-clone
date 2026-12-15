"""money.py: the rounding rule (D7), split calculators and base-currency conversion."""

from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from expenses.money import (
    SplitError,
    allocate,
    compute_owed,
    convert_parts,
    round_half_up,
    to_base,
)

D = Decimal


def test_hundred_three_ways_gives_the_extra_paisa_to_the_payer():
    assert allocate(D('100'), {1: 1, 2: 1, 3: 1}, payer_id=2) == {1: D('33.33'), 2: D('33.34'), 3: D('33.33')}


def test_ties_without_payer_go_to_lowest_user_id():
    assert allocate(D('0.02'), {5: 1, 3: 1, 9: 1}) == {5: D('0.01'), 3: D('0.01'), 9: D('0.00')}


def test_largest_remainder_beats_payer_preference():
    # Exact shares: 1 → 33.333.., 2 → 66.666..; the larger fraction (user 2) gets the paisa.
    assert allocate(D('100'), {1: 1, 2: 2}, payer_id=1) == {1: D('33.33'), 2: D('66.67')}


def test_negative_totals_mirror_positive_ones():
    assert allocate(D('-100'), {1: 1, 2: 1, 3: 1}, payer_id=1) == {1: D('-33.34'), 2: D('-33.33'), 3: D('-33.33')}


def test_zero_weight_gets_nothing():
    assert allocate(D('10'), {1: 0, 2: 1, 3: 2}) == {1: D('0.00'), 2: D('3.33'), 3: D('6.67')}


@pytest.mark.parametrize('total,weights,message', [
    (D('1.005'), {1: 1}, 'decimal places'),
    (D('10'), {}, 'at least one'),
    (D('10'), {1: 0}, 'more than zero'),
    (D('10'), {1: -1, 2: 2}, 'negative'),
])
def test_allocate_rejects_bad_input(total, weights, message):
    with pytest.raises(SplitError, match=message):
        allocate(total, weights)


@pytest.mark.parametrize('split_type,values,expected', [
    ('EQUAL', [None, None, None], ['33.34', '33.33', '33.33']),
    ('EXACT', ['50', '30.5', '19.5'], ['50.00', '30.50', '19.50']),
    ('PERCENTAGE', ['33.33', '33.33', '33.34'], ['33.33', '33.33', '33.34']),
    ('PERCENTAGE', ['50', '25', '25'], ['50.00', '25.00', '25.00']),
    ('SHARES', ['1', '2', '1'], ['25.00', '50.00', '25.00']),
    ('SHARES', ['1', '1', '1'], ['33.34', '33.33', '33.33']),
])
def test_compute_owed(split_type, values, expected):
    owed = compute_owed(split_type, D('100'), list(zip([1, 2, 3], values)), payer_id=1)
    assert [str(owed[k]) for k in (1, 2, 3)] == expected


@pytest.mark.parametrize('split_type,values,message', [
    ('EXACT', ['50', '40'], 'add up to 90.00, not the total of 100'),
    ('EXACT', ['50.005', '49.995'], 'at most 2 decimal'),
    ('PERCENTAGE', ['30', '30', '30', '20'], '110%'),
    ('SHARES', ['0', '0'], 'more than zero'),
    ('SHARES', ['1', None], 'Enter a value'),
    ('PERCENTAGE', ['-10', '110'], 'negative'),
    ('NONSENSE', ['1'], 'Unknown split type'),
])
def test_compute_owed_errors(split_type, values, message):
    with pytest.raises(SplitError, match=message):
        compute_owed(split_type, D('100'), list(enumerate(values, start=1)))


def test_compute_owed_rejects_duplicates_and_empty():
    with pytest.raises(SplitError, match='only once'):
        compute_owed('EQUAL', D('10'), [(1, None), (1, None)])
    with pytest.raises(SplitError, match='at least one'):
        compute_owed('EQUAL', D('10'), [])


def test_refund_split_equally():
    owed = compute_owed('EQUAL', D('-30'), [(1, None), (2, None), (3, None), (4, None)], payer_id=1)
    assert owed == {1: D('-7.50'), 2: D('-7.50'), 3: D('-7.50'), 4: D('-7.50')}


def test_round_half_up():
    assert round_half_up(D('899.995')) == D('900.00')
    assert round_half_up(D('-0.005')) == D('-0.01')


def test_conversion_converts_the_total_once_and_keeps_parts_summing():
    # 84 USD at 83.3333 = 6999.9972 → 7000.00 INR. Four equal parts of 21 USD each.
    parts = {1: D('21'), 2: D('21'), 3: D('21'), 4: D('21')}
    base = convert_parts(D('84'), D('83.3333'), parts, payer_id=2)
    assert to_base(D('84'), D('83.3333')) == D('7000.00')
    assert sum(base.values()) == D('7000.00')
    assert base == {1: D('1750.00'), 2: D('1750.00'), 3: D('1750.00'), 4: D('1750.00')}


def test_conversion_at_rate_one_is_identity():
    parts = {1: D('33.34'), 2: D('33.33'), 3: D('33.33')}
    assert convert_parts(D('100'), D('1'), parts) == parts


# --- Properties (BUILD_PLAN 1.2) ---------------------------------------------------

cents = st.integers(min_value=-10**9, max_value=10**9).map(lambda c: Decimal(c) / 100)
weight_maps = st.dictionaries(
    keys=st.integers(min_value=1, max_value=60),
    values=st.integers(min_value=0, max_value=1000),
    min_size=1,
    max_size=12,
).filter(lambda w: sum(w.values()) > 0)


@given(total=cents, weights=weight_maps)
def test_allocation_always_sums_to_total(total, weights):
    assert sum(allocate(total, weights).values()) == total


@given(total=cents, weights=weight_maps)
def test_no_share_is_more_than_a_paisa_from_exact(total, weights):
    result = allocate(total, weights, payer_id=next(iter(weights)))
    weight_sum = sum(weights.values())
    for key, share in result.items():
        exact = Fraction(total) * weights[key] / weight_sum
        assert abs(Fraction(share) - exact) < Fraction(1, 100)


@given(total=cents, weights=weight_maps)
def test_allocation_is_deterministic(total, weights):
    reordered = dict(reversed(list(weights.items())))
    assert allocate(total, weights, payer_id=1) == allocate(total, reordered, payer_id=1)


@given(
    total=st.integers(min_value=1, max_value=10**8).map(lambda c: Decimal(c) / 100),
    people=st.integers(min_value=1, max_value=10),
    rate=st.integers(min_value=1, max_value=10**10).map(lambda r: Decimal(r) / 10**8),
)
def test_converted_parts_sum_to_converted_total(total, people, rate):
    parts = compute_owed('EQUAL', total, [(i, None) for i in range(1, people + 1)])
    assert sum(convert_parts(total, rate, parts).values()) == to_base(total, rate)
