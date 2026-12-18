"""Version 1 API router aggregating REST and WebSocket endpoints."""

from fastapi import APIRouter

from cedalion.api.v1 import consultation, demo, health, recognition, signkit, speech, translation, websockets

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(demo.router)
api_v1_router.include_router(recognition.router)
api_v1_router.include_router(translation.router)
api_v1_router.include_router(consultation.router)
api_v1_router.include_router(signkit.router)
api_v1_router.include_router(speech.router)
api_v1_router.include_router(websockets.router)
