# CEDALION — MASTER MENTORING ROUND REPORT
## Full Project Review & Patient ↔ Doctor End-to-End Verification

**Date:** 2026-12-19  
**Branch:** `phase4g-ctc-training` (HEAD `5d27593`, uncommitted local changes)  
**Mode:** Strictly Read-Only Audit & Isolated Verification (no code/tests/assets modified, nothing committed/pushed, live demo `127.0.0.1:8767` / `task-1311` untouched).  
**Important State Transparency Note:** The current working tree already contains the **Phase 4J.1** changes applied immediately prior to this mentoring round (`registry.py`, `adapter.py`, `translation.py`, `patient.html`, `player.html`, `tests/test_signkit_integration.py`, [`PHASE4J1_IMPLEMENTATION_REPORT.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4J1_IMPLEMENTATION_REPORT.md)), alongside uncommitted Phase 4G.1–4I work. Zero files were altered during this round except creating this report and temporary scratch test artifacts outside the repo.

### Test Status Legend
- **PASS** — directly verified in this round via automated tests or isolated server `127.0.0.1:18769`.
- **FAIL** — test failed.
- **PARTIAL** — software pipeline verified on synthetic or held-out files; real-world / continuous / clinical / visual check not yet complete.
- **NOT TESTED** — no test performed.
- **PENDING HARDWARE** — requires physical webcam, physical microphone, browser permission dialogs, or multi-device LAN setup.

---

## 1. Executive Summary

- **Automated Software Verification:** Full `pytest` passed **`107 passed, 0 failed, 0 skipped, 9 warnings in 78.27s`** (`$env:PYTHONPATH='src'; python -m pytest -q`). All frontend inline scripts (`patient.html`, `player.html`, `doctor.html`) passed `node --check` with `0` missing DOM IDs.
- **Isolated E2E Server (`127.0.0.1:18769`):** Booted cleanly in `8.09s` with OpenHands SL-GCN + MediaPipe Holistic + Faster-Whisper `base.en` (`cuda/float16`) + Sign-Kit active and experimental CTC disabled (`cedalion_ctc_trained: false`). All 12 HTTP endpoints (`health`, `readiness`, `demo`, `patient`, `doctor`, `state`, `vocabulary`, `player`, `ybot.glb`, `xbot.glb`, `three.min.js`, `GLTFLoader.js`) returned `HTTP 200`. Both **Patient -> Doctor** (24 real `MVI_5400.MOV` frames) and **Doctor -> Patient** (synthesized 16 kHz PCM speech -> Faster-Whisper -> interrupt -> `auto_send=false` review -> edited `doctor_text_send` -> Sign-Kit `ybot` + `xbot` fallback), plus 12 error/session edge checks **PASSED**.
- **Defects Surfaced by Live Testing:**
  1. `TextToISLConverter` ([`text_to_isl.py#L188`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py#L188)) misclassifies `"Do not take 500mg amoxicillin twice daily"` (starts with `"Do"`) as `sentence_type: "yes_no_question"` with `eyebrow_raise_yes_no_question`.
  2. `RealtimeBridgeManager.finalize_patient_stream()` ([`realtime_bridge.py#L348`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/realtime_bridge.py#L348)) hardcodes `valid_hand_frames=0` and, when overlapping windows only raise `uncertainty_confirmation` (`HARD`, `0.7813`) without hitting stability, returns `recognized_sign=None` paired with a clarification prompt referencing `'HARD'`.
  3. [`doctor.html#L201-L204`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html#L201-L204) writes `p.transcript` / `p.clinical_english` into `div.innerHTML` (XSS hygiene risk if unsanitized input enters).
- **Credibility Bottom Line:** The real-time software wiring is **solid and honest**, but live clinical usability is bottlenecked by **(a) isolated-only recognition** (`OpenHands SL-GCN` on `263` INCLUDE classes, `15`-clip smoke eval only), **(b) `4` Sign-Kit word animations (`1` clinical word `YOU`)** leaving almost all medical dialogue in caption-only fallback, and **(c) unexecuted physical hardware tests** (`PENDING HARDWARE`).

---

## 2. Verified Architecture (Code-Verified)

```text
PATIENT BROWSER (patient.html)                    DOCTOR BROWSER (doctor.html)
  - Webcam JPEG (320x240, ~8fps)                    - Mic PCM 16kHz / MediaRecorder / Typed text
  - Prepared Samples (explicitly badged)            - Editable transcript before Send (auto-send toggle)
  - Sign-Kit 3D GLB Avatar + High-Contrast Captions - Incoming Patient Gloss, Conf%, Candidates, History
               |                                                   |
               +---------- WebSocket /api/v1/ai/ws/consultation/{cid}?role=patient|doctor
                                           |
                          [ websockets.py (256KB payload cap, role enforcement) ]
                                           |
        +----------------------------------+----------------------------------+
        |                                                                     |
[ RealtimeBridgeManager ]                                         [ ConsultationHub ]
  |-- Patient Path:                                                 - Room isolation + presence broadcasts
  |   MediaPipeHolisticExtractor -> OpenHandsIsolatedStreaming      - Ephemeral stream events (partial/uncertainty)
  |   (263 INCLUDE classes; CTC disabled) -> safety clarification   - Persisted history + FIFO 1,000-id dedup
  |-- Doctor Path:                                                  - Room replay on reconnect + REST /reset
      DoctorStreamingSession (Faster-Whisper base.en cuda/fp16,
      30s ring buffer, interrupt/stop/dedup)
      -> TextToISLConverter (SOV + negation/WH/dosage/duration slots)
      -> SignKitAdapter (4 words + 26 alphas + Mixamo neck NMMs + caption fallback)
```

- **FastAPI Entry & DI:** [`src/cedalion/main.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/main.py) & [`src/cedalion/api/deps.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/deps.py) enforce `recognizer_backend="openhands_slgcn"` loading OpenHands SL-GCN without accidentally loading `checkpoints_dir/best.pt`, eagerly load Faster-Whisper when cached locally, and wire `RealtimeBridgeManager` + `ConsultationHub`.
- **Safety Gate:** [`src/cedalion/safety/clinical_safety.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/safety/clinical_safety.py) enforces `high >= 0.80`, `confirm >= 0.55`, regex detection of diagnostic/prescription claims, and `needs_confirmation=True` on all OpenHands isolated stream outputs ([`streaming_recognizer.py#L98`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/streaming_recognizer.py#L98)).

---

## 3. Patient Workflow Verification Results

| Step / Capability | Test Method & Asset Used | Status | Observed Evidence |
|---|---|---|---|
| Patient page loads & JS/DOM valid | `GET /demo/patient` + `node --check` | **PASS** | `HTTP 200` (`35,762` bytes), `node --check exit=0`, `33` DOM IDs, `missing_dom_ids=[]`. |
| Session creation & WS connect + `room_sync` + presence | Isolated WS (`mentor-e2e-01`) | **PASS** | Connected as `patient-0fa37bfb6b`, received `room_sync` (`model_ready=true, stt_ready=true, signkit_ready=true`), Doctor saw `[1,0] -> [1,1]`. |
| Video-frame event accepted & MediaPipe extraction | Real held-out `MVI_5400.MOV` (`24` frames, `320x240` JPEG) | **PASS** | All `24/24` frames ACKed (`patient_frame_ack`, `quality_ok_frames=24`). |
| Real OpenHands SL-GCN inference + partial/uncertainty events | Same real `MVI_5400.MOV` stream on `18769` + synthetic `32`-frame test in pytest | **PARTIAL** | Real video evaluated `2` sliding windows (`partial_recognition` + `uncertainty_confirmation`), detected `HARD` (`0.7813`, `12.23 s` cold window peak). **Partial** because `MVI_5400.MOV` is an INCLUDE `Electronics` (`Laptop`) test clip, NOT a continuous clinical sign, and `patient_stream_stop` emitted `recognized_sign=None` with clarification prompt for `HARD`. |
| Landmark-frame event accepted | Synthetic `landmark_frame` over WS | **PASS** | Returned `patient_frame_ack` cleanly alongside concurrent Doctor message. |
| `patient_stream_stop` event & history persistence | WS `patient_stream_stop` (`mentor-pat-real-1`) | **PASS** | Broadcast `consultation_message` (`patient_recognition`) to Doctor & persisted in room history (`elapsed_ms=17846.22` for full 24-frame run). |
| Disconnect cleanup | WS close + Doctor `presence_update` check | **PASS** | `RealtimeBridgeManager.cleanup_role` cleared buffer; Doctor saw `[1,1] -> [0,1]`. |
| Patient receives Doctor responses & captions | WS `doctor_text_send` (`You have time at home` & dosage string) | **PASS** | Delivered `doctor_signed_response` with `SignKitPlaybackPlan`, `YOU/TIME/HOME` animated (`coverage_ratio=0.75`), `AT` & medical tokens caption-only. |
| Physical webcam capture, permissions, lighting & WebGL GPU visuals | Physical browser + webcam hardware | **PENDING HARDWARE** | Deferred per Phase 4I; headless environment only. |

---

## 4. Doctor Workflow Verification Results

| Step / Capability | Test Method & Asset Used | Status | Observed Evidence |
|---|---|---|---|
| Doctor page loads & joins consultation room | `GET /demo/doctor` + `node --check` + WS `role=doctor` | **PASS** | `HTTP 200` (`28,849` bytes), `exit=0`, `missing_dom_ids=[]`, `room_sync` (`doctor-1711f5e23d`). |
| Audio chunks accepted & Faster-Whisper STT executes | Synthesized 16 kHz `pcm_s16le` speech (`"You have time at home"`, `51,334` bytes, `7` chunks) | **PARTIAL** | Real CUDA Faster-Whisper `base.en` decoded synthetic SAPI WAV (`"You have time at home."`, `stt_confidence=0.6837`, `latency_ms=64.15`). Live human voice & noise robustness remain unverified until mic test. |
| `doctor_audio_interrupt` mid-stream | WS `doctor_audio_interrupt` after `4` chunks | **PASS** | Emitted `doctor_audio_interrupted` (`partial_transcript="You have time at home."`) and `doctor_transcript` (`interrupted=true`, warning attached). |
| `doctor_audio_stop` review/edit workflow (`auto_send=false`) | WS `doctor_audio_stop` (`auto_send=false`) + edited `doctor_text_send` | **PASS** | Returned `doctor_audio_finalized` (`auto_sent=false`, `transcript_event` + `isl_preview`) without prematurely broadcasting to patient until explicit `doctor_text_send`. |
| Typed fallback & `TextToISLConverter` conversion | Typed `"Do not take 500mg amoxicillin twice daily"` | **PARTIAL** | Glosses `["500", "MG", "AMOXICILLIN", "TWICE", "DAILY", "TAKE", "NOT"]`, `dosages=["500 MG", "TWICE", "DAILY"]`, `negated=True`, dosage warning preserved — **HOWEVER** false-positive `sentence_type="yes_no_question"` defect observed (see §11). |
| Sign-Kit supported mapping & unsupported caption fallback | Same tests (`ybot` + `xbot`) | **PASS** | `YOU`/`TIME`/`HOME` -> `available=true`; `AT`, `500`, `MG`, `AMOXICILLIN`, `TWICE`, `DAILY`, `TAKE`, `NOT` -> `fallback_mode="caption_and_clarification"`. |
| Patient status/alerts update cleanly | Presence, `doctor_transcript`, `consultation_message` | **PASS** | Updated peer counts and warning banners deterministically. |
| Physical microphone, permissions, acoustic echo, LAN audio | Browser microphone hardware | **PENDING HARDWARE** | Not tested on physical mic hardware. |

---

## 5. Full Two-Way Integration Results (`127.0.0.1:18769`, `mentor-e2e-01`)

| Scenario / Check | Outcome | Exact Output Summary |
|---|---|---|
| **Scenario 1:** Patient -> Doctor (`MVI_5400.MOV` 24 frames + stop) | **PASS** | `ack_count=24`, `windows_evaluated=2`, `doctor_ephemeral_types=['partial_recognition', 'uncertainty_confirmation', ...]`, Doctor received `consultation_message` (`patient_recognition`, `backend=openhands_slgcn_isolated`, `needs_confirmation=true`, clarification `'HARD'`). |
| **Scenario 2:** Doctor -> Patient (speech interrupt + finalize edit + supported & unsupported text) | **PASS** | `audio_stop_auto_send_false.auto_sent=false`, supported msg `coverage=0.75, missing=['AT'], delivery_ms=0.24`, unsupported msg `coverage=0.0, warnings=3`, both received on Patient WS. |
| **Scenario 3.1:** Patient disconnect -> Doctor `presence_update` & reconnect history replay | **PASS** | Doctor saw `[1,1] -> [0,1]`; Patient reconnect `room_sync` replayed all `4` history records. |
| **Scenario 3.2:** Doctor disconnect -> Patient `presence_update` & reconnect history replay | **PASS** | Patient saw `[1,1] -> [1,0]`; Doctor reconnect `room_sync` replayed `4` records. |
| **Scenario 3.3:** Invalid role (`?role=admin`) | **PASS** | Rejected cleanly with `HTTP 403` / WS `1008` policy violation before room join. |
| **Scenario 3.4:** Invalid WS event (`{"type":"totally_invalid_event"}`) | **PASS** | `{"type": "error", "message": "Unsupported inbound consultation WS event 'totally_invalid_event'."}` |
| **Scenario 3.5:** Oversized payload (`>262,144` bytes) | **PASS** | `{"type": "error", "message": "Message payload exceeds 256 KB limit."}` |
| **Scenario 3.6:** Empty video/audio payload (`""`) | **PASS** | Returned `video_frame requires base64 'image_b64'.` and `doctor_audio_chunk requires 'audio_b64'.` cleanly. |
| **Scenario 3.7:** Stop-stream handling (`patient_stream_stop` & `doctor_audio_stop`) | **PASS** | Finalized cleanly and persisted patient output / returned doctor preview. |
| **Scenario 3.8:** Duplicate `message_id` dedup (`mentor-doc-unsup-1` resent) | **PASS** | `history_count_before_after_dup = [3, 3]` (`duplicate_message_id_history_unchanged=true`). |
| **Scenario 3.9:** Room reset (`POST /demo/consultation/mentor-e2e-01/reset`) | **PASS** | `HTTP 200`, `cleared_messages=4`, Patient received `consultation_reset`. |
| **Scenario 3.10:** Simultaneous Patient `landmark_frame` + Doctor `doctor_text_send` | **PASS** | Patient received `['patient_frame_ack', 'consultation_message']`; Doctor received `['consultation_message', 'doctor_text_ack']`. |

---

## 6. Software, API & WebSocket Verification Summary

- **Full Pytest Suite (`$env:PYTHONPATH='src'; python -m pytest -q`):** **`107 passed, 0 failed, 0 skipped, 9 warnings in 78.27s`** — **PASS** (`1` Starlette `BlockingPortal` `DeprecationWarning`, `8` PyTorch `norm_first` `UserWarning`).
  - *Known env quirk:* Exporting `CEDALION_DATA_DIR=C:\Users\ADMIN\cedalion_data` externally causes 3 legacy Phase 1/7 unloaded-fixture tests in `test_health_and_config.py`, `test_speech_to_isl.py`, and `test_websockets.py` to fail because `tests/conftest.py` loads cached Whisper `base.en` unexpectedly.
- **Isolated `18769` HTTP Smoke Checks (all `HTTP 200`):** `/health`, `/readiness` (`1,414 B`), `/demo` (`3,244 B`), `/demo/patient` (`35,762 B`), `/demo/doctor` (`28,849 B`), `/demo/consultation/mentor-e2e-01/state` (`741 B`), `/signkit/vocabulary` (`2,554 B`), `/signkit/player` (`23,706 B`), `/signkit/assets/ybot.glb` (`2,233,440 B`), `/signkit/assets/xbot.glb` (`2,233,444 B`), `/signkit/vendor/three.min.js` (`617,600 B`), `/signkit/vendor/GLTFLoader.js` (`103,556 B`) — **PASS**.
- **Isolated Cleanup & Live Demo Check:** Port `18769` freed cleanly (`port_18769_free_after=true`); live demo `127.0.0.1:8767` (`task-1311`) verified untouched (`[200, 126]` before and after) — **PASS**.

---

## 7. AI Model Readiness

| Component / Model | Status | Verified Benchmark / Scope | Honest Limitation |
|---|---|---|---|
| **AI4Bharat OpenHands SL-GCN** (`openhands_slgcn`) | **ACTIVE BASELINE** (`ready`) | `13 / 15` (`86.67%` Top-1, `100%` Top-3) across **5 `Electronics` classes** only (Phase 4B smoke eval). | Isolated-sign classifier (`263` INCLUDE labels); NOT continuous ISL; `53/89` clinical glosses absent; `6` INCLUDE lexical collisions (`COLD/HIGH/LOW/HARD/FAST/SLOW`) blocked for auto-clinical use. |
| **MediaPipe HolisticLandmarker** | **ACTIVE** (`ready`) | Extracts 33 pose + 21+21 hand + face landmarks cleanly from webcam/video frames. | Synchronous CPU/XNNPACK inference runs inside `RealtimeBridgeManager` `_mp_lock` on event loop. |
| **Faster-Whisper `base.en` (`cuda/float16`)** | **ACTIVE** (`ready`) | Real transcription verified on cached model & synthesized WAV (`64.15 ms` chunk step). | Not yet tested on physical mic audio, ambient clinic noise, or accented medical terms (`Amoxicillin`). |
| **`CedalionCTCTransformer` (Phase 4G)** | **DISABLED** (Experimental) | `test` internal GER `0.8017`, SER `0.9592` (`4/98`), `191/193` spikes at clip edges. | Severe boundary collapse; `UNKNOWN_SIGNER` split (`internal_split_unverified_signers`). Disabled in live runtime. |
| **`TCNBiGRURecognizer` (Phase 4G.2)** | **DISABLED** (Experimental) | `test` internal GER `0.7931`, SER `0.9694` (`3/98`), `235/236` spikes at clip edges. | Same boundary collapse + unmasked `TemporalConvFrontend` LayerNorm leakage (Phase 4G.3). Disabled in live runtime. |
| **Clinical RAG & LangGraph Agents** | **NOT BUILT / BASELINE** | Deterministic safety baseline active. | Scheduled for Phase 8 (`clinical_rag`: `not_loaded`, `langgraph_agents`: `baseline_only`). |

---

## 8. Avatar & Caption Results

- **Available Word Animations:** Only **`4` words** (`HOME`, `PERSON`, `TIME`, `YOU`) in [`external/Sign-Kit`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/external/Sign-Kit); **`1 / 89` (`1.1%`)** overlap with `CLINICAL_LEXICON` (`YOU`); **`0 / 40`** overlap with [`data/clinical_eval/phrases_manifest.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/clinical_eval/phrases_manifest.json).
- **Alphabet Animations:** `26` (`A`–`Z`; `23` bimanual, `3` right-hand `C/L/V`); **intentionally blocked** from replacing medical words (`SignKitAdapter`).
- **Rig & Non-Manuals:** `ybot.glb` & `xbot.glb` (`67` bones) have **`0` facial morph targets**; only procedural `mixamorigNeck` motions (`head_shake`, `head_nod`, `question_tilt`) run sequentially *after* manual keyframes. No sign carries `isl_expert_validated=True` (`expert_validated_word_count=0`).
- **Phase 4J.1 Verification (already present in working tree):** Validated speed/pause normalization (`resolvePlaybackTiming`), metadata/licensing (`UNSPECIFIED_DEFAULT_COPYRIGHT`), and `67`-bone bind-pose reset verified in `pytest` (`11 passed`) + Node.js harness — **PASS** in software; live browser GPU rendering **PENDING HARDWARE**.

---

## 9. Clinical Safety & UI Honesty Review

Verified required safety boundaries & audited visible UI/docs:
- **Accurately Enforced & Displayed:** OpenHands SL-GCN labelled isolated baseline (`Prototype (Not Clinically Validated)`), confidence labelled `(Model confidence, not medical certainty)`, `Cedalion CTC: UNTRAINED`, `PREPARED SAMPLE` badges distinct from live sensors, unsupported terms rendered via high-contrast caption fallback (`(caption only)`), zero fabricated animations or automatic medical diagnoses.
- **Misleading / Potentially Confusing Messages Identified (Unmodified):**
  1. [`demo.py#L100`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/demo.py#L100) displays badge `"Sign-Kit 3D Avatar: READY"` without stating right in the badge that only **4 words (1 clinical)** are animated (readers must inspect the smaller warning line or `vocabulary` endpoint).
  2. [`player.html#L141`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/player.html#L141) header says `"Patient Sign Recognition (SL-GCN -> Clinical English)"` without the `"Isolated Baseline"` caveat in the heading itself (unlike [`patient.html#L93`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html#L93)).
  3. Scenario 1 returned `recognized_sign=None` with `clinical_mapping_status="isolated_baseline_only"` while `clarification_prompt` discussed `'HARD'` — confusing if a clinician sees `UNRECOGNIZED` next to a `'HARD'` ambiguity prompt.

---

## 10. Hardware Validation Still Pending (`PENDING HARDWARE`)

The following remain **NOT verified physically** (do not claim pass before testing per [`PHASE4I_HARDWARE_VALIDATION_PLAN.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4I_HARDWARE_VALIDATION_PLAN.md)):
1. Real patient webcam stream (`getUserMedia`), actual camera FPS, resolution stability, lighting/framing.
2. Real doctor microphone capture (`AudioContext` + `ScriptProcessorNode`), Whisper latency/accuracy on live noisy/accented clinical speech.
3. Real browser camera/microphone permission grant, denial, recovery, and device hot-switching.
4. Acoustic echo/feedback loop tests when running Patient & Doctor near each other.
5. Two-machine LAN demo (`0.0.0.0`, Windows Firewall, HTTPS/secure-origin `getUserMedia` handling).
6. Patient WebGL avatar smoothness (`ybot`/`xbot`), audio-caption-animation sync timing, and full-duplex concurrent load on RTX 4050 GPU.

---

## 11. Known Defects (Code-Verified)

| ID | Severity | Location | Verified Defect Description |
| --- | --- | --- | --- |
| **DEF-01** | **High** | [`src/cedalion/language/text_to_isl.py#L188`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py#L188) | Sentences starting with `"Do"` + negation without `"?"` (e.g., `"Do not take 500mg amoxicillin twice daily"`) match `raw_tokens[0] in {"do",...}` and falsely emit `sentence_type="yes_no_question"` + `eyebrow_raise_yes_no_question`. |
| **DEF-02** | **Medium** | [`src/cedalion/api/realtime_bridge.py#L348`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/realtime_bridge.py#L348) & [`streaming_recognizer.py#L300-L308`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/streaming_recognizer.py#L300-L308) | `finalize_patient_stream` hardcodes `valid_hand_frames=0` in broadcast payloads; also when windows trigger `uncertainty_confirmation` without stability consensus, final broadcast shows `recognized_sign=None` (`UNRECOGNIZED`) while still displaying the prior window's `clarification_prompt`. |
| **DEF-03** | **Medium** | [`src/cedalion/signkit/doctor.html#L201-L204`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html#L201-L204) | `appendHistoryItem()` builds `div.innerHTML` with unescaped `p.transcript` / `p.clinical_english` instead of DOM `.textContent` nodes (latent HTML/XSS injection vector). |
| **DEF-04** | **Low** | [`src/cedalion/api/realtime_bridge.py#L246-L285`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/realtime_bridge.py#L246-L285) | Synchronous MediaPipe & OpenHands inference inside `async def` blocks the asyncio loop while `_mp_lock` is held (safe for 1:1 hackathon demo, stalls concurrent rooms). |
| **DEF-05** | **Low** | [`tests/conftest.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/conftest.py) | `test_settings` inherits outer `CEDALION_DATA_DIR`, failing 3 unloaded-STT unit tests if exported globally during `pytest`. |

---

## 12. Risk Register

| Risk | Impact | Likelihood | Mitigation |
| --- | --- | --- | --- |
| **Chrome/Edge blocks `getUserMedia` on HTTP LAN IP** | Physical 2-machine webcam/mic fails on non-`localhost` IP | **High** | Use HTTPS tunnel/reverse-proxy or loopback during judge demo; document in `PHASE4I_HARDWARE_VALIDATION_PLAN.md`. |
| **Judge perceives 4-word / caption fallback as fake ISL translation** | Credibility loss in MED-04 review | **Medium** | Keep explicit `"isolated baseline"`, `"caption only"`, and `4 words / 89 glosses` disclosures visible; complete Phase 4J vocabulary expansion. |
| **Sign-Kit missing `LICENSE` file** | Blocked open-source / commercial release (Phase 4K) | **High** | Obtain author permission or replace Sign-Kit models/scripts with CC0/CC-BY assets in Phase 4J.3–4J.4. |
| **`CEDALION_AUTH_MODE=disabled` exposed beyond trusted LAN** | Unauthenticated WS/API access | **High** | Lock `auth_mode="required"` (Firebase) + rate limits before Phase 4K deployment. |
| **CTC boundary collapse & unknown Signer IDs (`ISL-CSLTR`)** | Cannot claim continuous generalization | **High** | Keep experimental CTC disabled until temporal alignment (`TemporalConvFrontend` mask fix) + verified multi-signer clinical data exist. |

---

## 13. Mentoring Review — Clear Answers to the 12 Key Questions

1. **What have we built so far?** A functional, cleanly modularized FastAPI + WebSocket two-sided telehealth bridge with live frame/audio streaming hooks, MediaPipe Holistic + pretrained OpenHands SL-GCN isolated sign baseline, SOV-aware clinical NLP + safety thresholds, CUDA Faster-Whisper STT + editable transcript flow, Sign-Kit Three.js avatar playback + high-contrast captions, consultation history/dedup/reset, and `107` passing tests.
2. **How does Patient -> Doctor work internally?** `patient.html` captures ~8 fps `320x240` JPEGs (`video_frame`) over WS -> `RealtimeBridgeManager` decodes via OpenCV, extracts landmarks with `MediaPipeHolisticExtractor`, buffers a `16`-frame (`max=60`, `stride=8`) sliding window in `PatientStreamingPipeline`, runs persistent CUDA OpenHands `SL-GCN` (`75->27` keypoints, native `T`), checks clinical vocabulary equivalence (`CLINICAL_LEXICON` + mismatch guards), emits `partial_recognition` / `uncertainty_confirmation`, and on `patient_stream_stop` persists the candidate to `ConsultationHub` for `doctor.html`.
3. **How does Doctor -> Patient work internally?** `doctor.html` streams `16 kHz` `pcm_s16le` chunks -> `DoctorStreamingSession` buffers up to `30s`, transcribes incrementally via CUDA Faster-Whisper `base.en` with duplicate-partial suppression -> `doctor_audio_stop(auto_send=false)` populates the editable box + previews `TextToISLConverter` -> explicit `doctor_text_send` runs `TextToISLConverter` -> `SignKitAdapter` builds sequential bone keyframes (or caption fallback) -> `ConsultationHub` broadcasts `doctor_signed_response` -> `patient.html` plays 3D keyframes on `ybot.glb`/`xbot.glb` alongside high-contrast subtitles.
4. **Which AI models are active?** (a) **AI4Bharat OpenHands `SL-GCN`** (263 INCLUDE classes, isolated), (b) **MediaPipe `HolisticLandmarker`**, (c) **Systran `Faster-Whisper base.en`** (`cuda/float16` for Doctor STT).
5. **Which models are experimental (and disabled)?** `CedalionCTCTransformer` (Phase 4G, `80.17%` raw GER) and `TCNBiGRURecognizer` (Phase 4G.2, `79.31%` raw GER) remain gated off due to CTC boundary collapse and unverified `ISL-CSLTR` signers. Phase 8 `ClinicalRAGRetriever` and `LangGraph` workflow are placeholders/deterministic baselines only.
6. **Which components are real implementations?** WebSocket room hub + persistence + dedup, `MediaPipeHolisticExtractor`, OpenHands `SL-GCN` subprocess inference (`13/15` on held-out Electronics), CUDA Faster-Whisper transcription, deterministic `GlossReconstructor` + `ClinicalSafetyGuard`, `TextToISLConverter`, `SignKitAdapter` + Three.js GLB WebGL player, and Phase 4J.1 metadata & full-skeleton bind-pose reset.
7. **Which components are currently fallbacks?** `ClinicalRAGRetriever` & `LangGraph` (deterministic Phase 1/8 baseline), avatar signing for **`88/89` clinical glosses** (`caption_and_clarification` high-contrast banner + neck non-manual proxy), facial expressions (`0` morph targets -> neck tilt/shake proxy), continuous patient signing (isolated window baseline + confirmation prompt), and mic STT fallback (editable typed text / audio upload).
8. **What works automatically?** Room presence sync, WS reconnect + history replay, `256 KB` payload & invalid-role rejection, duplicate `message_id` filtering, OpenHands/Whisper GPU inference once frames/PCM arrive, clinical mismatch & dosage flagging, `SignKit` 4-word GLB animation + caption syncing, and `ybot`/`xbot` full-skeleton bind-pose reset.
9. **What still requires human confirmation?** Every continuous patient recognition from isolated OpenHands (`needs_confirmation=True`), any confidence `< 0.80` (`medium`/`low`), all `semantic_mismatch` / `needs_clip_verification` / OOV signs (`COLD`, `HARD`, `HIGH`, `LOW`, `GOOD`, `BAD`, `PATIENT`, `LAPTOP`), all Whisper transcripts (`auto_send` off by default for doctor edit), and all clinical/dosage instructions before medical action.
10. **Biggest technical limitations:** (a) Continuous ISL recognition dataset lack (`ISL-CSLTR` has unknown signers, `0` word timestamps -> CTC boundary collapse); (b) `4` Sign-Kit word animations (`1` clinical) & headless rigs with `0` facial morphs for true ISL NMM grammar; (c) synchronous MediaPipe/OpenHands blocking in event loop; (d) `TextToISLConverter` naive clause/imperative handling (`DEF-01`); (e) unverified physical camera/mic/LAN hardware.
11. **What remains before a credible end-to-end hackathon demo?** Fixing `DEF-01..DEF-03`, executing [`PHASE4I_HARDWARE_VALIDATION_PLAN.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4I_HARDWARE_VALIDATION_PLAN.md) on real webcam + mic + LAN (or single-host two tabs), and restarting `127.0.0.1:8767` *once approved* so the running demo includes Phase 4H–4J.1 fixes; longer-term credible clinical MVP additionally needs Phase 4J.2–4J.4 expert-verified clinical avatar clips + morph rig and Phase 4K auth (`CEDALION_AUTH_MODE=required`).
12. **Recommended next engineering priority:**
    - **Immediate (Small bugfix batch):** Fix `DEF-01` (`"Do not..."` imperative negation misclassification), `DEF-02` (`valid_hand_frames` & unclear fallback wording), and `DEF-03` (`doctor.html` `innerHTML` -> `textContent`), plus test suite re-run.
    - **Next operational gate:** Run physical webcam/mic checks per [`PHASE4I_HARDWARE_VALIDATION_PLAN.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4I_HARDWARE_VALIDATION_PLAN.md).
    - **Next feature phase:** **Phase 4J.2** (`TextToISLConverter` clause scoping + temporal fronting) and **Phase 4J.3** (`THREE.AnimationMixer` concurrent NMM track + open-license facial-morph GLB rig), keeping OpenHands SL-GCN active and CTC disabled.

---

## 14. Phase 4J Readiness Assessment
- **State Assessment:** Phase 4J.1 (registry metadata/licensing schema, speed/pause normalization, `67`-bone full-skeleton reset) is **already implemented and tested** in the working tree (`107 passed` pytest, `0` JS errors). Software readiness for **Phase 4J.2** (`TextToISLConverter` + lexicon sync) and **Phase 4J.3** (`AnimationMixer` + open-license morph avatar) is **READY**, provided the 3 small defects (`DEF-01..DEF-03`) are folded into the next approved edit batch and Sign-Kit licensing + expert clinical sign sourcing questions from [`PHASE4J_CAPABILITY_AUDIT.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4J_CAPABILITY_AUDIT.md) are confirmed.
