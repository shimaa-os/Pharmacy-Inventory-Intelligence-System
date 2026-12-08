"""Request/response bodies of the authentication API (ADR-0013 D6, D6.1)."""

from rest_framework import serializers

from apps.accounts.models import EMAIL_MAX_LENGTH


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=EMAIL_MAX_LENGTH)
    # Never trimmed: a password's spaces are significant. Never rendered back to the client.
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class MeSerializer(serializers.Serializer):
    """The only user fields the API exposes: the requester's own id and email."""

    id = serializers.IntegerField(read_only=True)
    email = serializers.EmailField(read_only=True)
