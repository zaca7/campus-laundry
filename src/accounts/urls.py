from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import views
from .forms import SignInForm
from .roles import Role

app_name = "accounts"

urlpatterns = [
    path("logistics/locks/", views.login_locks, name="login_locks"),
    path("logistics/locks/<int:pk>/unlock/", views.unlock, name="unlock"),
    path("logistics/accounts/", views.account_list, name="account_list"),
    path(
        "logistics/accounts/<int:pk>/reset-password/",
        views.reset_account_password,
        name="reset_account_password",
    ),
    path("", views.home, name="home"),
    path(
        "login/",
        LoginView.as_view(
            template_name="accounts/login.html", authentication_form=SignInForm
        ),
        name="login",
    ),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password/change/", views.PasswordChangeView.as_view(), name="password_change"),
    path("logistics/", views.dashboard, {"role": Role.LOGISTICS}, name="logistics"),
    path(
        "building-manager/",
        views.dashboard,
        {"role": Role.BUILDING_MANAGER},
        name="building_manager",
    ),
    path("student/", views.dashboard, {"role": Role.STUDENT}, name="student"),
]
