"""Version 1 API router aggregating REST and WebSocket endpoints."""

from fastapi import APIRouter

from cedalion.api.v1 import ai_assistant, consultation, demo, health, notifications, recognition, signkit, speech, translation, webrtc, websockets

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(ai_assistant.router)
api_v1_router.include_router(demo.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(recognition.router)
api_v1_router.include_router(translation.router)
api_v1_router.include_router(consultation.router)
api_v1_router.include_router(signkit.router)
api_v1_router.include_router(speech.router)
api_v1_router.include_router(webrtc.router)
api_v1_router.include_router(websockets.router)
