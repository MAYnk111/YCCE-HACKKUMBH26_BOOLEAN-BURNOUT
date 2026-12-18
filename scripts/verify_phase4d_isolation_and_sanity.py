"""Phase 4D pipeline sanity test (synthetic tensors only) + live demo isolation check.

Does NOT alter the running live demo backend or claim synthetic tensors are ISL training.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
from torch.utils.data import DataLoader

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_gloss_error_rate
from cedalion.ml.models import ModelConfig
from cedalion.ml.phase4d_prep import validate_ctc_feature_manifest
from cedalion.ml.trainer import TrainConfig, load_model_checkpoint, query_cuda_vram_mb, train_model
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.vision.features import RawLandmarkSequence


def _probe_live_demo(base_url: str = "http://127.0.0.1:8767/api/v1/ai") -> dict[str, object]:
    timings: dict[str, object] = {}
    for name, path in [
        ("health", "/health"),
        ("readiness", "/readiness"),
        ("consultation_state", "/demo/consultation/cedalion-demo-01/state"),
    ]:
        t0 = time.perf_counter()
        with urllib.request.urlopen(f"{base_url}{path}", timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            timings[name] = {
                "status": resp.status,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "summary": body.get("status") or body.get("backend") or body.get("consultation_id"),
            }
    return timings


def _write_seq(path: Path, n_frames: int, val: float) -> None:
    rng = np.random.default_rng(int(abs(val) * 100) + 13)
    pose = np.zeros((n_frames, 33, 4), dtype=np.float32)
    pose[:, 11, :3] = [-0.2, 0.0, 0.0]
    pose[:, 12, :3] = [0.2, 0.0, 0.0]
    pose[:, :, 3] = 1.0
    left = rng.normal(0.08 * val, 0.015, size=(n_frames, 21, 3)).astype(np.float32)
    right = rng.normal(-0.08 * val, 0.015, size=(n_frames, 21, 3)).astype(np.float32)
    face = np.zeros((n_frames, 40, 3), dtype=np.float32)
    RawLandmarkSequence(
        pose=pose,
        left_hand=left,
        right_hand=right,
        face_nonmanual=face,
        valid_mask=np.ones((n_frames, 4), dtype=bool),
        timestamps_ms=np.arange(n_frames, dtype=np.int32) * 33,
    ).save_npz(path)


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    exp_dir = data_dir / "experiments" / "phase4d" / "pipeline_sanity_check"
    exp_dir.mkdir(parents=True, exist_ok=True)

    pre_probe = _probe_live_demo()
    vram_pre = query_cuda_vram_mb()

    with tempfile.TemporaryDirectory() as tmp:
        troot = Path(tmp)
        s1, s2 = troot / "s1.npz", troot / "s2.npz"
        _write_seq(s1, 32, 2.0)
        _write_seq(s2, 32, -2.0)
        manifest_path = exp_dir / "sanity_manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "note": "SYNTHETIC_SANITY_TENSORS_NOT_AUTHENTIC_ISL",
                    "vocab": ["FEVER", "COUGH"],
                    "samples": [
                        {"sample_id": "syn_1", "split": "train", "signer_id": "SYN_S1", "npz_path": str(s1), "gloss_sequence": ["FEVER"]},
                        {"sample_id": "syn_2", "split": "val", "signer_id": "SYN_S2", "npz_path": str(s2), "gloss_sequence": ["COUGH"]},
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        m_val = validate_ctc_feature_manifest(manifest_path, subsample=2)

        vocab = SignVocabulary(tokens=["FEVER", "COUGH"])
        ds = NPZLandmarkDataset(
            [LandmarkSample("syn_1", s1, ["FEVER"]), LandmarkSample("syn_2", s2, ["COUGH"])],
            vocab,
        )
        loader = DataLoader(ds, batch_size=2, shuffle=False, collate_fn=collate_sequence_batch)
        mcfg = ModelConfig(arch="transformer", input_dim=654, num_classes=vocab.num_classes, d_model=128, nhead=4, num_layers=2, dim_feedforward=256)

        tcfg1 = TrainConfig(task="ctc", epochs=12, batch_size=2, learning_rate=3e-3, use_amp=False, device="cuda", save_every_epochs=6, min_free_vram_mb=1500)
        r1 = train_model(mcfg, tcfg1, vocab, loader, loader, exp_dir)
        mid_probe = _probe_live_demo()

        # Resume test (epochs 13..18)
        tcfg2 = TrainConfig(task="ctc", epochs=18, batch_size=2, learning_rate=3e-3, use_amp=False, device="cuda", save_every_epochs=6, min_free_vram_mb=1500)
        r2 = train_model(mcfg, tcfg2, vocab, loader, loader, exp_dir, resume_from=exp_dir / "last.pt")

        model, _, l_vocab, _ = load_model_checkpoint(exp_dir / "best.pt", device="cpu")
        batch = next(iter(loader))
        outs = model(batch["features"], batch["lengths"])
        l_np = outs["ctc_logits"].detach().numpy()
        refs = [["FEVER"], ["COUGH"]]
        hyps = []
        for i in range(2):
            toks, _ = decode_ctc_with_timestamps(l_np[i], batch["timestamps_ms"][i], l_vocab, temporal_subsample=2)
            hyps.append([t.gloss for t in toks])
        ger_metrics = compute_gloss_error_rate(refs, hyps)

    post_probe = _probe_live_demo()
    vram_post = query_cuda_vram_mb()

    out = {
        "purpose": "SYNTHETIC_PIPELINE_SANITY_CHECK_AND_LIVE_DEMO_ISOLATION_ONLY",
        "real_isl_csltr_training_started": False,
        "blocker": "Mendeley ISL_CSLRT_Corpus.zip HTTP 403 Cloudflare anti-bot challenge",
        "manifest_validation": m_val,
        "vram_before_mb": vram_pre,
        "vram_during_after_mb": vram_post,
        "sanity_device_used": r1["device"],
        "epoch1_train_loss": r1["history"][0]["train_loss"],
        "epoch12_train_loss": r1["history"][-1]["train_loss"],
        "resumed_epoch18_train_loss": r2["history"][-1]["train_loss"],
        "sanity_eval_ger": ger_metrics,
        "checkpoints_written": [p.name for p in sorted(exp_dir.glob("*.pt"))],
        "live_demo_pre_probe": pre_probe,
        "live_demo_during_probe": mid_probe,
        "live_demo_post_probe": post_probe,
    }
    audit_path = Path("data/audits/phase4d_sanity_and_isolation.json")
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
