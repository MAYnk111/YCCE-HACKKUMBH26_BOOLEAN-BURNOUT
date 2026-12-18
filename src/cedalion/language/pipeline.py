"""End-to-end Phase 3-5 orchestrator: Landmarks -> Recognition -> Segmentation -> Clinical English."""

from __future__ import annotations

from cedalion.language.gloss_reconstructor import ClinicalReconstructionResult, GlossReconstructor
from cedalion.ml.sign_recognizer import SignRecognitionEngine
from cedalion.schemas.sign_recognition import LandmarkFrame


class ContinuousClinicalISLPipeline:
    """Connects landmark buffering, CTC temporal recognition, and SOV clinical reconstruction."""

    def __init__(
        self,
        recognizer: SignRecognitionEngine,
        reconstructor: GlossReconstructor,
    ) -> None:
        self._recognizer = recognizer
        self._reconstructor = reconstructor

    def process_utterance(
        self,
        session_id: str,
        frames: list[LandmarkFrame] | None = None,
        *,
        non_manual_cues: list[str] | None = None,
    ) -> ClinicalReconstructionResult:
        if frames is not None:
            self._recognizer.start_session(session_id)
            for fr in frames:
                self._recognizer.push_frame(session_id, fr)

        tokens, utt_conf = self._recognizer.recognize_buffered(session_id)
        return self._reconstructor.reconstruct_clinical(
            tokens,
            non_manual_cues=non_manual_cues,
            utterance_confidence=utt_conf,
        )
