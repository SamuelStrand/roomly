from rest_framework import serializers

from apps.users.models import CustomUser


class LoginSerializer(serializers.Serializer):
    """Validate the email and password submitted to the login endpoint."""

    email = serializers.EmailField(max_length=CustomUser.EMAIL_MAX_LENGTH)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, email: str) -> str:
        return CustomUser.objects.normalize_email(email)
