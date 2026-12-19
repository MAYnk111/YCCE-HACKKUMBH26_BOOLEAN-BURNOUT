"""Consultation-scoped WebSocket room hub with deduplication, isolation, and reset."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import WebSocket

from cedalion.schemas.consultation_live import (
    ConsultationMessageRecord,
    validate_consultation_id,
)

logger = logging.getLogger(__name__)


@dataclass
class ConsultationConnection:
    connection_id: str
    role: Literal["patient", "doctor"]
    websocket: WebSocket
    client_id: str
    connected_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ConsultationRoom:
    consultation_id: str
    connections: dict[str, ConsultationConnection] = field(default_factory=dict)
    history: list[ConsultationMessageRecord] = field(default_factory=list)
    seen_message_ids: set[str] = field(default_factory=set)
    seen_message_order: deque[str] = field(default_factory=deque)
    event_seq: int = 0
    max_history: int = 200
    max_seen_ids: int = 1000


class ConsultationHub:
    """Routes Patient and Doctor events strictly within isolated consultation_id rooms."""

    def __init__(self) -> None:
        self._rooms: dict[str, ConsultationRoom] = {}

    def get_or_create_room(self, consultation_id: str) -> ConsultationRoom:
        cid = validate_consultation_id(consultation_id)
        if cid not in self._rooms:
            self._rooms[cid] = ConsultationRoom(consultation_id=cid)
        return self._rooms[cid]

    async def connect(
        self,
        websocket: WebSocket,
        *,
        consultation_id: str,
        role: Literal["patient", "doctor"],
        client_id: str | None = None,
    ) -> tuple[ConsultationRoom, ConsultationConnection]:
        room = self.get_or_create_room(consultation_id)
        await websocket.accept()
        conn_id = f"{role}-{uuid4().hex[:10]}"
        conn = ConsultationConnection(
            connection_id=conn_id,
            role=role,
            websocket=websocket,
            client_id=client_id or conn_id,
        )
        room.connections[conn_id] = conn
        logger.info("Consultation WS joined room=%s role=%s conn=%s", room.consultation_id, role, conn_id)
        return room, conn

    def disconnect(self, consultation_id: str, connection_id: str) -> None:
        room = self._rooms.get(consultation_id)
        if room is None:
            return
        removed = room.connections.pop(connection_id, None)
        if removed is not None:
            logger.info("Consultation WS left room=%s role=%s conn=%s", consultation_id, removed.role, connection_id)

    def role_counts(self, consultation_id: str) -> tuple[int, int]:
        room = self._rooms.get(consultation_id)
        if room is None:
            return 0, 0
        pat = sum(1 for c in room.connections.values() if c.role == "patient")
        doc = sum(1 for c in room.connections.values() if c.role == "doctor")
        return pat, doc

    def get_history(self, consultation_id: str) -> list[ConsultationMessageRecord]:
        room = self._rooms.get(consultation_id)
        return list(room.history) if room else []

    async def _broadcast_room_json(
        self,
        room: ConsultationRoom,
        payload: dict[str, object],
        *,
        roles: tuple[str, ...] | None = None,
    ) -> None:
        stale: list[str] = []
        for cid, conn in list(room.connections.items()):
            if roles is not None and conn.role not in roles:
                continue
            try:
                await conn.websocket.send_json(payload)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Dropping stale WS conn=%s in room=%s: %s", cid, room.consultation_id, exc)
                stale.append(cid)
        for cid in stale:
            room.connections.pop(cid, None)

    async def broadcast_presence(self, consultation_id: str) -> None:
        room = self.get_or_create_room(consultation_id)
        room.event_seq += 1
        pat, doc = self.role_counts(room.consultation_id)
        await self._broadcast_room_json(
            room,
            {
                "schema_version": "1.0.0",
                "type": "presence_update",
                "consultation_id": room.consultation_id,
                "room_event_seq": room.event_seq,
                "patient_connected_count": pat,
                "doctor_connected_count": doc,
            },
        )

    async def publish_ephemeral_event(
        self,
        consultation_id: str,
        event_payload: dict[str, object],
        *,
        roles: tuple[str, ...] | None = None,
    ) -> int:
        """Broadcast ordered partial/playback/status event within an isolated room without persisting history."""
        room = self.get_or_create_room(consultation_id)
        room.event_seq += 1
        out = {
            "schema_version": "1.0.0",
            "consultation_id": room.consultation_id,
            "room_event_seq": room.event_seq,
            **event_payload,
        }
        await self._broadcast_room_json(room, out, roles=roles)
        return room.event_seq

    async def relay_ephemeral_signal(
        self,
        consultation_id: str,
        *,
        sender_connection_id: str,
        sender_role: Literal["patient", "doctor"],
        event_payload: dict[str, object],
        target_role: Literal["patient", "doctor"] | None = None,
        target_connection_id: str | None = None,
    ) -> int:
        """Forward ephemeral WebRTC signaling/media events strictly inside room without self-echo or history persistence."""
        room = self.get_or_create_room(consultation_id)
        room.event_seq += 1
        out = {
            "schema_version": "1.0.0",
            "consultation_id": room.consultation_id,
            "room_event_seq": room.event_seq,
            "sender_connection_id": sender_connection_id,
            "sender_role": sender_role,
            **event_payload,
        }
        stale: list[str] = []
        for cid, conn in list(room.connections.items()):
            if cid == sender_connection_id:
                continue
            if target_connection_id and cid != target_connection_id:
                continue
            if target_role and conn.role != target_role:
                continue
            try:
                await conn.websocket.send_json(out)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Dropping stale WS conn=%s in room=%s: %s", cid, room.consultation_id, exc)
                stale.append(cid)
        for cid in stale:
            room.connections.pop(cid, None)
        return room.event_seq

    async def publish_message(self, record: ConsultationMessageRecord) -> tuple[bool, ConsultationMessageRecord]:
        """Store and broadcast message once per consultation room (idempotent on message_id)."""
        room = self.get_or_create_room(record.consultation_id)
        if record.message_id in room.seen_message_ids:
            existing = next((m for m in room.history if m.message_id == record.message_id), record)
            return False, existing

        room.seen_message_ids.add(record.message_id)
        room.seen_message_order.append(record.message_id)
        while len(room.seen_message_order) > room.max_seen_ids:
            oldest = room.seen_message_order.popleft()
            room.seen_message_ids.discard(oldest)
        room.history.append(record)
        if len(room.history) > room.max_history:
            room.history = room.history[-room.max_history :]
        room.event_seq += 1

        await self._broadcast_room_json(
            room,
            {
                "schema_version": "1.0.0",
                "type": "consultation_message",
                "consultation_id": room.consultation_id,
                "room_event_seq": room.event_seq,
                "message": record.model_dump(mode="json"),
            },
        )
        return True, record

    async def reset_room(self, consultation_id: str) -> dict[str, object]:
        room = self.get_or_create_room(consultation_id)
        cleared_count = len(room.history)
        room.history.clear()
        room.seen_message_ids.clear()
        room.seen_message_order.clear()
        room.event_seq += 1
        evt = {
            "schema_version": "1.0.0",
            "type": "consultation_reset",
            "consultation_id": room.consultation_id,
            "room_event_seq": room.event_seq,
            "cleared_messages": cleared_count,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
        await self._broadcast_room_json(room, evt)
        return evt
