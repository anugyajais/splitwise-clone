"""balances.py and GET /api/groups/{id}/balances/ (D3, D9, docs/data-model.md §4)."""

import datetime
from decimal import Decimal

from expenses import balances, ledger
from expenses.balances import simplify
from expenses.models import Expense

D = Decimal
DAY = datetime.date(2026, 2, 10)


def add_expense(group, payer, participants, amount, split_type='EQUAL', currency='INR', fx_rate=None, actor=None):
    return ledger.create_expense(actor or payer, ledger.ExpenseData(
        group=group, description='x', date=DAY, amount=D(amount), currency=currency,
        split_type=split_type, payer=payer, participants=participants, fx_rate=fx_rate,
    ))


def add_payment(group, from_user, to_user, amount):
    return ledger.create_settlement(from_user, ledger.SettlementData(
        group=group, from_user=from_user, to_user=to_user, amount=D(amount), currency='INR', date=DAY,
    ))


def nets_by_name(result):
    return {result.users[uid].username: str(net) for uid, net in result.nets.items()}


def test_equal_split_nets(make_group, aisha, rohan, priya):
    group = make_group('Flat', [aisha, rohan, priya])
    add_expense(group, aisha, [(aisha, None), (rohan, None), (priya, None)], '100')
    # Aisha paid 100 and owes 33.34 (payer takes the paisa); the others owe 33.33 each.
    result = balances.compute(group)
    assert nets_by_name(result) == {'aisha': '66.66', 'rohan': '-33.33', 'priya': '-33.33'}
    assert sum(result.nets.values()) == 0


def test_settlement_moves_both_balances(flat, aisha, rohan):
    add_expense(flat, aisha, [(aisha, None), (rohan, None)], '100')
    add_payment(flat, rohan, aisha, '30')
    assert nets_by_name(balances.compute(flat)) == {'aisha': '20.00', 'rohan': '-20.00'}


def test_deleted_records_do_not_count(flat, aisha, rohan):
    expense = add_expense(flat, aisha, [(aisha, None), (rohan, None)], '100')
    payment = add_payment(flat, rohan, aisha, '30')
    ledger.delete_expense(aisha, expense)
    ledger.delete_settlement(aisha, payment)
    assert nets_by_name(balances.compute(flat)) == {'aisha': '0.00', 'rohan': '0.00'}


def test_foreign_currency_converted_once_then_allocated(make_group, aisha, rohan, priya):
    group = make_group('Trip', [aisha, rohan, priya])
    # 10 USD split 3 ways is 3.33 / 3.34 (payer) / 3.33 USD. The total converts once:
    # 10 × 83.3333 = 833.33 INR, divided in proportion to those USD shares:
    # 3.33/10 × 833.33 = 277.50 each for Aisha and Priya, 278.33 for Rohan.
    add_expense(group, rohan, [(aisha, None), (rohan, None), (priya, None)], '10', currency='USD', fx_rate=D('83.3333'))
    result = balances.compute(group)
    assert nets_by_name(result) == {'aisha': '-277.50', 'rohan': '555.00', 'priya': '-277.50'}
    assert sum(result.nets.values()) == 0

    term = result.terms[aisha.pk][0]
    assert term['currency'] == 'USD'
    assert term['fx_rate'] == '83.33330000'
    assert term['owed'] == '3.33'
    assert term['base_amount'] == '-277.50'


def test_refund_reverses_in_proportion(make_group, aisha, rohan):
    group = make_group('Trip', [aisha, rohan])
    add_expense(group, aisha, [(aisha, None), (rohan, None)], '150')
    refund = ledger.create_expense(aisha, ledger.ExpenseData(
        group=group, description='refund', date=DAY, amount=D('-30'), currency='INR',
        split_type='EQUAL', payer=aisha, participants=[(aisha, None), (rohan, None)],
    ))
    assert refund.amount == D('-30')
    # 150 split: Aisha +75. Refund of 30: Aisha received 30 back, each bears −15 → Aisha −15.
    assert nets_by_name(balances.compute(group)) == {'aisha': '60.00', 'rohan': '-60.00'}


def test_breakdown_terms_add_up_to_net(make_group, aisha, rohan, priya):
    group = make_group('Flat', [aisha, rohan, priya])
    add_expense(group, aisha, [(aisha, None), (rohan, None), (priya, None)], '100')
    add_expense(group, rohan, [(aisha, '1'), (priya, '3')], '50', split_type='SHARES')
    add_payment(group, priya, aisha, '20')
    result = balances.compute(group)
    for uid, net in result.nets.items():
        assert sum(D(t['base_amount']) for t in result.terms[uid]) == net


def test_simplify_is_greedy_and_stable():
    # Debtors: 1 (−100), 2 (−50). Creditors: 3 (+120), 4 (+30).
    # 1 pays 3 100; now 4 (+30) is the biggest creditor, so 2 pays 4 30, then 3 20.
    assert simplify({1: D('-100'), 2: D('-50'), 3: D('120'), 4: D('30')}) == [
        (1, 3, D('100')), (2, 4, D('30')), (2, 3, D('20')),
    ]
    assert simplify({1: D('0'), 2: D('0')}) == []


def test_pairwise_mode_when_simplification_is_off(make_group, aisha, rohan, priya):
    group = make_group('Flat', [aisha, rohan, priya], simplify_debts=False)
    add_expense(group, aisha, [(rohan, None)], '100')   # Rohan owes Aisha 100
    add_expense(group, rohan, [(priya, None)], '100')   # Priya owes Rohan 100
    result = balances.compute(group)
    names = {u: result.users[u].username for u in result.users}
    pairs = [(names[a], names[b], str(x)) for a, b, x in result.transfers]
    assert sorted(pairs) == [('priya', 'rohan', '100.00'), ('rohan', 'aisha', '100.00')]

    group.simplify_debts = True
    group.save()
    result = balances.compute(group)
    assert [(names[a], names[b], str(x)) for a, b, x in result.transfers] == [('priya', 'aisha', '100.00')]


def test_balances_endpoint(client_for, make_group, aisha, rohan, priya):
    group = make_group('Flat', [aisha, rohan, priya])
    add_expense(group, aisha, [(aisha, None), (rohan, None), (priya, None)], '90')

    response = client_for(rohan).get(f'/api/groups/{group.id}/balances/')

    assert response.status_code == 200
    assert response.data['base_currency'] == 'INR'
    assert [(b['user']['username'], b['net']) for b in response.data['balances']] == [
        ('aisha', '60.00'), ('rohan', '-30.00'), ('priya', '-30.00'),
    ]
    transfers = [(t['from_user']['username'], t['to_user']['username'], t['amount']) for t in response.data['transfers']]
    assert transfers == [('rohan', 'aisha', '30.00'), ('priya', 'aisha', '30.00')]
    assert response.data['breakdown'][str(rohan.pk)][0]['base_amount'] == '-30.00'


def test_balances_endpoint_hidden_from_outsiders(client_for, flat, outsider):
    assert client_for(outsider).get(f'/api/groups/{flat.id}/balances/').status_code == 404


def test_members_without_expenses_show_zero(flat, aisha, rohan):
    assert Expense.objects.count() == 0
    assert nets_by_name(balances.compute(flat)) == {'aisha': '0.00', 'rohan': '0.00'}
