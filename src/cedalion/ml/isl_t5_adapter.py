"""Experimental iSign T5-Small Motion (PoseT5) subprocess runner and landmark adapter."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cedalion.schemas.sign_recognition import LandmarkFrame

DEFAULT_ISL_T5_PYTHON = Path(r"C:\Users\ADMIN\cedalion_data\.venv_isl_t5\Scripts\python.exe")
DEFAULT_ISL_T5_MODEL_DIR = Path(r"C:\Users\ADMIN\cedalion_data\models\isl_t5\t5-small-motion")
DEFAULT_ISL_T5_INFERENCE_DIR = Path(r"C:\Users\ADMIN\cedalion_data\models\isl_t5\inference")


@dataclass(frozen=True)
class ISLT5TranslationResult:
    generated_english: str
    experimental: bool = True
    model_name: str = "t5-small-motion"
    num_frames: int = 0
    error: str | None = None


def frames_to_isl_t5_600(frames: list[LandmarkFrame], max_frames: int = 256) -> np.ndarray:
    """Convert raw MediaPipe LandmarkFrames into (T, 600) PoseT5 motion features.

    Constructed from raw pose (33), left_hand (21), right_hand (21), and
    face_nonmanual (40) xy coordinates (115 landmarks), placed into the 150-slot
    (300-dim) pose vector + 300-dim frame-to-frame motion deltas = 600 dims.
    Never reshapes Cedalion's (T, 654) feature tensor.
    """
    if not frames:
        return np.zeros((0, 600), dtype=np.float32)

    clipped = frames[:max_frames]
    t_len = len(clipped)
    pose_150 = np.zeros((t_len, 150, 2), dtype=np.float32)
    for t, fr in enumerate(clipped):
        pts: list[tuple[float, float]] = []
        for group in (fr.pose[:33], fr.left_hand[:21], fr.right_hand[:21], getattr(fr, "face", [])[:40]):
            for p in group:
                pts.append((float(p.x), float(p.y)))
        n = min(len(pts), 150)
        if n > 0:
            pose_150[t, :n, :] = np.asarray(pts[:n], dtype=np.float32)

    flat = pose_150.reshape(t_len, 300)
    vel = np.zeros_like(flat)
    if t_len > 1:
        vel[1:] = flat[1:] - flat[:-1]
    return np.concatenate([flat, vel], axis=-1).astype(np.float32)


class ISLT5SubprocessRunner:
    """Runs experimental PoseT5 (t5-small-motion) inference in isolated .venv_isl_t5."""

    def __init__(
        self,
        python_exe: Path = DEFAULT_ISL_T5_PYTHON,
        model_dir: Path = DEFAULT_ISL_T5_MODEL_DIR,
        inference_dir: Path = DEFAULT_ISL_T5_INFERENCE_DIR,
    ) -> None:
        self.python_exe = python_exe
        self.model_dir = model_dir
        self.inference_dir = inference_dir

    @property
    def is_available(self) -> bool:
        return (
            self.python_exe.is_file()
            and (self.model_dir / "pose_encoder.pt").is_file()
            and (self.model_dir / "t5" / "model.safetensors").is_file()
            and (self.inference_dir / "model.py").is_file()
        )

    def translate_frames(self, frames: list[LandmarkFrame]) -> ISLT5TranslationResult:
        if not frames:
            return ISLT5TranslationResult(generated_english="", num_frames=0, error="No landmark frames provided.")
        if not self.is_available:
            return ISLT5TranslationResult(
                generated_english="",
                num_frames=len(frames),
                error="Experimental iSign T5 model or .venv_isl_t5 is not available.",
            )

        feats = frames_to_isl_t5_600(frames)
        payload = {
            "model_dir": str(self.model_dir),
            "inference_dir": str(self.inference_dir),
            "features": feats.tolist(),
        }
        script = "\n".join(
            [
                "import json, sys, torch",
                "payload = json.loads(sys.stdin.read())",
                "sys.path.insert(0, payload['inference_dir'])",
                "from transformers import T5Tokenizer",
                "from model import PoseT5",
                "device = 'cuda' if torch.cuda.is_available() else 'cpu'",
                "m = PoseT5(payload['model_dir'] + '/t5', 600)",
                "m.load_pretrained(payload['model_dir'])",
                "m = m.to(device).eval()",
                "tok = T5Tokenizer.from_pretrained('google/t5-v1_1-small')",
                "x = torch.tensor(payload['features'], dtype=torch.float32, device=device).unsqueeze(0)",
                "lengths = torch.tensor([x.shape[1]], dtype=torch.long, device=device)",
                "with torch.no_grad():",
                "    ids = m.generate(x, lengths, max_length=32, num_beams=2)",
                "print(json.dumps({'text': tok.decode(ids[0], skip_special_tokens=True)}))",
            ]
        )
        try:
            proc = subprocess.run(
                [str(self.python_exe), "-c", script],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                timeout=60,
                check=True,
            )
            data = json.loads(proc.stdout.strip().splitlines()[-1])
            return ISLT5TranslationResult(
                generated_english=str(data.get("text", "")).strip(),
                experimental=True,
                num_frames=feats.shape[0],
            )
        except Exception as exc:  # noqa: BLE001
            return ISLT5TranslationResult(
                generated_english="",
                experimental=True,
                num_frames=feats.shape[0],
                error=f"Experimental T5 inference failed: {exc}",
            )
