from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ExpenseViewSet,
    GroupViewSet,
    SettlementViewSet,
    StagedExpenseViewSet,
    UserViewSet,
    upload_csv,
)

router = DefaultRouter()
router.register(r'users', UserViewSet, basename='user')
router.register(r'groups', GroupViewSet, basename='group')
router.register(r'expenses', ExpenseViewSet, basename='expense')
router.register(r'settlements', SettlementViewSet, basename='settlement')
router.register(r'staged-expenses', StagedExpenseViewSet, basename='staged-expense')

urlpatterns = [
    path('upload-csv/', upload_csv, name='upload-csv'),
    path('', include(router.urls)),
]
