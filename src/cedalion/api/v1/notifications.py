"""Firebase Cloud Messaging (FCM) token registry and high-priority incoming-call push API."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from cedalion.core.config import Settings, get_settings
from cedalion.core.security import AuthContext, get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/notifications/fcm", tags=["notifications"])

_REGISTRY_LOCK = threading.Lock()
_FIREBASE_LOCK = threading.Lock()
_DEDUPE_LOCK = threading.Lock()
_RECENT_CALL_PUSHES: dict[tuple[str, str], float] = {}
_FIREBASE_READY = False


class FcmTokenRegisterRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    fcm_token: str = Field(min_length=10, max_length=4096)
    platform: Literal["android", "ios", "web"] = "android"


class FcmIncomingCallRequest(BaseModel):
    target_user_id: str = Field(min_length=1, max_length=128)
    call_id: str = Field(min_length=1, max_length=128)
    consultation_id: str | None = Field(default=None, max_length=128)
    call_type: Literal["ai_incoming_call", "incoming_call"] = "ai_incoming_call"
    caller_label: str = Field(default="Cedalion AI Check-in", max_length=80)


def _registry_path(settings: Settings) -> Path:
    base = Path(settings.data_dir)
    base.mkdir(parents=True, exist_ok=True)
    return base / "fcm_tokens.json"


def _load_registry(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_registry(path: Path, data: dict[str, dict[str, Any]]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _resolved_credentials_path(settings: Settings) -> str | None:
    raw = (
        settings.firebase_credentials_path
        or os.environ.get("CEDALION_FIREBASE_CREDENTIALS_PATH")
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        or ""
    ).strip()
    return raw or None


def _resolved_project_id(settings: Settings) -> str:
    return (
        settings.firebase_project_id
        or os.environ.get("CEDALION_FIREBASE_PROJECT_ID")
        or "helios-d184c"
    ).strip()


def _ensure_firebase_initialized(settings: Settings) -> tuple[bool, str | None]:
    """Initialize Firebase Admin SDK once using a real external service-account JSON."""
    global _FIREBASE_READY
    with _FIREBASE_LOCK:
        try:
            import firebase_admin
            from firebase_admin import credentials

            if firebase_admin._apps:  # noqa: SLF001
                _FIREBASE_READY = True
                return True, None

            cred_path = _resolved_credentials_path(settings)
            if not cred_path:
                return (
                    False,
                    "Missing CEDALION_FIREBASE_CREDENTIALS_PATH (or GOOGLE_APPLICATION_CREDENTIALS). "
                    "Generate a service-account JSON in Firebase Console -> Project Settings -> Service accounts "
                    "and store it outside Git (e.g. C:\\Users\\ADMIN\\cedalion_secrets\\helios-d184c-firebase-adminsdk.json).",
                )
            p = Path(cred_path)
            if not p.is_file():
                return False, f"Firebase credentials file not found at configured path: {p.name}"

            cred = credentials.Certificate(str(p))
            firebase_admin.initialize_app(cred, {"projectId": _resolved_project_id(settings)})
            _FIREBASE_READY = True
            logger.info("Firebase Admin SDK initialized for project=%s", _resolved_project_id(settings))
            return True, None
        except Exception as exc:  # noqa: BLE001
            return False, f"Firebase Admin SDK initialization failed: {exc}"


@router.get("/status", summary="Check FCM Admin SDK readiness without exposing secrets or tokens")
async def fcm_status(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    cred_path = _resolved_credentials_path(settings)
    cred_exists = bool(cred_path and Path(cred_path).is_file())
    reg_path = _registry_path(settings)
    with _REGISTRY_LOCK:
        tokens = _load_registry(reg_path)
    return {
        "project_id": _resolved_project_id(settings),
        "credentials_configured": bool(cred_path),
        "credentials_file_present": cred_exists,
        "firebase_ready": _FIREBASE_READY,
        "registered_users_count": len(tokens),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/register", summary="Register or refresh a device FCM token for incoming calls")
async def register_fcm_token(
    payload: FcmTokenRegisterRequest,
    settings: Settings = Depends(get_settings),
    user: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    if user.auth_mode != "disabled" and user.role == "patient" and payload.user_id != user.uid:
        raise HTTPException(status_code=403, detail="Cannot register FCM token for another user.")

    reg_path = _registry_path(settings)
    now = datetime.now(timezone.utc).isoformat()
    with _REGISTRY_LOCK:
        registry = _load_registry(reg_path)
        registry[payload.user_id] = {
            "fcm_token": payload.fcm_token.strip(),
            "platform": payload.platform,
            "updated_at": now,
        }
        _save_registry(reg_path, registry)

    logger.info(
        "Registered FCM token user=%s platform=%s token_len=%d",
        payload.user_id,
        payload.platform,
        len(payload.fcm_token.strip()),
    )
    return {
        "registered": True,
        "user_id": payload.user_id,
        "platform": payload.platform,
        "updated_at": now,
    }


@router.post("/send-incoming-call", summary="Send a high-priority Android incoming-call FCM push")
async def send_incoming_call_push(
    payload: FcmIncomingCallRequest,
    settings: Settings = Depends(get_settings),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    t0 = time.perf_counter()
    ready, err = _ensure_firebase_initialized(settings)
    if not ready:
        raise HTTPException(status_code=503, detail=err)

    dedupe_key = (payload.target_user_id, payload.call_id)
    now_mono = time.monotonic()
    with _DEDUPE_LOCK:
        # Evict entries older than 60s
        stale = [k for k, ts in _RECENT_CALL_PUSHES.items() if now_mono - ts > 60.0]
        for k in stale:
            _RECENT_CALL_PUSHES.pop(k, None)
        last_ts = _RECENT_CALL_PUSHES.get(dedupe_key)
        if last_ts is not None and (now_mono - last_ts) < 15.0:
            logger.info(
                "Suppressed duplicate FCM push user=%s call_id=%s",
                payload.target_user_id,
                payload.call_id,
            )
            return {
                "sent": False,
                "duplicate_suppressed": True,
                "target_user_id": payload.target_user_id,
                "call_id": payload.call_id,
                "fcm_send_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        _RECENT_CALL_PUSHES[dedupe_key] = now_mono

    reg_path = _registry_path(settings)
    with _REGISTRY_LOCK:
        entry = _load_registry(reg_path).get(payload.target_user_id)
    if not entry or not entry.get("fcm_token"):
        with _DEDUPE_LOCK:
            _RECENT_CALL_PUSHES.pop(dedupe_key, None)
        raise HTTPException(
            status_code=404,
            detail=f"No registered FCM token found for user '{payload.target_user_id}'.",
        )

    from firebase_admin import messaging

    # Privacy invariant: high-priority data-only payload NEVER contains medical symptoms or diagnoses.
    msg = messaging.Message(
        token=entry["fcm_token"],
        data={
            "type": payload.call_type,
            "call_id": payload.call_id,
            "consultation_id": payload.consultation_id or payload.call_id,
            "caller_label": payload.caller_label,
        },
        android=messaging.AndroidConfig(
            priority="high",
            ttl=60,
        ),
    )
    try:
        message_id = await asyncio.to_thread(messaging.send, msg)
    except Exception as exc:  # noqa: BLE001
        with _DEDUPE_LOCK:
            _RECENT_CALL_PUSHES.pop(dedupe_key, None)
        logger.warning("FCM send failed for user=%s: %s", payload.target_user_id, exc)
        raise HTTPException(status_code=502, detail=f"FCM send failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    logger.info(
        "FCM incoming call sent user=%s call_id=%s type=%s ms=%.1f msg_id=%s",
        payload.target_user_id,
        payload.call_id,
        payload.call_type,
        elapsed_ms,
        message_id,
    )
    return {
        "sent": True,
        "target_user_id": payload.target_user_id,
        "call_id": payload.call_id,
        "fcm_message_id": message_id,
        "fcm_send_ms": elapsed_ms,
    }
