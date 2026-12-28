"""Application service container and FastAPI dependency injection."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from cedalion.agents.workflow import ConsultationWorkflowService
from cedalion.api.consultation_hub import ConsultationHub
from cedalion.api.realtime_bridge import RealtimeBridgeManager
from cedalion.api.ws_manager import WebSocketConnectionManager
from cedalion.core.config import Settings
from cedalion.core.security import FirebaseAuthVerifier
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.model_comparison import ModelComparisonService
from cedalion.ml.sign_recognizer import SignRecognitionEngine
from cedalion.rag.retriever import ClinicalRAGRetriever
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.common import ComponentStatus, ReadinessResponse
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.speech.speech_processor import SpeechProcessor
from cedalion.vision.landmark_processor import LandmarkProcessor


@dataclass
class AppContainer:
    settings: Settings
    auth_verifier: FirebaseAuthVerifier
    ws_manager: WebSocketConnectionManager
    landmark_processor: LandmarkProcessor
    sign_recognizer: SignRecognitionEngine
    gloss_reconstructor: GlossReconstructor
    text_to_isl: TextToISLConverter
    speech_processor: SpeechProcessor
    signkit_adapter: SignKitAdapter
    safety_guard: ClinicalSafetyGuard
    rag_retriever: ClinicalRAGRetriever
    consultation_workflow: ConsultationWorkflowService
    clinical_recognizer: ClinicalRecognitionPipeline
    consultation_hub: ConsultationHub
    realtime_bridge: RealtimeBridgeManager
    model_comparison: ModelComparisonService

    def ensure_openhands_clinical_recognizer(self) -> ClinicalRecognitionPipeline:
        """Lazily initialize isolated OpenHands SL-GCN pipeline when assets exist."""
        if not self.clinical_recognizer.is_ready:
            self.clinical_recognizer = ClinicalRecognitionPipeline(
                self.gloss_reconstructor,
                data_dir=self.settings.data_dir,
                python_path=self.settings.openhands_python_path,
                checkpoint_dir=self.settings.openhands_checkpoint_dir,
                confidence_high=self.settings.confidence_high,
                confidence_confirm=self.settings.confidence_confirm,
            )
            if self.clinical_recognizer.is_ready and self.settings.recognizer_backend == "openhands_slgcn":
                self.sign_recognizer.set_openhands_pipeline(self.clinical_recognizer)
        return self.clinical_recognizer

    @classmethod
    def build(cls, settings: Settings) -> "AppContainer":
        safety = ClinicalSafetyGuard(settings)
        mp_model = settings.mediapipe_model_path or (
            settings.data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
        )
        gloss_recon = GlossReconstructor(safety_guard=safety)
        recognizer = SignRecognitionEngine(settings.checkpoints_dir, device=settings.device)
        best_ckpt = settings.checkpoints_dir / "best.pt"
        if settings.recognizer_backend == "cedalion_ctc_transformer" and best_ckpt.is_file():
            recognizer.load_checkpoint(best_ckpt)

        if settings.recognizer_backend == "openhands_slgcn":
            clinical_rec = ClinicalRecognitionPipeline(
                gloss_recon,
                data_dir=settings.data_dir,
                python_path=settings.openhands_python_path,
                checkpoint_dir=settings.openhands_checkpoint_dir,
                confidence_high=settings.confidence_high,
                confidence_confirm=settings.confidence_confirm,
            )
            if clinical_rec.is_ready:
                recognizer.set_openhands_pipeline(clinical_rec)
        else:
            clinical_rec = ClinicalRecognitionPipeline(
                gloss_recon,
                confidence_high=settings.confidence_high,
                confidence_confirm=settings.confidence_confirm,
            )

        whisper_dir = settings.whisper_download_dir or (
            settings.data_dir / "models" / "whisper"
        )
        speech_proc = SpeechProcessor(
            settings.whisper_model,
            settings.device,
            download_root=whisper_dir,
        )
        if speech_proc.has_local_model_cache():
            speech_proc.load_model(local_files_only=True)
        else:
            speech_proc.load_model(local_files_only=False)
        hub = ConsultationHub()
        text_to_isl = TextToISLConverter()
        signkit_adapter = SignKitAdapter(settings.signkit_dir)
        landmark_processor = LandmarkProcessor(model_path=mp_model)
        bridge_holder: dict[str, AppContainer] = {}
        container = cls(
            settings=settings,
            auth_verifier=FirebaseAuthVerifier(settings),
            ws_manager=WebSocketConnectionManager(),
            landmark_processor=landmark_processor,
            sign_recognizer=recognizer,
            gloss_reconstructor=gloss_recon,
            text_to_isl=text_to_isl,
            speech_processor=speech_proc,
            signkit_adapter=signkit_adapter,
            safety_guard=safety,
            rag_retriever=ClinicalRAGRetriever(),
            consultation_workflow=ConsultationWorkflowService(safety),
            clinical_recognizer=clinical_rec,
            consultation_hub=hub,
            realtime_bridge=RealtimeBridgeManager(
                settings=settings,
                hub=hub,
                landmark_processor=landmark_processor,
                gloss_reconstructor=gloss_recon,
                text_to_isl=text_to_isl,
                speech_processor=speech_proc,
                signkit_adapter=signkit_adapter,
                clinical_recognizer_getter=lambda: bridge_holder["c"].ensure_openhands_clinical_recognizer(),
            ),
            model_comparison=ModelComparisonService(
                data_dir=settings.data_dir,
                device=settings.device,
            ),
        )
        bridge_holder["c"] = container
        return container

    def readiness_report(self) -> ReadinessResponse:
        components = [
            self.landmark_processor.readiness(),
            self.sign_recognizer.readiness(),
            self.gloss_reconstructor.readiness(),
            self.speech_processor.readiness(),
            self.signkit_adapter.readiness(),
            self.safety_guard.readiness(),
            self.rag_retriever.readiness(),
            self.consultation_workflow.readiness(),
        ]
        full_ready = all(c.status == ComponentStatus.READY for c in components)
        return ReadinessResponse(
            ready_for_core_api=True,
            ready_for_full_inference=full_ready,
            auth_mode=self.settings.auth_mode,
            device=self.settings.device,
            components=components,
        )


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the initialized AppContainer."""
    return request.app.state.container
