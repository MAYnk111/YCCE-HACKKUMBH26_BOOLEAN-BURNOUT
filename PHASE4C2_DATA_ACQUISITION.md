# Phase 4C.2 / 4C.2-R — Authentic ISL Dataset Discovery, Acquisition & Readiness

**Project:** Cedalion Telehealth ISL Bridge (MED-04)  
**Branch:** `aiml`  
**Unified Manifest:** [`ISL_DATASET_MANIFEST.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/ISL_DATASET_MANIFEST.json)  
**Clinical Coverage JSON:** [`clinical_vocabulary_coverage.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/clinical_vocabulary_coverage.json)

---

## 1. Authentic ISL Dataset Discovery Matrix

Every investigated public ISL dataset below was audited from official sources and APIs/documentation (gloss-only text dictionaries, static alphabet JPG packs, and generated/synthetic videos are excluded):

| Dataset | Official Source | License & Commercial Terms | Total Size | Downloadable Subsets | Videos & Unique Labels | Signer IDs? | Granularity | Current Access & Blocker Status |
|---|---|---|---|---|---|---|---|---|
| **AI4Bharat INCLUDE** | [Zenodo 4010759](https://zenodo.org/records/4010759), [GitHub](https://github.com/AI4Bharat/INCLUDE) | `CC-BY-4.0` (GitHub code: `MIT`) | `52.85 GB` (`44` zips) | Category zips (`785.9–1760.5 MB`) or HTTP `206` Range per video; `8` clinical categories = `434` train clips (`~4.5–5.5 GB`) | `4,292` videos (`3,127` train, `348` val, `817` test), `263` labels | **No** (`signer_id=None`) | Isolated signs | **Accessible** (`HTTP 200`/`206`), throttled `59.8–326.6 KB/s` (`~62h` full, `~4–6h` clinical train/val). **`15` test-only clips on disk**; `0` train/val downloaded. |
| **AI4Bharat INCLUDE-50** | [GitHub `include50_*`](https://github.com/AI4Bharat/INCLUDE) | `CC-BY-4.0` | Subset of Zenodo `4010759` | Selectable via `include50_train/val` paths | `958` videos (`689` train, `77` val, `192` test), `50` labels (`5` overlap clinical lexicon) | **No** | Isolated signs | Same Zenodo `59.8–326.6 KB/s` throttle; `0` clips on disk. |
| **ISL-CSLTR** | [Mendeley Data `kcmpdxky7p/1`](https://data.mendeley.com/datasets/kcmpdxky7p/1) | `CC-BY-4.0` | `8.29 GiB` (`8,905,822,924` B) | Monolithic `ISL_CSLRT_Corpus.zip` only | Metadata states `700` sentence videos (`18,863` frames), `100` sentences | **Yes (`7` signers per metadata)** | Continuous sentences (+ `1,036` word images) | **Blocked from CLI (`HTTP 403` Cloudflare)**; requires manual browser download. `0` videos on disk. |
| **Exploration-Lab / iSign** | [HF `Exploration-Lab/iSign`](https://huggingface.co/datasets/Exploration-Lab/iSign) | **`CC-BY-NC-SA-4.0` (Non-Commercial)** | `57.9 GB` videos (`2` parts) / `170.2 GB` poses (`4` parts) | None (`25.3–48.3 GB` monolithic zip parts) | `>118,000` video-sentence pairs (general educational/ISLRTC) | Multi-signer (exact clip IDs unverified) | Continuous sentences | **Gated + Non-Commercial + Too Large** (`58–170 GB` exceeds `4h` budget). |
| **Exploration-Lab / CISLR** | [HF `Exploration-Lab/CISLR`](https://huggingface.co/datasets/Exploration-Lab/CISLR) | `AFL-3.0` (Academic research terms) | `~7,000` videos (HF `1K–10K` tier) | Gated repo; single video bundle + CSVs | `~7,000` videos, `~4,700` word glosses | Unverified (gated) | Isolated signs | **Gated** (manual HF approval & token required). `0` videos on disk. |
| **ISLVT (Mendeley)** | Mendeley Data (Waghmare & Deshpande) | `CC-BY-4.0` | Small studio set (`152` clips) | Monolithic Mendeley dataset | `152` front/side studio videos, `76` English–Marathi–ISL sentences | **Single signer (`1` signer)** | Continuous sentences | **Single signer only** (cannot support signer-independent evaluation) + Mendeley gate. |
| **INSIGNVID** | Mistree et al. (IJACSA 2021) | `CC-BY-4.0` (per publication) | Unpublished publicly | None | Multi-signer sentence corpus in paper | Multi-signer in paper | Continuous sentences | **Inaccessible** — no public Zenodo/GitHub/Mendeley download repository indexed. |
| **Bhashini / ISLRTC Dict & OpenHands `Pose_Signs`** | [Bhashini](https://bhashini.gov.in) / [OpenHands Docs](https://ai4bharat.github.io/OpenHands/latest/datasets/islr/) | `CC-BY-4.0` / `CC-BY-NC` | Varies | OpenHands `Pose_Signs` is **not** hosted for download (must extract from Zenodo videos) | Dictionary demos (`1` video/word) | Usually single presenter | Isolated dictionary demos | Unsuitable standalone (`1` signer/word); portal auth required. |

---

## 2. Actual Acquired Inventory & Leakage Isolation

- **Actual ISL-CSLTR videos extracted:** **`0`** (Cloudflare `HTTP 403`; safe extractor & annotation parser implemented in [`src/cedalion/data/isl_csltr.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/isl_csltr.py) and [`scripts/prepare_isl_csltr.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_isl_csltr.py)).
- **Actual signer IDs verified on disk:** **`0`**.
- **Actual INCLUDE training / validation clips acquired:** **`0`** (selective train/val HTTP-Range script ready at [`scripts/download_include_clinical_subset.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/download_include_clinical_subset.py) covering only the `27` verified equivalents, strictly excluding `test_include.csv` and the `6` mismatches).
- **Held-out Phase 4B test videos on disk:** **`15`** (`Electronics_2of2.zip`, `5` classes: `LAPTOP`, `SCREEN`, `CAMERA`, `TELEVISION`, `RADIO`) — strictly reserved as held-out evaluation only; **`0` used for training**.
- **Own clinical recordings collected:** **`0`** (`CLIN-01`..`CLIN-15` protocol in [`CLINICAL_RECORDING_PROTOCOL.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/CLINICAL_RECORDING_PROTOCOL.md)).
- **Usable isolated training signs currently on disk:** **`0`** (`15` test-only non-clinical Electronics clips).
- **Usable continuous training sequences currently on disk:** **`0`**.

---

## 3. Acquisition Strategy Within 12-Hour Hackathon Constraint

Given the **`4`-hour max acquisition budget** (`Zenodo` single-stream `~60–327 KB/s`):
1. **Manual Browser Rescue for ISL-CSLTR (`~10–25 min` on normal browser broadband):** Download `ISL_CSLRT_Corpus.zip` (`8.29 GiB`) once via browser to `CEDALION_DATA_DIR/isl_csltr/zips/` -> run `python scripts/prepare_isl_csltr.py --extract` to unlock **`7` real signers** and **`700` continuous sentence clips**.
2. **Targeted INCLUDE Train/Val Subset (`~3.5–4 hours` resumable via HTTP `Range`):** Run `python scripts/download_include_clinical_subset.py` (skipping `test_include.csv` and `6` mismatches) to fetch the `27` verified clinical-equivalent classes (`MEDICINE`, `HOSPITAL`, `DOCTOR`, `SICK`, `HEALTHY`, `WEAK`, time/pronoun/family words), while keeping `PATIENT`/`GOOD`/`BAD` excluded until visually verified.
3. **Parallel Multi-Signer Clinical Micro-Collection (`>= 5` signers):** Record `5` consenting signers for high-priority `missing` clinical signs (`PAIN`, `FEVER`, `COUGH`, `NO`, `NOT`, `CHEST`, `HEAD`, `STOMACH`, `BREATHE`, `DIZZY`, `ALLERGY`, `WHEN`, `WHERE`, `NEED`, `HELP`) plus held-out phrases `CLIN-01`..`CLIN-15`.

---

## 4. Training Readiness by Track

| Readiness Dimension | Verdict | Observed Justification |
|---|---|---|
| **Isolated-sign training readiness** | **`BLOCKED`** | `0` authentic isolated training/val videos on disk (`15` test-only `Electronics` clips). |
| **Continuous-sign training readiness** | **`BLOCKED`** | `0` continuous sentence videos on disk (`ISL-CSLTR` `HTTP 403` pending manual download; `0` clinical phrase recordings). |
| **Clinical vocabulary coverage** | **Partial metadata only (`30.3%` in INCLUDE)** | `27/89` equivalent in INCLUDE metadata (`0` downloaded), `3` unverified, `6` semantic mismatches excluded, `53/89` missing completely. |
| **Signer-independent evaluation readiness** | **`BLOCKED`** | INCLUDE has `0` signer IDs; `ISL-CSLTR` and `clinical_eval/recordings/` have `0` extracted videos on disk. |

> **Overall Phase 4C Fine-Tuning Status:** **`BLOCKED`** — No fine-tuning started; demo remains grounded in Phase 4A/4B pretrained `include_slgcn` inference (for supported isolated baseline demo), Phase 5 deterministic SOV clinical language reconstruction, Phase 6 Sign Kit playback, and Phase 7 Faster-Whisper STT until real multi-signer training data is placed on disk.
