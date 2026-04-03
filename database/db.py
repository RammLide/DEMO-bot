from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite

from business_profile import DEFAULT_PORTFOLIO_URL, DEFAULT_SERVICES
from utils.datetime_utils import build_visit_datetime, get_booking_window, get_timezone


class BookingError(Exception):
    pass


@dataclass(slots=True)
class AppointmentView:
    id: int
    user_id: int
    user_name: str
    user_phone: str
    date: str
    slot_time: str
    status: str


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)

    async def init(self) -> None:
        # Создаем базовые таблицы и индексы, если их нет.
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS work_days (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    work_date TEXT NOT NULL UNIQUE,
                    is_closed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS slots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    work_day_id INTEGER NOT NULL,
                    slot_time TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(work_day_id, slot_time),
                    FOREIGN KEY(work_day_id) REFERENCES work_days(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS services (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS portfolio_sections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS portfolio_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    section_id INTEGER NOT NULL,
                    item_type TEXT NOT NULL,
                    title TEXT,
                    url TEXT,
                    file_id TEXT,
                    caption TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(section_id) REFERENCES portfolio_sections(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    slot_id INTEGER NOT NULL,
                    service_id INTEGER,
                    client_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    canceled_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY(slot_id) REFERENCES slots(id) ON DELETE CASCADE,
                    FOREIGN KEY(service_id) REFERENCES services(id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_appointments_user_status
                    ON appointments(user_id, status);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_slot_active
                    ON appointments(slot_id)
                    WHERE status = 'active';
                CREATE INDEX IF NOT EXISTS idx_slots_work_day
                    ON slots(work_day_id, is_active);
                CREATE INDEX IF NOT EXISTS idx_services_active
                    ON services(is_active);
                CREATE INDEX IF NOT EXISTS idx_portfolio_sections_active
                    ON portfolio_sections(is_active);
                CREATE INDEX IF NOT EXISTS idx_portfolio_items_section
                    ON portfolio_items(section_id, is_active);

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                -- Мягкая миграция для старых БД без partial unique index.
                DROP INDEX IF EXISTS idx_appointments_slot;
                """
            )

            if not await self._column_exists(db, "appointments", "service_id"):
                await db.execute("ALTER TABLE appointments ADD COLUMN service_id INTEGER")

            if await self._table_is_empty(db, "services"):
                default_services = DEFAULT_SERVICES or [("Френч", 1000), ("Квадрат", 500)]
                await db.executemany(
                    "INSERT INTO services (name, price, is_active) VALUES (?, ?, 1)",
                    default_services,
                )

            await db.execute(
                """
                INSERT INTO app_settings (key, value)
                SELECT 'portfolio_url', ?
                WHERE NOT EXISTS (SELECT 1 FROM app_settings WHERE key = 'portfolio_url')
                """,
                (DEFAULT_PORTFOLIO_URL,),
            )

            await db.commit()

    async def add_or_update_user(
        self, user_id: int, username: str | None, full_name: str | None
    ) -> None:
        query = """
            INSERT INTO users (id, username, full_name)
            VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(query, (user_id, username, full_name))
            await db.commit()

    async def add_work_day(self, work_date: str) -> None:
        query = """
            INSERT INTO work_days (work_date, is_closed)
            VALUES (?, 0)
            ON CONFLICT(work_date) DO UPDATE SET is_closed = 0
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(query, (work_date,))
            await db.commit()

    async def set_day_closed(self, work_date: str, closed: bool) -> bool:
        query = """
            UPDATE work_days
            SET is_closed = ?
            WHERE work_date = ?
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (1 if closed else 0, work_date))
            await db.commit()
            return cursor.rowcount > 0

    async def add_slot(self, work_date: str, slot_time: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            day_id = await self._ensure_work_day_with_conn(db, work_date)
            query = """
                INSERT INTO slots (work_day_id, slot_time, is_active)
                VALUES (?, ?, 1)
                ON CONFLICT(work_day_id, slot_time)
                DO UPDATE SET is_active = 1
            """
            await db.execute(query, (day_id, slot_time))
            await db.commit()
            return True

    async def remove_slot(self, work_date: str, slot_time: str) -> bool:
        query = """
            UPDATE slots
            SET is_active = 0
            WHERE id IN (
                SELECT s.id
                FROM slots s
                JOIN work_days wd ON wd.id = s.work_day_id
                LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
                WHERE wd.work_date = ? AND s.slot_time = ?
                  AND s.is_active = 1
                  AND a.id IS NULL
            )
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (work_date, slot_time))
            await db.commit()
            return cursor.rowcount > 0

    async def get_free_slots_for_date(self, work_date: str) -> list[str]:
        query = """
            SELECT s.slot_time
            FROM slots s
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
            WHERE wd.work_date = ?
              AND s.is_active = 1
              AND a.id IS NULL
            ORDER BY s.slot_time ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (work_date,))
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def get_available_dates(self, tz_name: str) -> list[str]:
        start_date, end_date = get_booking_window(tz_name)
        now = datetime.now(get_timezone(tz_name))
        today = now.date().isoformat()
        current_time = now.strftime("%H:%M")
        query = """
            SELECT DISTINCT wd.work_date
            FROM work_days wd
            JOIN slots s ON s.work_day_id = wd.id
            LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
            WHERE wd.is_closed = 0
              AND s.is_active = 1
              AND a.id IS NULL
              AND wd.work_date BETWEEN ? AND ?
              AND (wd.work_date > ? OR s.slot_time >= ?)
            ORDER BY wd.work_date ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                query,
                (start_date.isoformat(), end_date.isoformat(), today, current_time),
            )
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def get_available_slots(self, work_date: str, tz_name: str | None = None) -> list[str]:
        query = """
            SELECT s.slot_time
            FROM slots s
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
            WHERE wd.work_date = ?
              AND wd.is_closed = 0
              AND s.is_active = 1
              AND a.id IS NULL
            ORDER BY s.slot_time ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (work_date,))
            rows = await cursor.fetchall()
            slot_times = [row[0] for row in rows]

        if tz_name:
            now = datetime.now(get_timezone(tz_name))
            if work_date == now.date().isoformat():
                now_time = now.strftime("%H:%M")
                slot_times = [slot for slot in slot_times if slot >= now_time]

        return slot_times

    async def user_has_active_appointment(self, user_id: int) -> bool:
        query = """
            SELECT 1
            FROM appointments
            WHERE user_id = ? AND status = 'active'
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (user_id,))
            row = await cursor.fetchone()
            return row is not None

    async def create_appointment(
        self,
        user_id: int,
        work_date: str,
        slot_time: str,
        service_id: int,
        client_name: str,
        phone: str,
        tz_name: str | None = None,
    ) -> dict[str, Any]:
        # Дополнительная защита от записи в уже прошедшее время.
        if tz_name:
            now = datetime.now(get_timezone(tz_name))
            if work_date == now.date().isoformat() and slot_time < now.strftime("%H:%M"):
                raise BookingError("Это время уже прошло")

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            db.row_factory = aiosqlite.Row
            try:
                await db.execute("BEGIN IMMEDIATE")

                has_query = """
                    SELECT 1
                    FROM appointments
                    WHERE user_id = ? AND status = 'active'
                    LIMIT 1
                """
                has_cursor = await db.execute(has_query, (user_id,))
                if await has_cursor.fetchone():
                    raise BookingError("У вас уже есть активная запись")

                service_query = """
                    SELECT id
                    FROM services
                    WHERE id = ? AND is_active = 1
                    LIMIT 1
                """
                service_cursor = await db.execute(service_query, (service_id,))
                if not await service_cursor.fetchone():
                    raise BookingError("Выбранная услуга недоступна")

                slot_query = """
                    SELECT s.id AS slot_id
                    FROM slots s
                    JOIN work_days wd ON wd.id = s.work_day_id
                    LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
                    WHERE wd.work_date = ?
                      AND wd.is_closed = 0
                      AND s.is_active = 1
                      AND s.slot_time = ?
                      AND a.id IS NULL
                    LIMIT 1
                """
                slot_cursor = await db.execute(slot_query, (work_date, slot_time))
                slot_row = await slot_cursor.fetchone()

                if not slot_row:
                    raise BookingError("Выбранный слот уже недоступен")

                insert_query = """
                    INSERT INTO appointments (user_id, slot_id, service_id, client_name, phone, status)
                    VALUES (?, ?, ?, ?, ?, 'active')
                """
                insert_cursor = await db.execute(
                    insert_query,
                    (user_id, slot_row["slot_id"], service_id, client_name, phone),
                )
                appointment_id = insert_cursor.lastrowid
                await db.commit()
            except sqlite3.IntegrityError as exc:
                await db.rollback()
                raise BookingError("Слот уже занят") from exc
            except BookingError:
                await db.rollback()
                raise
            except Exception:
                await db.rollback()
                raise

        return await self.get_appointment_by_id(appointment_id)

    async def cancel_appointment_by_user(self, user_id: int) -> dict[str, Any] | None:
        # Меняем только статус записи, чтобы слот снова считался свободным.
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN IMMEDIATE")

            find_query = """
                SELECT a.id
                FROM appointments a
                WHERE a.user_id = ?
                  AND a.status = 'active'
                LIMIT 1
            """
            cursor = await db.execute(find_query, (user_id,))
            row = await cursor.fetchone()
            if not row:
                await db.rollback()
                return None

            update_query = """
                UPDATE appointments
                SET status = 'cancelled', canceled_at = ?
                WHERE id = ?
            """
            await db.execute(update_query, (datetime.utcnow().isoformat(), row["id"]))
            await db.commit()

            return await self.get_appointment_by_id(row["id"])

    async def cancel_appointment_by_id(self, appointment_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN IMMEDIATE")

            find_query = """
                SELECT id
                FROM appointments
                WHERE id = ? AND status = 'active'
                LIMIT 1
            """
            cursor = await db.execute(find_query, (appointment_id,))
            row = await cursor.fetchone()
            if not row:
                await db.rollback()
                return None

            update_query = """
                UPDATE appointments
                SET status = 'cancelled', canceled_at = ?
                WHERE id = ?
            """
            await db.execute(update_query, (datetime.utcnow().isoformat(), row["id"]))
            await db.commit()

        return await self.get_appointment_by_id(row["id"])

    async def get_user_active_appointment(self, user_id: int) -> dict[str, Any] | None:
        query = """
            SELECT
                a.id,
                a.user_id,
                a.client_name,
                a.phone,
                a.status,
                a.service_id,
                wd.work_date,
                s.slot_time,
                sv.name AS service_name,
                sv.price AS service_price
            FROM appointments a
            JOIN slots s ON s.id = a.slot_id
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN services sv ON sv.id = a.service_id
            WHERE a.user_id = ?
              AND a.status = 'active'
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (user_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def get_appointment_by_id(self, appointment_id: int) -> dict[str, Any] | None:
        query = """
            SELECT
                a.id,
                a.user_id,
                a.client_name,
                a.phone,
                a.status,
                a.service_id,
                wd.work_date,
                s.slot_time,
                sv.name AS service_name,
                sv.price AS service_price
            FROM appointments a
            JOIN slots s ON s.id = a.slot_id
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN services sv ON sv.id = a.service_id
            WHERE a.id = ?
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (appointment_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def get_schedule_for_date(self, work_date: str) -> list[AppointmentView]:
        query = """
            SELECT
                a.id,
                a.user_id,
                a.client_name,
                a.phone,
                wd.work_date,
                s.slot_time,
                a.status
            FROM appointments a
            JOIN slots s ON s.id = a.slot_id
            JOIN work_days wd ON wd.id = s.work_day_id
            WHERE wd.work_date = ?
            ORDER BY s.slot_time ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (work_date,))
            rows = await cursor.fetchall()

        return [
            AppointmentView(
                id=row[0],
                user_id=row[1],
                user_name=row[2],
                user_phone=row[3],
                date=row[4],
                slot_time=row[5],
                status=row[6],
            )
            for row in rows
        ]

    async def get_all_slots_for_date(self, work_date: str) -> list[dict[str, Any]]:
        query = """
            SELECT
                s.id,
                wd.work_date,
                s.slot_time,
                s.is_active,
                CASE WHEN a.id IS NULL THEN 0 ELSE 1 END AS is_booked,
                a.id AS appointment_id,
                a.user_id,
                a.client_name,
                a.phone,
                u.username,
                a.status,
                a.service_id,
                sv.name AS service_name,
                sv.price AS service_price
            FROM slots s
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN appointments a ON a.slot_id = s.id AND a.status = 'active'
            LEFT JOIN users u ON u.id = a.user_id
            LEFT JOIN services sv ON sv.id = a.service_id
            WHERE wd.work_date = ?
            ORDER BY s.slot_time ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (work_date,))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_work_day(self, work_date: str) -> dict[str, Any] | None:
        query = """
            SELECT id, work_date, is_closed
            FROM work_days
            WHERE work_date = ?
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (work_date,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def get_active_appointments_by_date(self, work_date: str) -> list[dict[str, Any]]:
        query = """
            SELECT
                a.id,
                a.user_id,
                a.client_name,
                a.phone,
                u.username,
                a.service_id,
                sv.name AS service_name,
                sv.price AS service_price,
                wd.work_date,
                s.slot_time
            FROM appointments a
            JOIN slots s ON s.id = a.slot_id
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN users u ON u.id = a.user_id
            LEFT JOIN services sv ON sv.id = a.service_id
            WHERE wd.work_date = ?
              AND a.status = 'active'
            ORDER BY s.slot_time ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (work_date,))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def cancel_active_appointments_by_date(self, work_date: str) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN IMMEDIATE")

            find_query = """
                SELECT
                    a.id,
                    a.user_id,
                    a.client_name,
                    a.phone,
                    u.username,
                    a.service_id,
                    sv.name AS service_name,
                    sv.price AS service_price,
                    wd.work_date,
                    s.slot_time
                FROM appointments a
                JOIN slots s ON s.id = a.slot_id
                JOIN work_days wd ON wd.id = s.work_day_id
                LEFT JOIN users u ON u.id = a.user_id
                LEFT JOIN services sv ON sv.id = a.service_id
                WHERE wd.work_date = ?
                  AND a.status = 'active'
            """
            cursor = await db.execute(find_query, (work_date,))
            rows = await cursor.fetchall()
            if not rows:
                await db.rollback()
                return []

            appointment_ids = [row["id"] for row in rows]
            placeholders = ",".join("?" for _ in appointment_ids)
            update_query = f"""
                UPDATE appointments
                SET status = 'cancelled', canceled_at = ?
                WHERE id IN ({placeholders})
            """
            await db.execute(
                update_query,
                [datetime.utcnow().isoformat(), *appointment_ids],
            )
            await db.commit()

        return [dict(row) for row in rows]

    async def get_active_appointments_for_reminders(self, tz_name: str) -> list[dict[str, Any]]:
        query = """
            SELECT
                a.id,
                a.user_id,
                wd.work_date,
                s.slot_time,
                a.client_name,
                a.service_id,
                sv.name AS service_name,
                sv.price AS service_price
            FROM appointments a
            JOIN slots s ON s.id = a.slot_id
            JOIN work_days wd ON wd.id = s.work_day_id
            LEFT JOIN services sv ON sv.id = a.service_id
            WHERE a.status = 'active'
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query)
            rows = await cursor.fetchall()

        result: list[dict[str, Any]] = []
        for row in rows:
            record = dict(row)
            record["visit_datetime"] = build_visit_datetime(
                record["work_date"],
                record["slot_time"],
                tz_name,
            )
            result.append(record)
        return result

    async def get_work_day_exists(self, work_date: str) -> bool:
        query = "SELECT 1 FROM work_days WHERE work_date = ? LIMIT 1"
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (work_date,))
            row = await cursor.fetchone()
            return row is not None

    async def get_active_services(self) -> list[dict[str, Any]]:
        query = """
            SELECT id, name, price
            FROM services
            WHERE is_active = 1
            ORDER BY id ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_all_services(self) -> list[dict[str, Any]]:
        query = """
            SELECT id, name, price, is_active
            FROM services
            ORDER BY is_active DESC, id ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_service_by_id(self, service_id: int) -> dict[str, Any] | None:
        query = """
            SELECT id, name, price, is_active
            FROM services
            WHERE id = ?
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (service_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def add_service(self, name: str, price: int) -> int:
        query = """
            INSERT INTO services (name, price, is_active)
            VALUES (?, ?, 1)
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (name, price))
            await db.commit()
            return int(cursor.lastrowid)

    async def update_service_name(self, service_id: int, new_name: str) -> bool:
        query = """
            UPDATE services
            SET name = ?
            WHERE id = ? AND is_active = 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_name, service_id))
            await db.commit()
            return cursor.rowcount > 0

    async def update_service_price(self, service_id: int, new_price: int) -> bool:
        query = """
            UPDATE services
            SET price = ?
            WHERE id = ? AND is_active = 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_price, service_id))
            await db.commit()
            return cursor.rowcount > 0

    async def disable_service(self, service_id: int) -> bool:
        query = """
            UPDATE services
            SET is_active = 0
            WHERE id = ? AND is_active = 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (service_id,))
            await db.commit()
            return cursor.rowcount > 0

    async def get_work_days_in_range(self, start_date: str, end_date: str) -> list[dict[str, Any]]:
        query = """
            SELECT work_date, is_closed
            FROM work_days
            WHERE work_date BETWEEN ? AND ?
            ORDER BY work_date ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (start_date, end_date))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_active_portfolio_sections(self) -> list[dict[str, Any]]:
        query = """
            SELECT id, title
            FROM portfolio_sections
            WHERE is_active = 1
            ORDER BY id ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_portfolio_section(self, section_id: int) -> dict[str, Any] | None:
        query = """
            SELECT id, title, is_active
            FROM portfolio_sections
            WHERE id = ?
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (section_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def add_portfolio_section(self, title: str) -> int:
        query = """
            INSERT INTO portfolio_sections (title, is_active)
            VALUES (?, 1)
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (title,))
            await db.commit()
            return int(cursor.lastrowid)

    async def update_portfolio_section_title(self, section_id: int, new_title: str) -> bool:
        query = """
            UPDATE portfolio_sections
            SET title = ?
            WHERE id = ? AND is_active = 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_title, section_id))
            await db.commit()
            return cursor.rowcount > 0

    async def disable_portfolio_section(self, section_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            cursor_sec = await db.execute(
                "UPDATE portfolio_sections SET is_active = 0 WHERE id = ? AND is_active = 1",
                (section_id,),
            )
            if cursor_sec.rowcount <= 0:
                await db.rollback()
                return False

            await db.execute(
                "UPDATE portfolio_items SET is_active = 0 WHERE section_id = ?",
                (section_id,),
            )
            await db.commit()
            return True

    async def add_portfolio_link_item(
        self,
        section_id: int,
        title: str,
        url: str,
    ) -> int:
        query = """
            INSERT INTO portfolio_items (section_id, item_type, title, url, is_active)
            VALUES (?, 'link', ?, ?, 1)
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (section_id, title, url))
            await db.commit()
            return int(cursor.lastrowid)

    async def add_portfolio_media_item(
        self,
        section_id: int,
        media_type: str,
        file_id: str,
        caption: str | None,
    ) -> int:
        if media_type not in {"photo", "video"}:
            raise ValueError("media_type must be 'photo' or 'video'")

        query = """
            INSERT INTO portfolio_items (section_id, item_type, file_id, caption, is_active)
            VALUES (?, ?, ?, ?, 1)
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (section_id, media_type, file_id, caption))
            await db.commit()
            return int(cursor.lastrowid)

    async def get_portfolio_items_by_section(self, section_id: int) -> list[dict[str, Any]]:
        query = """
            SELECT id, section_id, item_type, title, url, file_id, caption
            FROM portfolio_items
            WHERE section_id = ? AND is_active = 1
            ORDER BY id ASC
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (section_id,))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_portfolio_item(self, item_id: int) -> dict[str, Any] | None:
        query = """
            SELECT id, section_id, item_type, title, url, file_id, caption, is_active
            FROM portfolio_items
            WHERE id = ?
            LIMIT 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(query, (item_id,))
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def disable_portfolio_item(self, item_id: int) -> bool:
        query = """
            UPDATE portfolio_items
            SET is_active = 0
            WHERE id = ? AND is_active = 1
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (item_id,))
            await db.commit()
            return cursor.rowcount > 0

    async def get_portfolio_url(self) -> str:
        query = "SELECT value FROM app_settings WHERE key = 'portfolio_url' LIMIT 1"
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query)
            row = await cursor.fetchone()
            if row and row[0]:
                return str(row[0])
            return DEFAULT_PORTFOLIO_URL

    async def set_portfolio_url(self, url: str) -> None:
        query = """
            INSERT INTO app_settings (key, value)
            VALUES ('portfolio_url', ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(query, (url,))
            await db.commit()

    async def update_portfolio_link_title(self, item_id: int, new_title: str) -> bool:
        query = """
            UPDATE portfolio_items
            SET title = ?
            WHERE id = ? AND is_active = 1 AND item_type = 'link'
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_title, item_id))
            await db.commit()
            return cursor.rowcount > 0

    async def update_portfolio_link_url(self, item_id: int, new_url: str) -> bool:
        query = """
            UPDATE portfolio_items
            SET url = ?
            WHERE id = ? AND is_active = 1 AND item_type = 'link'
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_url, item_id))
            await db.commit()
            return cursor.rowcount > 0

    async def update_portfolio_media_caption(self, item_id: int, new_caption: str | None) -> bool:
        query = """
            UPDATE portfolio_items
            SET caption = ?
            WHERE id = ? AND is_active = 1 AND item_type IN ('photo', 'video')
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, (new_caption, item_id))
            await db.commit()
            return cursor.rowcount > 0

    async def _ensure_work_day_with_conn(self, db: aiosqlite.Connection, work_date: str) -> int:
        check_query = "SELECT id FROM work_days WHERE work_date = ? LIMIT 1"
        cursor = await db.execute(check_query, (work_date,))
        row = await cursor.fetchone()
        if row:
            return row[0]

        insert_query = "INSERT INTO work_days (work_date, is_closed) VALUES (?, 0)"
        insert_cursor = await db.execute(insert_query, (work_date,))
        return int(insert_cursor.lastrowid)

    async def _column_exists(
        self,
        db: aiosqlite.Connection,
        table_name: str,
        column_name: str,
    ) -> bool:
        cursor = await db.execute(f"PRAGMA table_info({table_name})")
        rows = await cursor.fetchall()
        return any(row[1] == column_name for row in rows)

    async def _table_is_empty(self, db: aiosqlite.Connection, table_name: str) -> bool:
        cursor = await db.execute(f"SELECT 1 FROM {table_name} LIMIT 1")
        row = await cursor.fetchone()
        return row is None
