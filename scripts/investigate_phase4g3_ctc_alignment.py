"""Read-only Phase 4G.3 investigation of shared data, features, padding, length handling, and CTC alignment."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.trainer import load_model_checkpoint
from cedalion.ml.vocabulary import BLANK_ID, UNK_ID, SignVocabulary
from cedalion.vision.constants import STATIC_FEAT_DIM, UNIFIED_FEAT_DIM
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = Path(r"C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json")
CSV_PATH = Path(r"C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\raw\ISL_CSLRT_Corpus\corpus_csv_files\ISL Corpus sign glosses.csv")
TF_CKPT = Path(r"C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc\best.pt")
GRU_CKPT = Path(r"C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc_v2\best.pt")
OUT_JSON = REPO_ROOT / "data" / "audits" / "phase4g3_alignment_investigation.json"


def _trace_single_sample(manifest: dict, vocab: SignVocabulary, tf_mod, gru_mod, device: torch.device) -> dict[str, object]:
    """Task 1: Trace one sample end-to-end from video -> NPZ -> (T,654) -> frontend -> logits -> CTC -> decode."""
    target_id = "isl_csltr:i am hungry/i am hungry   (6).MP4"
    meta = next(s for s in manifest["samples"] if s["sample_id"] == target_id)

    cap = cv2.VideoCapture(meta["video_path"])
    vid_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    vid_fps = float(cap.get(cv2.CAP_PROP_FPS))
    vid_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    vid_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()

    raw = RawLandmarkSequence.load_npz(Path(meta["npz_path"]))
    feats, valid = build_temporal_features(raw, include_velocity=True)
    ds = NPZLandmarkDataset(
        [LandmarkSample(meta["sample_id"], Path(meta["npz_path"]), meta["gloss_sequence"])],
        vocab,
        max_frames=None,
    )
    batch = collate_sequence_batch([ds[0]])

    ctc_loss_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    trace_models = {}
    for name, mod in (("transformer_ep13", tf_mod), ("bigru_ep28", gru_mod)):
        mod.eval()
        with torch.no_grad():
            x = batch["features"].to(device)
            lengths = batch["lengths"].to(device)
            h, out_lengths, out_mask = mod.frontend(x, lengths)
            out = mod(x, lengths)
            log_probs = torch.nn.functional.log_softmax(out["ctc_logits"].float(), dim=-1).transpose(0, 1)
            loss = ctc_loss_fn(
                log_probs,
                batch["flat_targets"].cpu(),
                out["out_lengths"].cpu(),
                batch["target_lengths"].cpu(),
            )
            logits_np = out["ctc_logits"][0, : int(out_lengths[0])].cpu().numpy()
            pred_ids = np.argmax(logits_np, axis=-1)
            nb_steps = [int(i) for i in range(len(pred_ids)) if pred_ids[i] != BLANK_ID]
            toks_raw, conf_raw = decode_ctc_with_timestamps(
                logits_np, batch["timestamps_ms"][0], vocab, temporal_subsample=2, smooth_kernel=1, min_segment_confidence=0.0
            )
            toks_pipe, conf_pipe = decode_ctc_with_timestamps(
                logits_np, batch["timestamps_ms"][0], vocab, temporal_subsample=2, smooth_kernel=3, min_segment_confidence=0.10
            )
            h_norms = torch.norm(h[0, : int(out_lengths[0])], dim=-1).cpu().numpy()
            trace_models[name] = {
                "frontend_h_shape": list(h.shape),
                "h_norm_t0": round(float(h_norms[0]), 4),
                "h_norm_interior_mean": round(float(h_norms[1:-1].mean()), 4),
                "h_norm_tend": round(float(h_norms[-1]), 4),
                "ctc_logits_shape": list(out["ctc_logits"].shape),
                "out_lengths": int(out_lengths[0].item()),
                "expected_subsampled_len": (int(lengths[0].item()) + 1) // 2,
                "out_mask_sum": int(out_mask[0].sum().item()),
                "ctc_loss": round(float(loss.item()), 4),
                "non_blank_steps": [(s, vocab.id_to_token(int(pred_ids[s]))) for s in nb_steps],
                "decoded_raw": [t.gloss for t in toks_raw],
                "decoded_pipeline": [t.gloss for t in toks_pipe],
            }

    return {
        "sample_id": target_id,
        "video_props": {"frames": vid_frames, "fps": round(vid_fps, 2), "res": f"{vid_w}x{vid_h}", "dur_s": round(vid_frames / vid_fps, 2)},
        "npz_shapes": {
            "pose": list(raw.pose.shape),
            "left_hand": list(raw.left_hand.shape),
            "right_hand": list(raw.right_hand.shape),
            "face_nonmanual": list(raw.face_nonmanual.shape),
            "valid_mask": list(raw.valid_mask.shape),
            "timestamps_first3": raw.timestamps_ms[:3].tolist(),
            "timestamps_last3": raw.timestamps_ms[-3:].tolist(),
        },
        "feature_tensor": {
            "shape": list(feats.shape),
            "dtype": str(feats.dtype),
            "finite": bool(np.isfinite(feats).all()),
            "t0_static_l2": round(float(np.linalg.norm(feats[0, :STATIC_FEAT_DIM])), 4),
            "t0_vel_l2": round(float(np.linalg.norm(feats[0, STATIC_FEAT_DIM:])), 6),
            "interior_vel_l2_mean": round(float(np.linalg.norm(feats[1:-1, STATIC_FEAT_DIM:], axis=-1).mean()), 4),
            "tend_vel_l2": round(float(np.linalg.norm(feats[-1, STATIC_FEAT_DIM:])), 4),
        },
        "batch_targets": {
            "gloss_sequence": meta["gloss_sequence"],
            "target_ids": batch["flat_targets"].tolist(),
            "target_lengths": batch["target_lengths"].tolist(),
        },
        "model_traces": trace_models,
    }


def _audit_lengths_and_vocab(manifest: dict, tf_mod) -> dict[str, object]:
    """Tasks 2 & 4: Verify all 679 clips' CTC lengths, target IDs, blank/UNK presence, and CSV mapping parity."""
    vocab = SignVocabulary(tokens=manifest["vocab"])
    assert vocab.token_to_id("<BLANK>") == BLANK_ID == 0
    assert vocab.token_to_id("<UNK>") == UNK_ID == 1

    csv_df = pd.read_csv(CSV_PATH)
    csv_gloss_map = {
        " ".join(str(r["Sentence"]).strip().lower().split()): [
            tok.strip().upper() for tok in str(r["SIGN GLOSSES"]).strip().replace(",", " ").replace(";", " ").split() if tok.strip()
        ]
        for _, r in csv_df.iterrows()
    }

    length_mismatches = 0
    ctc_too_short = 0
    unk_targets = 0
    blank_targets = 0
    csv_mismatches = 0

    device = next(tf_mod.parameters()).device
    for item in manifest["samples"]:
        raw = RawLandmarkSequence.load_npz(Path(item["npz_path"]))
        t_feat = len(build_temporal_features(raw)[0])
        t_out_formula = (t_feat + 1) // 2
        with torch.no_grad():
            dummy_x = torch.zeros((1, t_feat, UNIFIED_FEAT_DIM), dtype=torch.float32, device=device)
            dummy_l = torch.tensor([t_feat], dtype=torch.long, device=device)
            _, out_lens, out_mask = tf_mod.frontend(dummy_x, dummy_l)
            if int(out_lens[0].item()) != t_out_formula or int(out_mask[0].sum().item()) != t_out_formula:
                length_mismatches += 1

        t_ids = vocab.encode(item["gloss_sequence"])
        if t_out_formula < len(t_ids):
            ctc_too_short += 1
        if any(tid == UNK_ID for tid in t_ids):
            unk_targets += 1
        if any(tid == BLANK_ID for tid in t_ids):
            blank_targets += 1
        if csv_gloss_map.get(item["canonical_sentence"]) != item["gloss_sequence"]:
            csv_mismatches += 1

    return {
        "total_clips_checked": len(manifest["samples"]),
        "blank_id": BLANK_ID,
        "unk_id": UNK_ID,
        "vocab_num_classes": vocab.num_classes,
        "length_mismatches_frontend_vs_formula": length_mismatches,
        "ctc_infeasible_clips_T_out_lt_L": ctc_too_short,
        "targets_containing_unk": unk_targets,
        "targets_containing_blank": blank_targets,
        "csv_gloss_mismatches": csv_mismatches,
    }


def _check_padding_and_batching(manifest: dict, vocab: SignVocabulary, tf_mod, gru_mod, device: torch.device) -> dict[str, object]:
    """Task 3: Compare batch_size=1 vs batch_size=4 (padded to T_max=192) across both architectures."""
    short_meta = next(s for s in manifest["samples"] if s["sample_id"] == "isl_csltr:do me a favour/do me a favour.mp4")
    long_metas = [s for s in manifest["samples"] if s["split"] == "train"][:3]
    long_metas[0] = next(s for s in manifest["samples"] if s["sample_id"] == "isl_csltr:i am in dilemma what to do/dilemma (4).MP4")

    ds = NPZLandmarkDataset(
        [LandmarkSample(m["sample_id"], Path(m["npz_path"]), m["gloss_sequence"]) for m in [short_meta, *long_metas]],
        vocab,
        max_frames=None,
    )
    items = [ds[i] for i in range(4)]
    b_single = collate_sequence_batch([items[0]])
    b_padded = collate_sequence_batch(items)
    t_in = int(b_single["lengths"][0].item())
    t_max = int(b_padded["features"].shape[1])

    res = {"short_sample_T": t_in, "padded_batch_T_max": t_max, "architectures": {}}
    for name, mod in (("transformer", tf_mod), ("bigru", gru_mod)):
        mod.eval()
        with torch.no_grad():
            h1, ol1, _ = mod.frontend(b_single["features"].to(device), b_single["lengths"].to(device))
            h4, ol4, _ = mod.frontend(b_padded["features"].to(device), b_padded["lengths"].to(device))
            o1 = mod(b_single["features"].to(device), b_single["lengths"].to(device))["ctc_logits"][0, : int(ol1[0])]
            o4 = mod(b_padded["features"].to(device), b_padded["lengths"].to(device))["ctc_logits"][0, : int(ol4[0])]
            # Also check what frontend emits at PADDED zero indices t >= t_in
            pad_proj = mod.frontend.proj(b_padded["features"][0:1, t_in:].to(device))
            pad_norm_l2 = float(torch.norm(pad_proj, dim=-1).mean().item())

            h_diff = torch.abs(h1[0, : int(ol1[0])] - h4[0, : int(ol4[0])])
            o_diff = torch.abs(o1 - o4)
            res["architectures"][name] = {
                "out_len": int(ol1[0].item()),
                "frontend_proj_nonzero_on_zero_pad_l2": round(pad_norm_l2, 4),
                "frontend_h_diff_t0": round(float(h_diff[0].max().item()), 6),
                "frontend_h_diff_interior_max": round(float(h_diff[1:-1].max().item()), 6),
                "frontend_h_diff_t_last": round(float(h_diff[-1].max().item()), 6),
                "logits_diff_t0": round(float(o_diff[0].max().item()), 6),
                "logits_diff_interior_max": round(float(o_diff[1:-1].max().item()), 6),
                "logits_diff_t_last": round(float(o_diff[-1].max().item()), 6),
            }
    return res


def _audit_boundary_feature_stats(manifest: dict, vocab: SignVocabulary, tf_mod, gru_mod, device: torch.device) -> dict[str, object]:
    """Tasks 5 & 6: Compare first, interior, and last timestep feature + frontend stats across 482 train clips, with & without aug."""
    train_metas = [s for s in manifest["samples"] if s["split"] == "train"]
    train_samples = [LandmarkSample(m["sample_id"], Path(m["npz_path"]), m["gloss_sequence"]) for m in train_metas]

    ds_clean = NPZLandmarkDataset(train_samples, vocab, max_frames=None, augment=False)
    ds_aug = NPZLandmarkDataset(
        train_samples, vocab, max_frames=None, augment=True, jitter_prob=0.5, jitter_sigma=0.01, speed_min=0.9, speed_max=1.1, augment_seed=20261219
    )

    out_stats = {}
    for label, ds in (("clean_train", ds_clean), ("augmented_train", ds_aug)):
        static_0, static_mid, static_end = [], [], []
        vel_0, vel_mid, vel_end = [], [], []
        hand_0, hand_mid, hand_end = [], [], []
        tf_h0, tf_hmid, tf_hend = [], [], []
        gru_h0, gru_hmid, gru_hend = [], [], []

        for idx in range(len(ds)):
            item = ds[idx]
            f = item["features"]
            static_l2 = np.linalg.norm(f[:, :STATIC_FEAT_DIM], axis=-1)
            vel_l2 = np.linalg.norm(f[:, STATIC_FEAT_DIM:], axis=-1)
            # hand flags are at dims 322 (left) and 323 (right)
            hand_any = (f[:, 322] > 0.5) | (f[:, 323] > 0.5)
            static_0.append(float(static_l2[0]))
            static_mid.append(float(static_l2[1:-1].mean()))
            static_end.append(float(static_l2[-1]))
            vel_0.append(float(vel_l2[0]))
            vel_mid.append(float(vel_l2[1:-1].mean()))
            vel_end.append(float(vel_l2[-1]))
            hand_0.append(float(hand_any[0]))
            hand_mid.append(float(hand_any[1:-1].mean()))
            hand_end.append(float(hand_any[-1]))

            if idx < 50:
                b = collate_sequence_batch([item])
                with torch.no_grad():
                    x = b["features"].to(device)
                    l = b["lengths"].to(device)
                    ht, olt, _ = tf_mod.frontend(x, l)
                    hg, olg, _ = gru_mod.frontend(x, l)
                    nt = torch.norm(ht[0, : int(olt[0])], dim=-1).cpu().numpy()
                    ng = torch.norm(hg[0, : int(olg[0])], dim=-1).cpu().numpy()
                    tf_h0.append(float(nt[0]))
                    tf_hmid.append(float(nt[1:-1].mean()))
                    tf_hend.append(float(nt[-1]))
                    gru_h0.append(float(ng[0]))
                    gru_hmid.append(float(ng[1:-1].mean()))
                    gru_hend.append(float(ng[-1]))

        out_stats[label] = {
            "num_clips": len(ds),
            "raw_feature_stats": {
                "static_l2": {"t0": round(float(np.mean(static_0)), 4), "interior": round(float(np.mean(static_mid)), 4), "t_last": round(float(np.mean(static_end)), 4)},
                "vel_l2": {"t0": round(float(np.mean(vel_0)), 6), "interior": round(float(np.mean(vel_mid)), 4), "t_last": round(float(np.mean(vel_end)), 4)},
                "either_hand_valid_rate": {"t0": round(float(np.mean(hand_0)), 4), "interior": round(float(np.mean(hand_mid)), 4), "t_last": round(float(np.mean(hand_end)), 4)},
            },
            "frontend_h_l2_first50": {
                "transformer": {"t0": round(float(np.mean(tf_h0)), 4), "interior": round(float(np.mean(tf_hmid)), 4), "t_last": round(float(np.mean(tf_hend)), 4)},
                "bigru": {"t0": round(float(np.mean(gru_h0)), 4), "interior": round(float(np.mean(gru_hmid)), 4), "t_last": round(float(np.mean(gru_hend)), 4)},
            },
        }
    return out_stats


def _inspect_1500_frame_detailed(manifest: dict, vocab: SignVocabulary, tf_mod, gru_mod, device: torch.device) -> dict[str, object]:
    """Task 7: Inspect the raw MP4 vs NPZ vs features vs hidden norms of the 1,500-frame clip."""
    meta = next(s for s in manifest["samples"] if s["sample_id"] == "isl_csltr:i do not like it/i do not like it (2).mp4")
    cap = cv2.VideoCapture(meta["video_path"])
    vid_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    vid_fps = float(cap.get(cv2.CAP_PROP_FPS))
    cap.release()

    raw = RawLandmarkSequence.load_npz(Path(meta["npz_path"]))
    feats, valid = build_temporal_features(raw, include_velocity=True)
    vel_l2 = np.linalg.norm(feats[:, STATIC_FEAT_DIM:], axis=-1)
    # Count quiet frames (vel_l2 < 0.25) vs active signing bursts
    quiet_frac = float(np.mean(vel_l2 < 0.25))
    b = collate_sequence_batch(
        [
            NPZLandmarkDataset(
                [LandmarkSample(meta["sample_id"], Path(meta["npz_path"]), meta["gloss_sequence"])],
                vocab,
                max_frames=None,
            )[0]
        ]
    )
    hidden_summary = {}
    for name, mod in (("transformer", tf_mod), ("bigru", gru_mod)):
        mod.eval()
        with torch.no_grad():
            x = b["features"].to(device)
            l = b["lengths"].to(device)
            h, ol, out_mask = mod.frontend(x, l)
            t_out = int(ol[0].item())
            if name == "transformer":
                h_pos = mod.pos_enc(h)
                enc = mod.encoder(h_pos, src_key_padding_mask=~out_mask)
            else:
                packed = nn.utils.rnn.pack_padded_sequence(h, ol.cpu(), batch_first=True, enforce_sorted=False)
                pout, _ = mod.rnn(packed)
                enc, _ = nn.utils.rnn.pad_packed_sequence(pout, batch_first=True, total_length=h.size(1))
                enc = mod.norm(enc)
            logits = mod.ctc_head(enc)[0, :t_out]
            probs = torch.softmax(logits, dim=-1).cpu().numpy()
            enc_norms = torch.norm(enc[0, :t_out], dim=-1).cpu().numpy()
            hidden_summary[name] = {
                "out_steps": t_out,
                "enc_norm_t0": round(float(enc_norms[0]), 4),
                "enc_norm_interior_mean": round(float(enc_norms[1:-1].mean()), 4),
                "enc_norm_t_last": round(float(enc_norms[-1]), 4),
                "p_blank_t0": round(float(probs[0, 0]), 5),
                "p_blank_interior_mean": round(float(probs[1:-1, 0].mean()), 5),
                "p_blank_t_last": round(float(probs[-1, 0]), 5),
                "top1_t0": (vocab.id_to_token(int(probs[0].argmax())), round(float(probs[0].max()), 4)),
                "top1_t_last": (vocab.id_to_token(int(probs[-1].argmax())), round(float(probs[-1].max()), 4)),
            }

    return {
        "video_frames": vid_frames,
        "video_fps": round(vid_fps, 2),
        "video_duration_s": round(vid_frames / vid_fps, 2),
        "npz_frames": len(feats),
        "vel_l2_percentiles": np.percentile(vel_l2, [0, 25, 50, 75, 95, 99]).round(3).tolist(),
        "quiet_frame_frac_vel_lt_0_25": round(quiet_frac, 4),
        "hidden_and_probs": hidden_summary,
    }


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tf_mod, _, vocab, _ = load_model_checkpoint(TF_CKPT, device=str(device))
    gru_mod, _, _, _ = load_model_checkpoint(GRU_CKPT, device=str(device))

    report = {
        "task1_single_sample_trace": _trace_single_sample(manifest, vocab, tf_mod, gru_mod, device),
        "task2_4_lengths_and_vocab_audit": _audit_lengths_and_vocab(manifest, tf_mod),
        "task3_padding_and_batch_invariance": _check_padding_and_batching(manifest, vocab, tf_mod, gru_mod, device),
        "task5_6_boundary_feature_stats": _audit_boundary_feature_stats(manifest, vocab, tf_mod, gru_mod, device),
        "task7_clip_1500_deep_audit": _inspect_1500_frame_detailed(manifest, vocab, tf_mod, gru_mod, device),
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
