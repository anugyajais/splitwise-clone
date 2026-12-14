from decimal import Decimal

from django.contrib.auth.models import User
from rest_framework import serializers

from .membership import is_current_member
from .models import Expense, ExpenseSplit, Group, GroupMember, Settlement, StagedExpense
from .splits import SplitError, compute_split_amounts

POSITIVE_AMOUNT = {'max_digits': 12, 'decimal_places': 2, 'min_value': Decimal('0.01')}


def _validate_currency(value):
    code = value.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise serializers.ValidationError("Use a 3-letter currency code such as INR or USD.")
    return code


class UserSerializer(serializers.ModelSerializer):
    # No email: other members don't need it, and /users/ is visible to co-members.
    class Meta:
        model = User
        fields = ['id', 'username']


class GroupMemberSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = GroupMember
        fields = ['id', 'user', 'joined_date', 'left_date']


class GroupSerializer(serializers.ModelSerializer):
    members = GroupMemberSerializer(many=True, read_only=True)
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = Group
        fields = ['id', 'name', 'created_by', 'created_at', 'members']


class ExpenseSplitSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = ExpenseSplit
        fields = ['id', 'user', 'owed_amount']


class ExpenseSerializer(serializers.ModelSerializer):
    """Read representation of an expense and its splits."""
    splits = ExpenseSplitSerializer(many=True, read_only=True)
    payer = UserSerializer(read_only=True)

    class Meta:
        model = Expense
        fields = [
            'id', 'group', 'payer', 'amount', 'currency', 'description',
            'split_type', 'date', 'created_at', 'splits',
        ]


class SplitInputSerializer(serializers.Serializer):
    user_id = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), source='user')
    owed_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('0'), required=False, allow_null=True
    )
    percentage = serializers.DecimalField(
        max_digits=7, decimal_places=4, min_value=Decimal('0'), required=False, allow_null=True
    )
    share = serializers.DecimalField(
        max_digits=10, decimal_places=4, min_value=Decimal('0'), required=False, allow_null=True
    )


class ExpenseCreateSerializer(serializers.ModelSerializer):
    """Validates a new expense and works out its splits before anything is saved."""
    group = serializers.PrimaryKeyRelatedField(queryset=Group.objects.all())
    amount = serializers.DecimalField(**POSITIVE_AMOUNT)
    splits = SplitInputSerializer(many=True, write_only=True)

    class Meta:
        model = Expense
        fields = ['group', 'amount', 'currency', 'description', 'split_type', 'date', 'splits']
        extra_kwargs = {'date': {'required': True}}

    def validate_currency(self, value):
        return _validate_currency(value)

    def validate_group(self, group):
        if not is_current_member(self.context['request'].user, group):
            raise serializers.ValidationError("You are not a current member of this group.")
        return group

    def validate(self, attrs):
        group, splits = attrs['group'], attrs['splits']
        users = [entry['user'] for entry in splits]
        if len({u.pk for u in users}) != len(users):
            raise serializers.ValidationError({'splits': "Each participant can appear only once."})

        member_ids = set(
            GroupMember.objects.filter(group=group, user__in=users).values_list('user_id', flat=True)
        )
        outsiders = [u.username for u in users if u.pk not in member_ids]
        if outsiders:
            raise serializers.ValidationError(
                {'splits': f"Not members of this group: {', '.join(outsiders)}."}
            )

        try:
            amounts = compute_split_amounts(
                attrs.get('split_type', 'EQUAL'), attrs['amount'], splits
            )
        except SplitError as exc:
            raise serializers.ValidationError({'splits': str(exc)})
        attrs['split_amounts'] = list(zip(users, amounts))
        return attrs

    def create(self, validated_data):
        validated_data.pop('splits')
        split_amounts = validated_data.pop('split_amounts')
        expense = Expense.objects.create(**validated_data)
        ExpenseSplit.objects.bulk_create(
            ExpenseSplit(expense=expense, user=user, owed_amount=amount)
            for user, amount in split_amounts
        )
        return expense


class SettlementSerializer(serializers.ModelSerializer):
    payer = UserSerializer(read_only=True)
    payee = UserSerializer(read_only=True)
    payee_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), source='payee', write_only=True
    )
    group = serializers.PrimaryKeyRelatedField(queryset=Group.objects.all())
    amount = serializers.DecimalField(**POSITIVE_AMOUNT)

    class Meta:
        model = Settlement
        fields = ['id', 'payer', 'payee', 'payee_id', 'group', 'amount', 'currency', 'date']

    def validate_currency(self, value):
        return _validate_currency(value)

    def validate_group(self, group):
        if not is_current_member(self.context['request'].user, group):
            raise serializers.ValidationError("You are not a current member of this group.")
        return group

    def validate(self, attrs):
        payee, group = attrs['payee'], attrs['group']
        if payee == self.context['request'].user:
            raise serializers.ValidationError({'payee_id': "You can't record a payment to yourself."})
        if not GroupMember.objects.filter(group=group, user=payee).exists():
            raise serializers.ValidationError({'payee_id': "The payee is not a member of this group."})
        return attrs


class StagedExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = StagedExpense
        exclude = ['uploaded_by']
