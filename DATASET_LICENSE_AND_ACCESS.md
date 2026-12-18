# Cedalion (MED-04) — Dataset Licences & Access Status

| Dataset | Official Source URL | Verified Licence | Commercial / Hackathon Use | Access Method & Current Status |
|---|---|---|---|---|
| **AI4Bharat INCLUDE** | https://zenodo.org/records/4010759 | **CC-BY-4.0** (verified via Zenodo API `license: cc-by-4.0`) | Permitted with attribution | Public HTTP 200; metadata/splits downloaded (`C:\Users\ADMIN\cedalion_data\include\metadata\`); raw zips (`52.85 GB`, 44 parts) measured at ~`244 KB/s` single-stream, resumable script at `scripts/download_include.py`. |
| **AI4Bharat INCLUDE Code & Splits** | https://github.com/AI4Bharat/INCLUDE | **MIT License** (verified in `LICENSE`) | Permitted | Public GitHub; split manifests and label maps downloaded and verified. |
| **AI4Bharat INCLUDE-50** | https://github.com/AI4Bharat/INCLUDE | **CC-BY-4.0** | Permitted with attribution | Public; `train/val/test` manifests downloaded; videos inside Zenodo 4010759 zips. |
| **ISL-CSLTR** | https://data.mendeley.com/datasets/kcmpdxky7p/1 | **CC-BY-4.0** (verified via Mendeley API `data_licence.short_name`) | Permitted with attribution; note third-party permission clause in standard CC-BY | Metadata API public; direct binary download returns **`HTTP 403`** (Cloudflare `"Just a moment..."` challenge). Requires manual browser download of `ISL_CSLRT_Corpus.zip` (`8.91 GB`) to `C:\Users\ADMIN\cedalion_data\isl_csltr\zips\`. |
| **Held-Out Clinical Evaluation Set** | Project-internal (`data/clinical_eval/phrases_manifest.json`) | Project-internal evaluation protocol | Evaluation only (never trained on) | 15-phrase specification ready; `0` signer video recordings collected yet (consent required from volunteer signers before recording). |

---

## Required Attribution (CC-BY-4.0)
- **INCLUDE:** Sridhar, A., Ganesan, R. G., Kumar, P., & Khapra, M. (2020). *INCLUDE: A Large Scale Dataset for Indian Sign Language Recognition.* ACM MM '20. DOI: `10.1145/3394171.3413528`.
- **ISL-CSLTR:** Elakkiya, R., & Natarajan, B. (2021). *ISL-CSLTR: Indian Sign Language Dataset for Continuous Sign Language Translation and Recognition.* Mendeley Data, V1. DOI: `10.17632/kcmpdxky7p.1`.
