# Cedalion (MED-04) — Phase 7 Doctor Speech to Patient Signed Output

**Branch:** `aiml`  
**Benchmark Script:** [benchmark_speech_to_isl.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/benchmark_speech_to_isl.py)

---

## 1. End-to-End Doctor-to-Patient Pipeline
```text
Doctor Microphone / Audio Upload (WAV, PCM S16LE, WebM/Opus)
  └─▶ decode_audio_bytes() + assess_audio_signal() (16 kHz mono float32, RMS/clipping/duration checks)
        └─▶ SpeechProcessor (Faster-Whisper `base.en` CUDA float16 / CPU int8 fallback)
              └─▶ TextToISLConverter (SOV clinical glosses preserving dosage, duration, negation, body/symptom, WH/polar cues)
                    └─▶ SignKitAdapter.build_playback_plan() (verified `HOME`/`PERSON`/`TIME`/`YOU` + neck non-manual cues + caption fallback)
                          └─▶ Patient Player (`player.html` & `/ws/speech` `patient_signed_output`)
```

- **Backend Integration:**
  - `POST /api/v1/ai/speech/transcribe-to-isl` ([speech.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/speech.py))
  - `WS /api/v1/ai/ws/speech` ([websockets.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py)) — buffers streamed `audio_chunk`s, emits `stt_partial`, runs finalized transcription + ISL gloss + Sign-Kit playback plan on `end_of_speech`, and preserves `transcript_input`.
  - Frontend ([player.html](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/player.html)) — adds **Start Mic / Stop & Sign**, WAV upload, live transcript & STT confidence display, ISL gloss pills, Play/Pause/Resume/Replay 3D avatar controls, and missing-sign warnings.

---

## 2. Measured Speech Recognition Performance (RTX 4050 CUDA, `base.en` `float16`)
Measured directly on `5` clinical WAV utterances synthesized via offline `pyttsx3` (`python scripts/benchmark_speech_to_isl.py`):

- **WER (Gloss/Word Error Rate across `31` words):** **`3.23%`** (`0.0323`; `1` normalization difference `"three"` → `"3"` preserving clinical meaning)
- **STT Inference Latency:** **`44.58 ms` – `180.73 ms`** (`86.70 ms` mean across the `5` clips)

| Reference Clinical Utterance | Transcribed Text | STT Latency | ISL Glosses | Sign-Kit Coverage |
|---|---|---|---|---|
| You have time at home. | `You have time at home.` | `180.73 ms` | `YOU, TIME, AT, HOME` | `75.00%` |
| Do you have chest pain? | `Do you have chest pain?` | `47.91 ms` | `YOU, CHEST, PAIN` | `33.33%` |
| Take 500 mg tablet every morning for three days. | `Take 500 mg tablet every morning for 3 days.` | `80.14 ms` | `500, MG, TABLET, EVERY, MORNING, 3, DAY, TAKE` | `0.00%` (caption fallback) |
| Do not eat heavy food at night. | `Do not eat heavy food at night.` | `80.12 ms` | `HEAVY, FOOD, AT, NIGHT, EAT, NOT` | `0.00%` (caption + `head_shake`) |
| When did your fever start? | `When did your fever start?` | `44.58 ms` | `YOUR, FEVER, START, WHEN` | `0.00%` (caption + `question_tilt`) |

---

## 3. Observed Limitations & Compatibility Notes
1. **`faster-whisper 1.2.1` + `av 19.1.0`:** Passing file paths to `WhisperModel.transcribe()` raises `TypeError` on `metadata_errors`; Cedalion avoids this by decoding audio into `float32` 16 kHz NumPy waveforms directly via `decode_audio_bytes()`.
2. **Windows `ctranslate2` CUDA DLL Discovery:** PyTorch's `torch/lib` (`cublas64_12.dll`) is registered via `_register_torch_cuda_dlls()` at model load time, with automatic fallback to CPU `int8`.
3. **Sign-Kit Coverage:** Because Sign-Kit only provides `4` word animations (`HOME`, `PERSON`, `TIME`, `YOU`), clinical instructions relying on medical terms (`500 MG TABLET`, `FEVER`, `CHEST`, `PAIN`) rely on synchronized high-contrast captions and missing-sign warnings rather than fabricated animations.
4. **Live Mic Hardware:** Physical microphone capture in `player.html` uses standard browser `MediaRecorder` (`getUserMedia`) and requires a microphone-equipped device during live testing.
