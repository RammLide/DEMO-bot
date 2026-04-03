from __future__ import annotations

import calendar
from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from utils.datetime_utils import RU_WEEKDAYS, month_title, shift_month


def booking_calendar_keyboard(
    available_dates: list[str],
    year: int,
    month: int,
    min_date: date,
    max_date: date,
) -> InlineKeyboardMarkup:
    available_set = set(available_dates)
    cal = calendar.monthcalendar(year, month)
    keyboard: list[list[InlineKeyboardButton]] = []

    keyboard.append(
        [InlineKeyboardButton(text=month_title(year, month), callback_data="book|noop")]
    )
    keyboard.append(
        [InlineKeyboardButton(text=day, callback_data="book|noop") for day in RU_WEEKDAYS]
    )

    for week in cal:
        row: list[InlineKeyboardButton] = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="book|noop"))
                continue

            current = date(year, month, day)
            if current < min_date or current > max_date:
                row.append(InlineKeyboardButton(text="-", callback_data="book|noop"))
                continue

            current_iso = current.isoformat()
            if current_iso in available_set:
                row.append(
                    InlineKeyboardButton(
                        text=str(day), callback_data=f"book|date|{current_iso}"
                    )
                )
            else:
                row.append(InlineKeyboardButton(text=f"{day}x", callback_data="book|noop"))
        keyboard.append(row)

    prev_year, prev_month = shift_month(year, month, -1)
    next_year, next_month = shift_month(year, month, 1)
    keyboard.append(
        [
            InlineKeyboardButton(
                text="<",
                callback_data=f"book|month|{prev_year}-{prev_month:02d}",
            ),
            InlineKeyboardButton(text="Обновить", callback_data="book|refresh_cal"),
            InlineKeyboardButton(
                text=">",
                callback_data=f"book|month|{next_year}-{next_month:02d}",
            ),
        ]
    )
    keyboard.append([InlineKeyboardButton(text="Отменить", callback_data="book|cancel_flow")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def admin_calendar_keyboard(
    action_code: str,
    year: int,
    month: int,
    min_date: date,
    max_date: date,
    day_statuses: dict[str, int] | None = None,
) -> InlineKeyboardMarkup:
    cal = calendar.monthcalendar(year, month)
    keyboard: list[list[InlineKeyboardButton]] = []

    keyboard.append(
        [InlineKeyboardButton(text=month_title(year, month), callback_data="admcal|noop")]
    )
    keyboard.append(
        [InlineKeyboardButton(text=day, callback_data="admcal|noop") for day in RU_WEEKDAYS]
    )

    for week in cal:
        row: list[InlineKeyboardButton] = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="admcal|noop"))
                continue

            current = date(year, month, day)
            if current < min_date or current > max_date:
                row.append(InlineKeyboardButton(text="-", callback_data="admcal|noop"))
                continue

            current_iso = current.isoformat()
            if day_statuses is None:
                day_text = str(day)
            elif current_iso not in day_statuses:
                day_text = f"⚪{day}"
            elif day_statuses[current_iso]:
                day_text = f"🔴{day}"
            else:
                day_text = f"🟢{day}"

            row.append(
                InlineKeyboardButton(
                    text=day_text,
                    callback_data=f"admcal|{action_code}|d|{current_iso}",
                )
            )
        keyboard.append(row)

    prev_year, prev_month = shift_month(year, month, -1)
    next_year, next_month = shift_month(year, month, 1)

    keyboard.append(
        [
            InlineKeyboardButton(
                text="<",
                callback_data=f"admcal|{action_code}|m|{prev_year}-{prev_month:02d}",
            ),
            InlineKeyboardButton(text="Легенда", callback_data="admcal|noop"),
            InlineKeyboardButton(
                text=">",
                callback_data=f"admcal|{action_code}|m|{next_year}-{next_month:02d}",
            ),
        ]
    )
    keyboard.append(
        [InlineKeyboardButton(text="🟢 рабочий  🔴 закрыт  ⚪ выходной", callback_data="admcal|noop")]
    )
    keyboard.append([InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
