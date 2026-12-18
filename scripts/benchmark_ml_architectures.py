"""Hardware benchmark comparing Transformer, BiGRU, and BiLSTM on synthetic tensors (no fake accuracy)."""

from __future__ import annotations

import json
import time

import torch
import torch.nn as nn
import torch.nn.functional as F

from cedalion.ml.models import ModelConfig, build_model


def benchmark_arch(arch: str, device: torch.device, batch_size: int = 16, seq_len: int = 150) -> dict[str, object]:
    cfg = ModelConfig(arch=arch, num_classes=265, d_model=256, nhead=4, num_layers=4, dim_feedforward=512, temporal_subsample=2)
    model = build_model(cfg).to(device)
    params = sum(p.numel() for p in model.parameters())

    x = torch.randn(batch_size, seq_len, cfg.input_dim, device=device)
    lengths = torch.full((batch_size,), seq_len, dtype=torch.long, device=device)
    flat_targets = torch.randint(2, 265, (batch_size * 4,), dtype=torch.long)
    target_lengths = torch.full((batch_size,), 4, dtype=torch.long)
    ctc_fn = nn.CTCLoss(blank=0, zero_infinity=True)

    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
        torch.cuda.synchronize(device)

    # Warmup + measure train step (FP16 AMP on CUDA)
    model.train()
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4)
    amp = device.type == "cuda"
    for _ in range(2):
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", enabled=amp):
            out = model(x, lengths)
            lp = F.log_softmax(out["ctc_logits"].float(), dim=-1).transpose(0, 1)
            loss = ctc_fn(lp, flat_targets, out["out_lengths"].cpu(), target_lengths)
        loss.backward()
        opt.step()

    if device.type == "cuda":
        torch.cuda.synchronize(device)
    t0 = time.perf_counter()
    iters = 10
    for _ in range(iters):
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", enabled=amp):
            out = model(x, lengths)
            lp = F.log_softmax(out["ctc_logits"].float(), dim=-1).transpose(0, 1)
            loss = ctc_fn(lp, flat_targets, out["out_lengths"].cpu(), target_lengths)
        loss.backward()
        opt.step()
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    train_ms = (time.perf_counter() - t0) * 1000.0 / iters
    peak_vram_mb = (torch.cuda.max_memory_allocated(device) / (1024**2)) if device.type == "cuda" else 0.0

    # Single-utterance inference latency (B=1, T=150 = 6s clip at 25fps)
    model.eval()
    x1 = torch.randn(1, seq_len, cfg.input_dim, device=device)
    l1 = torch.tensor([seq_len], dtype=torch.long, device=device)
    with torch.no_grad():
        for _ in range(5):
            _ = model(x1, l1)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        t1 = time.perf_counter()
        for _ in range(30):
            _ = model(x1, l1)
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        infer_ms = (time.perf_counter() - t1) * 1000.0 / 30.0

    return {
        "arch": arch,
        "parameters": params,
        "train_step_ms_b16_t150": round(train_ms, 2),
        "infer_ms_b1_t150": round(infer_ms, 2),
        "peak_vram_mb": round(peak_vram_mb, 2),
    }


def main() -> int:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    results = [benchmark_arch(a, device) for a in ("transformer", "bigru", "bilstm")]
    print(json.dumps({"device": str(device), "note": "Synthetic tensor hardware benchmark only", "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
