from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DATE_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%H:%M"

RU_MONTHS = [
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
]

RU_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def get_timezone(tz_name: str) -> ZoneInfo:
    return ZoneInfo(tz_name)


def get_booking_window(tz_name: str, days_ahead: int = 30) -> tuple[date, date]:
    tz = get_timezone(tz_name)
    today = datetime.now(tz).date()
    return today, today + timedelta(days=days_ahead)


def parse_date(value: str) -> date:
    return datetime.strptime(value, DATE_FORMAT).date()


def parse_time(value: str) -> time:
    return datetime.strptime(value, TIME_FORMAT).time()


def format_date(value: date) -> str:
    return value.strftime(DATE_FORMAT)


def format_date_ru(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def month_title(year: int, month: int) -> str:
    return f"{RU_MONTHS[month - 1]} {year}"


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    month_index = (year * 12 + (month - 1)) + delta
    new_year, new_month_index = divmod(month_index, 12)
    return new_year, new_month_index + 1


def build_visit_datetime(date_str: str, time_str: str, tz_name: str) -> datetime:
    visit_date = parse_date(date_str)
    visit_time = parse_time(time_str)
    tz = get_timezone(tz_name)
    return datetime.combine(visit_date, visit_time, tzinfo=tz)
