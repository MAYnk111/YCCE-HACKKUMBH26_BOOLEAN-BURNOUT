# Phase 4E — Existing Model & Engineering Audit

**Branch:** `aiml`  
**Audit Date:** 2026-12-18  
**Live Server Status During Audit:** `http://127.0.0.1:8767` (`cedalion-demo-01`, OpenHands SL-GCN + Faster-Whisper `base.en`) preserved running without restart or weight modification.

---

## 1. Audited Local Assets Inventory
- **Pretrained OpenHands Model (`C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt`):**
  - Pretrained `263`-class isolated ISL SL-GCN (`2`-channel `x,y`, minimal `27` keypoints selected from MediaPipe `75`-keypoint pose+hands, native temporal length). Left completely unmodified.
  - Real-data evaluation asset on disk: **`15`** held-out non-clinical AI4Bharat INCLUDE Electronics test clips (`5` classes: `LAPTOP`, `SCREEN`, `CAMERA`, `TELEVISION`, `RADIO`) — kept strictly evaluation-only (`0` training/tuning).
- **Cedalion Sequence Architectures ([`models.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py)):**
  - `CedalionCTCTransformer`, `TCNBiGRURecognizer`, and `BiLSTMRecognizer` share `TemporalConvFrontend` (`input_dim=654`, `stride=2` Conv1d subsampling) and `_DualHeadMixin` (`ctc_head` + attention-pooled `isolated_head`).
  - Zero real ISL weights exist for any of the three architectures (`ISL_CSLRT_Corpus.zip` blocked by corrupt `kcmpdxky7p-1.zip` download stream).
- **Sign-Kit Repository Assets ([`external/Sign-Kit`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/external/Sign-Kit)):**
  - Authentic word scripts in `client/src/Animations/Words/`: strictly `4` verified animations (`HOME`, `PERSON`, `TIME`, `YOU`), `26` alphabets (`A`–`Z`), `defaultPose.js`, and Mixamo rigs `ybot.glb`/`xbot.glb` (`0` facial morph targets).
- **Doctor-to-Patient Text Converter ([`text_to_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py)):**
  - Deterministic SOV grammar mapper supporting dosage/duration/negation/WH/yes-no non-manual cues.

---

## 2. Concrete Bugs Identified & Fixed in Code
1. **`openhands_adapter.py` (`select_and_normalize_openhands_27`):** Dropped/zero-padded frames where shoulder distance `<= 1e-5` were included in clip-level `(center, mean_dist)`, skewing normalization when intermediate pose detections dropped. Fixed by computing shoulder statistics strictly over valid shoulder frames (`valid_shoulders = np.isfinite(dist) & (dist > 1e-5)`).
2. **`clinical_recognition.py` (`ClinicalRecognitionPipeline`):** Only rejected confidence `< 0.55`; did not flag narrow Top-1/Top-2 margins (`margin < 0.15`), zero detected hand frames (`valid_hand_frames == 0`), or short clip warnings (`< 4` frames). Added ambiguity/no-hand confirmation gates and configurable `min_valid_frames` suppression without altering SL-GCN weights.
3. **`patient.html` (Avatar Playback State & Reset):** `consultation_reset` and new playback sequences did not reset Mixamo bones back to `defaultPose` (`neutralPose`) or cancel active timer/queue state mid-sign. Added `resetAvatarToNeutral()` across avatar load, new playback/replay, and `consultation_reset`.
4. **`text_to_isl.py` (`TextToISLConverter`):** Regex split decimal numbers (`"2.5 ml"` → `"2"` + `"5 ML"`), failed to split attached dosage/duration units (`"500mg"`, `"3days"`), and moved `"cough"`/`"pain"` away from adjacent symptom modifiers when a main action verb (`"take"`) anchored the clause. Fixed tokenization and verb classification while preserving all Phase 5/7 contracts.
5. **`models.py` & `trainer.py`:** `TemporalConvFrontend` did not clamp sequence `lengths` against tensor length `x.size(1)` (risking `pack_padded_sequence` errors on boundary inputs), lacked `grad_accum_steps` (`--grad-accum`) for low-VRAM training, called `scheduler.step()` on zero-step epochs, and did not short-circuit on non-finite validation loss. Fixed cleanly across all three architectures.
