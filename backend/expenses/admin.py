from django.contrib import admin

from .models import Expense, ExpenseSplit, Group, GroupMember, Settlement, StagedExpense


class GroupMemberInline(admin.TabularInline):
    model = GroupMember
    extra = 1
    autocomplete_fields = ['user']


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ['name', 'created_by', 'created_at']
    search_fields = ['name']
    inlines = [GroupMemberInline]


class ExpenseSplitInline(admin.TabularInline):
    model = ExpenseSplit
    extra = 0
    autocomplete_fields = ['user']


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ['date', 'description', 'amount', 'currency', 'payer', 'group', 'split_type']
    list_filter = ['group', 'split_type', 'currency']
    search_fields = ['description']
    date_hierarchy = 'date'
    inlines = [ExpenseSplitInline]


@admin.register(Settlement)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ['date', 'payer', 'payee', 'amount', 'currency', 'group']
    list_filter = ['group']


@admin.register(StagedExpense)
class StagedExpenseAdmin(admin.ModelAdmin):
    list_display = ['raw_date', 'raw_description', 'raw_paid_by', 'raw_amount', 'status', 'uploaded_by']
    list_filter = ['status', 'uploaded_by']
    search_fields = ['raw_description']
