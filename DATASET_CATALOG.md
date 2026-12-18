# Cedalion (MED-04) — Dataset Catalog

**External Data Directory (`CEDALION_DATA_DIR`):** `C:\Users\ADMIN\cedalion_data` (outside Git repository and OneDrive)  
**Machine-Readable Audit Output:** [DATASET_METADATA.json](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/DATASET_METADATA.json)

---

## Summary Table

| Dataset | Role in Cedalion | Official Source | Licence | Metadata Acquired | Raw Videos on Disk | Verified Sample Count | Classes / Signers |
|---|---|---|---|---|---|---|---|
| **AI4Bharat INCLUDE** | Isolated sign baseline (263 signs, 15 categories) | [Zenodo 4010759](https://zenodo.org/records/4010759), [GitHub](https://github.com/AI4Bharat/INCLUDE), [HuggingFace](https://huggingface.co/datasets/ai4bharat/INCLUDE) | `CC-BY-4.0` (code: `MIT`) | Yes (`train/val/test` paths, `label_map_include.json`, Zenodo manifest, HF parquets) | No (`52.85 GB` across 44 zips; ~`244 KB/s` measured throttle) | `4,292` (GitHub authoritative); `5,250` rows in HF mirror | `263` classes; signer IDs unavailable |
| **AI4Bharat INCLUDE-50** | Rapid isolated-sign benchmark & hyperparameter tuning | [GitHub `train_test_paths/include50_*`](https://github.com/AI4Bharat/INCLUDE) | `CC-BY-4.0` (code: `MIT`) | Yes (`include50_train/val/test.txt`, `label_map_include50.json`) | No (subset of Zenodo 4010759 zips) | `958` | `50` classes; signer IDs unavailable |
| **ISL-CSLTR** | Continuous sentence-level ISL recognition & transition segmentation | [Mendeley Data `10.17632/kcmpdxky7p.1`](https://data.mendeley.com/datasets/kcmpdxky7p/1) | `CC-BY-4.0` | Yes (`mendeley_dataset.json`, `mendeley_files.json`, SHA-256) | No (`ISL_CSLRT_Corpus.zip`, `8.91 GB`, `HTTP 403` Cloudflare gate) | Metadata only (author description states `700` videos, `100` sentences, `7` signers) | `100` sentences / `7` signers (pending extraction) |
| **Cedalion Clinical Eval Set** | Held-out multi-sign clinical phrase evaluation (3–5 signs/phrase) | [phrases_manifest.json](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/clinical_eval/phrases_manifest.json) | Project-internal evaluation protocol | Yes (`15` phrases defined) | No (`0` recordings collected) | `15` phrase specs (`40` unique glosses) | Independent signers required (pending collection) |

---

## Storage Layout (`C:\Users\ADMIN\cedalion_data`)

```text
C:\Users\ADMIN\cedalion_data\
├── include\
│   ├── metadata\
│   │   ├── github\        # Official README, LICENSE, configs.py, dataset.py, label_maps/, train_test_paths/
│   │   ├── huggingface\   # train.parquet, val.parquet, test.parquet (audited for leakage)
│   │   └── zenodo\        # record_4010759.json (46 files + MD5), README.md, download_data.sh
│   ├── zips\              # Resumable Zenodo downloads (via scripts/download_include.py)
│   └── videos\            # Extracted Category/NN. Label/*.MOV files
├── isl_csltr\
│   ├── metadata\          # mendeley_dataset.json, mendeley_files.json
│   ├── zips\              # Manual browser placement of ISL_CSLRT_Corpus.zip
│   └── raw\               # Verified extracted corpus (via scripts/prepare_isl_csltr.py)
└── clinical_eval\
    ├── manifests\
    └── recordings\        # Future independent signer recordings (never mixed into training)
```
