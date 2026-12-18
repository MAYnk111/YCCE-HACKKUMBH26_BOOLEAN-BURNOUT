"""SOV-aware continuous ISL gloss-to-clinical-English reconstruction with fidelity & safety gates."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field

from cedalion.language.clinical_lexicon import CLINICAL_LEXICON, canonicalize_gloss
from cedalion.language.sov_parser import (
    SOVClinicalFrame,
    filter_transition_tokens,
    parse_sov_clinical_frame,
)
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.common import ComponentReadiness, ComponentStatus, ConfidenceLevel
from cedalion.schemas.sign_recognition import GlossToken

logger = logging.getLogger(__name__)

_NEGATION_GLOSSES = {"NO", "NOT", "NEVER", "NONE", "NO-PAIN"}
_NEGATION_WORDS_RE = re.compile(r"\b(no|not|never|none|cannot|can't|couldn't|didn't|don't|without)\b", re.IGNORECASE)


@dataclass
class ClinicalReconstructionResult:
    gloss_sequence: list[GlossToken]
    clinical_english: str
    sov_frame: dict[str, object]
    confidence: float
    confidence_level: ConfidenceLevel
    needs_confirmation: bool
    clarification_prompt: str | None = None
    warnings: list[str] = field(default_factory=list)
    used_llm: bool = False


def _format_time_phrase(time_markers: list[str]) -> str:
    if not time_markers:
        return ""
    words = [CLINICAL_LEXICON[t].english if t in CLINICAL_LEXICON else t.lower() for t in time_markers]
    joined = " ".join(words)
    if joined == "yesterday night":
        return "last night"
    if joined in {"today morning", "today afternoon", "today evening"}:
        return f"this {joined.split()[1]}"
    return joined


def realize_sov_clinical_english(frame: SOVClinicalFrame) -> str:
    """Deterministically convert an SOVClinicalFrame into grammatical clinical English."""
    if not frame.canonical_glosses:
        return ""

    # Handle completive multi-clause ("FOOD EAT FINISH STOMACH PAIN")
    if frame.has_finish_aspect and "FINISH" in frame.canonical_glosses:
        split_idx = frame.canonical_glosses.index("FINISH")
        pre_glosses = frame.canonical_glosses[:split_idx]
        post_glosses = frame.canonical_glosses[split_idx + 1 :]
        if pre_glosses and post_glosses:
            pre_frame = parse_sov_clinical_frame(pre_glosses)
            post_frame = parse_sov_clinical_frame(post_glosses)
            pre_objs = " ".join(
                CLINICAL_LEXICON[o].english if o in CLINICAL_LEXICON else o.lower()
                for o in pre_frame.objects
            )
            pre_verbs = " ".join(
                (CLINICAL_LEXICON[v].english + "ing") if v in CLINICAL_LEXICON else v.lower()
                for v in pre_frame.verbs
            )
            clause_prefix = " ".join(part for part in ["After", pre_verbs, pre_objs] if part).strip()
            post_sent = realize_sov_clinical_english(post_frame)
            if post_sent:
                if post_sent.startswith("I ") or post_sent == "I":
                    post_lower = post_sent
                else:
                    post_lower = post_sent[0].lower() + post_sent[1:]
                return f"{clause_prefix}, {post_lower}"

    time_str = _format_time_phrase(frame.time_markers)
    dur_str = " and ".join(frame.duration_phrases)

    # Severity / modifier words
    mod_words = [CLINICAL_LEXICON[m].english if m in CLINICAL_LEXICON else m.lower() for m in frame.modifiers]
    loc_words = [CLINICAL_LEXICON[b].english if b in CLINICAL_LEXICON else b.lower() for b in frame.body_locations]
    sym_words = [CLINICAL_LEXICON[s].english if s in CLINICAL_LEXICON else s.lower() for s in frame.symptoms]
    obj_words = [CLINICAL_LEXICON[o].english if o in CLINICAL_LEXICON else o.lower() for o in frame.objects]
    verb_words = [CLINICAL_LEXICON[v].english if v in CLINICAL_LEXICON else v.lower() for v in frame.verbs]

    # Case 1: Polite / Urgent Request ("DOCTOR CALL FAST PLEASE")
    if frame.sentence_type == "request" or ("CALL" in frame.verbs and "DOCTOR" in frame.subjects):
        prefix = "Please " if frame.is_polite else ""
        target = "the doctor" if "DOCTOR" in frame.subjects else "for help"
        adv = "urgently" if "FAST" in frame.modifiers else ""
        action = verb_words[0] if verb_words else "call"
        sent = f"{prefix}{action} {target} {adv}".strip()
        sent = sent[0].upper() + sent[1:]
        return f"{sent}."

    # Case 2: WH-Question ("THIS MEDICINE TAKE WHEN")
    if frame.sentence_type == "wh_question":
        wh = CLINICAL_LEXICON[frame.wh_words[0]].english if frame.wh_words else "when"
        wh_cap = wh.capitalize()
        personal_subjs = [s for s in frame.subjects if s not in {"THIS", "THAT", "MY", "YOUR"}]
        subj = "I" if ("I" in personal_subjs or not personal_subjs) else personal_subjs[0].lower()
        det = "this " if "THIS" in frame.subjects else ""
        obj_phrase = f"{det}{' '.join(obj_words)}".strip()
        verb_phrase = " ".join(verb_words) if verb_words else "do this"
        if obj_phrase:
            return f"{wh_cap} should {subj} {verb_phrase} {obj_phrase}?"
        return f"{wh_cap} should {subj} {verb_phrase}?"

    # Case 3: Yes/No Question ("DOCTOR I HOSPITAL NEED" with brow raise)
    if frame.sentence_type == "yes_no_question":
        vocative = "Doctor, " if "DOCTOR" in frame.subjects else ""
        obj_phrase = " ".join(obj_words) if obj_words else " ".join(sym_words)
        verb_phrase = " ".join(verb_words) if verb_words else "need"
        if "HOSPITAL" in frame.objects and "NEED" in frame.verbs:
            return f"{vocative}do I need hospital care?"
        return f"{vocative}do I {verb_phrase} {obj_phrase}?".strip()

    # Case 4: Symptom improvement ("TODAY MY COUGH GOOD")
    if "GOOD" in frame.modifiers and (sym_words or loc_words) and not frame.negated:
        target = " ".join(loc_words + sym_words)
        poss = "my " if "MY" in frame.subjects else ""
        prefix = f"{time_str.capitalize()} " if time_str else ""
        return f"{prefix}{poss}{target} is better.".strip()

    # Case 5: Respiratory/Sleep difficulty ("NIGHT I BREATHE HARD", "YESTERDAY NIGHT I SLEEP NO")
    if "BREATHE" in frame.verbs:
        if "HARD" in frame.modifiers or frame.negated:
            t_suffix = f" at {time_str}" if time_str in {"night", "morning", "evening"} else (f" {time_str}" if time_str else "")
            return f"I have difficulty breathing{t_suffix}."
        return f"I am breathing{' ' + time_str if time_str else ''}."

    if "SLEEP" in frame.verbs and frame.negated:
        t_phrase = f" {time_str}" if time_str else ""
        return f"I could not sleep{t_phrase}."

    # Case 6: Allergy ("THIS TABLET I ALLERGY HAVE")
    if "ALLERGY" in frame.symptoms:
        det = "this " if "THIS" in frame.subjects else ""
        target = f"{det}{' '.join(obj_words)}".strip() or "this medication"
        return f"I am allergic to {target}."

    # Case 7: Medication / object efficacy or intake ("MEDICINE HELP NOT", "TODAY MORNING I MEDICINE TAKE")
    if "HELP" in frame.verbs and obj_words:
        subj = f"The {' '.join(obj_words)}"
        if frame.negated:
            return f"{subj} did not help me."
        return f"{subj} helped me."

    if "TAKE" in frame.verbs and obj_words:
        det = "this " if "THIS" in frame.subjects else ""
        obj_phrase = f"{det}{' '.join(obj_words)}".strip()
        if frame.negated:
            t_phrase = f" {time_str}" if time_str else ""
            return f"I did not take {obj_phrase}{t_phrase}."
        t_phrase = f" {time_str}" if time_str else ""
        return f"I took {obj_phrase}{t_phrase}."

    # Case 8: General symptom / body-location / pain / fever / cough with optional negation & duration
    if sym_words or loc_words:
        # Build symptom core
        sev = ""
        if "HIGH" in frame.modifiers:
            sev = "severe "
        elif "LOW" in frame.modifiers:
            sev = "mild "
        elif "BAD" in frame.modifiers:
            sev = "bad "

        loc_str = " ".join(loc_words)
        sym_str = " ".join(sym_words)
        if loc_str and sym_str:
            core = f"{sev}{loc_str} {sym_str}".strip()
        elif sym_str:
            core = f"{sev}{sym_str}".strip()
        else:
            core = f"{sev}{loc_str} symptoms".strip()

        if frame.negated:
            t_suffix = f" {time_str}" if time_str else ""
            return f"I do not have {core}{t_suffix}."

        if dur_str:
            return f"I have had {core} for {dur_str}."
        if "FEEL" in frame.verbs:
            if time_str:
                prep = "since " if time_str in {"yesterday", "morning", "last night"} else ""
                return f"I feel {core} {prep}{time_str}.".replace("  ", " ")
            return f"I feel {core}."
        if time_str:
            prep = "since " if time_str in {"yesterday", "morning", "last night"} else ""
            if time_str == "today" and "MY" in frame.subjects and "PAIN" in frame.symptoms and loc_str:
                adv = " badly" if "HIGH" in frame.modifiers else ""
                return f"My {loc_str} hurts{adv} today."
            return f"I have had {core} {prep}{time_str}.".replace("  ", " ")
        return f"I have {core}."

    # Fallback: ordered clinical tokens preserving negation and time
    words = [CLINICAL_LEXICON[g].english if g in CLINICAL_LEXICON else g.lower() for g in frame.canonical_glosses]
    sentence = " ".join(words)
    return sentence[0].upper() + sentence[1:] + "."


def verify_clinical_fidelity(candidate: str, frame: SOVClinicalFrame) -> tuple[bool, list[str]]:
    """Ensure reconstructed English preserves negation, body locations, symptoms, and duration."""
    issues: list[str] = []
    lower = candidate.lower()

    has_neg_word = bool(_NEGATION_WORDS_RE.search(lower))
    if frame.negated and not has_neg_word:
        issues.append("Negation from ISL gloss/head-shake was dropped.")
    if not frame.negated and has_neg_word:
        issues.append("Unexpected negation introduced into affirmative ISL utterance.")

    for loc in frame.body_locations:
        eng = CLINICAL_LEXICON[loc].english.lower()
        if eng not in lower:
            issues.append(f"Body location '{eng}' missing from reconstruction.")

    for sym in frame.symptoms:
        eng = CLINICAL_LEXICON[sym].english.lower()
        # Allow morphological variants like allergic/allergy, dizzy/dizziness, pain/hurts
        stem = eng[:4] if len(eng) >= 5 else eng
        if eng not in lower and stem not in lower and not (eng == "pain" and "hurt" in lower):
            issues.append(f"Symptom '{eng}' missing from reconstruction.")

    for dur in frame.duration_phrases:
        for part in dur.split():
            if part.rstrip("s") not in lower:
                issues.append(f"Duration element '{part}' missing from reconstruction.")

    return len(issues) == 0, issues


class GlossReconstructor:
    """Reconstructs structured clinical English from continuous ISL gloss sequences."""

    def __init__(self, safety_guard: ClinicalSafetyGuard | None = None, *, use_llm: bool = False) -> None:
        self._safety_guard = safety_guard
        self._use_llm = use_llm
        self._llm_ready = bool(use_llm and os.environ.get("GEMINI_API_KEY"))

    def reconstruct_baseline(self, glosses: list[str]) -> tuple[str, list[str]]:
        """Deterministic Phase 1 baseline preserving negation and token order notes."""
        cleaned = [g.strip().upper() for g in glosses if g.strip()]
        if not cleaned:
            return "", ["Empty gloss sequence."]

        warnings: list[str] = []
        has_negation = any(g in _NEGATION_GLOSSES for g in cleaned)
        joined = " ".join(g.lower().replace("_", " ") for g in cleaned)
        if has_negation:
            warnings.append("Negation marker detected; verify clinical polarity.")
        return f"[Baseline SOV Glosses]: {joined}", warnings

    def _refine_with_llm(self, frame: SOVClinicalFrame, fallback_english: str) -> tuple[str, bool, list[str]]:
        """Optional controlled LLM fluency pass strictly constrained to extracted SOV slots."""
        api_key = os.environ.get("GEMINI_API_KEY")
        if not self._use_llm or not api_key:
            return fallback_english, False, []
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            prompt = (
                "Convert the following Indian Sign Language SOV clinical gloss frame into one concise, "
                "natural first-person English sentence for a doctor. Strictly preserve negation, body locations, "
                "symptoms, durations, and objects. NEVER invent diagnoses, dosages, or new symptoms.\n"
                f"Glosses: {frame.canonical_glosses}\n"
                f"SOV Frame: {frame.to_dict()}\n"
                f"Draft: {fallback_english}\n"
                "Output ONLY the single English sentence."
            )
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            candidate = (resp.text or "").strip().splitlines()[0].strip()
            ok, issues = verify_clinical_fidelity(candidate, frame)
            if ok and candidate:
                if self._safety_guard and self._safety_guard.check_no_fabricated_clinical_claims(candidate):
                    return fallback_english, False, ["LLM output flagged by safety guard; used deterministic SOV realization."]
                return candidate, True, []
            return fallback_english, False, [f"LLM fidelity fallback: {'; '.join(issues)}"]
        except Exception as exc:
            logger.warning("Controlled LLM refinement unavailable (%s); using deterministic SOV realization.", type(exc).__name__)
            return fallback_english, False, []

    def reconstruct_clinical(
        self,
        tokens_or_glosses: list[GlossToken] | list[str],
        *,
        non_manual_cues: list[str] | None = None,
        utterance_confidence: float | None = None,
        use_llm: bool | None = None,
    ) -> ClinicalReconstructionResult:
        """Full Phase 5 pipeline: transition filter -> SOV parse -> clinical English -> fidelity & clarification."""
        if not tokens_or_glosses:
            return ClinicalReconstructionResult(
                gloss_sequence=[],
                clinical_english="",
                sov_frame={},
                confidence=0.0,
                confidence_level=ConfidenceLevel.LOW,
                needs_confirmation=True,
                clarification_prompt="No signs recognized. Please repeat your message clearly.",
                warnings=["Empty gloss sequence."],
            )

        if isinstance(tokens_or_glosses[0], str):
            raw_tokens = [
                GlossToken(gloss=str(g), start_ms=i * 400, end_ms=(i + 1) * 400, confidence=utterance_confidence or 0.9)
                for i, g in enumerate(tokens_or_glosses)
                if str(g).strip()
            ]
        else:
            raw_tokens = list(tokens_or_glosses)  # type: ignore[arg-type]

        filtered_tokens, filter_notes = filter_transition_tokens(raw_tokens)
        if not filtered_tokens:
            return ClinicalReconstructionResult(
                gloss_sequence=[],
                clinical_english="",
                sov_frame={},
                confidence=0.0,
                confidence_level=ConfidenceLevel.LOW,
                needs_confirmation=True,
                clarification_prompt="Only brief transition noise detected. Please sign clearly and confirm.",
                warnings=filter_notes,
            )

        gloss_strs = [t.gloss for t in filtered_tokens]
        frame = parse_sov_clinical_frame(gloss_strs, non_manual_cues=non_manual_cues)
        deterministic_english = realize_sov_clinical_english(frame)

        should_llm = self._use_llm if use_llm is None else use_llm
        if should_llm:
            final_english, used_llm, llm_notes = self._refine_with_llm(frame, deterministic_english)
        else:
            final_english, used_llm, llm_notes = deterministic_english, False, []

        # Confidence & ambiguity checks
        token_confs = [t.confidence for t in filtered_tokens]
        overall_conf = (
            utterance_confidence
            if utterance_confidence is not None
            else (min(token_confs) if token_confs else 0.0)
        )
        high_thresh = 0.80
        confirm_thresh = 0.55
        if self._safety_guard is not None:
            level = self._safety_guard.classify_confidence(overall_conf)
            needs_conf = self._safety_guard.requires_confirmation(overall_conf)
            safety_warnings = self._safety_guard.check_no_fabricated_clinical_claims(final_english)
        else:
            level = ConfidenceLevel.HIGH if overall_conf >= high_thresh else (ConfidenceLevel.MEDIUM if overall_conf >= confirm_thresh else ConfidenceLevel.LOW)
            needs_conf = overall_conf < high_thresh
            safety_warnings = []

        low_conf_glosses = [t.gloss for t in filtered_tokens if t.confidence < confirm_thresh]
        warnings = list(filter_notes) + list(llm_notes) + list(safety_warnings)

        clarification_parts: list[str] = []
        if frame.unknown_glosses:
            needs_conf = True
            warnings.append(f"Unknown/OOV glosses: {', '.join(frame.unknown_glosses)}")
            clarification_parts.append(f"unrecognized gloss(es) {', '.join(frame.unknown_glosses)}")
        if low_conf_glosses:
            needs_conf = True
            clarification_parts.append(f"low-confidence sign(s) {', '.join(low_conf_glosses)}")
        if needs_conf and not clarification_parts:
            clarification_parts.append(f"overall confidence {overall_conf:.2f}")
        if safety_warnings:
            needs_conf = True

        clarification_prompt = (
            f"Please confirm translation '{final_english}' (flagged: {'; '.join(clarification_parts)})."
            if needs_conf
            else None
        )

        return ClinicalReconstructionResult(
            gloss_sequence=filtered_tokens,
            clinical_english=final_english,
            sov_frame=frame.to_dict(),
            confidence=round(overall_conf, 4),
            confidence_level=level,
            needs_confirmation=needs_conf,
            clarification_prompt=clarification_prompt,
            warnings=warnings,
            used_llm=used_llm,
        )

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="gloss_reconstruction",
            status=ComponentStatus.READY,
            phase="Phase 5",
            detail=(
                "Clinical SOV reconstructor active (controlled lexicon + fidelity guard"
                + (" + Gemini LLM refinement)." if self._llm_ready else ", deterministic mode).")
            ),
        )
