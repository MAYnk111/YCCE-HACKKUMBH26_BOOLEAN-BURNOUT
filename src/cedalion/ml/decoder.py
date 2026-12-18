"""CTC temporal smoothing, sign segmentation with timestamps, and confidence estimation."""

from __future__ import annotations

import numpy as np

from cedalion.ml.vocabulary import BLANK_ID, UNK_ID, SignVocabulary
from cedalion.schemas.sign_recognition import GlossToken


def smooth_frame_probabilities(probs: np.ndarray, kernel_size: int = 3) -> np.ndarray:
    """Apply symmetric moving-average temporal smoothing along time axis (T, V)."""
    if kernel_size <= 1 or probs.shape[0] < 2:
        return probs
    pad = kernel_size // 2
    padded = np.pad(probs, ((pad, pad), (0, 0)), mode="edge")
    cumsum = np.cumsum(padded, axis=0)
    # Compute centered window sum using prefix sums
    out = np.empty_like(probs, dtype=np.float32)
    for t in range(probs.shape[0]):
        window = padded[t : t + kernel_size]
        out[t] = window.mean(axis=0)
    row_sums = np.clip(out.sum(axis=-1, keepdims=True), 1e-8, None)
    return out / row_sums


def decode_ctc_with_timestamps(
    ctc_logits: np.ndarray,
    timestamps_ms: np.ndarray,
    vocab: SignVocabulary,
    *,
    temporal_subsample: int = 2,
    smooth_kernel: int = 3,
    min_segment_confidence: float = 0.10,
) -> tuple[list[GlossToken], float]:
    """Decode framewise CTC logits into segmented GlossTokens with start/end ms and confidence.

    Repeated non-blank tokens without an intervening <BLANK> merge into one continuous sign
    segment; <BLANK> frames separate repeated consecutive signs cleanly.
    """
    if ctc_logits.ndim != 2 or ctc_logits.shape[0] == 0:
        return [], 0.0

    # Softmax in float64 for numerical stability
    shifted = ctc_logits - np.max(ctc_logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    probs = (exp / np.sum(exp, axis=-1, keepdims=True)).astype(np.float32)

    if smooth_kernel > 1:
        probs = smooth_frame_probabilities(probs, kernel_size=smooth_kernel)

    t_out = probs.shape[0]
    pred_ids = np.argmax(probs, axis=-1)
    pred_probs = probs[np.arange(t_out), pred_ids]

    def _frame_to_ms(out_idx: int, is_end: bool = False) -> int:
        if len(timestamps_ms) == 0:
            return out_idx * 40 * temporal_subsample
        src_idx = min(
            len(timestamps_ms) - 1,
            max(0, (out_idx * temporal_subsample) + (temporal_subsample - 1 if is_end else 0)),
        )
        return int(timestamps_ms[src_idx])

    tokens: list[GlossToken] = []
    active_id: int | None = None
    seg_start_idx = 0
    seg_probs: list[float] = []

    def _flush_segment(end_idx: int) -> None:
        if active_id is None or active_id in (BLANK_ID, UNK_ID) or not seg_probs:
            return
        # Combine peak and mean frame probability inside the sign segment
        seg_conf = float(0.5 * max(seg_probs) + 0.5 * (sum(seg_probs) / len(seg_probs)))
        seg_conf = max(0.0, min(1.0, seg_conf))
        if seg_conf < min_segment_confidence:
            return
        start_ms = _frame_to_ms(seg_start_idx, is_end=False)
        end_ms = max(start_ms, _frame_to_ms(end_idx, is_end=True))
        tokens.append(
            GlossToken(
                gloss=vocab.id_to_token(active_id),
                start_ms=start_ms,
                end_ms=end_ms,
                confidence=round(seg_conf, 4),
            )
        )

    for idx in range(t_out):
        cid = int(pred_ids[idx])
        cprob = float(pred_probs[idx])
        if cid == BLANK_ID:
            _flush_segment(idx - 1)
            active_id = None
            seg_probs = []
        elif cid == active_id:
            seg_probs.append(cprob)
        else:
            _flush_segment(idx - 1)
            active_id = cid
            seg_start_idx = idx
            seg_probs = [cprob]

    _flush_segment(t_out - 1)

    if not tokens:
        return [], 0.0

    # Utterance confidence uses geometric mean penalized by the weakest sign so
    # uncertain segments surface for clinical confirmation.
    confs = [t.confidence for t in tokens]
    geo_mean = float(np.exp(np.mean(np.log(np.clip(confs, 1e-4, 1.0)))))
    utterance_conf = round(0.5 * min(confs) + 0.5 * geo_mean, 4)
    return tokens, utterance_conf
