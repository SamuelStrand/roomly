from django.urls import path

from apps.users.views import CsrfView, LoginView, LogoutView

app_name = "users_auth"

urlpatterns = [
    path("csrf/", CsrfView.as_view(), name="csrf"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
