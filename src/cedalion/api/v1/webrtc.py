"""WebRTC ICE server configuration endpoint (STUN + env-configured TURN)."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user

router = APIRouter(prefix="/webrtc", tags=["webrtc"])


class IceConfigResponse(BaseModel):
    schema_version: str = "1.0.0"
    ice_servers: list[dict[str, Any]] = Field(default_factory=list)
    turn_configured: bool = False


@router.get(
    "/ice-config",
    response_model=IceConfigResponse,
    summary="Return WebRTC ICE server configuration from environment variables",
)
async def get_webrtc_ice_config(
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> IceConfigResponse:
    ice_servers: list[dict[str, Any]] = [
        {
            "urls": [
                "stun:stun.l.google.com:19302",
                "stun:stun1.l.google.com:19302",
            ]
        }
    ]
    turn_url = (container.settings.turn_server_url or os.environ.get("TURN_SERVER_URL") or "").strip()
    turn_user = (container.settings.turn_username or os.environ.get("TURN_USERNAME") or "").strip()
    turn_cred = (container.settings.turn_credential or os.environ.get("TURN_CREDENTIAL") or "").strip()

    turn_configured = bool(turn_url and turn_user and turn_cred)
    if turn_configured:
        ice_servers.append(
            {
                "urls": turn_url,
                "username": turn_user,
                "credential": turn_cred,
            }
        )

    return IceConfigResponse(
        ice_servers=ice_servers,
        turn_configured=turn_configured,
    )
