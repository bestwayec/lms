"""Keep existing sessions valid until an administrator explicitly revokes them."""

from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.tokens import RefreshToken


class SessionRefreshToken(RefreshToken):
    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        token["session_version"] = user.session_version
        return token


def verify_session_version(user, token):
    if token.get("session_version", 0) != user.session_version:
        raise InvalidToken("This session has been revoked. Sign in again.")


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        verify_session_version(user, validated_token)
        return user
