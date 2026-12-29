"""Modular context-aware rule-based sentence composer for multi-keyword `sign_ds` sequences.

Uses deterministic local clinical rules for common phrases and doctor-question contexts.
Never invents symptoms, durations, times of day, medications, or dosages.
Keeps `HEAD` explicitly ambiguous unless context/confirmation resolves it.
Supports optional asynchronous LLM refinement ONLY for ambiguous/unsupported sequences.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable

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

_SEVERITY_ADJECTIVES: dict[str, dict[str, str]] = {
    "HIGH": {
        "FEVER": "a high fever",
        "HEADACHE": "a severe headache",
        "COLD": "a bad cold",
        "COUGH": "a severe cough",
        "PAIN": "severe pain",
        "STOMACH_ACHE": "a severe stomach ache",
    },
    "LOW": {
        "FEVER": "a low fever",
        "HEADACHE": "a mild headache",
        "COLD": "a mild cold",
        "COUGH": "a mild cough",
        "PAIN": "mild pain",
        "STOMACH_ACHE": "a mild stomach ache",
    },
}

_NEED_PHRASES: dict[str, str] = {
    "WATER": "water",
    "FOOD": "food",
    "DOCTOR": "a doctor",
    "SLEEP": "to sleep",
}


def _collapse_consecutive_duplicates(keywords: list[str]) -> list[str]:
    """Collapse repeated consecutive signs (e.g. FEVER + FEVER -> FEVER) while preserving order."""
    out: list[str] = []
    for kw in keywords:
        if not out or out[-1] != kw:
            out.append(kw)
    return out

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
    method: str  # "rule" | "llm" | "clarification_required"
    composition_method: str = "rule"  # explicit alias: "rule" | "llm" | "clarification_required"
    clarification_prompt: str | None = None
    warnings: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    llm_used: bool = False
    llm_provider: str | None = None
    llm_cache_hit: bool = False

    def __post_init__(self) -> None:
        self.composition_method = self.method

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
    *,
    deduped: list[str] | None = None,
) -> ContextCompositionResult:
    work = deduped if deduped is not None else _collapse_consecutive_duplicates(keywords)

    # Safety check: never silently assume HEAD means HEADACHE
    if "HEAD" in work and context != "symptom_location":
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

    # Extract optional leading HELLO and trailing THANK_YOU so greetings never break symptom rules
    lead_greeting = ""
    trail_thanks = ""
    core = list(work)
    if len(core) > 1 and core[0] == "HELLO":
        lead_greeting = "Hello. "
        core = core[1:]
    if len(core) > 1 and core[-1] == "THANK_YOU":
        trail_thanks = " Thank you."
        core = core[:-1]

    def _wrap(sentence: str) -> str:
        return f"{lead_greeting}{sentence}{trail_thanks}"

    # Single keyword rule
    if len(core) == 1 and core[0] in _SINGLE_GENERAL_RULES:
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=_wrap(_SINGLE_GENERAL_RULES[core[0]]),
            ambiguous=False,
            needs_confirmation=core[0] not in {"HELLO", "THANK_YOU", "SORRY"} or bool(lead_greeting),
            method="rule",
        )

    # Negation/confirmation + need (e.g. NO + WATER, NO + FOOD, YES + DOCTOR)
    if len(core) == 2 and core[0] in {"YES", "NO"} and core[1] in _NEED_PHRASES:
        phrase = _NEED_PHRASES[core[1]]
        if core[0] == "NO":
            sent = f"I do not need {phrase}."
        else:
            sent = f"Yes, I need {phrase}."
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=_wrap(sent),
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Negation/confirmation + symptom (+ optional TODAY/YESTERDAY)
    if (
        len(core) in {2, 3}
        and core[0] in {"YES", "NO"}
        and core[1] in _SYMPTOM_NOUN_PHRASES
        and (len(core) == 2 or core[2] in {"TODAY", "YESTERDAY"})
    ):
        prefix = "Yes, I have" if core[0] == "YES" else "I do not have"
        time_suffix = ""
        if len(core) == 3:
            time_suffix = " today" if core[2] == "TODAY" else " since yesterday"
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=_wrap(f"{prefix} {_SYMPTOM_NOUN_PHRASES[core[1]]}{time_suffix}."),
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Severity + symptom (+ optional TODAY/YESTERDAY) in any order
    # e.g. PAIN + HIGH, HIGH + FEVER, HEADACHE + HIGH + YESTERDAY
    sev_tokens = [k for k in core if k in _SEVERITY_ADJECTIVES]
    time_in_core = [k for k in core if k in _TIME_TOKENS]
    rest_core = [k for k in core if k not in _SEVERITY_ADJECTIVES and k not in _TIME_TOKENS]
    if len(sev_tokens) == 1 and len(rest_core) == 1 and rest_core[0] in _SYMPTOM_NOUN_PHRASES and len(time_in_core) <= 1:
        sev = sev_tokens[0]
        sym = rest_core[0]
        phrase = _SEVERITY_ADJECTIVES[sev][sym]
        if len(time_in_core) == 1:
            t_kw = time_in_core[0]
            if t_kw == "TOMORROW":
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
            t_suffix = " today" if t_kw == "TODAY" else " since yesterday"
        else:
            t_suffix = ""
        return ContextCompositionResult(
            source_keywords=keywords,
            confidences=confs,
            doctor_question=doctor_question,
            context=context,
            sentence=_wrap(f"I have {phrase}{t_suffix}."),
            ambiguous=False,
            needs_confirmation=True,
            method="rule",
        )

    # Multi-symptom + optional time token (e.g. FEVER + HEADACHE + TODAY)
    symptom_nouns: list[str] = []
    symptom_verbs: list[str] = []
    time_tokens: list[str] = []
    unmatched: list[str] = []
    seen_sym: set[str] = set()
    for kw in core:
        if kw in _SYMPTOM_NOUN_PHRASES:
            if kw not in seen_sym:
                symptom_nouns.append(_SYMPTOM_NOUN_PHRASES[kw])
                seen_sym.add(kw)
        elif kw in _SYMPTOM_VERB_CLAUSES:
            if kw not in seen_sym:
                symptom_verbs.append(_SYMPTOM_VERB_CLAUSES[kw])
                seen_sym.add(kw)
        elif kw in _TIME_TOKENS:
            time_tokens.append(kw)
        else:
            unmatched.append(kw)

    if not unmatched and (symptom_nouns or symptom_verbs) and len(time_tokens) <= 1:
        parts: list[str] = []
        if symptom_nouns:
            parts.append(f"I have {_join_natural(symptom_nouns)}")
        if symptom_verbs:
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
            sentence=_wrap(sentence),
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

    deduped = _collapse_consecutive_duplicates(clean)
    handler = CONTEXT_RULES.get(ctx)
    if handler is not None:
        matched = handler(deduped, confs, dq)
        if matched is not None:
            matched.source_keywords = clean
            matched.latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return matched

    res = _apply_general_rules(clean, confs, dq, ctx, deduped=deduped)
    res.latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return res


_LLM_CACHE: dict[tuple[tuple[str, ...], str, str, str], tuple[str, str, bool]] = {}
_QWEN_CACHE_MODEL: dict[str, Any] = {}


def clear_llm_compose_cache() -> None:
    """Clear the deduplication cache (used in tests or session reset)."""
    _LLM_CACHE.clear()


def _build_llm_prompt(
    result: ContextCompositionResult,
    conversation_context: str = "",
) -> str:
    return (
        "You are assisting a deaf/hard-of-hearing patient communicating with a doctor via Indian Sign Language keywords.\n"
        "Convert the ordered patient-confirmed keywords into ONE short, faithful English sentence.\n"
        "STRICT SAFETY RULES:\n"
        "- NEVER invent symptoms, durations, times of day, medications, or dosages.\n"
        "- Do NOT assume HEAD means headache unless context explicitly confirms it.\n"
        "- Preserve negation (NO) and exact keyword order.\n"
        "- If the sequence is medically ambiguous or incomplete, respond with a brief clarification question ending in '?'.\n"
        f"- Doctor question context: {result.context} ({result.doctor_question or 'none'})\n"
        f"- Conversation context: {conversation_context or 'none'}\n"
        f"- Ordered keywords: {', '.join(result.source_keywords)}\n"
        "Return ONLY the single English sentence or clarification question."
    )


def _call_qwen_local_sync(prompt: str, max_new_tokens: int = 80) -> tuple[str, str]:
    """Run local Qwen2.5-3B-Instruct (kuru_backend weights) synchronously for thread offload."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from cedalion.agents.config import AgentSettings

    settings = AgentSettings()
    model_dir = settings.qwen_model_path
    if not model_dir.is_dir():
        raise FileNotFoundError(f"Local Qwen directory not found: {model_dir}")

    key = str(model_dir)
    if key not in _QWEN_CACHE_MODEL:
        tok = AutoTokenizer.from_pretrained(key, local_files_only=True)
        mdl = AutoModelForCausalLM.from_pretrained(
            key,
            local_files_only=True,
            dtype=torch.float16,
            device_map="auto",
        ).eval()
        _QWEN_CACHE_MODEL[key] = (tok, mdl)

    tok, mdl = _QWEN_CACHE_MODEL[key]
    msgs = [{"role": "user", "content": prompt}]
    text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    inputs = tok([text], return_tensors="pt").to(mdl.device)
    with torch.no_grad():
        out_ids = mdl.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    raw = tok.decode(out_ids[0][inputs.input_ids.shape[1] :], skip_special_tokens=True).strip()
    return raw, f"qwen_local:{model_dir.name}"


def _call_gemini_fallback_sync(prompt: str) -> tuple[str, str]:
    """Fallback to Gemini only if local Qwen is unavailable or fails."""
    from google import genai
    from cedalion.agents.config import AgentSettings

    settings = AgentSettings()
    if not settings.google_api_key:
        raise RuntimeError("GOOGLE_API_KEY not configured for Gemini fallback.")
    client = genai.Client(api_key=settings.google_api_key)
    resp = client.models.generate_content(model=settings.llm_model, contents=prompt)
    return (resp.text or "").strip(), f"gemini:{settings.llm_model}"


async def refine_sentence_optional_async(
    result: ContextCompositionResult,
    *,
    conversation_context: str = "",
    timeout_seconds: float = 15.0,
    llm_caller: Callable[[str], Awaitable[tuple[str, str]]] | None = None,
) -> ContextCompositionResult:
    """Optionally refine ONLY ambiguous/unmatched sequences using Qwen-first -> Gemini fallback.

    - Never called for rule-matched phrases or individual keywords.
    - Deduplicates repeated requests for the exact same (keywords, context, doctor_question, conversation_context).
    - Runs off the event loop with a timeout so live recognition never freezes.
    - Preserves original `source_keywords` and `confidences`.
    """
    if not result.ambiguous or not result.source_keywords:
        return result

    cache_key = (
        tuple(result.source_keywords),
        result.context,
        result.doctor_question.strip().lower(),
        conversation_context.strip().lower(),
    )
    if cache_key in _LLM_CACHE:
        cached_text, cached_provider, cached_is_question = _LLM_CACHE[cache_key]
        result.llm_used = True
        result.llm_provider = cached_provider
        result.llm_cache_hit = True
        if cached_is_question:
            result.sentence = ""
            result.ambiguous = True
            result.method = "clarification_required"
            result.composition_method = "clarification_required"
            result.clarification_prompt = cached_text
        else:
            result.sentence = cached_text
            result.ambiguous = False
            result.method = "llm"
            result.composition_method = "llm"
        result.warnings.append("Served from deduplicated LLM composition cache.")
        return result

    t0 = time.perf_counter()
    prompt = _build_llm_prompt(result, conversation_context=conversation_context)
    refined = ""
    provider = ""
    try:
        if llm_caller is not None:
            refined, provider = await asyncio.wait_for(llm_caller(prompt), timeout=timeout_seconds)
        else:
            # Prefer local Qwen first to reduce network latency; fallback to Gemini only on failure
            try:
                refined, provider = await asyncio.wait_for(
                    asyncio.to_thread(_call_qwen_local_sync, prompt),
                    timeout=timeout_seconds,
                )
            except Exception as qwen_exc:  # noqa: BLE001
                logger.info("Local Qwen unavailable for sentence compose (%s); trying Gemini fallback.", qwen_exc)
                refined, provider = await asyncio.wait_for(
                    asyncio.to_thread(_call_gemini_fallback_sync, prompt),
                    timeout=timeout_seconds,
                )

        cleaned = refined.strip().strip('"').strip("'").strip()
        if not cleaned or len(cleaned) > 220:
            raise ValueError("LLM returned empty or overly long sentence.")

        is_question = cleaned.endswith("?") or any(
            tok in cleaned.lower() for tok in ("clarify", "could you confirm", "did you mean", "unclear")
        )
        _LLM_CACHE[cache_key] = (cleaned, provider, is_question)
        result.llm_used = True
        result.llm_provider = provider
        if is_question:
            result.sentence = ""
            result.ambiguous = True
            result.method = "clarification_required"
            result.composition_method = "clarification_required"
            result.clarification_prompt = cleaned
            result.warnings.append("LLM requested patient clarification instead of guessing.")
        else:
            result.sentence = cleaned
            result.ambiguous = False
            result.method = "llm"
            result.composition_method = "llm"
            result.warnings.append(
                f"Generated via {provider}; doctor should inspect source keywords."
            )
    except asyncio.TimeoutError:
        logger.warning("Optional LLM sentence composition timed out after %.1fs", timeout_seconds)
        result.method = "clarification_required"
        result.composition_method = "clarification_required"
        result.warnings.append(f"LLM fallback timed out ({timeout_seconds:.0f}s); please clarify or confirm keywords.")
    except Exception as exc:  # noqa: BLE001
        logger.debug("Optional LLM sentence refinement skipped cleanly: %s", exc)
        result.method = "clarification_required"
        result.composition_method = "clarification_required"
        result.warnings.append("LLM fallback unavailable; keeping rule-based clarification.")
    finally:
        result.latency_ms = round(result.latency_ms + (time.perf_counter() - t0) * 1000.0, 2)
    return result
