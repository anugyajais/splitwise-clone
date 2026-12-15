"""Request parsing and response shapes. Business rules live in the service modules
(ledger.py, membership.py, balances.py); serializers only check input types and
turn ids into objects."""

from decimal import Decimal

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from . import accounts, membership
from .ledger import ExpenseData, SettlementData
from .models import (
    ActivityEvent,
    Expense,
    ExpenseShare,
    Group,
    GroupInvite,
    GroupMembership,
    ImportBatch,
    ImportRow,
    Settlement,
    display_name,
)

POSITIVE_MONEY = {'max_digits': 12, 'decimal_places': 2, 'min_value': Decimal('0.01')}
RATE_FIELD = {'max_digits': 18, 'decimal_places': 8, 'min_value': Decimal('0.00000001')}


def clean_currency(value):
    code = value.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise serializers.ValidationError("Use a 3-letter currency code such as INR or USD.")
    return code


# --- Users and accounts --------------------------------------------------------


class UserSerializer(serializers.ModelSerializer):
    """How a person appears to others. No email: co-members don't need it."""
    display_name = serializers.SerializerMethodField()
    is_placeholder = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'display_name', 'is_placeholder']

    def get_display_name(self, user):
        return display_name(user)

    def get_is_placeholder(self, user):
        profile = getattr(user, 'profile', None)
        return bool(profile and profile.is_placeholder)


class MeSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(source='profile.display_name', max_length=100)
    default_currency = serializers.CharField(source='profile.default_currency', max_length=3)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'display_name', 'default_currency']
        read_only_fields = ['id', 'username']

    def validate_default_currency(self, value):
        return clean_currency(value)

    def update(self, user, validated_data):
        profile_data = validated_data.pop('profile', {})
        if 'email' in validated_data:
            user.email = validated_data['email']
            user.save(update_fields=['email'])
        for key, value in profile_data.items():
            setattr(user.profile, key, value)
        user.profile.save()
        return user


class SignupSerializer(serializers.Serializer):
    username = serializers.RegexField(
        r'^[\w.@+-]+$', max_length=150,
        error_messages={'invalid': "Use letters, numbers and @ . + - _ only."},
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    display_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    def validate_username(self, value):
        if value.lower().startswith('guest-'):
            raise serializers.ValidationError("Usernames starting with 'guest-' are reserved.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("That username is taken.")
        return value

    def validate_email(self, value):
        if value and User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with that email already exists.")
        return value

    def validate(self, attrs):
        candidate = User(username=attrs['username'], email=attrs.get('email', ''))
        try:
            validate_password(attrs['password'], user=candidate)
        except Exception as exc:  # Django's ValidationError carries a list of messages
            raise serializers.ValidationError({'password': list(getattr(exc, 'messages', [str(exc)]))})
        return attrs

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
        )
        name = (validated_data.get('display_name') or '').strip()
        if name:
            user.profile.display_name = name
            user.profile.save(update_fields=['display_name'])
        return user


class LoginSerializer(TokenObtainPairSerializer):
    """simplejwt's login, also accepting an email address in the username field."""

    def validate(self, attrs):
        user = accounts.user_for_login(attrs.get(self.username_field))
        if user is not None:
            attrs[self.username_field] = user.get_username()
        return super().validate(attrs)


# --- Groups and membership -------------------------------------------------------


class MembershipSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = GroupMembership
        fields = ['id', 'user', 'role', 'joined_on', 'left_on']


class GroupSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    memberships = MembershipSerializer(many=True, read_only=True)
    my_role = serializers.SerializerMethodField()
    is_current_member = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = [
            'id', 'name', 'base_currency', 'simplify_debts', 'created_by', 'created_at',
            'memberships', 'my_role', 'is_current_member',
        ]
        read_only_fields = ['created_at']

    def validate_base_currency(self, value):
        value = clean_currency(value)
        group = self.instance
        if group and value != group.base_currency and (
            group.expenses.exists() or group.settlements.exists()
        ):
            raise serializers.ValidationError(
                "The base currency can't change once the group has expenses or payments, "
                "because their saved exchange rates are into the current currency."
            )
        return value

    def _current(self, group):
        user = self.context['request'].user
        return [m for m in group.memberships.all() if m.user_id == user.pk and _active_today(m)]

    def get_my_role(self, group):
        current = self._current(group)
        return current[0].role if current else None

    def get_is_current_member(self, group):
        return bool(self._current(group))


def _active_today(m):
    today = timezone.localdate()
    return m.joined_on <= today and (m.left_on is None or today <= m.left_on)


class MembershipCreateSerializer(serializers.Serializer):
    """Add a period for an existing member (user_id), or a placeholder by name."""
    user_id = serializers.IntegerField(required=False)
    display_name = serializers.CharField(max_length=100, required=False)
    role = serializers.ChoiceField(choices=GroupMembership.Role.choices, default=GroupMembership.Role.MEMBER)
    joined_on = serializers.DateField()
    left_on = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        has_user, has_name = 'user_id' in attrs, bool((attrs.get('display_name') or '').strip())
        if has_user == has_name:
            raise serializers.ValidationError(
                "Give either user_id (another period for an existing member) or display_name (a new placeholder)."
            )
        if has_user:
            group = self.context['group']
            if attrs['user_id'] not in membership.ever_member_ids(group):
                raise serializers.ValidationError(
                    {'user_id': "Only people already in the group can be given another period. Invite new people with a link."}
                )
            attrs['user'] = User.objects.get(pk=attrs['user_id'])
        return attrs


class MembershipUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=GroupMembership.Role.choices, required=False)
    joined_on = serializers.DateField(required=False)
    left_on = serializers.DateField(required=False, allow_null=True)


class InviteSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    group_name = serializers.CharField(source='group.name', read_only=True)
    group_id = serializers.IntegerField(source='group.id', read_only=True)

    class Meta:
        model = GroupInvite
        fields = ['token', 'group_id', 'group_name', 'created_by', 'expires_at', 'used_at']


class ActivitySerializer(serializers.ModelSerializer):
    actor = UserSerializer(read_only=True)

    class Meta:
        model = ActivityEvent
        fields = ['id', 'actor', 'verb', 'target_type', 'target_id', 'summary', 'before', 'after', 'created_at']


# --- Ledger ------------------------------------------------------------------------


class ShareSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = ExpenseShare
        fields = ['user', 'paid_amount', 'owed_amount', 'split_input']


class ExpenseSerializer(serializers.ModelSerializer):
    """Read representation of an expense."""
    shares = ShareSerializer(many=True, read_only=True)
    paid_by = serializers.SerializerMethodField()
    created_by = UserSerializer(read_only=True)
    base_amount = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            'id', 'group', 'description', 'notes', 'date', 'amount', 'currency', 'fx_rate',
            'base_amount', 'split_type', 'source', 'paid_by', 'shares',
            'created_by', 'created_at', 'updated_at', 'deleted_at',
        ]

    def get_paid_by(self, expense):
        payers = [share.user for share in expense.shares.all() if share.paid_amount]
        return UserSerializer(payers[0]).data if len(payers) == 1 else None

    def get_base_amount(self, expense):
        from .money import to_base
        return str(to_base(expense.amount, expense.fx_rate))


class SplitEntrySerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    # The amount (EXACT), percentage (PERCENTAGE) or share count (SHARES). Ignored for EQUAL.
    value = serializers.DecimalField(
        max_digits=12, decimal_places=4, required=False, allow_null=True, min_value=Decimal('0')
    )


def _members_by_id(group, ids, field_name):
    """Turn user ids into Users, accepting only people who have been in the group."""
    known = membership.ever_member_ids(group)
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise serializers.ValidationError({field_name: "Everyone must be a member of this group."})
    users = {u.pk: u for u in User.objects.filter(pk__in=ids).select_related('profile')}
    return [users[i] for i in ids]


class ExpenseWriteSerializer(serializers.Serializer):
    """Input for creating (all fields) or editing (any subset) an expense."""
    group = serializers.PrimaryKeyRelatedField(queryset=Group.objects.alive())
    description = serializers.CharField(max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    date = serializers.DateField()
    amount = serializers.DecimalField(**POSITIVE_MONEY)
    currency = serializers.CharField(max_length=3, required=False)
    fx_rate = serializers.DecimalField(**RATE_FIELD, required=False, allow_null=True)
    split_type = serializers.ChoiceField(choices=Expense.SplitType.choices, default=Expense.SplitType.EQUAL)
    paid_by = serializers.IntegerField(required=False)
    splits = SplitEntrySerializer(many=True)

    def validate_currency(self, value):
        return clean_currency(value)

    def validate_splits(self, value):
        if not value:
            raise serializers.ValidationError("Choose at least one person to split with.")
        return value

    def to_expense_data(self, base=None):
        """Merge the validated input over `base` (the current expense when editing)."""
        attrs = self.validated_data
        request_user = self.context['request'].user
        group = base.group if base else attrs['group']

        payer = base.payer if base else request_user
        if 'paid_by' in attrs:
            payer = _members_by_id(group, [attrs['paid_by']], 'paid_by')[0]

        participants = base.participants if base else []
        if 'splits' in attrs:
            entries = attrs['splits']
            users = _members_by_id(group, [e['user_id'] for e in entries], 'splits')
            participants = [(user, entry.get('value')) for user, entry in zip(users, entries)]

        def pick(name, default=None):
            if name in attrs:
                return attrs[name]
            return getattr(base, name) if base else default

        currency = pick('currency', group.base_currency)
        fx_rate = attrs['fx_rate'] if 'fx_rate' in attrs else None
        if base and 'fx_rate' not in attrs and currency == base.currency and pick('date') == base.date:
            fx_rate = base.fx_rate  # keep the saved rate unless the currency or date changed

        return ExpenseData(
            group=group,
            description=pick('description'),
            notes=pick('notes', ''),
            date=pick('date'),
            amount=pick('amount'),
            currency=currency,
            fx_rate=fx_rate,
            split_type=pick('split_type', Expense.SplitType.EQUAL),
            payer=payer,
            participants=participants,
        )


class SettlementSerializer(serializers.ModelSerializer):
    from_user = UserSerializer(read_only=True)
    to_user = UserSerializer(read_only=True)
    created_by = UserSerializer(read_only=True)
    base_amount = serializers.SerializerMethodField()

    class Meta:
        model = Settlement
        fields = [
            'id', 'group', 'from_user', 'to_user', 'amount', 'currency', 'fx_rate', 'base_amount',
            'date', 'note', 'source', 'created_by', 'created_at', 'updated_at', 'deleted_at',
        ]

    def get_base_amount(self, settlement):
        from .money import to_base
        return str(to_base(settlement.amount, settlement.fx_rate))


class SettlementWriteSerializer(serializers.Serializer):
    group = serializers.PrimaryKeyRelatedField(queryset=Group.objects.alive())
    from_user = serializers.IntegerField(required=False)
    to_user = serializers.IntegerField()
    amount = serializers.DecimalField(**POSITIVE_MONEY)
    currency = serializers.CharField(max_length=3, required=False)
    fx_rate = serializers.DecimalField(**RATE_FIELD, required=False, allow_null=True)
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_currency(self, value):
        return clean_currency(value)

    def to_settlement_data(self, base=None):
        attrs = self.validated_data
        group = base.group if base else attrs['group']

        def pick(name, default=None):
            if name in attrs:
                return attrs[name]
            return getattr(base, name) if base else default

        from_user = base.from_user if base else self.context['request'].user
        if 'from_user' in attrs:
            from_user = _members_by_id(group, [attrs['from_user']], 'from_user')[0]
        to_user = base.to_user if base else None
        if 'to_user' in attrs:
            to_user = _members_by_id(group, [attrs['to_user']], 'to_user')[0]

        currency = pick('currency', group.base_currency)
        fx_rate = attrs['fx_rate'] if 'fx_rate' in attrs else None
        if base and 'fx_rate' not in attrs and currency == base.currency and pick('date') == base.date:
            fx_rate = base.fx_rate

        return SettlementData(
            group=group,
            from_user=from_user,
            to_user=to_user,
            amount=pick('amount'),
            currency=currency,
            fx_rate=fx_rate,
            date=pick('date'),
            note=pick('note', ''),
        )



# --- Import ----------------------------------------------------------------------------


class ImportBatchSerializer(serializers.ModelSerializer):
    uploaded_by = UserSerializer(read_only=True)
    committed_by = UserSerializer(read_only=True)
    date_runs = serializers.SerializerMethodField()
    counts = serializers.SerializerMethodField()

    class Meta:
        model = ImportBatch
        fields = [
            'id', 'group', 'filename', 'status', 'uploaded_by', 'created_at',
            'committed_by', 'committed_at', 'date_runs', 'counts',
        ]

    def get_date_runs(self, batch):
        return batch.meta.get('date_runs', [])

    def get_counts(self, batch):
        counts = {status: 0 for status, _ in ImportRow.Status.choices}
        for status in batch.rows.values_list('status', flat=True):
            counts[status] += 1
        return counts


class ImportRowSerializer(serializers.ModelSerializer):
    resolved_by = UserSerializer(read_only=True)
    duplicate_of_line = serializers.IntegerField(source='duplicate_of.line_number', read_only=True, default=None)

    class Meta:
        model = ImportRow
        fields = [
            'id', 'line_number', 'raw', 'parsed', 'anomalies', 'status', 'resolution',
            'resolved_by', 'resolved_at', 'duplicate_of_line',
        ]
