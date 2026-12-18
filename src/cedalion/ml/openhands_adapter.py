"""Compatibility adapter for AI4Bharat OpenHands 75-keypoint & 27-keypoint INCLUDE models."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from cedalion.data.loaders import normalize_include_label
from cedalion.vision.features import RawLandmarkSequence

# Exact preset from OpenHands `openhands/datasets/pose_transforms.py`
OPENHANDS_MINIMAL_27_INDICES: tuple[int, ...] = (
    0, 2, 5, 11, 12, 13, 14,
    33, 37, 38, 41, 42, 45, 46, 49, 50, 53, 54,
    58, 59, 62, 63, 66, 67, 70, 71, 74,
)
OPENHANDS_SHOULDER_PAIR: tuple[int, int] = (3, 4)  # Pose indices 11, 12 inside minimal_27


def load_openhands_include_glosses(train_csv_path: Path) -> list[str]:
    """Reproduce OpenHands INCLUDEDataset.read_glosses() exact class ordering (263 classes)."""
    df = pd.read_csv(train_csv_path)
    return sorted({str(df["Word"][i]) for i in range(len(df))})


def map_openhands_word_to_cedalion_gloss(raw_word: str) -> str:
    """Convert OpenHands raw Word label (e.g. '1. loud') to Cedalion canonical uppercase gloss."""
    return normalize_include_label(raw_word).upper()


def raw_sequence_to_openhands_75(seq: RawLandmarkSequence) -> np.ndarray:
    """Convert RawLandmarkSequence into OpenHands (C=2, T, V=75) pose tensor.

    Constructed strictly from raw pose (33), left_hand (21), and right_hand (21)
    xy coordinates — never reshaped from Cedalion's 654-dim feature tensor.
    """
    t_len = len(seq.timestamps_ms)
    if t_len == 0:
        return np.zeros((2, 0, 75), dtype=np.float32)

    pose_xy = seq.pose[:, :33, :2].astype(np.float32)  # (T, 33, 2)
    lh_xy = seq.left_hand[:, :21, :2].astype(np.float32)  # (T, 21, 2)
    rh_xy = seq.right_hand[:, :21, :2].astype(np.float32)  # (T, 21, 2)
    combined = np.concatenate([pose_xy, lh_xy, rh_xy], axis=1)  # (T, 75, 2)
    return np.transpose(combined, (2, 0, 1)).astype(np.float32)  # (2, T, 75)


def select_and_normalize_openhands_27(
    pose_75: np.ndarray,
    *,
    num_frames: int | None = 120,
    scale_factor: float = 1.0,
) -> np.ndarray:
    """Apply OpenHands PoseSelect(27), PoseUniformSubsampling, and CenterAndScaleNormalize."""
    if pose_75.ndim != 3 or pose_75.shape[0] != 2 or pose_75.shape[2] != 75:
        raise ValueError(f"Expected pose_75 shape (2, T, 75), got {pose_75.shape}.")

    # 1. PoseSelect('mediapipe_holistic_minimal_27')
    x = pose_75[:, :, list(OPENHANDS_MINIMAL_27_INDICES)].copy()  # (2, T, 27)
    t_cur = x.shape[1]
    if t_cur == 0:
        return np.zeros((2, num_frames or 0, 27), dtype=np.float32)

    # 2. PoseUniformSubsampling (matches OpenHands torch.linspace + zero-pad)
    if num_frames is not None:
        indices = np.clip(np.linspace(0, t_cur - 1, num_frames).astype(np.int64), 0, t_cur - 1)
        x = x[:, indices, :]
        if x.shape[1] < num_frames:
            pad = np.zeros((2, num_frames - x.shape[1], 27), dtype=np.float32)
            x = np.concatenate([x, pad], axis=1)

    # 3. CenterAndScaleNormalize (clip-level over shoulder indices [3, 4])
    # Transpose to (T, V, C) to match OpenHands calc_center_and_scale(x)
    tvc = np.transpose(x, (1, 2, 0))  # (T, 27, 2)
    i1, i2 = OPENHANDS_SHOULDER_PAIR
    p1 = tvc[:, i1, :]  # (T, 2)
    p2 = tvc[:, i2, :]  # (T, 2)
    center = ((p1 + p2) / 2.0).mean(axis=0)  # (2,)
    dist = np.sqrt(np.sum((p1 - p2) ** 2, axis=-1))
    mean_dist = float(dist.mean())
    if mean_dist <= 1e-6 or not np.isfinite(mean_dist):
        return x.astype(np.float32)

    scale = scale_factor / mean_dist
    tvc = (tvc - center) * scale
    return np.transpose(tvc, (2, 0, 1)).astype(np.float32)


class OpenHandsSubprocessRunner:
    """Runs isolated OpenHands SL-GCN inference via the dedicated .venv_openhands interpreter."""

    def __init__(self, python_exe: Path, config_path: Path, checkpoint_path: Path) -> None:
        self.python_exe = python_exe
        self.config_path = config_path
        self.checkpoint_path = checkpoint_path

    @property
    def is_available(self) -> bool:
        return self.python_exe.is_file() and self.config_path.is_file() and self.checkpoint_path.is_file()

    def predict_from_pose27(self, pose_27_ctv: np.ndarray, *, top_k: int = 3) -> dict[str, object]:
        """Run single-clip inference on a (2, T, 27) tensor using OpenHands include_slgcn."""
        if not self.is_available:
            raise FileNotFoundError("OpenHands venv or checkpoint files not found.")

        script = "\n".join(
            [
                "import json, sys, torch, omegaconf",
                "from openhands.models.loader import get_model",
                "payload = json.loads(sys.stdin.read())",
                "cfg = omegaconf.OmegaConf.load(payload['cfg'])",
                "ckpt = torch.load(payload['ckpt'], map_location='cpu', weights_only=False)",
                "sd = {k.replace('model.', '', 1): v for k, v in ckpt['state_dict'].items() if k.startswith('model.')}",
                "m = get_model(cfg.model, in_channels=2, num_class=263)",
                "m.load_state_dict(sd, strict=False)",
                "dev = 'cuda' if torch.cuda.is_available() else 'cpu'",
                "m.to(dev).eval()",
                "x = torch.tensor(payload['frames'], dtype=torch.float32, device=dev).unsqueeze(0)",
                "with torch.no_grad():",
                "    logits = m(x)[0]",
                "    probs = torch.softmax(logits, dim=-1)",
                "    vals, idxs = torch.topk(probs, k=payload['top_k'])",
                "print(json.dumps({'top_indices': idxs.tolist(), 'top_probs': [round(float(v), 4) for v in vals.tolist()]}))",
            ]
        )
        req = json.dumps(
            {
                "cfg": str(self.config_path),
                "ckpt": str(self.checkpoint_path),
                "frames": pose_27_ctv.tolist(),
                "top_k": top_k,
            }
        )
        res = subprocess.run(
            [str(self.python_exe), "-c", script],
            input=req,
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(res.stdout.strip().splitlines()[-1])

    def predict_batch_pose27(
        self,
        clips_ctv: list[np.ndarray],
        *,
        top_k: int = 5,
    ) -> dict[str, object]:
        """Load SL-GCN once in .venv_openhands and return logits, top-k predictions, and GPU timings."""
        if not self.is_available:
            raise FileNotFoundError("OpenHands venv or checkpoint files not found.")

        script = "\n".join(
            [
                "import json, sys, time, torch, omegaconf",
                "from openhands.models.loader import get_model",
                "payload = json.loads(sys.stdin.read())",
                "cfg = omegaconf.OmegaConf.load(payload['cfg'])",
                "dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')",
                "t_load0 = time.perf_counter()",
                "ckpt = torch.load(payload['ckpt'], map_location='cpu', weights_only=False)",
                "sd = {k.replace('model.', '', 1): v for k, v in ckpt['state_dict'].items() if k.startswith('model.')}",
                "m = get_model(cfg.model, in_channels=2, num_class=263)",
                "m.load_state_dict(sd, strict=False)",
                "m.to(dev).eval()",
                "load_ms = round((time.perf_counter() - t_load0) * 1000.0, 2)",
                "if dev.type == 'cuda': torch.cuda.reset_peak_memory_stats(dev)",
                "logits_list, infer_ms_list, top_idxs, top_probs = [], [], [], []",
                "top_k = int(payload['top_k'])",
                "with torch.no_grad():",
                "    for frames in payload['clips']:",
                "        x = torch.tensor(frames, dtype=torch.float32, device=dev).unsqueeze(0)",
                "        if dev.type == 'cuda': torch.cuda.synchronize(dev)",
                "        t0 = time.perf_counter()",
                "        out = m(x)[0]",
                "        if dev.type == 'cuda': torch.cuda.synchronize(dev)",
                "        infer_ms_list.append(round((time.perf_counter() - t0) * 1000.0, 2))",
                "        probs = torch.softmax(out, dim=-1)",
                "        vals, idxs = torch.topk(probs, k=top_k)",
                "        logits_list.append(out.detach().cpu().tolist())",
                "        top_idxs.append(idxs.detach().cpu().tolist())",
                "        top_probs.append([round(float(v), 4) for v in vals.detach().cpu().tolist()])",
                "peak_vram_mb = round((torch.cuda.max_memory_allocated(dev) / (1024 ** 2)) if dev.type == 'cuda' else 0.0, 2)",
                "print(json.dumps({'device': str(dev), 'load_ms': load_ms, 'peak_vram_mb': peak_vram_mb, 'infer_ms_per_clip': infer_ms_list, 'logits': logits_list, 'top_indices': top_idxs, 'top_probs': top_probs}))",
            ]
        )
        req = json.dumps(
            {
                "cfg": str(self.config_path),
                "ckpt": str(self.checkpoint_path),
                "clips": [clip.tolist() for clip in clips_ctv],
                "top_k": top_k,
            }
        )
        res = subprocess.run(
            [str(self.python_exe), "-c", script],
            input=req,
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(res.stdout.strip().splitlines()[-1])
