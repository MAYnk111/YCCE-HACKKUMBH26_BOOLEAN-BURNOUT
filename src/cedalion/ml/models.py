"""PyTorch temporal architectures for isolated and continuous ISL recognition."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Literal

import torch
import torch.nn as nn

from cedalion.vision.constants import UNIFIED_FEAT_DIM


@dataclass
class ModelConfig:
    arch: Literal["transformer", "bigru", "bilstm"] = "transformer"
    input_dim: int = UNIFIED_FEAT_DIM  # 654
    num_classes: int = 265  # includes <BLANK>=0 and <UNK>=1
    d_model: int = 256
    nhead: int = 4
    num_layers: int = 4
    dim_feedforward: int = 512
    dropout: float = 0.2
    temporal_subsample: int = 2  # 1 or 2 via Conv1d frontend

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "ModelConfig":
        return cls(**data)


class SinusoidalPositionalEncoding(nn.Module):
    """Standard sinusoidal positional encoding for variable-length temporal sequences."""

    def __init__(self, d_model: int, max_len: int = 2048) -> None:
        super().__init__()
        pe = torch.zeros(max_len, d_model, dtype=torch.float32)
        position = torch.arange(0, max_len, dtype=torch.float32).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2, dtype=torch.float32) * (-math.log(10000.0) / d_model))
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        self.register_buffer("pe", pe.unsqueeze(0), persistent=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        seq_len = x.size(1)
        if seq_len > self.pe.size(1):
            raise ValueError(
                f"Sequence length {seq_len} exceeds SinusoidalPositionalEncoding max_len={self.pe.size(1)}."
            )
        return x + self.pe[:, :seq_len]


class TemporalConvFrontend(nn.Module):
    """Projects 654-dim landmark features and optionally subsamples temporally by 2x."""

    def __init__(self, input_dim: int, d_model: int, dropout: float, subsample: int = 2) -> None:
        super().__init__()
        self.subsample = subsample
        self.proj = nn.Sequential(
            nn.Linear(input_dim, d_model),
            nn.LayerNorm(d_model),
            nn.GELU(),
            nn.Dropout(dropout),
        )
        stride = 2 if subsample == 2 else 1
        self.conv = nn.Sequential(
            nn.Conv1d(d_model, d_model, kernel_size=3, stride=stride, padding=1),
            nn.GELU(),
            nn.Conv1d(d_model, d_model, kernel_size=3, stride=1, padding=1),
            nn.GELU(),
        )
        self.norm = nn.LayerNorm(d_model)

    def forward(
        self,
        x: torch.Tensor,
        lengths: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        # x: (B, T, input_dim)
        clamped_lengths = lengths.clamp(min=1, max=max(1, x.size(1)))
        h = self.proj(x)
        h = self.conv(h.transpose(1, 2)).transpose(1, 2)
        h = self.norm(h)
        if self.subsample == 2:
            out_lengths = torch.div(clamped_lengths + 1, 2, rounding_mode="floor").clamp(min=1, max=h.size(1))
        else:
            out_lengths = clamped_lengths.clamp(min=1, max=h.size(1))
        t_out = h.size(1)
        arange = torch.arange(t_out, device=h.device).unsqueeze(0)
        out_mask = arange < out_lengths.unsqueeze(1)  # True = valid
        return h, out_lengths, out_mask


class _DualHeadMixin(nn.Module):
    """Provides shared CTC frame logits and masked attention-pooled isolated logits."""

    def _init_heads(self, feat_dim: int, num_classes: int, dropout: float) -> None:
        self.ctc_head = nn.Linear(feat_dim, num_classes)
        self.pool_attn = nn.Linear(feat_dim, 1)
        self.isolated_head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(feat_dim, num_classes),
        )

    def _compute_heads(
        self,
        encoded: torch.Tensor,
        out_mask: torch.Tensor,
    ) -> dict[str, torch.Tensor]:
        # encoded: (B, T_out, D), out_mask: (B, T_out) True=valid
        ctc_logits = self.ctc_head(encoded)  # (B, T_out, V)

        attn_scores = self.pool_attn(encoded).squeeze(-1)  # (B, T_out)
        attn_scores = attn_scores.masked_fill(~out_mask, torch.finfo(attn_scores.dtype).min)
        attn_weights = torch.softmax(attn_scores, dim=-1).unsqueeze(-1)
        pooled = torch.sum(encoded * attn_weights, dim=1)  # (B, D)
        isolated_logits = self.isolated_head(pooled)  # (B, V)
        return {
            "ctc_logits": ctc_logits,
            "isolated_logits": isolated_logits,
        }


class CedalionCTCTransformer(_DualHeadMixin):
    """Shared Cedalion CTC-Transformer supporting isolated signs and continuous CTC sequences."""

    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.config = config
        self.frontend = TemporalConvFrontend(
            config.input_dim, config.d_model, config.dropout, subsample=config.temporal_subsample
        )
        self.pos_enc = SinusoidalPositionalEncoding(config.d_model)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=config.d_model,
            nhead=config.nhead,
            dim_feedforward=config.dim_feedforward,
            dropout=config.dropout,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=config.num_layers)
        self._init_heads(config.d_model, config.num_classes, config.dropout)

    def forward(self, x: torch.Tensor, lengths: torch.Tensor) -> dict[str, torch.Tensor]:
        h, out_lengths, out_mask = self.frontend(x, lengths)
        h = self.pos_enc(h)
        encoded = self.encoder(h, src_key_padding_mask=~out_mask)
        out = self._compute_heads(encoded, out_mask)
        out["out_lengths"] = out_lengths
        out["out_mask"] = out_mask
        return out


class TCNBiGRURecognizer(_DualHeadMixin):
    """Temporal Conv + Bidirectional GRU baseline for sequence comparison."""

    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.config = config
        self.frontend = TemporalConvFrontend(
            config.input_dim, config.d_model, config.dropout, subsample=config.temporal_subsample
        )
        hidden = config.d_model // 2
        self.rnn = nn.GRU(
            input_size=config.d_model,
            hidden_size=hidden,
            num_layers=max(1, config.num_layers // 2),
            batch_first=True,
            bidirectional=True,
            dropout=config.dropout if config.num_layers >= 4 else 0.0,
        )
        self.norm = nn.LayerNorm(hidden * 2)
        self._init_heads(hidden * 2, config.num_classes, config.dropout)

    def forward(self, x: torch.Tensor, lengths: torch.Tensor) -> dict[str, torch.Tensor]:
        h, out_lengths, out_mask = self.frontend(x, lengths)
        packed = nn.utils.rnn.pack_padded_sequence(
            h, out_lengths.cpu(), batch_first=True, enforce_sorted=False
        )
        packed_out, _ = self.rnn(packed)
        encoded, _ = nn.utils.rnn.pad_packed_sequence(
            packed_out, batch_first=True, total_length=h.size(1)
        )
        encoded = self.norm(encoded)
        out = self._compute_heads(encoded, out_mask)
        out["out_lengths"] = out_lengths
        out["out_mask"] = out_mask
        return out


class BiLSTMRecognizer(_DualHeadMixin):
    """Stacked Bidirectional LSTM baseline for sequence comparison."""

    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.config = config
        self.frontend = TemporalConvFrontend(
            config.input_dim, config.d_model, config.dropout, subsample=config.temporal_subsample
        )
        hidden = config.d_model // 2
        self.rnn = nn.LSTM(
            input_size=config.d_model,
            hidden_size=hidden,
            num_layers=max(1, config.num_layers // 2),
            batch_first=True,
            bidirectional=True,
            dropout=config.dropout if config.num_layers >= 4 else 0.0,
        )
        self.norm = nn.LayerNorm(hidden * 2)
        self._init_heads(hidden * 2, config.num_classes, config.dropout)

    def forward(self, x: torch.Tensor, lengths: torch.Tensor) -> dict[str, torch.Tensor]:
        h, out_lengths, out_mask = self.frontend(x, lengths)
        packed = nn.utils.rnn.pack_padded_sequence(
            h, out_lengths.cpu(), batch_first=True, enforce_sorted=False
        )
        packed_out, _ = self.rnn(packed)
        encoded, _ = nn.utils.rnn.pad_packed_sequence(
            packed_out, batch_first=True, total_length=h.size(1)
        )
        encoded = self.norm(encoded)
        out = self._compute_heads(encoded, out_mask)
        out["out_lengths"] = out_lengths
        out["out_mask"] = out_mask
        return out


def build_model(config: ModelConfig) -> nn.Module:
    """Instantiate the requested temporal ISL architecture."""
    if config.arch == "transformer":
        return CedalionCTCTransformer(config)
    if config.arch == "bigru":
        return TCNBiGRURecognizer(config)
    if config.arch == "bilstm":
        return BiLSTMRecognizer(config)
    raise ValueError(f"Unsupported architecture: {config.arch}")
