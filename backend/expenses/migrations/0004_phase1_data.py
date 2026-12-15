"""Phase 1 schema, step 2 of 3: move existing data into the new shape.

- Every user gets a Profile.
- Each group gets an admin: its creator, or else its earliest member.
- Split type names: UNEQUAL -> EXACT, SHARE -> SHARES.
- Expense.payer + ExpenseSplit rows become ExpenseShare rows. If the old splits
  missed the total by a paisa or two (the pre-D7 rounding bug), the difference is
  given to the payer's share when the payer took part, else to the largest share,
  so every expense satisfies sum(owed) == amount.
- Expenses and settlements without a group can't be carried over automatically:
  the migration stops and says which ones to fix (assign a group in the admin).
"""

from decimal import Decimal

from django.db import migrations


def forwards(apps, schema_editor):
    User = apps.get_model('auth', 'User')
    Profile = apps.get_model('expenses', 'Profile')
    Group = apps.get_model('expenses', 'Group')
    GroupMembership = apps.get_model('expenses', 'GroupMembership')
    Expense = apps.get_model('expenses', 'Expense')
    ExpenseSplit = apps.get_model('expenses', 'ExpenseSplit')
    ExpenseShare = apps.get_model('expenses', 'ExpenseShare')
    Settlement = apps.get_model('expenses', 'Settlement')

    orphans = [f"expense {pk}" for pk in Expense.objects.filter(group__isnull=True).values_list('pk', flat=True)]
    orphans += [f"settlement {pk}" for pk in Settlement.objects.filter(group__isnull=True).values_list('pk', flat=True)]
    if orphans:
        raise RuntimeError(
            "These records have no group, and every expense and settlement needs one from Phase 1 on: "
            f"{', '.join(orphans)}. Assign each a group in the Django admin, then run migrate again."
        )

    for user in User.objects.filter(profile__isnull=True):
        Profile.objects.create(user=user, display_name=user.first_name or user.username)

    for group in Group.objects.all():
        memberships = GroupMembership.objects.filter(group=group).order_by('joined_on', 'id')
        admins = memberships.filter(user_id=group.created_by_id) if group.created_by_id else memberships.none()
        if not admins.exists():
            admins = memberships[:1]
        GroupMembership.objects.filter(pk__in=[m.pk for m in admins]).update(role='ADMIN')

    Expense.objects.filter(split_type='UNEQUAL').update(split_type='EXACT')
    Expense.objects.filter(split_type='SHARE').update(split_type='SHARES')

    for expense in Expense.objects.all():
        owed = {}
        for split in ExpenseSplit.objects.filter(expense=expense).order_by('id'):
            owed[split.user_id] = owed.get(split.user_id, Decimal('0')) + split.owed_amount

        drift = expense.amount - sum(owed.values(), Decimal('0'))
        if drift:
            if expense.payer_id in owed or not owed:
                absorber = expense.payer_id
            else:
                absorber = max(owed, key=lambda user_id: (owed[user_id], -user_id))
            owed[absorber] = owed.get(absorber, Decimal('0')) + drift

        exact = expense.split_type == 'EXACT'
        for user_id in sorted(set(owed) | {expense.payer_id}):
            ExpenseShare.objects.create(
                expense=expense,
                user_id=user_id,
                paid_amount=expense.amount if user_id == expense.payer_id else Decimal('0'),
                owed_amount=owed.get(user_id, Decimal('0')),
                split_input=owed.get(user_id) if exact and user_id in owed else None,
            )
        expense.created_by_id = expense.payer_id
        expense.save(update_fields=['created_by'])

    for settlement in Settlement.objects.filter(created_by__isnull=True):
        settlement.created_by_id = settlement.from_user_id
        settlement.save(update_fields=['created_by'])


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0003_phase1_schema'),
    ]

    operations = [
        # Not reversible: the old single-payer shape can't hold every new record.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
