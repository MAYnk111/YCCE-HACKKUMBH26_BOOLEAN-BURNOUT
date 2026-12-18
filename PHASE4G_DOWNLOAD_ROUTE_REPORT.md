# Phase 4G — Official Mendeley Download Route Diagnostic

**Dataset Page:** `https://data.mendeley.com/datasets/kcmpdxky7p/1` (`CC BY 4.0`)  
**Individual File Endpoint (per `mendeley_files.json`):**  
`https://data.mendeley.com/public-files/datasets/kcmpdxky7p/files/c14c8953-be53-4c7a-85d5-5bcd7e79d86e/file_downloaded`

---

## 1. Observed HTTP Probe Results (Non-Invasive Read-Only Probes)

| Probe | URL | Method / Headers | HTTP Status | Observed Headers |
|---|---|---|---|---|
| **Dataset Page** | `https://data.mendeley.com/datasets/kcmpdxky7p/1` | `HEAD` | `200 OK` | `server: cloudflare`, `cf-ray: a6bfb1f7ca478fe0-BOM` |
| **Public API Files** | `.../public-api/datasets/kcmpdxky7p/files?version=1` | `GET` | `200 OK` | `content-type: application/json; charset=utf-8`, `content-length: 13`, `etag: W/"d-wcxbq5ethx33WEwbVg4bH5iwkhA"`, `server: cloudflare` |
| **Individual File HEAD** | `.../files/c14c8953-.../file_downloaded` | `HEAD` | **`403 Forbidden`** | `content-type: text/html; charset=UTF-8`, `content-length: 5380`, `server: cloudflare`, **`cf-mitigated: challenge`** |
| **Small Byte Range** | `.../files/c14c8953-.../file_downloaded` | `GET`, `Range: bytes=0-1023` | **`403 Forbidden`** | `content-type: text/html; charset=UTF-8`, `content-length: 5380`, `server: cloudflare`, **`cf-mitigated: challenge`** |

---

## 2. Route & Session Characteristics Found
1. **Cloudflare Anti-Bot Gate on Payload URL:** Direct non-browser HTTP clients receive `HTTP 403 Forbidden` with a `5,380`-byte HTML challenge (`cf-mitigated: challenge`), so automated scripts cannot directly inspect `Accept-Ranges`, `Content-Range`, `HTTP 206 Partial Content`, payload `Content-Length`, or strong `ETag` consistency without user-completed browser verification.
2. **Metadata Link Details:** In [`mendeley_files.json`](file:///C:/Users/ADMIN/cedalion_data/isl_csltr/metadata/mendeley_files.json), Mendeley lists `download_expiry_time: 2126-12-18T08:32:52Z`, while actual browser download authorization depends on the active Cloudflare clearance session (`cf_clearance`) rather than anonymous static CDN pulls.
3. **Why Range / Segmented Downloading Is UNPROVEN and UNSAFE Here:** Because `Range: bytes=0-1023` returned `403` (`cf-mitigated: challenge`) rather than `HTTP 206` + `Content-Range` + strong consistent `ETag`, AND our forensic scan showed corruption specifically at exact `1/3` (`~2.968 GB`) and `2/3` (`~5.937 GB`) boundaries, **segmented / multi-connection parallel downloading is contraindicated**.
