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


def account_socket_group(user_id) -> str:
    return f"account-sessions-{user_id}"


def disconnect_account_sockets(user_id) -> None:
    """Close live WebSocket sessions after the revocation transaction commits."""
    import logging

    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(account_socket_group(user_id), {"type": "account.revoked"})
    except Exception:  # noqa: BLE001 - revocation already persisted; reconnects are rejected.
        logging.getLogger(__name__).warning("Could not notify live sockets for account %s", user_id, exc_info=True)
