# Judge Demo Runbook — Cedalion MED-04 Two-Way ISL Telehealth Bridge

## 1. Prerequisites & Cached Model Paths

Verify external caches exist in `CEDALION_DATA_DIR` (`C:\Users\ADMIN\cedalion_data` by default):
- `models\mediapipe\holistic_landmarker.task`
- `models\whisper\models--Systran--faster-whisper-base.en`
- `.venv_openhands\Scripts\python.exe` + `models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt`
- Held-out real test clips for video-upload demo (e.g., `C:\Users\ADMIN\cedalion_data\include\videos\Electronics\56. Laptop\MVI_5400.MOV`)

---

## 2. Exact Startup Command (Windows PowerShell)

Run from the repository root (`c:\Users\ADMIN\OneDrive\Desktop\ycce_aiml`) on branch `aiml`:

```powershell
$env:PYTHONPATH = "src"
$env:CEDALION_DATA_DIR = "C:\Users\ADMIN\cedalion_data"
$env:CEDALION_AUTH_MODE = "disabled"
$env:CEDALION_RECOGNIZER_BACKEND = "openhands_slgcn"
$env:CEDALION_DEVICE = "cuda"
python -m uvicorn cedalion.main:app --host 127.0.0.1 --port 8767
```

*(Note: For two physical laptops on the same LAN, bind `--host 0.0.0.0 --port 8767` and use HTTPS or Chrome `--unsafely-treat-insecure-origin-as-secure` for remote `getUserMedia` camera/mic access.)*

---

## 3. Browser URLs

- **Judge Launcher:** `http://127.0.0.1:8767/api/v1/ai/demo`
- **Patient Interface:** `http://127.0.0.1:8767/api/v1/ai/demo/patient?session=cedalion-demo-01`
- **Doctor Dashboard:** `http://127.0.0.1:8767/api/v1/ai/demo/doctor?session=cedalion-demo-01`
- **OpenAPI Docs:** `http://127.0.0.1:8767/api/v1/ai/docs`

---

## 4. Live Demo Sequence (~4 Minutes)

1. **Open Two Screens:** Open **Patient Interface** and **Doctor Dashboard** side-by-side (or on two machines with matching `session=cedalion-demo-01`). Verify both show **`Connected`** and peer **`online`**. Note the `Sign-Kit 'ybot.glb' ready` status on Patient view.
2. **Real Isolated-Sign Video Recognition (Patient -> Doctor):**
   - On **Patient**, click **Upload Video Clip** and select e.g. `MVI_5400.MOV` (or click **Start Webcam Sign** -> perform sign -> **Stop & Recognize**).
   - Wait ~`4s` warm (`~15s` very first request while worker loads SL-GCN once) -> Patient displays `LAPTOP` (`confidence`, disclaimer *"Model confidence, not medical certainty"*), and **Doctor Dashboard** immediately receives the card + clarification notice (flagging non-clinical INCLUDE class without inventing symptoms).
3. **Judge Demo Mode — Clinical Sign & Semantic Mismatch Check:**
   - On **Patient**, click **`Sample: SICK (Supported)`** -> Doctor immediately receives `[PREPARED SAMPLE] SICK` (`"I have sick."`).
   - Click **`Sample: COLD (Mismatch)`** -> Both screens show `semantic_mismatch` warning (explaining INCLUDE `'88.cold'` thermal sense vs clinical common cold) and confirmation prompt.
4. **Doctor Microphone / Editable Transcript -> Signed Avatar (Doctor -> Patient):**
   - On **Doctor**, click **Start Mic**, speak *"You do not take 500 mg tablet at home for 3 days"*, click **Stop & Transcribe** (or type/click **`Sample Doctor: 500mg + NOT`**).
   - Edit transcript if desired, click **Preview ISL Glosses** to show original English vs ISL SOV glosses (`YOU ... HOME ... TAKE NOT`), then click **Send Signed Response to Patient**.
   - On **Patient**, observe `ybot.glb` animate supported signs (`YOU`, `HOME`), highlight active pills, show high-contrast captions, and preserve `500`, `MG`, `TABLET`, `3`, `DAY`, `TAKE`, `NOT` as caption-only pills (no fake A–Z substitution).

---

## 5. Reset & Troubleshooting

- **Reset Consultation:** Click **Reset Consultation** on either view (or `POST /api/v1/ai/demo/consultation/cedalion-demo-01/reset`). Both screens clear history and reset cards simultaneously.
- **Session Isolation Check:** Changing `Session` to `room-02` isolates all messages cleanly from `cedalion-demo-01`.
- **Microphone / Camera Blocked on LAN IP:** Browser `getUserMedia` requires `localhost` or `https://`; use **Upload Video Clip** / **Upload Doctor Audio** or **Typed Fallback** when on plain HTTP.
- **SL-GCN Worker Cold Start (~8–15s on first clip):** Run one warm upload or sample test right before judging starts so `PersistentOpenHandsWorker` is already resident on GPU (`~4s` warm full video / `~26 ms` post-landmark).
