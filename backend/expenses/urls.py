from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

router = DefaultRouter()
router.register(r'users', views.UserViewSet, basename='user')
router.register(r'groups', views.GroupViewSet, basename='group')
router.register(r'expenses', views.ExpenseViewSet, basename='expense')
router.register(r'settlements', views.SettlementViewSet, basename='settlement')
router.register(r'staged-expenses', views.StagedExpenseViewSet, basename='staged-expense')


class ThrottledRefreshView(TokenRefreshView):
    throttle_scope = 'auth'


urlpatterns = [
    path('auth/signup/', views.SignupView.as_view(), name='signup'),
    path('auth/login/', views.LoginView.as_view(), name='token_obtain_pair'),
    path('auth/refresh/', ThrottledRefreshView.as_view(), name='token_refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/', views.MeView.as_view(), name='me'),
    path('invites/<str:token>/', views.invite_detail, name='invite-detail'),
    path('invites/<str:token>/accept/', views.invite_accept, name='invite-accept'),
    path('upload-csv/', views.upload_csv, name='upload-csv'),
    path('', include(router.urls)),
]
