"""Continuous ISL temporal sign recognition module (models trained in Phase 4)."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame


class SignRecognitionEngine:
    """Manages temporal frame buffers and continuous ISL inference."""

    def __init__(self, checkpoints_dir: Path, max_buffer_frames: int = 300) -> None:
        self._checkpoints_dir = checkpoints_dir
        self._max_buffer_frames = max_buffer_frames
        self._session_buffers: dict[str, deque[LandmarkFrame]] = {}
        self._model_loaded = False

    @property
    def is_model_loaded(self) -> bool:
        return self._model_loaded

    def start_session(self, session_id: str) -> None:
        self._session_buffers[session_id] = deque(maxlen=self._max_buffer_frames)

    def end_session(self, session_id: str) -> None:
        self._session_buffers.pop(session_id, None)

    def push_frame(self, session_id: str, frame: LandmarkFrame) -> int:
        if session_id not in self._session_buffers:
            self.start_session(session_id)
        buf = self._session_buffers[session_id]
        buf.append(frame)
        return len(buf)

    def recognize_buffered(self, session_id: str) -> tuple[list[GlossToken], float | None]:
        """Run temporal inference if a trained checkpoint is loaded; never fabricate predictions."""
        if not self._model_loaded:
            return [], None
        return [], None

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="sign_recognition",
            status=ComponentStatus.READY if self._model_loaded else ComponentStatus.NOT_LOADED,
            phase="Phase 4",
            detail=(
                "Continuous ISL checkpoint loaded."
                if self._model_loaded
                else f"No trained ISL checkpoint loaded in {self._checkpoints_dir}; scheduled for Phase 4."
            ),
        )
