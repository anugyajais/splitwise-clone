from decimal import Decimal

import pytest

from expenses.splits import SplitError, compute_split_amounts


def d(value):
    return Decimal(value)


def test_equal_split():
    assert compute_split_amounts('EQUAL', d('90'), [{}, {}, {}]) == [d('30.00')] * 3


def test_unequal_split_must_match_total():
    entries = [{'owed_amount': d('70')}, {'owed_amount': d('30')}]
    assert compute_split_amounts('UNEQUAL', d('100'), entries) == [d('70'), d('30')]

    with pytest.raises(SplitError, match='add up to 90'):
        compute_split_amounts('UNEQUAL', d('100'), [{'owed_amount': d('60')}, {'owed_amount': d('30')}])


def test_percentage_split_must_total_100():
    entries = [{'percentage': d('60')}, {'percentage': d('40')}]
    assert compute_split_amounts('PERCENTAGE', d('1440'), entries) == [d('864.00'), d('576.00')]

    # The Pizza Friday row from the sample CSV: 30 + 30 + 30 + 20 = 110
    bad = [{'percentage': d(p)} for p in ('30', '30', '30', '20')]
    with pytest.raises(SplitError, match='110'):
        compute_split_amounts('PERCENTAGE', d('1440'), bad)


def test_share_split():
    # Scooter rentals from the sample CSV: 3600 split 1:2:1:2
    entries = [{'share': d(s)} for s in ('1', '2', '1', '2')]
    assert compute_split_amounts('SHARE', d('3600'), entries) == [
        d('600.00'), d('1200.00'), d('600.00'), d('1200.00'),
    ]


def test_zero_total_shares_is_an_error_not_a_crash():
    with pytest.raises(SplitError, match='more than 0'):
        compute_split_amounts('SHARE', d('100'), [{'share': d('0')}, {'share': d('0')}])


@pytest.mark.parametrize('split_type,field', [
    ('UNEQUAL', 'owed_amount'), ('PERCENTAGE', 'percentage'), ('SHARE', 'share'),
])
def test_missing_value_is_an_error(split_type, field):
    with pytest.raises(SplitError, match='Every participant needs'):
        compute_split_amounts(split_type, d('100'), [{field: d('100')}, {}])


def test_no_participants_is_an_error():
    with pytest.raises(SplitError, match='at least one'):
        compute_split_amounts('EQUAL', d('100'), [])
