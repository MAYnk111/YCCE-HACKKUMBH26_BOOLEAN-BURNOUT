"""Evaluate Phase 5 SOV clinical reconstruction on the 15 held-out clinical phrases."""

from __future__ import annotations

import json
from pathlib import Path

from cedalion.core.config import Settings
from cedalion.data.loaders import load_clinical_eval_manifest
from cedalion.language.gloss_reconstructor import GlossReconstructor, verify_clinical_fidelity
from cedalion.language.sov_parser import parse_sov_clinical_frame
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.sign_recognition import GlossToken


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    manifest = repo_root / "data" / "clinical_eval" / "phrases_manifest.json"
    phrases = load_clinical_eval_manifest(manifest)

    guard = ClinicalSafetyGuard(Settings(env="test"))
    reconstructor = GlossReconstructor(safety_guard=guard, use_llm=False)

    results: list[dict[str, object]] = []
    fidelity_passed = 0
    transition_passed = 0
    low_conf_flagged = 0

    for p in phrases:
        # 1. Clean gloss sequence + expected non-manual cues
        res = reconstructor.reconstruct_clinical(
            p.isl_gloss_sequence,
            non_manual_cues=p.expected_non_manual_cues,
            utterance_confidence=0.90,
        )
        frame = parse_sov_clinical_frame(p.isl_gloss_sequence, non_manual_cues=p.expected_non_manual_cues)
        ok, issues = verify_clinical_fidelity(res.clinical_english, frame)
        if ok:
            fidelity_passed += 1

        # 2. Transition noise robustness: inject a 40ms low-confidence transition artifact between sign 1 & 2
        noisy_tokens = [
            GlossToken(gloss=p.isl_gloss_sequence[0], start_ms=0, end_ms=350, confidence=0.91),
            GlossToken(gloss="WAIT", start_ms=360, end_ms=400, confidence=0.30),
        ]
        for idx, g in enumerate(p.isl_gloss_sequence[1:], start=1):
            noisy_tokens.append(
                GlossToken(gloss=g, start_ms=420 + idx * 400, end_ms=780 + idx * 400, confidence=0.90)
            )
        noisy_res = reconstructor.reconstruct_clinical(
            noisy_tokens,
            non_manual_cues=p.expected_non_manual_cues,
            utterance_confidence=0.90,
        )
        if [t.gloss for t in noisy_res.gloss_sequence] == p.isl_gloss_sequence:
            transition_passed += 1

        # 3. Low-confidence clarification check
        low_res = reconstructor.reconstruct_clinical(
            p.isl_gloss_sequence,
            non_manual_cues=p.expected_non_manual_cues,
            utterance_confidence=0.60,
        )
        if low_res.needs_confirmation and low_res.clarification_prompt:
            low_conf_flagged += 1

        results.append(
            {
                "phrase_id": p.phrase_id,
                "glosses": p.isl_gloss_sequence,
                "reference_english": p.clinical_english,
                "reconstructed_english": res.clinical_english,
                "fidelity_ok": ok,
                "fidelity_issues": issues,
                "transition_filtered_exact": [t.gloss for t in noisy_res.gloss_sequence] == p.isl_gloss_sequence,
                "low_conf_triggered_clarification": low_res.needs_confirmation,
            }
        )

    summary = {
        "total_phrases": len(phrases),
        "fidelity_preserved_count": fidelity_passed,
        "transition_noise_filtered_count": transition_passed,
        "low_conf_clarification_count": low_conf_flagged,
        "note": "Evaluated on manifest gloss sequences (0 signer video recordings collected yet).",
        "results": results,
    }
    print(json.dumps(summary, indent=2))
    return 0 if fidelity_passed == len(phrases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
