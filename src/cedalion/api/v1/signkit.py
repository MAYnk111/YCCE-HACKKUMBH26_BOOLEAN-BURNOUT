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
from cedalion.signkit.clinical_expressions import (
    build_clinical_15_registry_report,
    match_clinical_expression,
)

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


class ClinicalExpressionMatchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    stt_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain_stt: bool = False
    fallback_mode: Literal["caption_only", "english_fingerspelling"] = "caption_only"
    avatar_id: Literal["ybot", "xbot"] = "ybot"
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    letter_pause_ms: int = Field(default=250, ge=0, le=2000)


@router.get(
    "/clinical-expressions",
    summary="List the 15 target Doctor->Patient clinical expressions with licensing, expert-validation, and honest coverage",
)
async def signkit_clinical_expressions(container: AppContainer = Depends(get_container)) -> dict[str, object]:
    return build_clinical_15_registry_report(container.signkit_adapter.registry)


@router.post(
    "/clinical-expressions/match",
    summary="Match English clinical text against the 15 expressions and preview Sign-Kit playback safely (no history mutation)",
)
async def signkit_clinical_expression_match(
    payload: ClinicalExpressionMatchRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    conv = container.text_to_isl.convert(payload.text)
    expr_match = match_clinical_expression(
        payload.text,
        stt_confidence=payload.stt_confidence,
        is_uncertain_stt=payload.is_uncertain_stt,
    )
    if payload.fallback_mode == "english_fingerspelling":
        plan = container.signkit_adapter.build_phrase_fingerspelling_plan(
            payload.text,
            avatar_id=payload.avatar_id,
            speed=payload.speed,
            pause_ms=payload.pause_ms,
            letter_pause_ms=payload.letter_pause_ms,
        )
    else:
        plan = container.signkit_adapter.build_playback_plan(
            conv.glosses,
            caption_text=conv.high_contrast_caption,
            non_manual_cues=conv.non_manual_cues,
            avatar_id=payload.avatar_id,
            speed=payload.speed,
            pause_ms=payload.pause_ms,
        )
    combined_warnings = list(conv.warnings)
    for w in list(plan.warnings) + list(expr_match.get("warnings", [])):
        if w not in combined_warnings:
            combined_warnings.append(w)
    return {
        "isolated_from_clinical_history": True,
        "english_text": conv.high_contrast_caption,
        "isl_glosses": conv.glosses,
        "non_manual_cues": conv.non_manual_cues,
        "clinical_slots": conv.clinical_slots,
        "match_result": expr_match,
        "playback_plan": plan.model_dump(mode="json"),
        "warnings": combined_warnings,
    }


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


class FingerspellRequest(BaseModel):
    text: str = Field(min_length=1, max_length=64)
    avatar_id: Literal["ybot", "xbot"] = "ybot"
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)


@router.post(
    "/fingerspell",
    response_model=SignKitPlaybackPlan,
    summary="Build explicit opt-in A-Z Sign-Kit fingerspelling playback plan",
)
async def signkit_fingerspell(
    payload: FingerspellRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> SignKitPlaybackPlan:
    return container.signkit_adapter.build_fingerspelling_plan(
        payload.text,
        avatar_id=payload.avatar_id,
        speed=payload.speed,
        pause_ms=payload.pause_ms,
    )


class PhraseFingerspellRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    avatar_id: Literal["ybot", "xbot"] = "ybot"
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    letter_pause_ms: int = Field(default=250, ge=0, le=2000)


@router.post(
    "/phrase-fingerspell",
    response_model=SignKitPlaybackPlan,
    summary="Resolve full phrase via Priority 1 exact word animation -> Priority 2 A-Z fingerspelling -> Priority 3 caption fallback",
)
async def signkit_phrase_fingerspell(
    payload: PhraseFingerspellRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> SignKitPlaybackPlan:
    return container.signkit_adapter.build_phrase_fingerspelling_plan(
        payload.text,
        avatar_id=payload.avatar_id,
        speed=payload.speed,
        pause_ms=payload.pause_ms,
        letter_pause_ms=payload.letter_pause_ms,
    )


@router.get("/player", response_class=HTMLResponse, summary="Serve patient-facing Sign-Kit 3D avatar player")
async def signkit_player() -> HTMLResponse:
    html_path = Path(__file__).resolve().parents[2] / "signkit" / "player.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@router.get("/avatar-embed", response_class=HTMLResponse, summary="Serve embeddable Sign-Kit 3D avatar widget for consultation UI")
async def signkit_avatar_embed() -> HTMLResponse:
    html_path = Path(__file__).resolve().parents[2] / "signkit" / "avatar_embed.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@router.get("/webrtc-peer.js", summary="Serve shared WebRTC P2P signaling helper for Cedalion consultation rooms")
async def signkit_webrtc_peer_js() -> FileResponse:
    js_path = Path(__file__).resolve().parents[2] / "signkit" / "webrtc_peer.js"
    return FileResponse(js_path, media_type="application/javascript")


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
