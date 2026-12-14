import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .membership import group_ids_for, is_current_member
from .models import Expense, Group, GroupMember, Settlement, StagedExpense
from .serializers import (
    ExpenseCreateSerializer,
    ExpenseSerializer,
    GroupSerializer,
    SettlementSerializer,
    StagedExpenseSerializer,
    UserSerializer,
)
from .services import CSVFormatError, process_csv_import

logger = logging.getLogger(__name__)

# Every view relies on the default IsAuthenticated permission in settings.
# Querysets are limited to groups the requester belongs to (DECISIONS.md D13),
# so records from other groups return 404 rather than 403.


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """The requester and the people who share a group with them."""
    serializer_class = UserSerializer

    def get_queryset(self):
        user = self.request.user
        return (
            User.objects.filter(Q(memberships__group_id__in=group_ids_for(user)) | Q(pk=user.pk))
            .distinct()
            .order_by('username')
        )


class GroupViewSet(viewsets.ModelViewSet):
    serializer_class = GroupSerializer
    # No DELETE: deleting a group would cascade to its whole ledger.
    # Group deletion arrives with soft delete in Phase 1 (D14).
    http_method_names = ['get', 'post', 'put', 'patch', 'head', 'options']

    def get_queryset(self):
        return (
            Group.objects.filter(id__in=group_ids_for(self.request.user))
            .select_related('created_by')
            .prefetch_related('members__user')
            .order_by('name')
        )

    @transaction.atomic
    def perform_create(self, serializer):
        group = serializer.save(created_by=self.request.user)
        GroupMember.objects.create(
            group=group, user=self.request.user, joined_date=timezone.localdate()
        )

    def perform_update(self, serializer):
        if not is_current_member(self.request.user, serializer.instance):
            raise PermissionDenied("Only current members can change this group.")
        serializer.save()


class ExpenseViewSet(viewsets.ModelViewSet):
    # No PUT/PATCH yet: editing must recalculate the splits, which comes with
    # the Phase 1 expense service (BUILD_PLAN 1.3).
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_serializer_class(self):
        return ExpenseCreateSerializer if self.action == 'create' else ExpenseSerializer

    def get_queryset(self):
        user = self.request.user
        return (
            Expense.objects.filter(
                Q(group_id__in=group_ids_for(user)) | Q(payer=user) | Q(splits__user=user)
            )
            .distinct()
            .select_related('payer')
            .prefetch_related('splits__user')
            .order_by('-date', '-id')
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expense = serializer.save(payer=request.user)
        return Response(ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        if instance.payer != self.request.user:
            raise PermissionDenied("Only the person who paid can delete this expense.")
        instance.delete()


class SettlementViewSet(viewsets.ModelViewSet):
    serializer_class = SettlementSerializer
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        return (
            Settlement.objects.filter(
                Q(group_id__in=group_ids_for(user)) | Q(payer=user) | Q(payee=user)
            )
            .distinct()
            .select_related('payer', 'payee')
            .order_by('-date', '-id')
        )

    def perform_create(self, serializer):
        serializer.save(payer=self.request.user)

    def perform_destroy(self, instance):
        if instance.payer != self.request.user:
            raise PermissionDenied("Only the person who paid can delete this settlement.")
        instance.delete()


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
    """The requester's own staged import rows. Approving rows is Phase 1 (BUILD_PLAN 1.6)."""
    serializer_class = StagedExpenseSerializer

    def get_queryset(self):
        queryset = StagedExpense.objects.filter(uploaded_by=self.request.user).order_by('id')
        status_param = self.request.query_params.get('status')
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset
