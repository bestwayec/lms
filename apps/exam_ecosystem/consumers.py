"""Pure AsyncWebsocketConsumer for 6-digit PIN Live sessions."""

from __future__ import annotations

import asyncio
import contextlib
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .live_pin import can_manage_live_session, get_live_state_payload
from .models import LivePinParticipant, LivePinSession

HEARTBEAT_SECONDS = 35


class LivePinConsumer(AsyncJsonWebsocketConsumer):
    """Real-time session channel with 35s heartbeat, last_event_id resync & clean disconnect."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pin_code: str = ""
        self.session_id: int | None = None
        self.group_name: str = ""
        self._heartbeat_task: asyncio.Task | None = None

    @database_sync_to_async
    def _authorize_and_snapshot(self, pin_code: str, user, after_event_id: int):
        session = (
            LivePinSession.objects.select_related("host_teacher")
            .filter(pin_code=pin_code)
            .order_by("-created_at")
            .first()
        )
        if session is None:
            return None, False, None
        is_host = can_manage_live_session(user, session)
        is_member = LivePinParticipant.objects.filter(session=session, user=user).exclude(
            status=LivePinParticipant.Status.KICKED
        ).exists()
        if not (is_host or is_member):
            return session.pk, False, None
        snap = get_live_state_payload(session, user, after_event_id=after_event_id)
        return session.pk, True, snap

    @database_sync_to_async
    def _resync_payload(self, after_event_id: int):
        if self.session_id is None:
            return None
        session = LivePinSession.objects.filter(pk=self.session_id).first()
        if session is None:
            return None
        return get_live_state_payload(session, self.scope.get("user"), after_event_id=after_event_id)

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not getattr(user, "is_authenticated", False):
            await self.close(code=4401)
            return

        self.pin_code = str(self.scope.get("url_route", {}).get("kwargs", {}).get("pin", "")).strip()
        qs = parse_qs(self.scope.get("query_string", b"").decode("utf-8", errors="ignore"))
        try:
            after_id = int((qs.get("after_event_id") or ["0"])[0])
        except (TypeError, ValueError):
            after_id = 0

        session_id, allowed, snapshot = await self._authorize_and_snapshot(self.pin_code, user, after_id)
        if not allowed or session_id is None:
            await self.close(code=4403)
            return

        self.session_id = session_id
        self.group_name = f"live_pin_{session_id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        await self.send_json({"type": "snapshot", "data": snapshot})
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        try:
            while True:
                await asyncio.sleep(HEARTBEAT_SECONDS)
                await self.send_json({"type": "heartbeat"})
        except asyncio.CancelledError:
            return
        except Exception:
            return

    async def receive_json(self, content, **kwargs):
        msg_type = str((content or {}).get("type") or "").lower()
        if msg_type == "ping":
            await self.send_json({"type": "pong"})
        elif msg_type == "resync":
            try:
                after_id = int((content or {}).get("after_event_id") or 0)
            except (TypeError, ValueError):
                after_id = 0
            snap = await self._resync_payload(after_id)
            if snap is not None:
                await self.send_json({"type": "snapshot", "data": snap})

    async def live_event(self, event):
        await self.send_json({"type": "event", "data": event.get("event")})

    async def disconnect(self, close_code):
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._heartbeat_task
            self._heartbeat_task = None
        if self.group_name and self.channel_layer is not None:
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
