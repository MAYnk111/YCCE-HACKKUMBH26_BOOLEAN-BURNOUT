"""AI Patient Assistant consultation engine, patient-scoped medical memory, memo generator & call scheduler.

Safety invariants:
- Clearly separated from Doctor-to-Patient consultations (`mode="ai_assistant"`).
- Never diagnoses, prescribes, or modifies medications.
- Recognises emergency warning signs and immediately directs patients to urgent care.
- Separates `patient_reported` information from `doctor_confirmed` facts.
- Reuses existing local Qwen2.5-3B-Instruct first with Gemini fallback, plus deterministic
  safe intake fallback so consultations work reliably without blocking or hanging.
- Never stores sensitive clinical text in lock-screen notification payloads.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(r"C:\Users\ADMIN\cedalion_data\agents\cedalion_ai_assistant.db")

_EMERGENCY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("chest_pain", re.compile(r"\b(chest pain|chest tightness|heart attack|pressure in chest)\b", re.I)),
    ("breathing", re.compile(r"\b(can'?t breathe|cannot breathe|difficulty breathing|shortness of breath|gasping)\b", re.I)),
    ("bleeding", re.compile(r"\b(severe bleeding|heavy bleeding|won'?t stop bleeding|coughing blood|vomiting blood)\b", re.I)),
    ("stroke", re.compile(r"\b(face drooping|slurred speech|sudden numbness|sudden weakness|stroke)\b", re.I)),
    ("consciousness", re.compile(r"\b(fainted|passed out|unconscious|seizure|convulsion)\b", re.I)),
    ("self_harm", re.compile(r"\b(kill myself|suicide|suicidal|want to die|self[- ]?harm)\b", re.I)),
]

_DURATION_RE = re.compile(
    r"\b(today|yesterday|last night|this morning|since \w+|for \d+ (hour|day|week|month)s?|\d+ (hour|day|week|month)s? ago)\b",
    re.I,
)
_SEVERITY_RE = re.compile(
    r"\b(mild|moderate|severe|very bad|high|low|unbearable|worst|\b([1-9]|10)\s*(/\s*10|out of 10)?\b)\b",
    re.I,
)
_SYMPTOM_WORDS: tuple[str, ...] = (
    "fever", "headache", "cold", "cough", "pain", "stomach ache", "stomach_ache",
    "vomiting", "nausea", "dizziness", "fatigue", "rash", "sore throat", "body ache",
    "chills", "diarrhea", "weakness", "swelling", "burning",
)
_HISTORY_WORDS: tuple[str, ...] = (
    "diabetes", "asthma", "blood pressure", "hypertension", "allergy", "allergic",
    "thyroid", "heart", "kidney", "surgery", "pregnant", "medication", "tablet",
    "medicine", "no history", "none", "no allergies",
)
_AFFIRM_RE = re.compile(r"^\s*(yes|yeah|yep|correct|right|true|confirmed)\b", re.I)


def detect_emergency_flags(text: str) -> list[str]:
    if not text:
        return []
    hits = [code for code, pat in _EMERGENCY_PATTERNS if pat.search(text)]
    return hits


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_intake_updates(text: str) -> dict[str, Any]:
    lower = text.lower()
    found_symptoms = [s.replace("_", " ") for s in _SYMPTOM_WORDS if s in lower]
    dur_match = _DURATION_RE.search(text)
    sev_match = _SEVERITY_RE.search(text)
    has_history = any(w in lower for w in _HISTORY_WORDS)
    return {
        "symptoms": found_symptoms,
        "duration": dur_match.group(0).strip() if dur_match else None,
        "severity": sev_match.group(0).strip() if sev_match else None,
        "history_note": text.strip() if has_history else None,
    }


def _safe_next_question(slots: dict[str, Any], asked_stages: list[str]) -> tuple[str, str]:
    """Return (stage, question) avoiding any previously asked stage."""
    if not slots.get("symptoms") and "chief_complaint" not in asked_stages:
        return (
            "chief_complaint",
            "Hello! I am your Cedalion AI Patient Assistant (not a doctor). What symptoms or health concerns are troubling you today?",
        )
    if not slots.get("duration") and "onset_duration" not in asked_stages:
        syms = ", ".join(slots.get("symptoms") or ["these symptoms"])
        return (
            "onset_duration",
            f"Thank you for sharing that you have {syms}. When did this start, and how long has it been going on?",
        )
    if not slots.get("severity") and "severity" not in asked_stages:
        return (
            "severity",
            "How severe is it right now — mild, moderate, or severe (or on a scale from 1 to 10)?",
        )
    if "associated_symptoms" not in asked_stages:
        return (
            "associated_symptoms",
            "Are you experiencing any other symptoms alongside this, such as cough, vomiting, dizziness, or body ache?",
        )
    if not slots.get("history_notes") and "medical_history" not in asked_stages:
        return (
            "medical_history",
            "Do you have any relevant medical history, allergies, or current medications the doctor should know about?",
        )
    if "confirmation" not in asked_stages:
        syms = ", ".join(slots.get("symptoms") or ["unspecified symptoms"])
        dur = slots.get("duration") or "duration not specified"
        sev = slots.get("severity") or "severity not specified"
        return (
            "confirmation",
            f"Just to confirm before I prepare your intake memo: {syms}, started {dur}, severity {sev}. Is that accurate?",
        )
    return (
        "ready_for_memo",
        "Thank you. I have collected your details. You can add anything else or tap 'End & Generate Memo' to review and submit it for your doctor.",
    )


class AIAssistantStore:
    """SQLite persistence for AI consultations, patient-scoped medical memory, memos, and scheduled AI calls."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or DEFAULT_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ai_medical_memory (
                    memory_id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source_status TEXT NOT NULL CHECK (source_status IN ('patient_reported', 'doctor_confirmed')),
                    consultation_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_ai_mem_patient ON ai_medical_memory(patient_id);

                CREATE TABLE IF NOT EXISTS ai_consultations (
                    session_id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'ai_assistant',
                    status TEXT NOT NULL DEFAULT 'active',
                    messages_json TEXT NOT NULL DEFAULT '[]',
                    slots_json TEXT NOT NULL DEFAULT '{}',
                    asked_stages_json TEXT NOT NULL DEFAULT '[]',
                    emergency_flags_json TEXT NOT NULL DEFAULT '[]',
                    consent_mic INTEGER NOT NULL DEFAULT 0,
                    consent_cam INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_consultation_memos (
                    memo_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    memo_json TEXT NOT NULL,
                    ai_generated INTEGER NOT NULL DEFAULT 1,
                    doctor_review_status TEXT NOT NULL DEFAULT 'pending_patient_review',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_scheduled_calls (
                    call_id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    scheduled_at TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    patient_approved INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'scheduled',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 2,
                    linked_followup_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # --- Medical Memory ---
    def add_memory(
        self,
        *,
        patient_id: str,
        category: str,
        content: str,
        source_status: str = "patient_reported",
        consultation_id: str | None = None,
    ) -> dict[str, Any]:
        if source_status not in {"patient_reported", "doctor_confirmed"}:
            raise ValueError("source_status must be 'patient_reported' or 'doctor_confirmed'.")
        mem_id = f"mem-{uuid.uuid4().hex[:10]}"
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_medical_memory (memory_id, patient_id, category, content, source_status, consultation_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mem_id, patient_id.strip(), category.strip(), content.strip(), source_status, consultation_id, now),
            )
        return {
            "memory_id": mem_id,
            "patient_id": patient_id.strip(),
            "category": category.strip(),
            "content": content.strip(),
            "source_status": source_status,
            "consultation_id": consultation_id,
            "created_at": now,
        }

    def list_memories(self, patient_id: str, *, source_status: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if source_status:
                rows = conn.execute(
                    "SELECT * FROM ai_medical_memory WHERE patient_id = ? AND source_status = ? ORDER BY created_at DESC",
                    (patient_id.strip(), source_status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ai_medical_memory WHERE patient_id = ? ORDER BY created_at DESC",
                    (patient_id.strip(),),
                ).fetchall()
        return [dict(r) for r in rows]

    def retrieve_relevant_memories(
        self,
        patient_id: str,
        query_text: str,
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        all_mems = self.list_memories(patient_id)
        if not all_mems:
            return []
        q_tokens = set(re.findall(r"[a-z0-9_]{3,}", (query_text or "").lower()))

        def _score(item: dict[str, Any]) -> tuple[int, int, str]:
            c_tokens = set(re.findall(r"[a-z0-9_]{3,}", item["content"].lower()))
            overlap = len(q_tokens & c_tokens) if q_tokens else 0
            # Prioritize doctor_confirmed facts and allergy/medication categories
            priority = 2 if item["source_status"] == "doctor_confirmed" else 1
            if item["category"] in {"allergy", "medication", "medical_history"}:
                priority += 1
            return (overlap, priority, item["created_at"])

        ranked = sorted(all_mems, key=_score, reverse=True)
        return ranked[:limit]

    # --- AI Consultations ---
    def create_session(
        self,
        *,
        patient_id: str,
        consent_mic: bool = False,
        consent_cam: bool = False,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (session_id or "").strip() or f"ai-{uuid.uuid4().hex[:10]}"
        existing = self.get_session(sid)
        if existing is not None:
            existing["relevant_memory"] = self.retrieve_relevant_memories(existing["patient_id"], "", limit=4)
            return existing
        now = _utc_now_iso()
        relevant = self.retrieve_relevant_memories(patient_id, "", limit=4)
        greeting = (
            "Hello! I am your Cedalion AI Patient Assistant. This is an AI-assisted intake call, not a doctor consultation. "
            "I cannot diagnose or prescribe medicine. What symptoms or health concerns are troubling you today?"
        )
        messages = [
            {
                "role": "assistant",
                "text": greeting,
                "stage": "chief_complaint",
                "input_mode": "system",
                "source_keywords": [],
                "provider": "intake_state_machine",
                "timestamp": now,
            }
        ]
        slots: dict[str, Any] = {
            "symptoms": [],
            "duration": None,
            "severity": None,
            "associated_symptoms": [],
            "history_notes": [],
            "confirmed": False,
        }
        asked_stages = ["chief_complaint"]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_consultations (
                    session_id, patient_id, mode, status, messages_json, slots_json,
                    asked_stages_json, emergency_flags_json, consent_mic, consent_cam, created_at, updated_at
                ) VALUES (?, ?, 'ai_assistant', 'active', ?, ?, ?, '[]', ?, ?, ?, ?)
                """,
                (
                    sid,
                    patient_id.strip(),
                    json.dumps(messages),
                    json.dumps(slots),
                    json.dumps(asked_stages),
                    int(consent_mic),
                    int(consent_cam),
                    now,
                    now,
                ),
            )
        return {
            "session_id": sid,
            "patient_id": patient_id.strip(),
            "mode": "ai_assistant",
            "status": "active",
            "messages": messages,
            "slots": slots,
            "asked_stages": asked_stages,
            "emergency_flags": [],
            "relevant_memory": relevant,
            "created_at": now,
        }

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_consultations WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "session_id": row["session_id"],
            "patient_id": row["patient_id"],
            "mode": row["mode"],
            "status": row["status"],
            "messages": json.loads(row["messages_json"]),
            "slots": json.loads(row["slots_json"]),
            "asked_stages": json.loads(row["asked_stages_json"]),
            "emergency_flags": json.loads(row["emergency_flags_json"]),
            "consent_mic": bool(row["consent_mic"]),
            "consent_cam": bool(row["consent_cam"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def save_session_state(self, session: dict[str, Any]) -> None:
        now = _utc_now_iso()
        session["updated_at"] = now
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_consultations
                SET status = ?, messages_json = ?, slots_json = ?, asked_stages_json = ?,
                    emergency_flags_json = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (
                    session["status"],
                    json.dumps(session["messages"]),
                    json.dumps(session["slots"]),
                    json.dumps(session["asked_stages"]),
                    json.dumps(session["emergency_flags"]),
                    now,
                    session["session_id"],
                ),
            )

    # --- Memos ---
    def save_memo(self, memo: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_consultation_memos (
                    memo_id, session_id, patient_id, memo_json, ai_generated,
                    doctor_review_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    memo["memo_id"],
                    memo["session_id"],
                    memo["patient_id"],
                    json.dumps(memo),
                    memo["doctor_review_status"],
                    now,
                    now,
                ),
            )
        return memo

    def submit_memo_for_doctor_review(self, memo_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT memo_json FROM ai_consultation_memos WHERE memo_id = ?",
                (memo_id,),
            ).fetchone()
            if row is None:
                return None
            memo = json.loads(row["memo_json"])
            memo["doctor_review_status"] = "submitted_for_doctor_review"
            memo["submitted_at"] = _utc_now_iso()
            conn.execute(
                "UPDATE ai_consultation_memos SET memo_json = ?, doctor_review_status = ?, updated_at = ? WHERE memo_id = ?",
                (json.dumps(memo), memo["doctor_review_status"], _utc_now_iso(), memo_id),
            )
        return memo

    def list_memos(self, patient_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT memo_json FROM ai_consultation_memos WHERE patient_id = ? ORDER BY created_at DESC",
                (patient_id.strip(),),
            ).fetchall()
        return [json.loads(r["memo_json"]) for r in rows]

    # --- Scheduled AI Check-in Calls ---
    def schedule_call(
        self,
        *,
        patient_id: str,
        scheduled_at: str,
        purpose: str,
        patient_approved: bool = True,
        linked_followup_id: str | None = None,
    ) -> dict[str, Any]:
        if not patient_approved:
            raise ValueError("AI check-in calls require explicit patient approval.")
        call_id = f"aicall-{uuid.uuid4().hex[:10]}"
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_scheduled_calls (
                    call_id, patient_id, scheduled_at, purpose, patient_approved,
                    status, retry_count, max_retries, linked_followup_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 1, 'scheduled', 0, 2, ?, ?, ?)
                """,
                (call_id, patient_id.strip(), scheduled_at.strip(), purpose.strip(), linked_followup_id, now, now),
            )
        return {
            "call_id": call_id,
            "patient_id": patient_id.strip(),
            "scheduled_at": scheduled_at.strip(),
            "purpose": purpose.strip(),
            "patient_approved": True,
            "status": "scheduled",
            "retry_count": 0,
            "max_retries": 2,
            "linked_followup_id": linked_followup_id,
            "lock_screen_title": "Cedalion AI Check-in Call",
            "created_at": now,
        }

    def list_calls(self, patient_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_scheduled_calls WHERE patient_id = ? ORDER BY scheduled_at ASC",
                (patient_id.strip(),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["patient_approved"] = bool(d["patient_approved"])
            d["lock_screen_title"] = "Cedalion AI Check-in Call"
            out.append(d)
        return out

    def update_call_status(self, call_id: str, status: str) -> dict[str, Any] | None:
        if status not in {"scheduled", "answered", "declined", "missed", "completed", "cancelled"}:
            raise ValueError(f"Unsupported call status: {status}")
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM ai_scheduled_calls WHERE call_id = ?", (call_id,)).fetchone()
            if row is None:
                return None
            retry_count = int(row["retry_count"])
            max_retries = int(row["max_retries"])
            new_status = status
            if status == "missed" and retry_count < max_retries:
                retry_count += 1
            conn.execute(
                "UPDATE ai_scheduled_calls SET status = ?, retry_count = ?, updated_at = ? WHERE call_id = ?",
                (new_status, retry_count, _utc_now_iso(), call_id),
            )
            updated = conn.execute("SELECT * FROM ai_scheduled_calls WHERE call_id = ?", (call_id,)).fetchone()
        d = dict(updated)
        d["patient_approved"] = bool(d["patient_approved"])
        d["lock_screen_title"] = "Cedalion AI Check-in Call"
        return d


class AIPatientAssistantEngine:
    """Conversational AI intake engine reusing Qwen-first -> Gemini fallback with safe local intake."""

    def __init__(self, store: AIAssistantStore | None = None) -> None:
        self.store = store or AIAssistantStore()

    async def process_patient_turn(
        self,
        session_id: str,
        *,
        text: str,
        input_mode: str = "text",
        source_keywords: list[str] | None = None,
        use_llm: bool = False,
        llm_caller: Callable[[str], Awaitable[tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        session = self.store.get_session(session_id)
        if session is None:
            raise KeyError(f"AI consultation session '{session_id}' not found.")

        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("Patient message text cannot be empty.")

        now = _utc_now_iso()
        session["messages"].append(
            {
                "role": "patient",
                "text": clean_text,
                "input_mode": input_mode,
                "source_keywords": list(source_keywords or []),
                "timestamp": now,
            }
        )

        # 1. Emergency red-flag check (always takes priority over LLM or intake flow)
        em_flags = detect_emergency_flags(clean_text)
        if em_flags:
            for fl in em_flags:
                if fl not in session["emergency_flags"]:
                    session["emergency_flags"].append(fl)
            reply = (
                "Your message mentions possible urgent warning signs. Please seek immediate emergency "
                "medical care or call your local emergency number (e.g., 112 / 108 in India) right away. "
                "I cannot handle emergencies or provide diagnoses."
            )
            session["messages"].append(
                {
                    "role": "assistant",
                    "text": reply,
                    "stage": "emergency_alert",
                    "provider": "safety_guard",
                    "timestamp": _utc_now_iso(),
                }
            )
            self.store.save_session_state(session)
            return {
                "session_id": session_id,
                "reply": reply,
                "stage": "emergency_alert",
                "emergency_alert": True,
                "emergency_flags": session["emergency_flags"],
                "provider": "safety_guard",
                "slots": session["slots"],
                "relevant_memory": [],
            }

        # 2. Extract structured intake facts from patient turn (never invent!)
        slots = session["slots"]
        updates = _extract_intake_updates(clean_text)
        for s in updates["symptoms"]:
            if s not in slots["symptoms"]:
                slots["symptoms"].append(s)
        if updates["duration"] and not slots.get("duration"):
            slots["duration"] = updates["duration"]
        if updates["severity"] and not slots.get("severity"):
            slots["severity"] = updates["severity"]
        if updates["history_note"]:
            slots["history_notes"].append(updates["history_note"])
        if session["asked_stages"] and session["asked_stages"][-1] == "associated_symptoms":
            slots["associated_symptoms"].append(clean_text)
        if session["asked_stages"] and session["asked_stages"][-1] == "confirmation" and _AFFIRM_RE.search(clean_text):
            slots["confirmed"] = True

        # 3. Retrieve relevant patient-specific medical memory
        relevant = self.store.retrieve_relevant_memories(session["patient_id"], clean_text, limit=4)

        # 4. Determine next safe intake question
        next_stage, default_reply = _safe_next_question(slots, session["asked_stages"])
        reply = default_reply
        provider = "intake_state_machine"

        t_llm = time.perf_counter()
        if use_llm:
            mem_lines = [f"- [{m['source_status']}] ({m['category']}) {m['content']}" for m in relevant]
            prompt = (
                "You are Cedalion's AI Patient Assistant conducting a pre-doctor intake video call.\n"
                "RULES:\n"
                "- Do NOT diagnose, prescribe, or change medications.\n"
                "- Do NOT repeat questions already answered.\n"
                "- Ask ONE short, empathetic follow-up question.\n"
                f"- Collected slots so far: {json.dumps(slots)}\n"
                f"- Relevant patient memory:\n" + ("\n".join(mem_lines) if mem_lines else "- none") + "\n"
                f"- Latest patient message ({input_mode}): {clean_text}\n"
                f"- Suggested next intake focus: {next_stage}\n"
                "Respond in 1-2 short sentences suitable for text-to-speech."
            )
            try:
                if llm_caller is not None:
                    llm_text, prov = await asyncio.wait_for(llm_caller(prompt), timeout=15.0)
                else:
                    from cedalion.language.context_sentence_composer import (
                        _call_gemini_fallback_sync,
                        _call_qwen_local_sync,
                    )

                    try:
                        llm_text, prov = await asyncio.wait_for(
                            asyncio.to_thread(_call_qwen_local_sync, prompt, 90),
                            timeout=15.0,
                        )
                    except Exception:
                        llm_text, prov = await asyncio.wait_for(
                            asyncio.to_thread(_call_gemini_fallback_sync, prompt),
                            timeout=15.0,
                        )
                if llm_text and len(llm_text.strip()) <= 360:
                    reply = llm_text.strip()
                    provider = prov
            except Exception as exc:  # noqa: BLE001
                logger.debug("AI assistant LLM unavailable (%s); using safe intake state machine.", exc)
        latency_ms = round((time.perf_counter() - t_llm) * 1000.0, 2)

        if next_stage not in session["asked_stages"]:
            session["asked_stages"].append(next_stage)
        session["messages"].append(
            {
                "role": "assistant",
                "text": reply,
                "stage": next_stage,
                "provider": provider,
                "latency_ms": latency_ms,
                "timestamp": _utc_now_iso(),
            }
        )
        self.store.save_session_state(session)
        return {
            "session_id": session_id,
            "reply": reply,
            "stage": next_stage,
            "emergency_alert": False,
            "emergency_flags": session["emergency_flags"],
            "provider": provider,
            "latency_ms": latency_ms,
            "slots": slots,
            "relevant_memory": relevant,
        }

    def generate_memo(self, session_id: str) -> dict[str, Any]:
        session = self.store.get_session(session_id)
        if session is None:
            raise KeyError(f"AI consultation session '{session_id}' not found.")

        slots = session["slots"]
        patient_msgs = [m for m in session["messages"] if m["role"] == "patient"]
        memories = self.store.list_memories(session["patient_id"])
        doctor_confirmed_mem = [m for m in memories if m["source_status"] == "doctor_confirmed"]

        unanswered: list[str] = []
        if not slots.get("symptoms"):
            unanswered.append("Primary symptoms / concerns not clearly stated.")
        if not slots.get("duration"):
            unanswered.append("Symptom onset / duration not yet collected.")
        if not slots.get("severity"):
            unanswered.append("Symptom severity not yet collected.")
        if not slots.get("history_notes"):
            unanswered.append("Relevant medical history / allergies / current medications not yet collected.")

        syms_str = ", ".join(slots.get("symptoms") or []) or "none specifically identified"
        dur_str = slots.get("duration") or "not provided"
        sev_str = slots.get("severity") or "not provided"
        summary = (
            f"AI-generated intake summary (patient-reported, not doctor-verified): "
            f"Patient reported {syms_str}; duration: {dur_str}; severity: {sev_str}. "
            f"{len(patient_msgs)} patient message(s) recorded."
        )
        if session["emergency_flags"]:
            summary += f" URGENT warning signs flagged: {', '.join(session['emergency_flags'])}."

        memo_id = f"aimemo-{uuid.uuid4().hex[:10]}"
        memo = {
            "memo_id": memo_id,
            "session_id": session_id,
            "patient_id": session["patient_id"],
            "ai_generated": True,
            "label": "AI-Generated Patient Intake Memo — Requires Doctor Review",
            "consultation_datetime": session["created_at"],
            "patient_reported_concerns": [m["text"] for m in patient_msgs],
            "symptoms_and_duration": {
                "symptoms": slots.get("symptoms") or [],
                "duration": slots.get("duration"),
                "severity": slots.get("severity"),
                "associated_symptoms": slots.get("associated_symptoms") or [],
            },
            "answers_collected": [
                {"input_mode": m.get("input_mode", "text"), "text": m["text"], "source_keywords": m.get("source_keywords", [])}
                for m in patient_msgs
            ],
            "important_medical_history": {
                "doctor_confirmed": doctor_confirmed_mem,
                "patient_reported_notes": slots.get("history_notes") or [],
            },
            "unanswered_questions": unanswered,
            "ai_summary": summary,
            "suggested_doctor_followup": (
                "Urgent immediate medical evaluation recommended."
                if session["emergency_flags"]
                else "Doctor should review patient-reported symptoms, confirm duration/severity, and decide on next steps."
            ),
            "emergency_flag": bool(session["emergency_flags"]),
            "emergency_flags": session["emergency_flags"],
            "doctor_review_status": "pending_patient_review",
            "prescriptions_created": False,
        }
        self.store.save_memo(memo)

        # Store memo summary as patient_reported memory (never doctor_confirmed!)
        self.store.add_memory(
            patient_id=session["patient_id"],
            category="consultation_memo",
            content=summary,
            source_status="patient_reported",
            consultation_id=session_id,
        )
        session["status"] = "completed"
        self.store.save_session_state(session)
        return memo
