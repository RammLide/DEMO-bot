from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from business_profile import REMINDER_VISIT_TEXT
from database import Database
from utils.datetime_utils import build_visit_datetime, get_timezone


class ReminderService:
    def __init__(
        self,
        scheduler: AsyncIOScheduler,
        bot: Bot,
        db: Database,
        timezone: str,
    ) -> None:
        self.scheduler = scheduler
        self.bot = bot
        self.db = db
        self.timezone = timezone

    @staticmethod
    def _job_id(appointment_id: int) -> str:
        return f"reminder_{appointment_id}"

    async def restore_jobs(self) -> None:
        appointments = await self.db.get_active_appointments_for_reminders(self.timezone)
        for appointment in appointments:
            await self.schedule_for_appointment(appointment)

    async def schedule_for_appointment(self, appointment: dict[str, Any]) -> bool:
        visit_datetime = build_visit_datetime(
            appointment["work_date"], appointment["slot_time"], self.timezone
        )
        remind_at = visit_datetime - timedelta(hours=24)
        now = datetime.now(get_timezone(self.timezone))

        if remind_at <= now:
            return False

        self.scheduler.add_job(
            self._send_reminder,
            trigger="date",
            run_date=remind_at,
            kwargs={
                "user_id": appointment["user_id"],
                "slot_time": appointment["slot_time"],
                "service_name": appointment.get("service_name") or "услугу",
                "appointment_id": appointment["id"],
            },
            id=self._job_id(int(appointment["id"])),
            replace_existing=True,
        )
        return True

    def remove_for_appointment(self, appointment_id: int) -> None:
        job_id = self._job_id(appointment_id)
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)

    async def _send_reminder(
        self,
        user_id: int,
        slot_time: str,
        service_name: str,
        appointment_id: int,
    ) -> None:
        text = (
            f"Напоминаем, что вы записаны на {service_name or REMINDER_VISIT_TEXT} завтра "
            f"в {slot_time}.\n"
            "Ждём вас"
        )
        try:
            await self.bot.send_message(user_id, text)
        finally:
            self.remove_for_appointment(appointment_id)
