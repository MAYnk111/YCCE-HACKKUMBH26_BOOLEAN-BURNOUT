# Cedalion (MED-04) — Project Audit

**Audit Date:** 2026-12-18  
**Workspace Path:** `c:\Users\ADMIN\OneDrive\Desktop\ycce_aiml`  
**Audit Scope:** Existing codebase, datasets, models, external repositories, toolchain, dependencies, and hardware resources.

---

## 1. Existing Implementation Status

| Component | Status | Observed Evidence |
|---|---|---|
| Workspace Root (`ycce_aiml`) | **Empty** | `os.listdir('.')` returned `[]`; no source files, configs, or `.git` repository exist. |
| Antigravity-Generated Artifacts/Code | **None in workspace** | No pre-existing code or project documentation found in workspace or artifact directories. |
| AI/ML Backend (FastAPI) | **Not Started** | No Python package structure, endpoints, WebSocket handlers, or config modules present. |
| CV & Landmark Pipeline | **Not Started** | No OpenCV/MediaPipe scripts; `cv2` and `mediapipe` are not yet installed. |
| ISL Recognition Models & Checkpoints | **Not Started** | No training scripts, architectures, or saved weights exist. |
| Datasets (INCLUDE, INCLUDE-50, ISL-CSLTR, Clinical Eval) | **Not Acquired** | No `data/` directory or dataset manifests exist in the workspace. |
| Sign Kit Repository & Adapter | **Not Cloned / Not Started** | `spectre900/Sign-Kit-An-Avatar-based-ISL-Toolkit.git` has not been cloned yet (scheduled for Phase 6). |
| LangChain / LangGraph / RAG | **Not Started** | Core Python packages (`langchain`, `langgraph`) are installed globally, but no project code exists. |
| Speech Recognition (STT) & TTS | **Not Started** | Neither `faster-whisper`/`whisper` nor TTS libraries are installed yet. |
| Flutter / Firebase / WebRTC Repos | **External (Not in Workspace)** | `flutter` CLI not found in `PATH`; no Firebase service account JSON or WebRTC signalling code in workspace. |

---

## 2. Hardware & Operating System Audit

Measured directly on the host machine during Phase 0:

- **Operating System:** `Windows-11-10.0.26300-SP0`
- **CPU:** `13th Gen Intel(R) Core(TM) i5-13420H` (`12` logical processors)
- **System RAM:** `13.70 GB` total, **`2.62 GB` available** at inspection time
- **GPU:** `NVIDIA GeForce RTX 4050 Laptop GPU`
  - **VRAM:** `6141 MiB` (~6 GB)
  - **Driver / CUDA UMD:** Driver `610.91`, CUDA UMD `13.3`
  - **Power Cap:** `40 W` (`0 MiB` used at audit time)
  - **PyTorch CUDA Verification:** `torch 2.5.1+cu121`, `torch.cuda.is_available() == True`, `1` CUDA device detected.
- **Disk Space:** `475.44 GB` total, `189.64 GB` free on current volume.

### Hardware & Environment Implications
1. **RAM Pressure (`2.62 GB` available):** Host background processes leave limited free system RAM. Data loaders, landmark extraction, and model inference must avoid loading large raw video tensors into memory at once. Processing videos frame-by-frame into compact landmark arrays (`numpy`/`torch` tensors) is essential.
2. **VRAM Budget (`6 GB`):** Adequate for training temporal landmark models (GRU/LSTM/TCN/lightweight Transformer) and running `faster-whisper` (`tiny`/`base`/`small` with `int8`/`float16`), provided VRAM is managed cleanly and raw 3D video networks are avoided.
3. **OneDrive Sync Risk:** The workspace resides inside `OneDrive\Desktop\ycce_aiml`. Storing gigabytes of raw video datasets (INCLUDE, INCLUDE-50, ISL-CSLTR) or frequent model checkpoints inside OneDrive can cause sync locks and bandwidth exhaustion. Raw datasets should live outside OneDrive (referenced via an environment variable such as `CEDALION_DATA_DIR`) or be excluded from sync.

---

## 3. Toolchain & Dependency Audit

### 3.1 System CLI Tools
| Tool | Status | Observed Version / Path |
|---|---|---|
| Python | **Installed** | `3.12.10` |
| Git | **Installed** | `2.55.0.windows.3` (`C:\Program Files\Git\cmd\git.exe`) |
| Node.js / npm | **Installed** | Node `v26.7.0`, npm `12.2.3` |
| FFmpeg | **Installed** | `ffmpeg N-125875-g5d4d3bdc61-20260731` |
| Flutter CLI | **Not Found** | Not in `PATH` (owned by Flutter team) |
| Conda / uv | **Not Found** | Not in `PATH` |

### 3.2 Python Package Inventory (Global Environment)
- **Already Installed:**
  - *API & Web:* `fastapi 0.135.1`, `uvicorn 0.24.0`, `websockets 15.0.1`, `pydantic 2.12.5`, `pydantic-settings 2.15.0`, `httpx 0.28.1`, `python-multipart 0.0.22`, `aiofiles 24.1.0`
  - *ML & Data:* `torch 2.5.1+cu121`, `torchvision 0.20.1+cu121`, `numpy 2.4.2`, `scipy 1.17.1`, `scikit-learn 1.8.0`, `pandas 3.0.1`, `datasets 5.0.1`, `transformers 5.17.0`, `accelerate 1.15.0`, `peft 0.20.0`, `pillow 12.1.1`, `RapidFuzz 3.14.5`
  - *LLM / Orchestration:* `langchain 1.4.6`, `langchain-core 1.6.11`, `langgraph 1.2.15`, `google-genai 2.25.0`, `qdrant-client 1.19.0`
  - *Firebase & Testing:* `firebase-admin 7.5.0`, `pytest 9.1.1`, `pytest-asyncio 1.4.0`
  - *Env Vars:* `GEMINI_API_KEY` is configured in the host environment.
- **Missing (Required for Upcoming Phases):**
  - *CV / Landmarks (Phase 3):* `opencv-python` (`cv2`), `mediapipe`
  - *Speech & Audio (Phase 7):* `faster-whisper` (or `openai-whisper`), `torchaudio`
  - *TTS (Phase 7):* `pyttsx3`, `edge-tts`, or `gTTS`
  - *Vector Store / RAG (Phase 8):* `chromadb` or `faiss-cpu` (note: `qdrant-client` is installed, though architecture specifies Chroma or FAISS)
  - *LangChain Provider Integration (Phase 5/8):* `langchain-google-genai` (or `langchain-openai` depending on LLM provider)
  - *Environment Isolation:* No project-local virtual environment (`.venv`) or `pyproject.toml`/`requirements.txt` exists yet.

---

## 4. Integration Boundaries (External Teams)

Because this repository represents the **Cedalion AI/ML & Backend** layer, external team components are not present in this directory and must integrate over stable, versioned API contracts:

1. **Flutter Team (Client UIs):**
   - Consumes `POST /api/v1/ai/translate-to-isl`, `POST /api/v1/ai/validate-translation`, `POST /api/v1/ai/consultation/summary`, and WebSockets (`/api/v1/ai/ws/sign-recognition`, `/api/v1/ai/ws/speech`).
   - Hosts or embeds the Sign Kit React/Three.js patient avatar view (or WebView) driven by gloss/animation payloads from the AI backend.
2. **Firebase Team (Auth & Data Persistence):**
   - Supplies Firebase ID tokens (`Authorization: Bearer <token>`) verified via `firebase-admin` (optional/configurable dev bypass for local isolated testing, strict verification in integrated mode).
   - Owns user profiles, consent records, and clinical consultation persistence; AI backend exposes structured outputs without duplicating auth infrastructure.
3. **WebRTC Team (Transport & Signalling):**
   - Owns peer-to-peer audio/video transport and signalling between Patient (Machine 1) and Doctor (Machine 2).
   - AI backend must **not** build a competing WebRTC signalling server. Instead, client streams or extracted frames/landmarks/audio chunks connect to the AI backend WebSockets with `session_id` correlation and synchronized timestamps.

---

## 5. Missing Components & Technical Blockers

### Missing Components
- Project scaffolding (`pyproject.toml`, `.env.example`, `.gitignore`, `src/`, `tests/`).
- Phase 1 FastAPI skeleton, schemas, auth middleware hook, and WS event contracts.
- Phase 2 dataset audit, download/preparation scripts, label maps, and held-out clinical evaluation set.
- Phase 3 MediaPipe landmark extractor and normalizer.
- Phase 4 isolated + continuous ISL temporal recognition models.
- Phase 5 SOV-aware clinical English reconstruction & safety guardrails.
- Phase 6 Sign Kit clone, legal/asset audit, and animation adapter.
- Phase 7–14 speech pipeline, LangGraph workflows, pain/care UI contracts, two-machine integration, and benchmarking.

### Current Technical Blockers & Risks
1. **External Team Artifacts Absent:** Flutter app, Firebase project credentials (`GOOGLE_APPLICATION_CREDENTIALS`), and WebRTC signalling endpoints are not in this workspace. *Mitigation:* Define strict JSON/WebSocket contracts in Phase 1 and build standalone WebSocket/browser test harnesses until Phase 11 integration.
2. **Dataset Access & Storage:** INCLUDE, INCLUDE-50, and ISL-CSLTR must be audited for download URLs, licensing, and signer metadata in Phase 2, and stored outside OneDrive sync if large.
3. **Python 3.12 + MediaPipe Compatibility:** Must be tested during dependency installation (`mediapipe` wheels on Windows Python 3.12; fallback to Python 3.11 `.venv` if `mediapipe` lacks 3.12 support or requires `mediapipe>=0.10.14`).
4. **Low Available Host RAM (`2.62 GB`):** Requires streaming landmark extraction, batch size discipline, and freeing host memory before training/live demo runs.
5. **External Network/Credentials:** Dataset downloads, Sign Kit cloning, and LLM API calls require internet access and valid credentials; sandboxed runs will document any network-bound steps clearly.
