"""Sign Kit vocabulary, playback planning, Three.js asset serving, and player routes."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.schemas.translation import SignKitPlaybackPlan

router = APIRouter(prefix="/signkit", tags=["signkit"])


class PlaybackPlanRequest(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    glosses: list[str] | None = None
    non_manual_cues: list[str] = Field(default_factory=list)
    avatar_id: Literal["ybot", "xbot"] = "ybot"
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)


@router.get("/vocabulary", summary="Inspect verified Sign-Kit animations and coverage")
async def signkit_vocabulary(container: AppContainer = Depends(get_container)) -> dict[str, object]:
    clinical_manifest = container.settings.data_dir / "clinical_eval" / "phrases_manifest.json"
    if not clinical_manifest.is_file():
        clinical_manifest = Path(__file__).resolve().parents[4] / "data" / "clinical_eval" / "phrases_manifest.json"
    return container.signkit_adapter.coverage_report(clinical_manifest_path=clinical_manifest)


@router.post(
    "/playback-plan",
    response_model=SignKitPlaybackPlan,
    summary="Build synchronized Sign-Kit avatar playback plan from text or clinical glosses",
)
async def signkit_playback_plan(
    payload: PlaybackPlanRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> SignKitPlaybackPlan:
    if payload.glosses:
        glosses = [g.strip().upper() for g in payload.glosses if g.strip()]
        caption = payload.text.strip() if payload.text else " ".join(g.lower() for g in glosses)
    elif payload.text and payload.text.strip():
        conv = container.text_to_isl.convert(payload.text)
        glosses = conv.glosses
        caption = conv.high_contrast_caption
    else:
        raise HTTPException(status_code=422, detail="Either 'text' or non-empty 'glosses' must be provided.")

    return container.signkit_adapter.build_playback_plan(
        glosses,
        caption_text=caption,
        non_manual_cues=payload.non_manual_cues,
        avatar_id=payload.avatar_id,
        speed=payload.speed,
        pause_ms=payload.pause_ms,
    )


@router.get("/player", response_class=HTMLResponse, summary="Serve patient-facing Sign-Kit 3D avatar player")
async def signkit_player() -> HTMLResponse:
    html_path = Path(__file__).resolve().parents[2] / "signkit" / "player.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@router.get("/assets/{avatar_name}.glb", summary="Serve Sign-Kit GLB avatar model")
async def signkit_avatar_glb(
    avatar_name: Literal["ybot", "xbot"],
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    glb = container.signkit_adapter.get_avatar_glb_path(avatar_name)
    if glb is None or not glb.is_file():
        raise HTTPException(status_code=404, detail=f"Avatar '{avatar_name}.glb' not found.")
    return FileResponse(glb, media_type="model/gltf-binary", filename=f"{avatar_name}.glb")


@router.get("/vendor/{filename}", summary="Serve local Three.js 0.136.0 assets for Sign-Kit player")
async def signkit_vendor_js(
    filename: Literal["three.min.js", "GLTFLoader.js"],
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    three_base = container.settings.signkit_dir / "three_vendor" / "node_modules" / "three"
    target = (
        three_base / "build" / "three.min.js"
        if filename == "three.min.js"
        else three_base / "examples" / "js" / "loaders" / "GLTFLoader.js"
    )
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Three.js vendor asset '{filename}' not installed.")
    return FileResponse(target, media_type="application/javascript")
