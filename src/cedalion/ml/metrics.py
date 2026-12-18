"""Evaluation metrics for isolated ISL classification and continuous CTC gloss recognition."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support


def compute_isolated_metrics(
    y_true: list[int] | np.ndarray,
    logits: np.ndarray,
    *,
    num_classes: int | None = None,
) -> dict[str, object]:
    """Compute Top-1, Top-3, macro Precision/Recall/F1, and Confusion Matrix."""
    targets = np.asarray(y_true, dtype=np.int64)
    if len(targets) == 0:
        return {
            "num_samples": 0,
            "top1_accuracy": 0.0,
            "top3_accuracy": 0.0,
            "macro_precision": 0.0,
            "macro_recall": 0.0,
            "macro_f1": 0.0,
            "confusion_matrix": [],
        }

    preds_top1 = np.argmax(logits, axis=-1)
    top1 = float(np.mean(preds_top1 == targets))

    k = min(3, logits.shape[-1])
    top3_idx = np.argsort(logits, axis=-1)[:, -k:]
    top3 = float(np.mean([t in row for t, row in zip(targets, top3_idx)]))

    labels = list(range(num_classes)) if num_classes is not None else sorted(set(targets.tolist()) | set(preds_top1.tolist()))
    prec, rec, f1, _ = precision_recall_fscore_support(
        targets, preds_top1, labels=labels, average="macro", zero_division=0
    )
    cm = confusion_matrix(targets, preds_top1, labels=labels)
    return {
        "num_samples": int(len(targets)),
        "top1_accuracy": round(top1, 4),
        "top3_accuracy": round(top3, 4),
        "macro_precision": round(float(prec), 4),
        "macro_recall": round(float(rec), 4),
        "macro_f1": round(float(f1), 4),
        "confusion_matrix": cm.tolist(),
    }


def compute_subset_classification_report(
    y_true: list[int] | np.ndarray,
    logits: np.ndarray,
    class_names: list[str] | dict[int, str],
) -> dict[str, object]:
    """Compute Top-1/3, macro/weighted P/R/F1 over true classes, per-class metrics, and compact confusion matrix."""
    targets = np.asarray(y_true, dtype=np.int64)
    if len(targets) == 0:
        return {
            "num_samples": 0,
            "top1_accuracy": 0.0,
            "top3_accuracy": 0.0,
            "macro_precision": 0.0,
            "macro_recall": 0.0,
            "macro_f1": 0.0,
            "weighted_precision": 0.0,
            "weighted_recall": 0.0,
            "weighted_f1": 0.0,
            "per_class": {},
            "confusion_labels": [],
            "confusion_matrix": [],
        }

    preds_top1 = np.argmax(logits, axis=-1)
    top1 = float(np.mean(preds_top1 == targets))
    k = min(3, logits.shape[-1])
    top3_idx = np.argsort(logits, axis=-1)[:, -k:]
    top3 = float(np.mean([t in row for t, row in zip(targets, top3_idx)]))

    true_labels = sorted(set(targets.tolist()))
    p_cls, r_cls, f_cls, sup_cls = precision_recall_fscore_support(
        targets, preds_top1, labels=true_labels, average=None, zero_division=0
    )
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        targets, preds_top1, labels=true_labels, average="macro", zero_division=0
    )
    w_p, w_r, w_f1, _ = precision_recall_fscore_support(
        targets, preds_top1, labels=true_labels, average="weighted", zero_division=0
    )

    def _name(cid: int) -> str:
        if isinstance(class_names, dict):
            return class_names.get(cid, str(cid))
        return class_names[cid] if 0 <= cid < len(class_names) else str(cid)

    per_class = {
        _name(cid): {
            "class_id": int(cid),
            "support": int(s),
            "precision": round(float(p), 4),
            "recall": round(float(r), 4),
            "f1": round(float(f), 4),
        }
        for cid, p, r, f, s in zip(true_labels, p_cls, r_cls, f_cls, sup_cls)
    }

    cm_ids = sorted(set(targets.tolist()) | set(preds_top1.tolist()))
    cm = confusion_matrix(targets, preds_top1, labels=cm_ids)
    return {
        "num_samples": int(len(targets)),
        "num_evaluated_classes": len(true_labels),
        "top1_accuracy": round(top1, 4),
        "top3_accuracy": round(top3, 4),
        "macro_precision": round(float(macro_p), 4),
        "macro_recall": round(float(macro_r), 4),
        "macro_f1": round(float(macro_f1), 4),
        "weighted_precision": round(float(w_p), 4),
        "weighted_recall": round(float(w_r), 4),
        "weighted_f1": round(float(w_f1), 4),
        "per_class": per_class,
        "confusion_labels": [_name(cid) for cid in cm_ids],
        "confusion_matrix": cm.tolist(),
    }


def align_gloss_sequence(ref: list[str], hyp: list[str]) -> tuple[int, int, int, int, list[tuple[str, str | None, str | None]]]:
    """Compute Levenshtein alignment (edits, subs, dels, ins, [(op, ref_tok, hyp_tok)])."""
    n, m = len(ref), len(hyp)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    op = [[""] * (m + 1) for _ in range(n + 1)]

    for i in range(1, n + 1):
        dp[i][0] = i
        op[i][0] = "D"
    for j in range(1, m + 1):
        dp[0][j] = j
        op[0][j] = "I"

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ref[i - 1] == hyp[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
                op[i][j] = "M"
            else:
                sub = dp[i - 1][j - 1] + 1
                dele = dp[i - 1][j] + 1
                ins = dp[i][j - 1] + 1
                best = min(sub, dele, ins)
                dp[i][j] = best
                op[i][j] = "S" if best == sub else ("D" if best == dele else "I")

    i, j = n, m
    subs = dels = ins_c = 0
    alignment: list[tuple[str, str | None, str | None]] = []
    while i > 0 or j > 0:
        cur = op[i][j]
        if cur == "M":
            alignment.append(("M", ref[i - 1], hyp[j - 1]))
            i -= 1
            j -= 1
        elif cur == "S":
            alignment.append(("S", ref[i - 1], hyp[j - 1]))
            subs += 1
            i -= 1
            j -= 1
        elif cur == "D":
            alignment.append(("D", ref[i - 1], None))
            dels += 1
            i -= 1
        else:
            alignment.append(("I", None, hyp[j - 1]))
            ins_c += 1
            j -= 1
    alignment.reverse()
    return dp[n][m], subs, dels, ins_c, alignment


def levenshtein_distance(ref: list[str], hyp: list[str]) -> tuple[int, int, int, int]:
    """Compute (edits, substitutions, deletions, insertions) between two gloss sequences."""
    edits, subs, dels, ins_c, _ = align_gloss_sequence(ref, hyp)
    return edits, subs, dels, ins_c


def compute_gloss_error_rate(
    references: list[list[str]],
    hypotheses: list[list[str]],
) -> dict[str, object]:
    """Compute corpus-level Gloss Error Rate (GER / token error rate) and sequence error rate."""
    if len(references) != len(hypotheses):
        raise ValueError("references and hypotheses must have equal length.")
    if not references:
        return {
            "num_sequences": 0,
            "ger": 0.0,
            "exact_match": 0.0,
            "sequence_error_rate": 0.0,
            "substitutions": 0,
            "deletions": 0,
            "insertions": 0,
            "total_ref_glosses": 0,
        }

    total_edits = 0
    total_ref_len = 0
    total_sub = total_del = total_ins = 0
    exact = 0

    for ref, hyp in zip(references, hypotheses):
        if ref == hyp:
            exact += 1
        edits, s, d, ins_c = levenshtein_distance(ref, hyp)
        total_edits += edits
        total_sub += s
        total_del += d
        total_ins += ins_c
        total_ref_len += max(len(ref), 1)

    exact_match = round(exact / len(references), 4)
    return {
        "num_sequences": len(references),
        "ger": round(total_edits / total_ref_len, 4),
        "exact_match": exact_match,
        "sequence_error_rate": round(1.0 - exact_match, 4),
        "substitutions": total_sub,
        "deletions": total_del,
        "insertions": total_ins,
        "total_ref_glosses": total_ref_len,
    }


def compute_ctc_per_gloss_metrics(
    references: list[list[str]],
    hypotheses: list[list[str]],
) -> dict[str, object]:
    """Compute aligned token-level precision, recall, F1, and error counts per reference gloss."""
    if len(references) != len(hypotheses):
        raise ValueError("references and hypotheses must have equal length.")
    if not references:
        return {
            "evaluated_gloss_count": 0,
            "macro_precision": 0.0,
            "macro_recall": 0.0,
            "macro_f1": 0.0,
            "per_gloss": {},
        }

    stats: dict[str, dict[str, int]] = {}

    def _entry(tok: str) -> dict[str, int]:
        return stats.setdefault(
            tok,
            {"support": 0, "predicted": 0, "matched": 0, "substitutions": 0, "deletions": 0, "insertions": 0},
        )

    for ref, hyp in zip(references, hypotheses):
        _, _, _, _, aligned = align_gloss_sequence(ref, hyp)
        for op_code, r_tok, h_tok in aligned:
            if op_code == "M" and r_tok is not None:
                e = _entry(r_tok)
                e["support"] += 1
                e["predicted"] += 1
                e["matched"] += 1
            elif op_code == "S":
                if r_tok is not None:
                    er = _entry(r_tok)
                    er["support"] += 1
                    er["substitutions"] += 1
                if h_tok is not None:
                    _entry(h_tok)["predicted"] += 1
            elif op_code == "D" and r_tok is not None:
                er = _entry(r_tok)
                er["support"] += 1
                er["deletions"] += 1
            elif op_code == "I" and h_tok is not None:
                eh = _entry(h_tok)
                eh["predicted"] += 1
                eh["insertions"] += 1

    per_gloss: dict[str, dict[str, object]] = {}
    precs: list[float] = []
    recs: list[float] = []
    f1s: list[float] = []
    for gloss in sorted(k for k, v in stats.items() if v["support"] > 0):
        v = stats[gloss]
        sup = v["support"]
        pred = v["predicted"]
        tp = v["matched"]
        p = (tp / pred) if pred > 0 else 0.0
        r = tp / sup
        f1 = (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0
        per_gloss[gloss] = {
            **v,
            "precision": round(p, 4),
            "recall": round(r, 4),
            "f1": round(f1, 4),
        }
        precs.append(p)
        recs.append(r)
        f1s.append(f1)

    return {
        "evaluated_gloss_count": len(per_gloss),
        "macro_precision": round(float(np.mean(precs)), 4) if precs else 0.0,
        "macro_recall": round(float(np.mean(recs)), 4) if recs else 0.0,
        "macro_f1": round(float(np.mean(f1s)), 4) if f1s else 0.0,
        "per_gloss": per_gloss,
    }
