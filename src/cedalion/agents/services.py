"""Three deterministic post-consultation agents: Smart Reminder, Follow-up, and Medical Memo."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from cedalion.agents.schemas import (
    ExtractedFollowup,
    ExtractedMemo,
    ExtractedReminder,
    FollowupRecord,
    MedicalMemoRecord,
    ReminderRecord,
)
from cedalion.language.text_to_isl import TextToISLConverter

_TIME_HHMM_RE = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.IGNORECASE)
_IN_DAYS_RE = re.compile(r"\b(?:in|after)\s+(\d+)\s+days?\b", re.IGNORECASE)
_IN_WEEKS_RE = re.compile(r"\b(?:in|after)\s+(\d+)\s+weeks?\b", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_WEEKDAY_MAP = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def parse_consultation_dt(timestamp_iso: str | None, timezone_name: str) -> datetime:
    tz = ZoneInfo(timezone_name)
    if timestamp_iso:
        dt = datetime.fromisoformat(timestamp_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    return datetime.now(tz)


def parse_clock_time(time_expr: str | None) -> tuple[int, int] | None:
    if not time_expr:
        return None
    clean = time_expr.strip().lower()
    named = {"morning": (8, 0), "afternoon": (13, 0), "evening": (19, 0), "night": (21, 0), "bedtime": (22, 0)}
    if clean in named:
        return named[clean]
    m = _TIME_HHMM_RE.match(clean)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = m.group(3)
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def resolve_relative_date(
    *,
    expr: str | None,
    pre_resolved: str | None,
    base_dt: datetime,
) -> str | None:
    """Resolve relative follow-up date phrases deterministically in consultation timezone."""
    if pre_resolved and _ISO_DATE_RE.match(pre_resolved.strip()):
        return pre_resolved.strip()
    if not expr:
        return None
    text = expr.strip().lower()
    iso_m = _ISO_DATE_RE.search(text)
    if iso_m:
        return iso_m.group(1)
    if "today" in text:
        return base_dt.date().isoformat()
    if "tomorrow" in text:
        return (base_dt + timedelta(days=1)).date().isoformat()
    days_m = _IN_DAYS_RE.search(text)
    if days_m:
        return (base_dt + timedelta(days=int(days_m.group(1)))).date().isoformat()
    weeks_m = _IN_WEEKS_RE.search(text)
    if weeks_m:
        return (base_dt + timedelta(weeks=int(weeks_m.group(1)))).date().isoformat()
    for day_name, weekday_idx in _WEEKDAY_MAP.items():
        if day_name in text:
            delta = (weekday_idx - base_dt.weekday()) % 7
            if delta == 0:
                delta = 7
            return (base_dt + timedelta(days=delta)).date().isoformat()
    return None


class SmartReminderAgent:
    """Deterministic schedule builder preserving exact dosage, frequency, and negation."""

    @staticmethod
    def _infer_interval_hours(rem: ExtractedReminder) -> int | None:
        if rem.interval_hours:
            return rem.interval_hours
        freq = (rem.frequency or "").lower()
        if "twice" in freq or "2 times" in freq or "bid" in freq:
            return 12
        if "thrice" in freq or "3 times" in freq or "tid" in freq:
            return 8
        if "once" in freq or "daily" in freq or "bed" in freq or "dinner" in freq or "breakfast" in freq:
            return 24
        m = re.search(r"every\s+(\d+)\s*hours?", freq)
        if m:
            return int(m.group(1))
        return None

    def build_proposals(
        self,
        *,
        run_id: str,
        consultation_id: str,
        patient_id: str,
        doctor_id: str,
        extracted: list[ExtractedReminder],
        consultation_dt: datetime,
        timezone_name: str,
    ) -> list[ReminderRecord]:
        now_iso = datetime.now(timezone.utc).isoformat()
        records: list[ReminderRecord] = []
        seen_keys: set[str] = set()
        for rem in extracted:
            clock = parse_clock_time(rem.time_of_day)
            interval_h = self._infer_interval_hours(rem)
            needs_confirm = False
            ambig = rem.ambiguity_reason

            if rem.negated:
                # Negated medication instruction is preserved as an explicit safety alert, not a dose schedule.
                next_trigger = None
            elif clock is None:
                needs_confirm = True
                ambig = ambig or "Exact time of day not stated; confirm schedule time before activation."
                next_trigger = None
            else:
                if ambig:
                    needs_confirm = True
                candidate_dt = consultation_dt.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
                if candidate_dt <= consultation_dt:
                    candidate_dt += timedelta(days=1)
                next_trigger = candidate_dt.isoformat()

            dedupe_raw = "|".join(
                [
                    patient_id,
                    consultation_id,
                    rem.category,
                    rem.title.strip().lower(),
                    (rem.medication_name or "").strip().lower(),
                    (rem.dose or "").strip().lower(),
                    (rem.unit or "").strip().lower(),
                    (rem.time_of_day or "").strip().lower(),
                    "neg" if rem.negated else "pos",
                ]
            )
            dedupe_key = hashlib.sha256(dedupe_raw.encode("utf-8")).hexdigest()[:24]
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            records.append(
                ReminderRecord(
                    id=f"rem-{uuid4().hex[:12]}",
                    run_id=run_id,
                    consultation_id=consultation_id,
                    patient_id=patient_id,
                    doctor_id=doctor_id,
                    category=rem.category,
                    title=rem.title,
                    medication_name=rem.medication_name,
                    dose=rem.dose,
                    unit=rem.unit,
                    frequency=rem.frequency,
                    schedule_kind=rem.schedule_kind,
                    time_of_day=rem.time_of_day,
                    interval_hours=interval_h,
                    duration_days=rem.duration_days,
                    timezone=timezone_name,
                    negated=rem.negated,
                    needs_confirmation=needs_confirm,
                    ambiguity_reason=ambig,
                    status="pending_confirmation" if needs_confirm else "proposed",
                    next_trigger_at=next_trigger,
                    dedupe_key=dedupe_key,
                    source_segment_ids=rem.source_segment_ids,
                    approved_by_doctor=False,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
            )
        return records


class FollowupAgent:
    """Deterministic follow-up resolver, overdue detector, and progress summary builder."""

    def build_proposals(
        self,
        *,
        run_id: str,
        consultation_id: str,
        patient_id: str,
        doctor_id: str,
        extracted: list[ExtractedFollowup],
        consultation_dt: datetime,
        timezone_name: str,
    ) -> list[FollowupRecord]:
        now_tz = datetime.now(ZoneInfo(timezone_name))
        now_iso = datetime.now(timezone.utc).isoformat()
        records: list[FollowupRecord] = []

        for fu in extracted:
            resolved = resolve_relative_date(
                expr=fu.target_date_expression,
                pre_resolved=fu.resolved_date,
                base_dt=consultation_dt,
            )
            is_overdue = False
            if resolved:
                try:
                    is_overdue = datetime.fromisoformat(resolved).date() < now_tz.date()
                except ValueError:
                    is_overdue = False

            records.append(
                FollowupRecord(
                    id=f"fu-{uuid4().hex[:12]}",
                    run_id=run_id,
                    consultation_id=consultation_id,
                    patient_id=patient_id,
                    doctor_id=doctor_id,
                    purpose=fu.purpose,
                    target_date_expression=fu.target_date_expression,
                    resolved_date=resolved,
                    timezone=timezone_name,
                    tests_ordered=fu.tests_ordered,
                    checkin_prompt=fu.checkin_prompt or "Please share symptom progress before your follow-up.",
                    urgency=fu.urgency,
                    status="pending",
                    booking_confirmed=False,
                    is_overdue=is_overdue,
                    source_segment_ids=fu.source_segment_ids,
                    approved_by_doctor=False,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
            )
        return records

    @staticmethod
    def apply_checkin(
        *,
        followup: FollowupRecord,
        progress_status: str,
        notes: str,
        completed: bool,
    ) -> FollowupRecord:
        """Record patient check-in and create doctor summary without changing treatment."""
        now_iso = datetime.now(timezone.utc).isoformat()
        history = list(followup.checkin_history)
        history.append(
            {
                "timestamp": now_iso,
                "progress_status": progress_status,
                "notes": notes.strip(),
            }
        )
        summary = (
            f"Doctor Review Summary: Patient reported '{progress_status}' — \"{notes.strip()}\". "
            "No treatment changes made automatically."
        )
        next_status = "completed" if completed else followup.status
        return followup.model_copy(
            update={
                "status": next_status,
                "latest_checkin_summary": summary,
                "checkin_history": history,
                "updated_at": now_iso,
            }
        )


class MedicalMemoAgent:
    """Deterministic structured memo formatter and ISL accessibility text bridge."""

    def __init__(self, text_to_isl: TextToISLConverter | None = None) -> None:
        self._text_to_isl = text_to_isl or TextToISLConverter()

    def format_memo_text(self, memo: ExtractedMemo) -> str:
        sections = [
            f"Patient Symptoms: {'; '.join(memo.patient_symptoms) or 'None recorded'}",
            f"Doctor Observations: {'; '.join(memo.doctor_observations) or 'None recorded'}",
            f"Diagnosis (Doctor-stated): {memo.diagnosis or 'Not explicitly stated'}",
            f"Medication Instructions: {'; '.join(memo.medication_instructions) or 'None'}",
            f"Tests & Care Instructions: {'; '.join(memo.tests_and_care) or 'None'}",
            f"Follow-up Requirements: {'; '.join(memo.followup_requirements) or 'None'}",
            f"Important Warnings: {'; '.join(memo.warnings) or 'None'}",
            f"Source Segments: {', '.join(memo.source_segment_ids) or 'N/A'}",
        ]
        return "\n".join(sections)

    def build_accessible_isl(self, memo: ExtractedMemo) -> tuple[str, list[str]]:
        parts = (
            memo.medication_instructions
            + memo.tests_and_care
            + memo.followup_requirements
            + memo.warnings
        )
        plain = ". ".join(p.strip().rstrip(".") for p in parts if p.strip())
        if not plain:
            plain = ". ".join(memo.doctor_observations) or "Follow doctor instructions."
        conv = self._text_to_isl.convert(plain)
        return conv.high_contrast_caption, conv.glosses

    def build_proposal(
        self,
        *,
        run_id: str,
        consultation_id: str,
        patient_id: str,
        doctor_id: str,
        extracted: ExtractedMemo,
    ) -> MedicalMemoRecord:
        now_iso = datetime.now(timezone.utc).isoformat()
        formatted = self.format_memo_text(extracted)
        isl_text, isl_glosses = self.build_accessible_isl(extracted)
        return MedicalMemoRecord(
            id=f"memo-{uuid4().hex[:12]}",
            run_id=run_id,
            consultation_id=consultation_id,
            patient_id=patient_id,
            doctor_id=doctor_id,
            patient_symptoms=extracted.patient_symptoms,
            doctor_observations=extracted.doctor_observations,
            diagnosis=extracted.diagnosis,
            medication_instructions=extracted.medication_instructions,
            tests_and_care=extracted.tests_and_care,
            followup_requirements=extracted.followup_requirements,
            warnings=extracted.warnings,
            formatted_text=formatted,
            accessible_isl_text=isl_text,
            isl_glosses=isl_glosses,
            source_segment_ids=extracted.source_segment_ids,
            approved_by_doctor=False,
            edited_by_doctor=False,
            created_at=now_iso,
            updated_at=now_iso,
        )
