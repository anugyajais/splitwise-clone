"""Group balances (DECISIONS.md D3, D9; formula in docs/data-model.md §4).

For each member m of a group with base currency B:

    net(m) = Σ expenses e:          base(e, paid(m)) − base(e, owed(m))
           + Σ settlements from m:  base(s)
           − Σ settlements to m:    base(s)

net > 0 means m is owed money; net < 0 means m owes money. Each expense's total is
converted to B once, then divided across its shares with allocate(), so the base
amounts add up exactly and the nets always sum to zero.

The breakdown for m is the list of terms in that sum, so every balance can be
traced back to the expenses and payments behind it.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from . import money
from .models import Expense, GroupMembership, Settlement, display_name


@dataclass
class GroupBalances:
    base_currency: str
    nets: dict = field(default_factory=dict)       # user_id -> Decimal
    terms: dict = field(default_factory=dict)      # user_id -> [term dict]
    transfers: list = field(default_factory=list)  # [(from_id, to_id, Decimal)]
    users: dict = field(default_factory=dict)      # user_id -> User


def _payer_id(shares):
    payers = [share.user_id for share in shares if share.paid_amount]
    return payers[0] if len(payers) == 1 else None


def compute(group):
    """Nets, breakdown terms and suggested transfers for a group, in one pass."""
    result = GroupBalances(base_currency=group.base_currency)
    memberships = GroupMembership.objects.filter(group=group).select_related('user__profile')
    for m in memberships:
        result.users[m.user_id] = m.user
    nets = defaultdict(lambda: money.ZERO)
    terms = defaultdict(list)
    debts = defaultdict(lambda: money.ZERO)  # (debtor, creditor) -> base amount, for pairwise mode

    expenses = (
        Expense.objects.alive().filter(group=group)
        .prefetch_related('shares__user__profile')
        .order_by('date', 'id')
    )
    for expense in expenses:
        shares = list(expense.shares.all())
        payer_id = _payer_id(shares)
        paid = {s.user_id: s.paid_amount for s in shares}
        owed = {s.user_id: s.owed_amount for s in shares}
        base_paid = money.convert_parts(expense.amount, expense.fx_rate, paid, payer_id)
        base_owed = money.convert_parts(expense.amount, expense.fx_rate, owed, payer_id)

        effects = {}
        for share in shares:
            result.users.setdefault(share.user_id, share.user)
            effect = base_paid[share.user_id] - base_owed[share.user_id]
            effects[share.user_id] = effect
            nets[share.user_id] += effect
            terms[share.user_id].append({
                'type': 'expense',
                'id': expense.pk,
                'date': expense.date.isoformat(),
                'description': expense.description,
                'currency': expense.currency,
                'fx_rate': str(expense.fx_rate),
                'paid': str(share.paid_amount),
                'owed': str(share.owed_amount),
                'amount': str(share.paid_amount - share.owed_amount),
                'base_paid': str(base_paid[share.user_id]),
                'base_owed': str(base_owed[share.user_id]),
                'base_amount': str(effect),
            })
        _add_pairwise(debts, effects, payer_id)

    settlements = (
        Settlement.objects.alive().filter(group=group)
        .select_related('from_user__profile', 'to_user__profile')
        .order_by('date', 'id')
    )
    for settlement in settlements:
        base = money.to_base(settlement.amount, settlement.fx_rate)
        payer, payee = settlement.from_user, settlement.to_user
        result.users.setdefault(payer.pk, payer)
        result.users.setdefault(payee.pk, payee)
        nets[payer.pk] += base
        nets[payee.pk] -= base
        debts[(payee.pk, payer.pk)] += base
        common = {
            'type': 'settlement',
            'id': settlement.pk,
            'date': settlement.date.isoformat(),
            'currency': settlement.currency,
            'fx_rate': str(settlement.fx_rate),
        }
        terms[payer.pk].append({
            **common,
            'description': f"Paid {display_name(payee)}",
            'amount': str(settlement.amount),
            'base_amount': str(base),
        })
        terms[payee.pk].append({
            **common,
            'description': f"Received from {display_name(payer)}",
            'amount': str(-settlement.amount),
            'base_amount': str(-base),
        })

    for user_id in result.users:
        result.nets[user_id] = nets[user_id]
        result.terms[user_id] = sorted(terms[user_id], key=lambda t: (t['date'], t['type'], t['id']))

    result.transfers = simplify(result.nets) if group.simplify_debts else _net_pairs(debts)
    return result


def _add_pairwise(debts, effects, payer_id):
    """Record who owes whom for one expense: each debtor owes the payers, in proportion."""
    creditors = {uid: amount for uid, amount in effects.items() if amount > 0}
    if not creditors:
        return
    for debtor, amount in effects.items():
        if amount >= 0:
            continue
        parts = money.allocate(-amount, creditors, payer_id)
        for creditor, part in parts.items():
            debts[(debtor, creditor)] += part


def _net_pairs(debts):
    """Offset debts in both directions between each pair of people."""
    transfers = []
    pairs = {tuple(sorted(pair)) for pair in debts}
    for a, b in sorted(pairs):
        difference = debts.get((a, b), money.ZERO) - debts.get((b, a), money.ZERO)
        if difference > 0:
            transfers.append((a, b, difference))
        elif difference < 0:
            transfers.append((b, a, -difference))
    return sorted(transfers, key=lambda t: (-t[2], t[0], t[1]))


def simplify(nets):
    """Greedy match (D9): the biggest debtor pays the biggest creditor, repeatedly.

    Needs at most n − 1 payments. Ties are broken by user id so results are stable.
    """
    balances = {uid: Decimal(amount) for uid, amount in nets.items() if amount}
    transfers = []
    while True:
        creditors = sorted((uid for uid, a in balances.items() if a > 0), key=lambda u: (-balances[u], u))
        debtors = sorted((uid for uid, a in balances.items() if a < 0), key=lambda u: (balances[u], u))
        if not creditors or not debtors:
            break
        creditor, debtor = creditors[0], debtors[0]
        amount = min(balances[creditor], -balances[debtor])
        transfers.append((debtor, creditor, amount))
        balances[creditor] -= amount
        balances[debtor] += amount
    return transfers
