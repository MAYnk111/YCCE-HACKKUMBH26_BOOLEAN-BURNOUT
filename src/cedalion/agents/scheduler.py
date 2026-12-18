"""Persistent APScheduler job manager and local notification adapter for approved reminders."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler

from cedalion.agents.schemas import ReminderRecord
from cedalion.agents.storage import AgentsSQLiteStore

logger = logging.getLogger(__name__)

# Global registry used by persistent APScheduler pickled job callbacks so jobs
# recover cleanly across process restarts without serializing DB connections.
_ACTIVE_STORES: dict[str, AgentsSQLiteStore] = {}


def execute_reminder_job(db_path_str: str, reminder_id: str, title: str, patient_id: str) -> None:
    """Top-level picklable APScheduler callback invoked when a scheduled reminder fires."""
    store = _ACTIVE_STORES.get(db_path_str)
    if store is None:
        store = AgentsSQLiteStore(Path(db_path_str))
        _ACTIVE_STORES[db_path_str] = store

    reminder = store.get_reminder(reminder_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    if reminder is not None and reminder.status in {"cancelled", "completed"}:
        return

    body = title
    if reminder is not None and reminder.dose and reminder.unit:
        body = f"{reminder.medication_name or reminder.title}: {reminder.dose} {reminder.unit} ({reminder.frequency or 'scheduled'})"

    store.record_notification(
        notification_id=f"notif-{uuid4().hex[:12]}",
        patient_id=patient_id,
        reminder_id=reminder_id,
        channel="local_notification_adapter",
        title=f"Cedalion Reminder: {title}",
        body=body,
        status="delivered_local",
        fired_at=now_iso,
    )
    logger.info("Local notification delivered for reminder_id=%s", reminder_id)


class PersistentReminderScheduler:
    """APScheduler-backed persistent reminder engine with restart recovery."""

    def __init__(self, store: AgentsSQLiteStore, timezone_name: str = "Asia/Kolkata") -> None:
        self._store = store
        self._db_key = str(store.db_path.resolve())
        _ACTIVE_STORES[self._db_key] = store
        self._tz = ZoneInfo(timezone_name)
        jobstore_url = f"sqlite:///{store.db_path.resolve().as_posix()}"
        self._jobstore = SQLAlchemyJobStore(url=jobstore_url)
        self._scheduler = BackgroundScheduler(
            jobstores={"default": self._jobstore},
            timezone=self._tz,
        )
        self._started = False

    def start(self) -> None:
        if not self._started:
            self._scheduler.start()
            self._started = True
            self.recover_active_reminders()

    def shutdown(self) -> None:
        if self._started:
            self._scheduler.shutdown(wait=False)
            self._started = False
        try:
            self._jobstore.engine.dispose()
        except Exception:
            pass

    def recover_active_reminders(self) -> int:
        """Ensure all approved active reminders in SQLite have live scheduler jobs."""
        recovered = 0
        for rem in self._store.list_reminders(approved_only=True):
            if rem.status in {"active", "snoozed"} and not rem.negated and not rem.needs_confirmation:
                job_id = f"rem:{rem.id}"
                if self._scheduler.get_job(job_id) is None:
                    self.schedule_reminder(rem)
                    recovered += 1
        return recovered

    def schedule_reminder(self, reminder: ReminderRecord) -> str | None:
        if not reminder.approved_by_doctor:
            raise ValueError("Cannot schedule unapproved reminder.")
        if reminder.negated or reminder.needs_confirmation:
            return None
        if not self._started:
            self.start()

        job_id = f"rem:{reminder.id}"
        now_local = datetime.now(self._tz)
        run_dt = now_local + timedelta(minutes=1)
        if reminder.next_trigger_at:
            try:
                parsed = datetime.fromisoformat(reminder.next_trigger_at)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=self._tz)
                if parsed > now_local:
                    run_dt = parsed
            except ValueError:
                pass

        if reminder.schedule_kind == "recurring" and reminder.interval_hours:
            self._scheduler.add_job(
                execute_reminder_job,
                trigger="interval",
                hours=reminder.interval_hours,
                start_date=run_dt,
                id=job_id,
                replace_existing=True,
                args=[self._db_key, reminder.id, reminder.title, reminder.patient_id],
            )
        else:
            self._scheduler.add_job(
                execute_reminder_job,
                trigger="date",
                run_date=run_dt,
                id=job_id,
                replace_existing=True,
                args=[self._db_key, reminder.id, reminder.title, reminder.patient_id],
            )
        return job_id

    def schedule_synthetic_test_reminder(
        self,
        *,
        reminder: ReminderRecord,
        delay_seconds: int = 35,
    ) -> str:
        if not self._started:
            self.start()
        run_dt = datetime.now(self._tz) + timedelta(seconds=delay_seconds)
        job_id = f"rem:{reminder.id}"
        self._scheduler.add_job(
            execute_reminder_job,
            trigger="date",
            run_date=run_dt,
            id=job_id,
            replace_existing=True,
            args=[self._db_key, reminder.id, reminder.title, reminder.patient_id],
        )
        return run_dt.isoformat()

    def snooze_reminder(self, reminder: ReminderRecord, minutes: int) -> ReminderRecord:
        if not self._started:
            self.start()
        tz = ZoneInfo(reminder.timezone)
        target = datetime.now(tz) + timedelta(minutes=minutes)
        updated = reminder.model_copy(
            update={
                "status": "snoozed",
                "snoozed_until": target.isoformat(),
                "next_trigger_at": target.isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.upsert_reminder(updated)
        self._scheduler.add_job(
            execute_reminder_job,
            trigger="date",
            run_date=target,
            id=f"rem:{reminder.id}",
            replace_existing=True,
            args=[self._db_key, reminder.id, reminder.title, reminder.patient_id],
        )
        return updated

    def cancel_reminder(self, reminder: ReminderRecord) -> ReminderRecord:
        job_id = f"rem:{reminder.id}"
        if self._started and self._scheduler.get_job(job_id) is not None:
            self._scheduler.remove_job(job_id)
        updated = reminder.model_copy(
            update={
                "status": "cancelled",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.upsert_reminder(updated)
        return updated

    def acknowledge_reminder(self, reminder: ReminderRecord) -> ReminderRecord:
        next_status = "completed" if reminder.schedule_kind == "one_time" else "acknowledged"
        updated = reminder.model_copy(
            update={
                "status": next_status,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.upsert_reminder(updated)
        return updated

    def list_jobs(self) -> list[dict[str, Any]]:
        if not self._started:
            return []
        return [
            {
                "id": job.id,
                "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
            }
            for job in self._scheduler.get_jobs()
        ]

    def status(self) -> dict[str, Any]:
        return {
            "running": self._started,
            "jobstore": "sqlite_persistent",
            "scheduled_jobs": len(self.list_jobs()),
            "notification_adapter": "local_notification_adapter (Firebase skipped: no device token/creds)",
        }
