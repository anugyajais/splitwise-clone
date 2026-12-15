from django.contrib import admin

from .models import (
    ActivityEvent,
    Expense,
    ExpenseShare,
    FxRate,
    Group,
    GroupInvite,
    GroupMembership,
    ImportBatch,
    ImportRow,
    NameAlias,
    Profile,
    Settlement,
)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'display_name', 'is_placeholder', 'default_currency']
    list_filter = ['is_placeholder']
    search_fields = ['user__username', 'display_name']


class GroupMembershipInline(admin.TabularInline):
    model = GroupMembership
    extra = 1
    autocomplete_fields = ['user']


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ['name', 'base_currency', 'simplify_debts', 'created_by', 'created_at', 'deleted_at']
    search_fields = ['name']
    inlines = [GroupMembershipInline]


@admin.register(GroupInvite)
class GroupInviteAdmin(admin.ModelAdmin):
    list_display = ['group', 'created_by', 'expires_at', 'used_by', 'used_at']
    readonly_fields = ['token']


class ExpenseShareInline(admin.TabularInline):
    model = ExpenseShare
    extra = 0
    autocomplete_fields = ['user']


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ['date', 'description', 'amount', 'currency', 'fx_rate', 'group', 'split_type', 'source', 'deleted_at']
    list_filter = ['group', 'split_type', 'currency', 'source']
    search_fields = ['description']
    date_hierarchy = 'date'
    inlines = [ExpenseShareInline]


@admin.register(Settlement)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ['date', 'from_user', 'to_user', 'amount', 'currency', 'group', 'deleted_at']
    list_filter = ['group']


@admin.register(FxRate)
class FxRateAdmin(admin.ModelAdmin):
    list_display = ['date', 'from_currency', 'to_currency', 'rate', 'source']
    list_filter = ['from_currency', 'to_currency']
    date_hierarchy = 'date'


class ImportRowInline(admin.TabularInline):
    model = ImportRow
    extra = 0
    fields = ['line_number', 'status', 'anomalies', 'resolved_by', 'resolved_at']
    readonly_fields = fields
    can_delete = False


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ['filename', 'group', 'uploaded_by', 'status', 'created_at', 'committed_at']
    list_filter = ['status']
    inlines = [ImportRowInline]


@admin.register(NameAlias)
class NameAliasAdmin(admin.ModelAdmin):
    list_display = ['group', 'raw_name', 'user']


@admin.register(ActivityEvent)
class ActivityEventAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'group', 'actor', 'verb', 'target_type', 'target_id', 'summary']
    list_filter = ['verb', 'target_type']
