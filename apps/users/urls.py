from django.urls import path

from apps.users.views import (
    CsrfView,
    LoginView,
    LogoutView,
    RefreshAccessView,
    RegisterView,
    TokenPairView,
)

app_name = "users_auth"

urlpatterns = [
    path("csrf/", CsrfView.as_view(), name="csrf"),
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("token/", TokenPairView.as_view(), name="token"),
    path("token/refresh/", RefreshAccessView.as_view(), name="token-refresh"),
]
