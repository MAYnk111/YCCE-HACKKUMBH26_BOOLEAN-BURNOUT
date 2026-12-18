"""WebSocket connection lifecycle and session tracking."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass
class WSSession:
    session_id: str
    channel: str
    user_uid: str
    websocket: WebSocket
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    frames_received: int = 0


class WebSocketConnectionManager:
    """Tracks active WebSocket connections for sign-recognition and speech streams."""

    def __init__(self) -> None:
        self._sessions: dict[str, WSSession] = {}

    async def connect(
        self,
        websocket: WebSocket,
        *,
        channel: str,
        user_uid: str,
        requested_session_id: str | None = None,
    ) -> WSSession:
        await websocket.accept()
        session_id = requested_session_id or f"{channel}-{uuid4().hex[:12]}"
        session = WSSession(
            session_id=session_id,
            channel=channel,
            user_uid=user_uid,
            websocket=websocket,
        )
        self._sessions[session_id] = session
        logger.info("WebSocket connected channel=%s session_id=%s", channel, session_id)
        return session

    def disconnect(self, session_id: str) -> None:
        removed = self._sessions.pop(session_id, None)
        if removed is not None:
            logger.info("WebSocket disconnected channel=%s session_id=%s", removed.channel, session_id)

    def get_session(self, session_id: str) -> WSSession | None:
        return self._sessions.get(session_id)

    @property
    def active_count(self) -> int:
        return len(self._sessions)
