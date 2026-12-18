"""Benchmark Faster-Whisper STT + Clinical Text-to-ISL + Sign-Kit coverage on synthesized speech."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.ml.metrics import compute_gloss_error_rate
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.speech.pipeline import DoctorSpeechToISLPipeline
from cedalion.speech.speech_processor import SpeechProcessor

TEST_UTTERANCES = [
    "You have time at home.",
    "Do you have chest pain?",
    "Take 500 mg tablet every morning for three days.",
    "Do not eat heavy food at night.",
    "When did your fever start?",
]


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    whisper_dir = data_dir / "models" / "whisper"

    speech = SpeechProcessor("base.en", "cuda", download_root=whisper_dir)
    if not speech.load_model(local_files_only=not speech.has_local_model_cache()):
        print("Faster-Whisper unavailable; exiting.")
        return 1

    adapter = SignKitAdapter(repo_root / "external" / "Sign-Kit")
    pipeline = DoctorSpeechToISLPipeline(speech, TextToISLConverter(), adapter)

    results = []
    refs = []
    hyps = []
    with tempfile.TemporaryDirectory() as tmp:
        for idx, text in enumerate(TEST_UTTERANCES):
            wav_path = Path(tmp) / f"utt_{idx}.wav"
            speech.synthesize_wav(text, wav_path)
            raw = wav_path.read_bytes()
            res = pipeline.process_audio_bytes(raw, encoding="wav")
            refs.append([w.strip(".,?!").lower() for w in text.split()])
            hyps.append([w.strip(".,?!").lower() for w in res.transcript.split()])
            results.append(
                {
                    "reference": text,
                    "transcript": res.transcript,
                    "stt_confidence": res.stt_confidence,
                    "stt_inference_ms": res.stt_inference_ms,
                    "isl_glosses": res.conversion.glosses if res.conversion else [],
                    "signkit_coverage": res.playback_plan.coverage_ratio if res.playback_plan else 0.0,
                    "missing_glosses": res.playback_plan.missing_glosses if res.playback_plan else [],
                }
            )

    wer_summary = compute_gloss_error_rate(refs, hyps)
    print(json.dumps({"wer_summary": wer_summary, "utterances": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
