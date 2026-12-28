"""Modular context-aware rule-based sentence composer for multi-keyword `sign_ds` sequences.

Uses deterministic local clinical rules for common phrases and doctor-question contexts.
Never invents symptoms, durations, times of day, medications, or dosages.
Keeps `HEAD` explicitly ambiguous unless context/confirmation resolves it.
Supports optional asynchronous LLM refinement ONLY for ambiguous/unsupported sequences.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Exact 24 trained keywords in sign_ds_isolated_p1_to_p2.pt
SIGN_DS_VOCAB: frozenset[str] = frozenset(
    {
        "COLD", "COUGH", "DOCTOR", "FEVER", "FOOD", "HEAD", "HEADACHE", "HELLO",
        "HIGH", "LOW", "NO", "PAIN", "REPEAT", "SLEEP", "SORRY", "STOMACH_ACHE",
        "STOP", "THANK_YOU", "TODAY", "TOMORROW", "VOMITING", "WATER", "YES", "YESTERDAY",
    }
)

_SYMPTOM_NOUN_PHRASES: dict[str, str] = {
    "FEVER": "a fever",
    "HEADACHE": "a headache",
    "COLD": "a cold",
    "COUGH": "a cough",
    "PAIN": "pain",
    "STOMACH_ACHE": "a stomach ache",
}

_SYMPTOM_VERB_CLAUSES: dict[str, str] = {
    "VOMITING": "vomiting",
}

_SINGLE_GENERAL_RULES: dict[str, str] = {
    "FEVER": "I have a fever.",
    "HEADACHE": "I have a headache.",
    "COLD": "I have a cold.",
    "COUGH": "I have a cough.",
    "PAIN": "I have pain.",
    "STOMACH_ACHE": "I have a stomach ache.",
    "VOMITING": "I am vomiting.",
    "HELLO": "Hello.",
    "YES": "Yes.",
    "NO": "No.",
    "THANK_YOU": "Thank you.",
    "SORRY": "Sorry.",
    "STOP": "Stop.",
    "REPEAT": "Please repeat.",
    "WATER": "I need water.",
    "FOOD": "I need food.",
    "DOCTOR": "I need a doctor.",
    "SLEEP": "I need to sleep.",
}

_TIME_TOKENS: dict[str, str] = {
    "TODAY": "today",
    "YESTERDAY": "yesterday",
    "TOMORROW": "tomorrow",
}

# Modular doctor-question context detector patterns (order matters)
_CONTEXT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "symptom_duration",
        re.compile(
            r"\b(since when|how long|when did .* (start|begin)|since what|for how many days)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "symptom_location",
        re.compile(
            r"\b(where .* (hurt|pain|ache)|which part|pointing|show me where)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "symptom_confirmation",
        re.compile(
            r"\b(do you have|are you feeling|are you having|any (fever|pain|cough|cold|headache|vomiting))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "severity_check",
        re.compile(
            r"\b(how (bad|severe|high|low)|severity|intensity|is (it|the pain|the fever) (high|low))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "follow_up_timing",
        re.compile(
            r"\b(when can you (come|visit|meet)|next appointment|follow[- ]?up|come back)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "greeting",
        re.compile(r"^(hello|hi|hey|good (morning|afternoon|evening))\b", re.IGNORECASE),
    ),
]

# Documented patterns intentionally NOT guessed without confirmation or extra vocabulary
UNSUPPORTED_PATTERNS: list[str] = [
    "Exact numeric duration/dosage (e.g., '3 days', '500 mg') — not in 24-keyword vocabulary.",
    "Time-of-day details (morning/afternoon/evening/night) — not in 24-keyword vocabulary.",
    "Unconfirmed HEAD keyword — never automatically mapped to 'headache' without patient confirmation.",
    "Complex multi-clause narratives with unrelated keywords (e.g., 'TOMORROW + LOW').",
    "Medication names (e.g., paracetamol, ibuprofen) — not in 24-keyword vocabulary.",
    "Body parts other than HEAD / STOMACH_ACHE — use the 3D body selector for location.",
]


@dataclass
class ContextCompositionResult:
    source_keywords: list[str]
    confidences: list[float]
    doctor_question: str
    context: str
    sentence: str
    ambiguous: bool
    needs_confirmation: bool
    method: str  # "rule" | "llm_refined" | "clarification_required"
    clarification_prompt: str | None = None
    warnings: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    llm_used: bool = False
    llm_provider: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_keywords(keywords: list[str]) -> list[str]:
    return [k.strip().upper().replace(" ", "_") for k in keywords if str(k).strip()]


def detect_doctor_context(doctor_question: str | None) -> str:
    """Detect structured conversation context from the latest doctor message."""
    if not doctor_question or not doctor_question.strip():
        return "general"
    text = doctor_question.strip()
    for ctx_id, pat in _CONTEXT_PATTERNS:
        if pat.search(text):
            return ctx_id
    return "general"


def _join_natural(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def _rule_symptom_duration(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if len(keywords) == 1:
        kw = keywords[0]
        if kw == "TODAY":
            return ContextCompositionResult(
                source_keywords=keywords,
                confidences=confs,
                doctor_question=doctor_question,
                context="symptom_duration",
                sentence="I have had these symptoms since today.",
                ambiguous=False,
                needs_confirmation=True,
                method="rule",
            )
        if kw == "YESTERDAY":
            return ContextCompositionResult(
                source_keywords=keywords,
                confidences=confs,
                doctor_question=doctor_question,
                context="symptom_duration",
                sentence="I have had these symptoms since yesterday.",
                ambiguous=False,
                needs_confirmation=True,
                method="rule",
            )
        if kw == "TOMORROW":
            return ContextCompositionResult(
                source_keywords=keywords,
                confidences=confs,
                doctor_question=doctor_question,
                context="symptom_duration",
                sentence="",
                ambiguous=True,
                needs_confirmation=True,
                method="clarification_required",
                clarification_prompt="You signed TOMORROW for when symptoms started. Please clarify (TODAY or YESTERDAY).",
            )
    return None


def _rule_symptom_confirmation(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if keywords == ["YES"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="symptom_confirmation",
            sentence="Yes, I have these symptoms.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    if keywords == ["NO"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="symptom_confirmation",
            sentence="No, I do not have these symptoms.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    if len(keywords) == 2 and keywords[0] in {"YES", "NO"} and keywords[1] in _SYMPTOM_NOUN_PHRASES:
        prefix = "Yes, I have" if keywords[0] == "YES" else "No, I do not have"
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="symptom_confirmation",
            sentence=f"{prefix} {_SYMPTOM_NOUN_PHRASES[keywords[1]]}.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    return None


def _rule_symptom_location(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if keywords == ["HEAD"] or keywords == ["HEAD", "PAIN"] or keywords == ["PAIN", "HEAD"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="symptom_location",
            sentence="The pain is in my head.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
            warnings=["Interpreted HEAD as body location because the doctor asked where the pain is."],
        )
    return None


def _rule_severity_check(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if keywords == ["HIGH"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="severity_check",
            sentence="It is high.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    if keywords == ["LOW"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="severity_check",
            sentence="It is low.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    return None


def _rule_follow_up_timing(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if len(keywords) == 1 and keywords[0] in {"TODAY", "TOMORROW"}:
        day = _TIME_TOKENS[keywords[0]]
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="follow_up_timing",
            sentence=f"I can come {day}.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )
    return None


def _rule_greeting(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
) -> ContextCompositionResult | None:
    if keywords == ["HELLO"]:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context="greeting",
            sentence="Hello.",
            ambiguous=False,
            needs_confirmation=False,
            method="rule",
        )
    return None


ContextRuleHandler = Callable[
    [list[str], list[float], str],
    ContextCompositionResult | None,
]

CONTEXT_RULES: dict[str, ContextRuleHandler] = {
    "symptom_duration": _rule_symptom_duration,
    "symptom_confirmation": _rule_symptom_confirmation,
    "symptom_location": _rule_symptom_location,
    "severity_check": _rule_severity_check,
    "follow_up_timing": _rule_follow_up_timing,
    "greeting": _rule_greeting,
}


def _apply_general_rules(
    keywords: list[str],
    confs: list[float],
    doctor_question: str,
    context: str,
) -> ContextCompositionResult:
    # Safety check: never silently assume HEAD means HEADACHE
    if "HEAD" in keywords and context != "symptom_location":
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence="",
            ambiguous=True,
            needs_confirmation=True,
            method="clarification_required",
            clarification_prompt=(
                "You signed HEAD. Did you mean 'headache' or pointing to your head? "
                "Please replace with HEADACHE or confirm."
            ),
            warnings=["HEAD is not automatically converted to headache without context or confirmation."],
        )

    # Single keyword rule
    if len(keywords) == 1 and keywords[0] in _SINGLE_GENERAL_RULES:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=_SINGLE_GENERAL_RULES[keywords[0]],
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Negation + symptom (e.g. NO + FEVER)
    if len(keywords) == 2 and keywords[0] == "NO" and keywords[1] in _SYMPTOM_NOUN_PHRASES:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=f"I do not have {_SYMPTOM_NOUN_PHRASES[keywords[1]]}.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Severity + symptom (e.g. HIGH + FEVER or FEVER + HIGH)
    if len(keywords) == 2 and set(keywords) == {"HIGH", "FEVER"}:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence="I have a high fever.",
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Multi-symptom + optional time token (e.g. FEVER + HEADACHE + TODAY)
    symptom_nouns: list[str] = []
    symptom_verbs: list[str] = []
    time_tokens: list[str] = []
    unmatched: list[str] = []
    for kw in keywords:
        if kw in _SYMPTOM_NOUN_PHRASES:
            symptom_nouns.append(_SYMPTOM_NOUN_PHRASES[kw])
        elif kw in _SYMPTOM_VERB_CLAUSES:
            symptom_verbs.append(_SYMPTOM_VERB_CLAUSES[kw])
        elif kw in _TIME_TOKENS:
            time_tokens.append(kw)
        else:
            unmatched.append(kw)

    if not unmatched and (symptom_nouns or symptom_verbs) and len(time_tokens) <= 1:
        parts: list[str] = []
        if symptom_nouns:
            parts.append(f"I have {_join_natural(symptom_nouns)}")
        if symptom_verbs:
            if parts:
                parts.append(f"I am {_join_natural(symptom_verbs)}")
            else:
                parts.append(f"I am {_join_natural(symptom_verbs)}")
        base = " and ".join(parts)

        if len(time_tokens) == 1:
            t_kw = time_tokens[0]
            if t_kw == "TODAY":
                sentence = f"{base} today."
            elif t_kw == "YESTERDAY":
                sentence = f"{base} since yesterday."
            else:
                return ContextCompositionResult(
                    source_keywords=keywords,
                    confidences=confs,
                    doctor_question=doctor_question,
                    context=context,
                    sentence="",
                    ambiguous=True,
                    needs_confirmation=True,
                    method="clarification_required",
                    clarification_prompt=(
                        f"Unclear combination of symptoms with TOMORROW: {' + '.join(keywords)}. Please clarify."
                    ),
                )
        else:
            sentence = f"{base}."

        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=sentence,
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Fallback: ambiguous sequence — preserve exact keywords without inventing text
    return ContextCompositionResult(
        source_keywords=keywords,
        confidences=confs,
        doctor_question=doctor_question,
        context=context,
        sentence="",
        ambiguous=True,
        needs_confirmation=True,
        method="clarification_required",
        clarification_prompt=(
            f"Recognised signs in order: {' + '.join(keywords)}. "
            "No exact local rule matched; please confirm or clarify."
        ),
    )


def compose_with_context(
    keywords: list[str],
    *,
    confidences: list[float] | None = None,
    doctor_question: str | None = None,
    context_override: str | None = None,
    min_confidence: float = 0.45,
) -> ContextCompositionResult:
    """Compose ordered confirmed keywords using doctor-question context and local rules."""
    t0 = time.perf_counter()
    clean = normalize_keywords(keywords)
    confs = list(confidences) if confidences is not None else [1.0] * len(clean)
    confs = confs[: len(clean)] + [1.0] * max(0, len(clean) - len(confs))
    dq = (doctor_question or "").strip()
    ctx = (context_override or "").strip() or detect_doctor_context(dq)

    if not clean:
        return ContextCompositionResult(
            source_keywords=[],
            confidences=[],
            doctor_question=dq,
            context=ctx,
            sentence="",
            ambiguous=True,
            needs_confirmation=True,
            method="clarification_required",
            clarification_prompt="No confirmed sign keywords yet.",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    if any(c < min_confidence for c in confs):
        return ContextCompositionResult(
            source_keywords=clean,
            confidences=confs,
            doctor_question=dq,
            context=ctx,
            sentence="",
            ambiguous=True,
            needs_confirmation=True,
            method="clarification_required",
            clarification_prompt=f"Low-confidence signs ({', '.join(clean)}); please confirm.",
            warnings=["At least one keyword is below the confidence threshold."],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    handler = CONTEXT_RULES.get(ctx)
    if handler is not None:
        matched = handler(clean, confs, dq)
        if matched is not None:
            matched.latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return matched

    res = _apply_general_rules(clean, confs, dq, ctx)
    res.latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return res


async def refine_sentence_optional_async(
    result: ContextCompositionResult,
) -> ContextCompositionResult:
    """Optionally refine ONLY ambiguous sequences using the existing LLM router.

    Never called for ordinary rule-matched phrases or individual keywords.
    Strictly preserves source keywords and refuses to invent medical details.
    """
    if not result.ambiguous or not result.source_keywords:
        return result

    t0 = time.perf_counter()
    try:
        from cedalion.agents.llm import get_llm_router

        router = get_llm_router()
        prompt = (
            "Convert these patient-confirmed ISL sign keywords into ONE short, faithful English sentence. "
            "RULES:\n"
            "- Never invent symptoms, durations, times of day, medications, or dosages.\n"
            "- If a word is ambiguous (like HEAD vs headache), ask a brief clarification question instead.\n"
            f"- Doctor question context: {result.context} ({result.doctor_question or 'none'})\n"
            f"- Keywords in order: {', '.join(result.source_keywords)}\n"
            "Return ONLY the single sentence or clarification question."
        )
        llm_out = await router.generate_text(prompt)
        refined = (llm_out.text if hasattr(llm_out, "text") else str(llm_out)).strip()
        if refined:
            result.sentence = refined
            result.method = "llm_refined"
            result.llm_used = True
            result.llm_provider = getattr(llm_out, "provider", "routed_llm")
            result.warnings.append(
                "Refined asynchronously via LLM fallback; doctor should inspect source keywords."
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Optional LLM sentence refinement skipped cleanly: %s", exc)
        result.warnings.append("Optional LLM refinement unavailable; keeping rule-based clarification.")
    finally:
        result.latency_ms = round(result.latency_ms + (time.perf_counter() - t0) * 1000.0, 2)
    return result
