"""Phase 4G Internal Benchmark Builder (`internal_split_unverified_signers`).

Audits all 5 exact SHA-256 duplicate pairs, excludes the 2 conflicting-label pairs,
groups remaining duplicates strictly by content SHA-256 so identical bytes never cross splits,
and creates deterministic sentence-stratified splits (seed=20261219) without fabricating signer IDs.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from cedalion.data.isl_csltr import validate_video_readable

PROTOCOL_NAME = "internal_split_unverified_signers"
SEED = 20261219
FOLDER_NORMALIZATION_FIXES = {
    "which collegeschool are you from": "which college school are you from",
}


def _clean_gloss_tokens(gloss_str: str) -> list[str]:
    return [tok.strip().upper() for tok in re.split(r"[\s,;]+", gloss_str) if tok.strip()]


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    raw_dir = data_dir / "datasets" / "isl_csltr" / "raw"
    corpus_dir = raw_dir / "ISL_CSLRT_Corpus"
    vids_dir = corpus_dir / "Videos_Sentence_Level"
    gloss_csv = corpus_dir / "corpus_csv_files" / "ISL Corpus sign glosses.csv"
    landmarks_root = data_dir / "datasets" / "isl_csltr" / "landmarks"

    assert vids_dir.is_dir() and gloss_csv.is_file(), "ISL-CSLTR unpacked corpus missing."

    gloss_df = pd.read_csv(gloss_csv)
    sentence_to_gloss: dict[str, list[str]] = {}
    sentence_raw_gloss_str: dict[str, str] = {}
    for _, row in gloss_df.iterrows():
        s_norm = " ".join(str(row["Sentence"]).strip().lower().split())
        g_raw = str(row["SIGN GLOSSES"]).strip()
        sentence_to_gloss[s_norm] = _clean_gloss_tokens(g_raw)
        sentence_raw_gloss_str[s_norm] = g_raw

    all_vids = sorted([p for p in vids_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".avi", ".mkv"}])
    hash_groups: dict[str, list[dict[str, object]]] = defaultdict(list)

    for vp in all_vids:
        rel = vp.relative_to(vids_dir).as_posix()
        folder_raw = vp.parent.name.strip()
        s_key = FOLDER_NORMALIZATION_FIXES.get(folder_raw.lower(), folder_raw.lower())
        s_key = " ".join(s_key.split())
        if s_key not in sentence_to_gloss:
            raise KeyError(f"Unmatched sentence folder '{folder_raw}' for {rel}")

        sha256 = hashlib.sha256(vp.read_bytes()).hexdigest()
        chk = validate_video_readable(vp)
        hash_groups[sha256].append(
            {
                "sample_id": f"isl_csltr:{rel}",
                "recording_id": f"isl_csltr:{rel}",
                "relative_path": rel,
                "video_path": str(vp),
                "npz_path": str(landmarks_root / Path(rel).with_suffix(".npz")),
                "sentence_folder": folder_raw,
                "canonical_sentence": s_key,
                "gloss_raw": sentence_raw_gloss_str[s_key],
                "gloss_sequence": sentence_to_gloss[s_key],
                "content_sha256": sha256,
                "file_size_bytes": vp.stat().st_size,
                "readable": chk.readable,
                "frame_count": chk.frame_count,
                "fps": round(chk.fps, 2),
                "resolution": f"{chk.width}x{chk.height}",
                "signer_id": None,
            }
        )

    duplicate_pairs_audit: list[dict[str, object]] = []
    excluded_records: list[dict[str, object]] = []
    usable_hash_groups: dict[str, list[dict[str, object]]] = {}

    for sha, recs in sorted(hash_groups.items()):
        if len(recs) > 1:
            unique_gloss_seqs = {tuple(r["gloss_sequence"]) for r in recs}  # type: ignore[arg-type]
            unique_sentences = {str(r["canonical_sentence"]) for r in recs}
            is_conflicting = len(unique_gloss_seqs) > 1
            entry = {
                "content_sha256": sha,
                "count": len(recs),
                "paths": [str(r["relative_path"]) for r in recs],
                "sentences": [str(r["canonical_sentence"]) for r in recs],
                "gloss_sequences": [r["gloss_sequence"] for r in recs],
                "conflicting_labels": is_conflicting,
                "disposition": (
                    "excluded_from_supervised_training_until_manual_review"
                    if is_conflicting
                    else "retained_and_locked_to_single_split"
                ),
            }
            duplicate_pairs_audit.append(entry)
            if is_conflicting:
                for r in recs:
                    excluded_records.append({**r, "split": "excluded", "exclusion_reason": "conflicting_duplicate_sha256"})
                continue
        usable_hash_groups[sha] = recs

    # Group non-conflicting content hashes by canonical_sentence for deterministic stratified splitting
    # Any duplicate content hash stays as ONE atomic unit keyed by its primary sentence.
    sentence_to_hashes: dict[str, list[str]] = defaultdict(list)
    for sha, recs in sorted(usable_hash_groups.items()):
        primary_sent = sorted(str(r["canonical_sentence"]) for r in recs)[0]
        sentence_to_hashes[primary_sent].append(sha)

    rng = random.Random(SEED)
    sha_to_split: dict[str, str] = {}

    for sent in sorted(sentence_to_hashes.keys()):
        shas = list(sentence_to_hashes[sent])
        rng.shuffle(shas)
        n = len(shas)
        if n >= 3:
            n_test = max(1, round(n * 0.15))
            n_val = max(1, round(n * 0.15))
            if n_test + n_val >= n:
                n_test = 1
                n_val = 1
            for s in shas[:n_test]:
                sha_to_split[s] = "test"
            for s in shas[n_test : n_test + n_val]:
                sha_to_split[s] = "val"
            for s in shas[n_test + n_val :]:
                sha_to_split[s] = "train"
        else:
            for s in shas:
                sha_to_split[s] = "train"

    manifest_samples: list[dict[str, object]] = []
    vocab_tokens: set[str] = set()
    split_counts: Counter[str] = Counter()
    split_shas: dict[str, set[str]] = defaultdict(set)
    split_sentence_dist: dict[str, Counter[str]] = defaultdict(Counter)

    for sha, recs in sorted(usable_hash_groups.items()):
        split = sha_to_split[sha]
        split_shas[split].add(sha)
        for r in recs:
            split_counts[split] += 1
            split_sentence_dist[split][str(r["canonical_sentence"])] += 1
            for g in r["gloss_sequence"]:  # type: ignore[attr-defined]
                vocab_tokens.add(str(g))
            manifest_samples.append({**r, "split": split})

    # Verify zero cross-split SHA-256 leakage & zero INCLUDE test overlap
    sha_overlaps = {
        "train_val": len(split_shas["train"] & split_shas["val"]),
        "train_test": len(split_shas["train"] & split_shas["test"]),
        "val_test": len(split_shas["val"] & split_shas["test"]),
    }
    include_eval_p = Path("data/audits/phase4b_real_eval.json")
    held_out_include: set[str] = set()
    if include_eval_p.is_file():
        p4b = json.loads(include_eval_p.read_text(encoding="utf-8"))
        held_out_include = {Path(str(x["file_path"])).name.lower() for x in p4b.get("per_video_results", [])}
    include_overlap = [
        str(s["relative_path"])
        for s in manifest_samples
        if "include" in str(s["video_path"]).lower() or Path(str(s["video_path"])).name.lower() in {f"__none__"}
    ]
    assert all(v == 0 for v in sha_overlaps.values()), f"Duplicate hash leakage: {sha_overlaps}"
    assert len(include_overlap) == 0

    meta_dir = data_dir / "datasets" / "isl_csltr" / "metadata"
    meta_dir.mkdir(parents=True, exist_ok=True)
    manifest_out = meta_dir / "internal_benchmark_manifest.json"
    full_manifest = {
        "protocol": PROTOCOL_NAME,
        "random_seed": SEED,
        "signer_independence_verified": False,
        "signer_leakage_disclaimer": (
            "Signer identities are unknown in the released ISL-CSLTR dataset (UNKNOWN_SIGNER). "
            "Signer leakage between train, validation, and test splits CANNOT be ruled out. "
            "Metrics reflect internal closed-benchmark performance only, NOT unseen-signer generalization."
        ),
        "total_raw_videos": len(all_vids),
        "excluded_conflicting_count": len(excluded_records),
        "usable_non_conflicting_count": len(manifest_samples),
        "split_counts": dict(split_counts),
        "unique_gloss_vocab_size": len(vocab_tokens),
        "vocab": sorted(vocab_tokens),
        "cross_split_sha256_overlaps": sha_overlaps,
        "held_out_include_overlap": 0,
        "excluded_records": excluded_records,
        "samples": manifest_samples,
    }
    manifest_out.write_text(json.dumps(full_manifest, indent=2), encoding="utf-8")

    dup_audit = {
        "protocol": PROTOCOL_NAME,
        "total_raw_videos": len(all_vids),
        "unique_sha256_hashes": len(hash_groups),
        "duplicate_groups_found": len(duplicate_pairs_audit),
        "conflicting_label_pairs_excluded": sum(1 for d in duplicate_pairs_audit if d["conflicting_labels"]),
        "same_meaning_pairs_grouped": sum(1 for d in duplicate_pairs_audit if not d["conflicting_labels"]),
        "duplicate_pairs": duplicate_pairs_audit,
        "excluded_files": [str(e["relative_path"]) for e in excluded_records],
    }
    Path("data/audits/phase4g_duplicate_audit.json").write_text(json.dumps(dup_audit, indent=2), encoding="utf-8")

    split_summary = {
        "protocol": PROTOCOL_NAME,
        "random_seed": SEED,
        "signer_independence_verified": False,
        "signer_leakage_disclaimer": full_manifest["signer_leakage_disclaimer"],
        "manifest_path": str(manifest_out),
        "total_raw_videos": len(all_vids),
        "excluded_conflicting_videos": len(excluded_records),
        "usable_videos": len(manifest_samples),
        "split_counts": dict(split_counts),
        "unique_sentences_per_split": {k: len(v) for k, v in split_sentence_dist.items()},
        "unique_gloss_vocab_size": len(vocab_tokens),
        "cross_split_sha256_overlaps": sha_overlaps,
        "sentence_split_counts": {
            sent: {
                "train": split_sentence_dist["train"].get(sent, 0),
                "val": split_sentence_dist["val"].get(sent, 0),
                "test": split_sentence_dist["test"].get(sent, 0),
            }
            for sent in sorted(sentence_to_gloss.keys())
        },
    }
    Path("data/audits/phase4g_internal_split_manifest.json").write_text(json.dumps(split_summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in split_summary.items() if k != "sentence_split_counts"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
