# Cedalion (MED-04) — Sign Kit Integration Audit & Architecture

**Upstream Repository:** `https://github.com/spectre900/Sign-Kit-An-Avatar-based-ISL-Toolkit.git`  
**Local Clone Path (gitignored):** `external/Sign-Kit/`

---

## 1. Repository & Branch Audit
| Branch | Contents | Relevance to Cedalion |
|---|---|---|
| `main` | React `17.0.2` + Three.js `0.136.0` frontend (`client/`) | **Primary asset source:** provides `xbot.glb`, `ybot.glb`, `defaultPose.js`, `Words/{HOME,PERSON,TIME,YOU}.js`, `Alphabets/{A..Z}.js`, and the Three.js bone-interpolation algorithm (`Convert.js`). |
| `api` | Node.js Express + Mongoose CRUD API (`models/Video.js`, `routes/videoRoutes.js`) | Text-video metadata storage only (`/all-videos`, `/:videoId`, `/create-video`); does **not** perform ISL translation or 3D animation rendering. |
| `hand` | `hand.blend`, `hand.glb`, `hand2.blend`, `hand2.glb` | Experimental standalone hand meshes; unused by `main`. |

---

## 2. Licence & Third-Party Asset Audit
- **Repository Licence:** **No `LICENSE` file** is present in `main`, `api`, or `hand`. Standard default copyright applies; commercial/production redistribution beyond hackathon prototyping requires explicit permission from the Sign-Kit authors.
- **3D Avatar Assets (`xbot.glb`, `ybot.glb`):** Standard Adobe Mixamo rigged humanoid bots (`70` skeleton nodes with `mixamorig:*` naming; `2,233,444` bytes and `2,233,440` bytes).
- **Cartoon Doctor Avatar Availability:** **Not present** in Sign-Kit. Cedalion reuses the actual Sign-Kit `ybot.glb` / `xbot.glb` models directly and labels the avatar honestly without fabricating missing GLB assets.

---

## 3. Avatar Rig & Animation System
- **Rig Inspection (`xbot.glb` / `ybot.glb`):**
  - `70` skeleton nodes (`mixamorig:Neck`, `mixamorig:Head`, arms, hands, 3-joint finger chains).
  - **Morph Targets (`blendshapes`):** `0` on both meshes (`Alpha_Joints`, `Alpha_Surface`). Facial expressions (eyebrows/lips) cannot deform the mesh; therefore non-manual ISL cues (`head_shake` for negation, `head_nod` for affirmation, `question_tilt` for questions) are driven via `mixamorigNeck` bone rotations alongside high-contrast captions.
- **Animation Representation:** Multi-phase arrays of `[boneName, action, axis, limitAngle, sign]` tuples parsed safely via AST in [registry.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/registry.py) and executed in [player.html](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/player.html).

---

## 4. Cedalion Integration Endpoints
- `GET /api/v1/ai/signkit/vocabulary` — Verified animation inventory & clinical coverage report.
- `POST /api/v1/ai/signkit/playback-plan` — Synchronized `SignKitPlaybackPlan` (keyframe phases, `start_ms`/`end_ms`, non-manual neck cues, missing-sign warnings).
- `GET /api/v1/ai/signkit/player` — Patient-facing Three.js `0.136.0` player supporting **Play, Pause, Resume, Replay**, avatar switching (`ybot`/`xbot`), speed/pause sliders, high-contrast captions, and unsupported-sign badges.
- `GET /api/v1/ai/signkit/assets/{avatar}.glb` & `GET /api/v1/ai/signkit/vendor/{file}` — Serves authentic Sign-Kit GLBs and local Three.js `0.136.0` scripts.
