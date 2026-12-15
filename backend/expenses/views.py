import datetime
import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action, api_view, parser_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from . import accounts, activity, balances, ledger, membership
from .fx import lookup_rate
from .ledger import LedgerError
from .membership import MembershipError, group_ids_for
from .models import (
    ActivityEvent,
    Expense,
    ExpenseShare,
    Group,
    GroupInvite,
    GroupMembership,
    Settlement,
    StagedExpense,
)
from .serializers import (
    ActivitySerializer,
    ExpenseSerializer,
    ExpenseWriteSerializer,
    GroupSerializer,
    InviteSerializer,
    LoginSerializer,
    MembershipCreateSerializer,
    MembershipSerializer,
    MembershipUpdateSerializer,
    MeSerializer,
    SettlementSerializer,
    SettlementWriteSerializer,
    SignupSerializer,
    StagedExpenseSerializer,
    UserSerializer,
)
from .services import CSVFormatError, process_csv_import

logger = logging.getLogger(__name__)

INVITE_LIFETIME = datetime.timedelta(days=7)

# Every view relies on the default IsAuthenticated permission in settings unless it
# says otherwise. Querysets are limited to groups the requester is or was in
# (DECISIONS.md D13), so other groups' records return 404 rather than 403.


def as_validation_error(exc):
    """Turn a service-layer rule violation into a 400 response body."""
    return ValidationError({getattr(exc, 'field', None) or 'detail': [str(exc)]})


def user_payload(user):
    return UserSerializer(user).data


# --- Accounts --------------------------------------------------------------------


def tokens_for(user):
    refresh = RefreshToken.for_user(user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


class SignupView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = SignupSerializer
    throttle_scope = 'auth'

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {**tokens_for(user), 'user': MeSerializer(user).data}, status=status.HTTP_201_CREATED
        )


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = 'auth'


class LogoutView(generics.GenericAPIView):
    """Blacklist a refresh token so it can't be used again."""

    def post(self, request):
        try:
            RefreshToken(request.data.get('refresh', '')).blacklist()
        except TokenError:
            pass  # already invalid: the outcome the client wanted
        return Response(status=status.HTTP_205_RESET_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        return User.objects.select_related('profile').get(pk=self.request.user.pk)


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """The requester and the people who share a group with them."""
    serializer_class = UserSerializer

    def get_queryset(self):
        user = self.request.user
        return (
            User.objects.filter(Q(group_memberships__group_id__in=group_ids_for(user)) | Q(pk=user.pk))
            .select_related('profile')
            .distinct()
            .order_by('username')
        )


# --- Groups ----------------------------------------------------------------------


class GroupViewSet(viewsets.ModelViewSet):
    serializer_class = GroupSerializer

    def get_queryset(self):
        return (
            Group.objects.alive()
            .filter(id__in=group_ids_for(self.request.user))
            .select_related('created_by__profile')
            .prefetch_related(
                Prefetch('memberships', GroupMembership.objects.select_related('user__profile'))
            )
            .order_by('name')
        )

    def _require_admin(self, group):
        if not membership.is_admin(self.request.user, group):
            raise PermissionDenied("Only group admins can do this.")

    @transaction.atomic
    def perform_create(self, serializer):
        user = self.request.user
        group = serializer.save(created_by=user)
        GroupMembership.objects.create(
            group=group, user=user, role=GroupMembership.Role.ADMIN, joined_on=timezone.localdate()
        )
        activity.record(group, user, ActivityEvent.Verb.CREATED, 'group', group.pk,
                        summary=f"created the group '{group.name}'")

    @transaction.atomic
    def perform_update(self, serializer):
        self._require_admin(serializer.instance)
        group = serializer.save()
        activity.record(group, self.request.user, ActivityEvent.Verb.UPDATED, 'group', group.pk,
                        summary="changed the group settings", after=dict(serializer.validated_data))

    @transaction.atomic
    def perform_destroy(self, group):
        self._require_admin(group)
        if any(balances.compute(group).nets.values()):
            raise ValidationError({'detail': ["Settle every balance before deleting the group."]})
        group.deleted_at = timezone.now()
        group.save(update_fields=['deleted_at', 'updated_at'])
        activity.record(group, self.request.user, ActivityEvent.Verb.DELETED, 'group', group.pk,
                        summary=f"deleted the group '{group.name}'")

    @action(detail=True, methods=['get'])
    def balances(self, request, pk=None):
        group = self.get_object()
        result = balances.compute(group)
        users = result.users
        return Response({
            'base_currency': result.base_currency,
            'simplify_debts': group.simplify_debts,
            'balances': [
                {'user': user_payload(users[uid]), 'net': str(net)}
                for uid, net in sorted(result.nets.items(), key=lambda item: (-item[1], item[0]))
            ],
            'transfers': [
                {'from_user': user_payload(users[a]), 'to_user': user_payload(users[b]), 'amount': str(amount)}
                for a, b, amount in result.transfers
            ],
            'breakdown': {str(uid): terms for uid, terms in result.terms.items()},
        })

    @action(detail=True, methods=['get'])
    def activity(self, request, pk=None):
        group = self.get_object()
        try:
            limit = max(1, min(int(request.query_params.get('limit', 100)), 500))
        except ValueError:
            limit = 100
        events = group.activity.select_related('actor__profile')[:limit]
        return Response(ActivitySerializer(events, many=True).data)

    @action(detail=True, methods=['get'], url_path='fx-rate')
    def fx_rate(self, request, pk=None):
        """The saved rate from ?currency= into the group's base currency on ?date=."""
        group = self.get_object()
        currency = request.query_params.get('currency', '').upper()
        try:
            on_date = datetime.date.fromisoformat(request.query_params.get('date', ''))
        except ValueError:
            on_date = timezone.localdate()
        rate = lookup_rate(currency, group.base_currency, on_date) if len(currency) == 3 else None
        return Response({
            'from_currency': currency, 'to_currency': group.base_currency,
            'date': on_date.isoformat(), 'rate': str(rate) if rate is not None else None,
        })

    @action(detail=True, methods=['get', 'post'])
    def members(self, request, pk=None):
        group = self.get_object()
        if request.method == 'GET':
            rows = group.memberships.select_related('user__profile')
            return Response(MembershipSerializer(rows, many=True).data)

        self._require_admin(group)
        serializer = MembershipCreateSerializer(data=request.data, context={'group': group})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            with transaction.atomic():
                user = data.get('user') or accounts.create_placeholder(data['display_name'])
                created = membership.add_period(
                    group, user, data['joined_on'], data.get('left_on'), data['role'], actor=request.user
                )
        except MembershipError as exc:
            raise as_validation_error(exc)
        return Response(MembershipSerializer(created).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch', 'delete'], url_path=r'members/(?P<membership_id>\d+)')
    def member_detail(self, request, pk=None, membership_id=None):
        group = self.get_object()
        self._require_admin(group)
        target = get_object_or_404(GroupMembership, pk=membership_id, group=group)
        try:
            if request.method == 'DELETE':
                membership.delete_period(target, actor=request.user)
                return Response(status=status.HTTP_204_NO_CONTENT)
            serializer = MembershipUpdateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            updated = membership.update_period(target, actor=request.user, **serializer.validated_data)
        except MembershipError as exc:
            raise as_validation_error(exc)
        return Response(MembershipSerializer(updated).data)

    @action(detail=True, methods=['get', 'post'])
    def invites(self, request, pk=None):
        group = self.get_object()
        self._require_admin(group)
        if request.method == 'GET':
            open_invites = group.invites.filter(used_at__isnull=True, expires_at__gt=timezone.now())
            return Response(InviteSerializer(open_invites.order_by('-created_at'), many=True).data)
        invite = GroupInvite.objects.create(
            group=group, created_by=request.user, expires_at=timezone.now() + INVITE_LIFETIME
        )
        return Response(InviteSerializer(invite).data, status=status.HTTP_201_CREATED)


def _invite_problem(invite, user):
    if invite.used_at:
        return "This invite has already been used. Ask for a new link."
    if invite.expires_at <= timezone.now():
        return "This invite has expired. Ask for a new link."
    if invite.group.deleted_at:
        return "This group no longer exists."
    if membership.is_current_member(user, invite.group):
        return "You're already a member of this group."
    return None


@api_view(['GET'])
def invite_detail(request, token):
    invite = get_object_or_404(GroupInvite.objects.select_related('group', 'created_by__profile'), token=token)
    return Response({**InviteSerializer(invite).data, 'problem': _invite_problem(invite, request.user)})


@api_view(['POST'])
def invite_accept(request, token):
    with transaction.atomic():
        invite = get_object_or_404(GroupInvite.objects.select_for_update().select_related('group'), token=token)
        problem = _invite_problem(invite, request.user)
        if problem:
            raise ValidationError({'detail': [problem]})
        try:
            membership.add_period(invite.group, request.user, timezone.localdate(), actor=request.user)
        except MembershipError as exc:
            raise as_validation_error(exc)
        invite.used_by, invite.used_at = request.user, timezone.now()
        invite.save(update_fields=['used_by', 'used_at'])
    return Response({'group_id': invite.group_id}, status=status.HTTP_201_CREATED)


# --- Ledger ------------------------------------------------------------------------


class LedgerViewSet(viewsets.ModelViewSet):
    """Shared behaviour for expenses and settlements: group scoping, soft delete, restore.

    ?group=<id> filters by group; ?include_deleted=1 also returns deleted records.
    """
    model = None
    read_serializer = None
    write_serializer = None

    def get_queryset(self):
        queryset = self.model.objects.filter(group_id__in=group_ids_for(self.request.user))
        include_deleted = self.request.query_params.get('include_deleted') == '1'
        if self.action == 'list' and not include_deleted:
            queryset = queryset.filter(deleted_at__isnull=True)
        group_id = self.request.query_params.get('group')
        if group_id:
            queryset = queryset.filter(group_id=group_id if group_id.isdigit() else 0)
        return self.optimise(queryset).order_by('-date', '-id')

    def optimise(self, queryset):
        return queryset

    def get_serializer_class(self):
        return self.write_serializer if self.action in ('create', 'update', 'partial_update') else self.read_serializer

    def _require_current_member(self, group):
        if not membership.is_current_member(self.request.user, group):
            raise PermissionDenied("Only current members of this group can change it.")

    def _respond(self, instance, code=status.HTTP_200_OK):
        instance = self.optimise(self.model.objects.filter(pk=instance.pk)).get()
        return Response(self.read_serializer(instance).data, status=code)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.validated_data['group']
        if not membership.is_current_member(request.user, group):
            raise ValidationError({'group': ["You are not a current member of this group."]})
        try:
            instance = self.create_record(serializer)
        except LedgerError as exc:
            raise as_validation_error(exc)
        return self._respond(instance, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        self._require_current_member(instance.group)
        serializer = self.get_serializer(data=request.data, partial=kwargs.get('partial', False))
        serializer.is_valid(raise_exception=True)
        try:
            instance = self.update_record(instance, serializer)
        except LedgerError as exc:
            raise as_validation_error(exc)
        return self._respond(instance)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self._require_current_member(instance.group)
        self.delete_record(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        instance = self.get_object()
        self._require_current_member(instance.group)
        try:
            instance = self.restore_record(instance)
        except LedgerError as exc:
            raise as_validation_error(exc)
        return self._respond(instance)


class ExpenseViewSet(LedgerViewSet):
    model = Expense
    read_serializer = ExpenseSerializer
    write_serializer = ExpenseWriteSerializer

    def optimise(self, queryset):
        return queryset.select_related('created_by__profile').prefetch_related(
            Prefetch('shares', ExpenseShare.objects.select_related('user__profile').order_by('user_id'))
        )

    def create_record(self, serializer):
        return ledger.create_expense(self.request.user, serializer.to_expense_data())

    def update_record(self, instance, serializer):
        base = ledger.expense_data_from(instance)
        return ledger.update_expense(self.request.user, instance, serializer.to_expense_data(base))

    def delete_record(self, instance):
        ledger.delete_expense(self.request.user, instance)

    def restore_record(self, instance):
        return ledger.restore_expense(self.request.user, instance)


class SettlementViewSet(LedgerViewSet):
    model = Settlement
    read_serializer = SettlementSerializer
    write_serializer = SettlementWriteSerializer

    def optimise(self, queryset):
        return queryset.select_related('from_user__profile', 'to_user__profile', 'created_by__profile')

    def create_record(self, serializer):
        return ledger.create_settlement(self.request.user, serializer.to_settlement_data())

    def update_record(self, instance, serializer):
        base = ledger.settlement_data_from(instance)
        return ledger.update_settlement(self.request.user, instance, serializer.to_settlement_data(base))

    def delete_record(self, instance):
        ledger.delete_settlement(self.request.user, instance)

    def restore_record(self, instance):
        return ledger.restore_settlement(self.request.user, instance)


# --- Legacy import (replaced by the importer rewrite, BUILD_PLAN 1.6) ----------------


@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
def upload_csv(request):
    """Stage an uploaded expenses CSV for review and return the import report."""
    csv_file = request.FILES.get('file')
    if csv_file is None:
        return Response({"error": "No file provided."}, status=status.HTTP_400_BAD_REQUEST)
    if not csv_file.name.lower().endswith('.csv'):
        return Response({"error": "File must be a CSV."}, status=status.HTTP_400_BAD_REQUEST)
    if csv_file.size > settings.IMPORT_MAX_UPLOAD_BYTES:
        limit_mb = settings.IMPORT_MAX_UPLOAD_BYTES // (1024 * 1024)
        return Response(
            {"error": f"File is too large. The limit is {limit_mb} MB."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        report = process_csv_import(csv_file, request.user)
    except CSVFormatError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.exception("CSV import failed")
        return Response(
            {"error": "The import failed unexpectedly. No data was changed."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response(report, status=status.HTTP_200_OK)


class StagedExpenseViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StagedExpenseSerializer

    def get_queryset(self):
        queryset = StagedExpense.objects.filter(uploaded_by=self.request.user).order_by('id')
        status_param = self.request.query_params.get('status')
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset
