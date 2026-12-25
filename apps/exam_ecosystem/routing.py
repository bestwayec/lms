"""WebSocket routing for GRANDEC Test Ecosystem 2.0 Live PIN sessions."""

from django.urls import re_path

from .consumers import LivePinConsumer

websocket_urlpatterns = [
    re_path(r"ws/ecosystem/live/(?P<pin>\d{6})/$", LivePinConsumer.as_asgi()),
]
