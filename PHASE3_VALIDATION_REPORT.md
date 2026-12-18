# Cedalion (MED-04) — Phase 3 Validation Report

**Date:** 2026-12-18  
**Branch:** `aiml`  
**Runtime Tested:** Windows 11 (`Windows-11-10.0.26300-SP0`), Python `3.12.10`, OpenCV `5.1.0`, MediaPipe `1.4.0`, NumPy `2.4.2`

---

## 1. Installed CV Runtime & Model Assets
- Installed `opencv-python==5.1.0.95`, `opencv-contrib-python==5.1.0.95`, and `mediapipe==1.4.0` cleanly with `numpy==2.4.2` and `torch==2.5.1+cu121`.
- **Important API Observation:** `mediapipe 1.4.0` exposes `mediapipe.tasks.python.vision.HolisticLandmarker` (`IMAGE`, `VIDEO`, `LIVE_STREAM` modes) rather than legacy `mp.solutions`.
- Downloaded and MD5-verified official `holistic_landmarker.task` (`13,683,609` bytes, MD5 `dd9cb00e9d9933dac7988d8ce347ba7b`) at `C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task`.

---

## 2. Measured Validation & Benchmark Results
1. **MediaPipe HolisticLandmarker Streaming Smoke Test (`scripts/webcam_landmark_preview.py --synthetic-frames 50`):**
   - `frames=50`, `elapsed=0.605s` (`12.11 ms/frame` on CPU XNNPACK delegate, `~82.6 FPS`), `features_shape=(50, 654)`, `mask_shape=(50, 4)`.
2. **Honest Missing-Dataset Handling (`scripts/extract_landmarks.py --dataset include`):**
   - Verified clean exit (`code 2`) reporting that metadata is present while raw Zenodo videos are not yet downloaded under `C:\Users\ADMIN\cedalion_data\include\videos`. No fake outputs produced.
3. **Automated Test Suite (`pytest`):**
   - Covered in `tests/test_vision_landmarks.py` alongside Phases 1–2 tests (see Phase 3 completion report for exact pass count).

---

## 3. Observed Hardware & Data Limitations
1. **No Physical Webcam Attached:** `cv2.VideoCapture(0).isOpened()` returned `False` on this machine, so live hardware camera testing under varied room lighting must be run on a webcam-equipped patient machine in Phase 11/14 (synthetic/video-file streaming paths are verified).
2. **Raw Video Datasets Pending Acquisition:** INCLUDE (`52.85 GB`) and ISL-CSLTR (`8.91 GB`, `HTTP 403` Cloudflare gate) raw videos are not yet on disk; batch `.npz` extraction was tested on real OpenCV-encoded synthetic `.mp4` clips and corrupt-file error paths rather than full dataset archives.
3. **MediaPipe Delegate:** MediaPipe Tasks `HolisticLandmarker` runs via LiteRT XNNPACK CPU delegate on Windows (~`12.1 ms/frame` at 320×240), leaving the RTX 4050 `6 GB` VRAM completely free for PyTorch CTC-Transformer and Faster-Whisper in Phases 4 and 7.
