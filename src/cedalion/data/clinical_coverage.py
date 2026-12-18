"""Clinical vocabulary coverage auditor for Phase 4C.1 training readiness."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from cedalion.language.clinical_lexicon import CLINICAL_LEXICON, _GLOSS_ALIASES, canonicalize_gloss
from cedalion.language.text_to_isl import (
    _BODY_LOCATIONS,
    _DOSAGE_UNITS,
    _DURATION_UNITS,
    _NEGATION_TOKENS,
    _SUBJECT_TOKENS,
    _SYMPTOMS,
    _VERB_TOKENS,
    _WH_TOKENS,
)
from cedalion.ml.openhands_adapter import load_openhands_include_glosses, map_openhands_word_to_cedalion_gloss
from cedalion.signkit.registry import SignKitRegistry

# Explicit human-reviewed semantic equivalence table (INCLUDE raw match -> clinical validity)
_SEMANTIC_EQUIVALENCE_REVIEWS: dict[str, tuple[str, str]] = {
    "COLD": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/88.cold' encodes thermal cold (paired with hot/warm/cool), not clinical common cold/chills.",
    ),
    "HARD": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/26.hard' encodes tactile hardness (paired with soft), not respiratory/functional difficulty.",
    ),
    "HIGH": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/23.high' encodes spatial elevation (alias BIGLARGE=physical size), not clinical symptom severity ('severe').",
    ),
    "LOW": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/24.low' encodes spatial height (alias SMALLLITTLE=size), not mild symptom severity.",
    ),
    "FAST": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/86.fast' encodes physical speed (paired with slow), not clinical urgency ('urgently').",
    ),
    "SLOW": (
        "semantic_mismatch",
        "INCLUDE 'Adjectives/85.slow' encodes physical motion speed rather than clinical onset/taper semantics.",
    ),
    "GOOD": (
        "needs_clip_verification",
        "INCLUDE 'Adjectives/94.good' expresses general approval/quality; verify clinical comparative usage ('better').",
    ),
    "BAD": (
        "needs_clip_verification",
        "INCLUDE 'Adjectives/95.bad' expresses general quality; verify clinical comparative usage ('worse').",
    ),
    "PATIENT": (
        "needs_clip_verification",
        "INCLUDE 'Jobs/88.Patient' is categorized under Jobs alongside Doctor rather than People; verify visually whether clip signs hospital patient vs patience.",
    ),
}

_CLINICAL_CATEGORY_OVERRIDES: dict[str, str] = {
    "PAIN": "Pain and severity",
    "HURT": "Pain and severity",
    "HIGH": "Pain and severity",
    "LOW": "Pain and severity",
    "HARD": "Pain and severity",
    "FAST": "Emergency expressions",
    "HELP": "Emergency expressions",
    "CALL": "Emergency expressions",
    "HOSPITAL": "Emergency expressions",
    "DOCTOR": "Patient responses & Roles",
    "PATIENT": "Patient responses & Roles",
    "THANKYOU": "Patient responses & Roles",
    "PLEASE": "Patient responses & Roles",
    "TAKE": "Common clinical instructions",
    "MEDICINE": "Common clinical instructions",
    "TABLET": "Common clinical instructions",
    "WAIT": "Common clinical instructions",
    "FINISH": "Common clinical instructions",
    "FOOD": "Common clinical instructions",
    "WATER": "Common clinical instructions",
    "EAT": "Common clinical instructions",
    "DRINK": "Common clinical instructions",
    "REPORT": "Common clinical instructions",
    "TEST": "Common clinical instructions",
    "ONE": "Duration and time",
    "TWO": "Duration and time",
    "THREE": "Duration and time",
    "FOUR": "Duration and time",
    "FIVE": "Duration and time",
}


def categorize_clinical_gloss(gloss: str) -> str:
    """Map a canonical CLINICAL_LEXICON gloss into its target telehealth audit category."""
    if gloss in _CLINICAL_CATEGORY_OVERRIDES:
        return _CLINICAL_CATEGORY_OVERRIDES[gloss]
    entry = CLINICAL_LEXICON[gloss]
    role_map = {
        "SYMPTOM": "Symptoms",
        "BODY_LOCATION": "Body locations",
        "TIME": "Duration and time",
        "DURATION_UNIT": "Duration and time",
        "NUMBER": "Duration and time",
        "WH_WORD": "Medical questions",
        "NEGATION": "Negation",
        "SUBJECT": "Patient responses & Roles",
        "VERB": "Symptoms & Actions",
        "MODIFIER": "Pain and severity",
        "OBJECT": "Common clinical instructions",
        "ASPECT": "Common clinical instructions",
        "POLITE": "Patient responses & Roles",
    }
    return role_map.get(entry.role, "Patient responses & Roles")


def validate_clinical_sample_labels(
    samples: list[dict[str, object]],
    *,
    allowed_glosses: set[str] | None = None,
) -> list[str]:
    """Validate gloss_sequence lists against CLINICAL_LEXICON and return human-readable error strings."""
    valid = allowed_glosses or set(CLINICAL_LEXICON.keys())
    errors: list[str] = []
    for idx, sample in enumerate(samples):
        sid = str(sample.get("sample_id", f"sample_{idx}"))
        seq = sample.get("gloss_sequence")
        if not isinstance(seq, list) or len(seq) == 0:
            errors.append(f"{sid}: empty or missing gloss_sequence")
            continue
        for tok in seq:
            canon = canonicalize_gloss(str(tok))
            if canon not in valid:
                errors.append(f"{sid}: unmapped clinical gloss '{tok}' -> '{canon}'")
    return errors


def build_clinical_vocabulary_coverage(
    *,
    data_dir: Path,
    signkit_dir: Path,
    phrases_manifest_path: Path,
) -> dict[str, object]:
    """Generate a factual clinical vocabulary coverage report across INCLUDE, Sign Kit, and disk."""
    train_csv = data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "train_include.csv"
    test_csv = data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "test_include.csv"
    train50_csv = data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "train_include50.csv"

    train_df = pd.read_csv(train_csv) if train_csv.is_file() else pd.DataFrame()
    test_df = pd.read_csv(test_csv) if test_csv.is_file() else pd.DataFrame()
    train50_df = pd.read_csv(train50_csv) if train50_csv.is_file() else pd.DataFrame()
    include50_words = (
        {map_openhands_word_to_cedalion_gloss(w) for w in train50_df["Word"].astype(str)}
        if not train50_df.empty
        else set()
    )

    ordered_glosses = load_openhands_include_glosses(train_csv) if train_csv.is_file() else []
    word_cat = (
        {str(r["Word"]): str(r["Category"]) for _, r in train_df.iterrows()}
        if not train_df.empty
        else {}
    )
    train_counts = train_df["Word"].value_counts().to_dict() if not train_df.empty else {}
    test_counts = test_df["Word"].value_counts().to_dict() if not test_df.empty else {}

    oh_lookup: dict[str, dict[str, object]] = {}
    for cid, raw_w in enumerate(ordered_glosses):
        norm = map_openhands_word_to_cedalion_gloss(raw_w)
        # Note test_include uses "NN. Word" while train_include uses "NN.Word"; match normalized
        t_cnt = sum(int(v) for k, v in test_counts.items() if map_openhands_word_to_cedalion_gloss(str(k)) == norm)
        oh_lookup[norm] = {
            "class_id": cid,
            "raw_word": raw_w,
            "category": word_cat.get(raw_w, "unknown"),
            "in_include50": norm in include50_words,
            "train_clips": int(train_counts.get(raw_w, 0)),
            "test_clips": t_cnt,
        }

    # Count authentic recordings actually present on disk
    videos_dir = data_dir / "include" / "videos"
    disk_train_counts: dict[str, int] = defaultdict(int)
    disk_test_counts: dict[str, int] = defaultdict(int)
    test_set_paths = set(test_df["FilePath"].astype(str)) if not test_df.empty else set()
    train_set_paths = set(train_df["FilePath"].astype(str)) if not train_df.empty else set()

    if videos_dir.is_dir():
        for vp in videos_dir.rglob("*"):
            if vp.is_file() and vp.suffix.lower() in {".mov", ".mp4", ".avi", ".mkv"}:
                rel = vp.relative_to(videos_dir).as_posix()
                norm_g = map_openhands_word_to_cedalion_gloss(vp.parent.name)
                if rel in train_set_paths:
                    disk_train_counts[norm_g] += 1
                elif rel in test_set_paths:
                    disk_test_counts[norm_g] += 1

    clinical_eval_dir = data_dir / "clinical_eval" / "recordings"
    own_rec_files = (
        [
            p
            for p in clinical_eval_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in {".mov", ".mp4", ".avi", ".mkv", ".webm"}
        ]
        if clinical_eval_dir.is_dir()
        else []
    )

    reg = SignKitRegistry.load_from_repo(signkit_dir)
    phrases_data = json.loads(phrases_manifest_path.read_text(encoding="utf-8")) if phrases_manifest_path.is_file() else {}
    phrase_usage: dict[str, list[str]] = defaultdict(list)
    for ph in phrases_data.get("phrases", []):
        pid = str(ph["phrase_id"])
        for g in ph.get("isl_gloss_sequence", []):
            phrase_usage[canonicalize_gloss(str(g))].append(pid)

    alias_reverse: dict[str, list[str]] = defaultdict(list)
    for alias, target in sorted(_GLOSS_ALIASES.items()):
        alias_reverse[target].append(alias)

    entries: list[dict[str, object]] = []
    status_counts: dict[str, int] = defaultdict(int)
    category_summary: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for gloss in sorted(CLINICAL_LEXICON.keys()):
        lex = CLINICAL_LEXICON[gloss]
        cat = categorize_clinical_gloss(gloss)
        aliases = alias_reverse.get(gloss, [])
        inc = oh_lookup.get(gloss)
        matched_via_alias = False
        if inc is None:
            for a in aliases:
                if a in oh_lookup:
                    inc = oh_lookup[a]
                    matched_via_alias = True
                    break

        if inc is None:
            sem_status = "not_in_include"
            sem_note = "Absent from all 263 INCLUDE classes; requires qualified ISL signer recording."
        elif gloss in _SEMANTIC_EQUIVALENCE_REVIEWS:
            sem_status, sem_note = _SEMANTIC_EQUIVALENCE_REVIEWS[gloss]
        else:
            sem_status = "equivalent"
            sem_note = (
                f"Direct semantic match with INCLUDE '{inc['category']}/{inc['raw_word']}'"
                + (" (via lexicon alias)." if matched_via_alias else ".")
            )

        sk_word = reg.word_animations.get(gloss)
        nonmanual_cue = None
        if gloss in {"NO", "NOT", "NEVER", "NONE"}:
            nonmanual_cue = "cedalion:nonmanual:head_shake"
        elif gloss in {"WHEN", "WHERE", "WHAT", "HOW", "WHY"}:
            nonmanual_cue = "cedalion:nonmanual:question_tilt"
        elif gloss == "GOOD":
            nonmanual_cue = "cedalion:nonmanual:head_nod"

        train_on_disk = int(disk_train_counts.get(gloss, 0))
        test_on_disk = int(disk_test_counts.get(gloss, 0))
        status_counts[sem_status] += 1
        category_summary[cat]["total"] += 1
        category_summary[cat][sem_status] += 1

        entries.append(
            {
                "canonical_gloss": gloss,
                "clinical_category": cat,
                "semantic_role": lex.role,
                "clinical_english": lex.english,
                "clinical_critical": lex.clinical_critical,
                "aliases": aliases,
                "used_in_clinical_eval_phrases": phrase_usage.get(gloss, []),
                "include_equivalent": inc["raw_word"] if inc else None,
                "include_category": inc["category"] if inc else None,
                "openhands_class_id": inc["class_id"] if inc else None,
                "in_include50": bool(inc["in_include50"]) if inc else False,
                "include_metadata_train_clips": inc["train_clips"] if inc else 0,
                "include_metadata_test_clips": inc["test_clips"] if inc else 0,
                "semantic_equivalence": sem_status,
                "semantic_notes": sem_note,
                "authentic_train_recordings_on_disk": train_on_disk,
                "authentic_test_recordings_on_disk": test_on_disk,
                "signkit_word_animation_id": sk_word.animation_id if sk_word else None,
                "signkit_nonmanual_cue_id": nonmanual_cue,
            }
        )

    # Extra Phase 7 TextToISLConverter tokens beyond CLINICAL_LEXICON
    extra_text_to_isl_tokens = sorted(
        {
            tok.upper().replace("'", "")
            for grp in (
                _SUBJECT_TOKENS,
                _VERB_TOKENS,
                _NEGATION_TOKENS,
                _WH_TOKENS,
                _BODY_LOCATIONS,
                _SYMPTOMS,
                _DOSAGE_UNITS,
                _DURATION_UNITS,
            )
            for tok in grp
            if tok.upper().replace("'", "") not in CLINICAL_LEXICON
            and tok.upper().replace("'", "") not in _GLOSS_ALIASES
        }
    )

    return {
        "schema_version": "1.0.0",
        "clinical_lexicon_size": len(CLINICAL_LEXICON),
        "held_out_clinical_phrase_count": len(phrases_data.get("phrases", [])),
        "held_out_unique_gloss_count": len(phrase_usage),
        "signkit_word_animations_available": sorted(reg.word_animations.keys()),
        "signkit_word_overlap_with_clinical_lexicon": sorted(
            set(CLINICAL_LEXICON.keys()) & set(reg.word_animations.keys())
        ),
        "include_total_classes": len(ordered_glosses),
        "coverage_summary": dict(status_counts),
        "category_summary": {k: dict(v) for k, v in sorted(category_summary.items())},
        "disk_inventory": {
            "include_train_videos_on_disk": sum(disk_train_counts.values()),
            "include_test_videos_on_disk": sum(disk_test_counts.values()),
            "clinical_eval_own_recordings_on_disk": len(own_rec_files),
            "openhands_include_slgcn_present": (
                data_dir / "models" / "openhands" / "include_slgcn" / "include" / "sl_gcn" / "epoch=112-step=12203.ckpt"
            ).is_file(),
            "cedalion_trained_checkpoints_on_disk": 0,
        },
        "extra_text_to_isl_tokens_not_in_lexicon": extra_text_to_isl_tokens,
        "glossary_entries": entries,
    }
