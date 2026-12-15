"""Database schema. The design and its reasons are in docs/data-model.md and DECISIONS.md.

Conventions:
- Money is Decimal(12, 2) in the stated currency; all arithmetic lives in money.py.
- Financial records are soft-deleted (`deleted_at`) and never removed.
- Foreign keys from financial tables to User use PROTECT, so deleting an account
  can't erase ledger history (D14).
"""

import secrets

from django.contrib.auth.models import User
from django.db import models

MONEY = {'max_digits': 12, 'decimal_places': 2}
RATE = {'max_digits': 18, 'decimal_places': 8}
DEFAULT_CURRENCY = 'INR'


class Source(models.TextChoices):
    MANUAL = 'MANUAL', 'Entered by hand'
    IMPORT = 'IMPORT', 'Imported'


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)


# --- Identity ----------------------------------------------------------------


class Profile(models.Model):
    """Extra details for a User. Created automatically for every user (see signals.py)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    display_name = models.CharField(max_length=100, blank=True)
    # People added by name who have no login yet. Their User has an unusable password (D15).
    is_placeholder = models.BooleanField(default=False)
    default_currency = models.CharField(max_length=3, default=DEFAULT_CURRENCY)

    def __str__(self):
        return self.display_name or self.user.username


def display_name(user):
    """The name to show for a user: the profile's display name, else the username."""
    profile = getattr(user, 'profile', None)
    return (profile.display_name if profile else '') or user.username


# --- Groups ------------------------------------------------------------------


class Group(models.Model):
    name = models.CharField(max_length=255)
    base_currency = models.CharField(max_length=3, default=DEFAULT_CURRENCY)
    simplify_debts = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='groups_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = SoftDeleteQuerySet.as_manager()

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    """One period of membership. A person can have several periods in a group (D2).

    "Member on date D" means joined_on <= D and (left_on is null or D <= left_on).
    Periods of the same person must not overlap; membership.py enforces that.
    """

    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Admin'
        MEMBER = 'MEMBER', 'Member'

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='memberships')
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='group_memberships')
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    joined_on = models.DateField()
    left_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['joined_on', 'id']

    def __str__(self):
        return f"{self.user.username} in {self.group.name} from {self.joined_on}"


def new_invite_token():
    return secrets.token_urlsafe(24)


class GroupInvite(models.Model):
    """A single-use link that adds whoever accepts it to the group."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='invites')
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='invites_created'
    )
    token = models.CharField(max_length=64, unique=True, default=new_invite_token)
    expires_at = models.DateTimeField()
    used_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='invites_used'
    )
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Invite to {self.group.name}"


# --- Ledger ------------------------------------------------------------------


class Expense(models.Model):
    class SplitType(models.TextChoices):
        EQUAL = 'EQUAL', 'Equal'
        EXACT = 'EXACT', 'Exact amounts'
        PERCENTAGE = 'PERCENTAGE', 'Percentage'
        SHARES = 'SHARES', 'Shares'

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='expenses')
    description = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    date = models.DateField(help_text='When the expense happened, not when it was entered.')
    # Negative amounts are refunds (anomaly #5); they reverse in the same proportions.
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3, default=DEFAULT_CURRENCY)
    # 1 unit of `currency` in the group's base currency, saved when recorded (D8).
    fx_rate = models.DecimalField(**RATE, default=1)
    split_type = models.CharField(max_length=15, choices=SplitType.choices, default=SplitType.EQUAL)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    import_row = models.ForeignKey(
        'ImportRow', on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses'
    )
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name='expenses_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = SoftDeleteQuerySet.as_manager()

    def __str__(self):
        return f"{self.description} ({self.amount} {self.currency})"


class ExpenseShare(models.Model):
    """One person's part in an expense: what they paid and what they bear (D6).

    sum(paid_amount) == amount and sum(owed_amount) == amount, exactly.
    """

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name='shares')
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='expense_shares')
    paid_amount = models.DecimalField(**MONEY, default=0)
    owed_amount = models.DecimalField(**MONEY, default=0)
    # What was entered: the exact amount, percentage or share count. Null for EQUAL.
    split_input = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['expense', 'user'], name='unique_share_per_user'),
        ]

    def __str__(self):
        return f"{self.user.username}: paid {self.paid_amount}, owes {self.owed_amount}"


class Settlement(models.Model):
    """A payment from one member to another. from_user's balance goes up by the amount."""

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='settlements')
    from_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='settlements_paid')
    to_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='settlements_received')
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3, default=DEFAULT_CURRENCY)
    fx_rate = models.DecimalField(**RATE, default=1)
    date = models.DateField()
    note = models.TextField(blank=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    import_row = models.ForeignKey(
        'ImportRow', on_delete=models.SET_NULL, null=True, blank=True, related_name='settlements'
    )
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name='settlements_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = SoftDeleteQuerySet.as_manager()

    def __str__(self):
        return f"{self.from_user.username} paid {self.to_user.username} {self.amount} {self.currency}"


class FxRate(models.Model):
    """Reference rates used to pre-fill fx_rate. Maintained by hand for the MVP (D8)."""

    from_currency = models.CharField(max_length=3)
    to_currency = models.CharField(max_length=3)
    date = models.DateField()
    rate = models.DecimalField(**RATE)
    source = models.CharField(max_length=100, default='manual')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['from_currency', 'to_currency', 'date'], name='unique_rate_per_day'
            ),
        ]

    def __str__(self):
        return f"1 {self.from_currency} = {self.rate} {self.to_currency} on {self.date}"


# --- Import ------------------------------------------------------------------


class ImportBatch(models.Model):
    """One uploaded file, reviewed and committed as a unit (D12)."""

    class Status(models.TextChoices):
        REVIEW = 'REVIEW', 'In review'
        COMMITTED = 'COMMITTED', 'Committed'
        DISCARDED = 'DISCARDED', 'Discarded'

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='import_batches')
    uploaded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='import_batches')
    filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REVIEW)
    # Batch-level review state, e.g. the inferred date runs and their approvals.
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    committed_at = models.DateTimeField(null=True, blank=True)
    committed_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name='import_batches_committed'
    )

    def __str__(self):
        return f"{self.filename} → {self.group.name} ({self.status})"


class ImportRow(models.Model):
    class Status(models.TextChoices):
        CLEAN = 'CLEAN', 'Clean'
        NEEDS_REVIEW = 'NEEDS_REVIEW', 'Needs review'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        COMMITTED = 'COMMITTED', 'Committed'

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name='rows')
    line_number = models.PositiveIntegerField()
    raw = models.JSONField(help_text='The original cells exactly as read.')
    parsed = models.JSONField(default=dict, help_text="The importer's normalised reading.")
    # [{code, message, handling: AUTO|REVIEW, suggestion}]; codes from docs/import-anomalies.md
    anomalies = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.CLEAN)
    resolution = models.JSONField(null=True, blank=True, help_text='The final values approved.')
    resolved_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='import_rows_resolved'
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    duplicate_of = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='possible_duplicates'
    )

    class Meta:
        ordering = ['line_number']
        constraints = [
            models.UniqueConstraint(fields=['batch', 'line_number'], name='unique_line_per_batch'),
        ]

    def __str__(self):
        return f"Line {self.line_number} of {self.batch.filename} ({self.status})"


class NameAlias(models.Model):
    """Remembers which member an imported name refers to, per group."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='name_aliases')
    raw_name = models.CharField(max_length=255, help_text='Trimmed and lowercased.')
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='name_aliases')
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='name_aliases_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['group', 'raw_name'], name='unique_alias_per_group'),
        ]

    def save(self, *args, **kwargs):
        self.raw_name = self.raw_name.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"'{self.raw_name}' → {self.user.username}"


# --- Audit -------------------------------------------------------------------


class ActivityEvent(models.Model):
    """The audit log (D14). Also the source of each group's activity feed."""

    class Verb(models.TextChoices):
        CREATED = 'CREATED', 'Created'
        UPDATED = 'UPDATED', 'Updated'
        DELETED = 'DELETED', 'Deleted'
        RESTORED = 'RESTORED', 'Restored'
        IMPORTED = 'IMPORTED', 'Imported'

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name='activity')
    actor = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity'
    )
    verb = models.CharField(max_length=10, choices=Verb.choices)
    target_type = models.CharField(max_length=30)
    target_id = models.PositiveBigIntegerField(null=True, blank=True)
    summary = models.CharField(max_length=255, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"{self.verb} {self.target_type} {self.target_id}"


# --- Legacy staging (removed by the importer rewrite, BUILD_PLAN 1.6) ---------


class StagedExpense(models.Model):
    """The Phase 0 holding table for CSV rows. Replaced by ImportBatch and ImportRow."""

    STATUS_CHOICES = [
        ('PENDING', 'Pending Review'),
        ('RESOLVED', 'Resolved & Imported'),
        ('REJECTED', 'Rejected / Deleted'),
    ]

    raw_date = models.CharField(max_length=50, blank=True, null=True)
    raw_description = models.CharField(max_length=255, blank=True, null=True)
    raw_paid_by = models.CharField(max_length=255, blank=True, null=True)
    raw_amount = models.CharField(max_length=50, blank=True, null=True)
    raw_currency = models.CharField(max_length=10, blank=True, null=True)
    raw_split_type = models.CharField(max_length=50, blank=True, null=True)
    raw_split_with = models.TextField(blank=True, null=True)
    raw_split_details = models.TextField(blank=True, null=True)
    raw_notes = models.TextField(blank=True, null=True)
    uploaded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='staged_expenses'
    )
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='PENDING')
    anomalies = models.JSONField(default=dict, blank=True)
    imported_expense = models.ForeignKey(Expense, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Staged: {self.raw_description} (Status: {self.status})"
