"""Thread-safe SQLite persistence for Cedalion agent runs, caches, reminders, follow-ups, and memos."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from cedalion.agents.schemas import (
    AgentRunRecord,
    ConsultationExtractionOutput,
    FollowupRecord,
    MedicalMemoRecord,
    ReminderRecord,
)


class AgentsSQLiteStore:
    """Isolated SQLite storage adapter with patient-scoped keys and idempotency."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS extraction_cache (
                    patient_id TEXT NOT NULL,
                    consultation_id TEXT NOT NULL,
                    transcript_version INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    model TEXT NOT NULL,
                    extraction_json TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    thinking_tokens INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (patient_id, consultation_id, transcript_version, content_hash)
                );

                CREATE TABLE IF NOT EXISTS agent_runs (
                    run_id TEXT PRIMARY KEY,
                    consultation_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    doctor_id TEXT NOT NULL,
                    transcript_version INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_runs_patient_consult
                    ON agent_runs (patient_id, consultation_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    consultation_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    doctor_id TEXT NOT NULL,
                    dedupe_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    approved_by_doctor INTEGER NOT NULL DEFAULT 0,
                    next_trigger_at TEXT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (patient_id, dedupe_key)
                );
                CREATE INDEX IF NOT EXISTS idx_reminders_patient
                    ON reminders (patient_id, status, next_trigger_at);

                CREATE TABLE IF NOT EXISTS followups (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    consultation_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    doctor_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    resolved_date TEXT,
                    approved_by_doctor INTEGER NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_followups_patient
                    ON followups (patient_id, status, resolved_date);

                CREATE TABLE IF NOT EXISTS memos (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    consultation_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    doctor_id TEXT NOT NULL,
                    approved_by_doctor INTEGER NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memos_patient
                    ON memos (patient_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    patient_id TEXT NOT NULL,
                    reminder_id TEXT,
                    channel TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fired_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_notifications_patient
                    ON notifications (patient_id, fired_at DESC);
                """
            )

    # ------------------------------------------------------------------
    # Patient-isolated extraction cache
    # ------------------------------------------------------------------

    def get_cached_extraction(
        self,
        *,
        patient_id: str,
        consultation_id: str,
        transcript_version: int,
        content_hash: str,
    ) -> tuple[ConsultationExtractionOutput, dict[str, Any]] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT extraction_json, model, input_tokens, output_tokens, thinking_tokens
                FROM extraction_cache
                WHERE patient_id = ?
                  AND consultation_id = ?
                  AND transcript_version = ?
                  AND content_hash = ?
                """,
                (patient_id, consultation_id, transcript_version, content_hash),
            ).fetchone()
            if row is None:
                return None
            parsed = ConsultationExtractionOutput.model_validate_json(row["extraction_json"])
            meta = {
                "model": row["model"],
                "input_tokens": row["input_tokens"],
                "output_tokens": row["output_tokens"],
                "thinking_tokens": row["thinking_tokens"],
            }
            return parsed, meta

    def save_cached_extraction(
        self,
        *,
        patient_id: str,
        consultation_id: str,
        transcript_version: int,
        content_hash: str,
        model: str,
        extraction: ConsultationExtractionOutput,
        input_tokens: int,
        output_tokens: int,
        thinking_tokens: int,
        created_at: str,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO extraction_cache
                    (patient_id, consultation_id, transcript_version, content_hash, model,
                     extraction_json, input_tokens, output_tokens, thinking_tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    patient_id,
                    consultation_id,
                    transcript_version,
                    content_hash,
                    model,
                    extraction.model_dump_json(),
                    input_tokens,
                    output_tokens,
                    thinking_tokens,
                    created_at,
                ),
            )

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def save_run(self, run: AgentRunRecord) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO agent_runs
                    (run_id, consultation_id, patient_id, doctor_id, transcript_version,
                     content_hash, status, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    run.consultation_id,
                    run.patient_id,
                    run.doctor_id,
                    run.transcript_version,
                    run.content_hash,
                    run.status,
                    run.model_dump_json(),
                    run.created_at,
                    run.updated_at,
                ),
            )

    def get_run(self, run_id: str) -> AgentRunRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM agent_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            return AgentRunRecord.model_validate_json(row["payload_json"])

    def get_latest_run_by_hash(
        self,
        *,
        patient_id: str,
        consultation_id: str,
        transcript_version: int,
        content_hash: str,
    ) -> AgentRunRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT payload_json FROM agent_runs
                WHERE patient_id = ?
                  AND consultation_id = ?
                  AND transcript_version = ?
                  AND content_hash = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (patient_id, consultation_id, transcript_version, content_hash),
            ).fetchone()
            if row is None:
                return None
            return AgentRunRecord.model_validate_json(row["payload_json"])

    # ------------------------------------------------------------------
    # Reminders (duplicate-safe via UNIQUE(patient_id, dedupe_key))
    # ------------------------------------------------------------------

    def upsert_reminder(self, reminder: ReminderRecord) -> tuple[ReminderRecord, bool]:
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                """
                SELECT payload_json FROM reminders
                WHERE patient_id = ? AND dedupe_key = ? AND id <> ?
                """,
                (reminder.patient_id, reminder.dedupe_key, reminder.id),
            ).fetchone()
            if existing is not None:
                return ReminderRecord.model_validate_json(existing["payload_json"]), False

            conn.execute(
                """
                INSERT OR REPLACE INTO reminders
                    (id, run_id, consultation_id, patient_id, doctor_id, dedupe_key,
                     status, approved_by_doctor, next_trigger_at, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reminder.id,
                    reminder.run_id,
                    reminder.consultation_id,
                    reminder.patient_id,
                    reminder.doctor_id,
                    reminder.dedupe_key,
                    reminder.status,
                    1 if reminder.approved_by_doctor else 0,
                    reminder.next_trigger_at,
                    reminder.model_dump_json(),
                    reminder.created_at,
                    reminder.updated_at,
                ),
            )
            return reminder, True

    def get_reminder(self, reminder_id: str) -> ReminderRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM reminders WHERE id = ?",
                (reminder_id,),
            ).fetchone()
            return ReminderRecord.model_validate_json(row["payload_json"]) if row else None

    def list_reminders(
        self,
        *,
        patient_id: str | None = None,
        consultation_id: str | None = None,
        status: str | None = None,
        approved_only: bool = False,
    ) -> list[ReminderRecord]:
        sql = "SELECT payload_json FROM reminders WHERE 1=1"
        params: list[Any] = []
        if patient_id:
            sql += " AND patient_id = ?"
            params.append(patient_id)
        if consultation_id:
            sql += " AND consultation_id = ?"
            params.append(consultation_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        if approved_only:
            sql += " AND approved_by_doctor = 1"
        sql += " ORDER BY created_at DESC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [ReminderRecord.model_validate_json(r["payload_json"]) for r in rows]

    # ------------------------------------------------------------------
    # Follow-ups
    # ------------------------------------------------------------------

    def upsert_followup(self, followup: FollowupRecord) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO followups
                    (id, run_id, consultation_id, patient_id, doctor_id, status,
                     resolved_date, approved_by_doctor, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    followup.id,
                    followup.run_id,
                    followup.consultation_id,
                    followup.patient_id,
                    followup.doctor_id,
                    followup.status,
                    followup.resolved_date,
                    1 if followup.approved_by_doctor else 0,
                    followup.model_dump_json(),
                    followup.created_at,
                    followup.updated_at,
                ),
            )

    def get_followup(self, followup_id: str) -> FollowupRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM followups WHERE id = ?",
                (followup_id,),
            ).fetchone()
            return FollowupRecord.model_validate_json(row["payload_json"]) if row else None

    def list_followups(
        self,
        *,
        patient_id: str | None = None,
        consultation_id: str | None = None,
        status: str | None = None,
        approved_only: bool = False,
    ) -> list[FollowupRecord]:
        sql = "SELECT payload_json FROM followups WHERE 1=1"
        params: list[Any] = []
        if patient_id:
            sql += " AND patient_id = ?"
            params.append(patient_id)
        if consultation_id:
            sql += " AND consultation_id = ?"
            params.append(consultation_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        if approved_only:
            sql += " AND approved_by_doctor = 1"
        sql += " ORDER BY created_at DESC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [FollowupRecord.model_validate_json(r["payload_json"]) for r in rows]

    # ------------------------------------------------------------------
    # Medical Memos
    # ------------------------------------------------------------------

    def upsert_memo(self, memo: MedicalMemoRecord) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memos
                    (id, run_id, consultation_id, patient_id, doctor_id,
                     approved_by_doctor, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memo.id,
                    memo.run_id,
                    memo.consultation_id,
                    memo.patient_id,
                    memo.doctor_id,
                    1 if memo.approved_by_doctor else 0,
                    memo.model_dump_json(),
                    memo.created_at,
                    memo.updated_at,
                ),
            )

    def get_memo(self, memo_id: str) -> MedicalMemoRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM memos WHERE id = ?",
                (memo_id,),
            ).fetchone()
            return MedicalMemoRecord.model_validate_json(row["payload_json"]) if row else None

    def list_memos(
        self,
        *,
        patient_id: str | None = None,
        approved_only: bool = True,
    ) -> list[MedicalMemoRecord]:
        sql = "SELECT payload_json FROM memos WHERE 1=1"
        params: list[Any] = []
        if patient_id:
            sql += " AND patient_id = ?"
            params.append(patient_id)
        if approved_only:
            sql += " AND approved_by_doctor = 1"
        sql += " ORDER BY created_at DESC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [MedicalMemoRecord.model_validate_json(r["payload_json"]) for r in rows]

    # ------------------------------------------------------------------
    # Local Notification Log
    # ------------------------------------------------------------------

    def record_notification(
        self,
        *,
        notification_id: str,
        patient_id: str,
        reminder_id: str | None,
        channel: str,
        title: str,
        body: str,
        status: str,
        fired_at: str,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO notifications
                    (id, patient_id, reminder_id, channel, title, body, status, fired_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (notification_id, patient_id, reminder_id, channel, title, body, status, fired_at),
            )

    def list_notifications(self, patient_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM notifications"
        params: list[Any] = []
        if patient_id:
            sql += " WHERE patient_id = ?"
            params.append(patient_id)
        sql += " ORDER BY fired_at DESC LIMIT 50"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [dict(r) for r in rows]
