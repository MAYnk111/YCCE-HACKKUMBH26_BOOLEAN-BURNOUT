"""Phase 4A Evaluation: Compare CedalionCTCTransformer vs official OpenHands INCLUDE checkpoints."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pandas as pd
import torch

from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.openhands_adapter import load_openhands_include_glosses


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    oh_venv_py = data_dir / ".venv_openhands" / "Scripts" / "python.exe"
    oh_models_dir = data_dir / "models" / "openhands"
    train_csv = oh_models_dir / "include_metadata" / "Train_Test_Split" / "train_include.csv"
    test_csv = oh_models_dir / "include_metadata" / "Train_Test_Split" / "test_include.csv"

    # 1. Inspect available real labelled INCLUDE test videos on disk
    test_df = pd.read_csv(test_csv) if test_csv.is_file() else pd.DataFrame()
    videos_dir = data_dir / "include" / "videos"
    available_real_videos = [
        str(videos_dir / fp)
        for fp in test_df.get("FilePath", [])
        if (videos_dir / fp).is_file()
    ]

    gloss_count = len(load_openhands_include_glosses(train_csv)) if train_csv.is_file() else 0

    # 2. Measure CedalionCTCTransformer hardware specs on this host
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    t_load0 = time.perf_counter()
    ced_cfg = ModelConfig(arch="transformer", num_classes=265, d_model=256, nhead=4, num_layers=4, dim_feedforward=512)
    ced_model = build_model(ced_cfg).to(device).eval()
    ced_load_ms = round((time.perf_counter() - t_load0) * 1000.0, 2)
    ced_params = sum(p.numel() for p in ced_model.parameters())

    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    x_ced = torch.randn(1, 120, 654, device=device)
    l_ced = torch.tensor([120], dtype=torch.long, device=device)
    with torch.no_grad():
        for _ in range(5):
            _ = ced_model(x_ced, l_ced)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        t0 = time.perf_counter()
        for _ in range(30):
            _ = ced_model(x_ced, l_ced)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        ced_infer_ms = round((time.perf_counter() - t0) * 1000.0 / 30.0, 2)
    ced_vram_mb = round((torch.cuda.max_memory_allocated(device) / (1024**2)) if device.type == "cuda" else 0.0, 2)

    # 3. Measure OpenHands include_slgcn & include_bert hardware specs via .venv_openhands
    oh_results: dict[str, object] = {}
    if oh_venv_py.is_file():
        probe_code = "\n".join(
            [
                "import json, time, torch, omegaconf",
                "from openhands.models.loader import get_model",
                "dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')",
                "out = {}",
                r"cfg = omegaconf.OmegaConf.load(r'C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\config.yaml')",
                "t0 = time.perf_counter()",
                r"ckpt = torch.load(r'C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt', map_location='cpu', weights_only=False)",
                "sd = {k.replace('model.', '', 1): v for k, v in ckpt['state_dict'].items() if k.startswith('model.')}",
                "m = get_model(cfg.model, in_channels=2, num_class=263)",
                "m.load_state_dict(sd, strict=False)",
                "m.to(dev).eval()",
                "load_ms = round((time.perf_counter() - t0) * 1000, 1)",
                "params = sum(p.numel() for p in m.parameters())",
                "x = torch.randn(1, 2, 120, 27, device=dev)",
                "torch.cuda.reset_peak_memory_stats(dev)",
                "with torch.no_grad():",
                "    for _ in range(5):",
                "        m(x)",
                "    torch.cuda.synchronize(dev)",
                "    t1 = time.perf_counter()",
                "    for _ in range(30):",
                "        m(x)",
                "    torch.cuda.synchronize(dev)",
                "    inf_ms = round((time.perf_counter() - t1) * 1000 / 30, 2)",
                "out['include_slgcn'] = {'params': params, 'load_ms': load_ms, 'infer_ms_t120': inf_ms, 'peak_vram_mb': round(torch.cuda.max_memory_allocated(dev) / 1024**2, 2)}",
                r"cfg_b = omegaconf.OmegaConf.load(r'C:\Users\ADMIN\cedalion_data\models\openhands\include_bert\include\bert\config.yaml')",
                "t0 = time.perf_counter()",
                r"ckpt_b = torch.load(r'C:\Users\ADMIN\cedalion_data\models\openhands\include_bert\include\bert\epoch=328-step=18094.ckpt', map_location='cpu', weights_only=False)",
                "sd_b = {k.replace('model.', '', 1): v for k, v in ckpt_b['state_dict'].items() if k.startswith('model.')}",
                "mb = get_model(cfg_b.model, in_channels=2, num_class=263)",
                "mb.load_state_dict(sd_b, strict=False)",
                "out['include_bert'] = {'params': sum(p.numel() for p in mb.parameters()), 'load_ms': round((time.perf_counter() - t0) * 1000, 1), 'forward_status': 'incompatible_with_transformers_5_x_bert_layer'}",
                "print(json.dumps(out))",
            ]
        )
        proc = subprocess.run([str(oh_venv_py), "-c", probe_code], capture_output=True, text=True, check=True)
        oh_results = json.loads(proc.stdout.strip().splitlines()[-1])

    report = {
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "gpu_vram_mb": round(torch.cuda.get_device_properties(0).total_memory / (1024**2), 1) if torch.cuda.is_available() else 0.0,
        "include_classes_in_metadata": gloss_count,
        "real_labelled_test_videos_on_disk": len(available_real_videos),
        "real_accuracy_status": (
            "ready"
            if len(available_real_videos) >= 10
            else "blocked_no_real_test_videos_on_disk_zenodo_4010759_not_downloaded"
        ),
        "hardware_comparison_t120": {
            "cedalion_ctc_transformer": {
                "params": ced_params,
                "load_ms": ced_load_ms,
                "infer_ms_t120": ced_infer_ms,
                "peak_vram_mb": ced_vram_mb,
                "supports_continuous_ctc": True,
                "supports_face_nonmanual": True,
            },
            **oh_results,
        },
        "next_action_to_unlock_accuracy": (
            "Download at least one INCLUDE category zip (e.g. `python scripts/download_include.py --categories Electronics --extract`) "
            "and run `python scripts/extract_landmarks.py --dataset include` before computing Top-1/Top-3/F1."
        ),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
