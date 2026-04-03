from __future__ import annotations

from datetime import date
import html

from business_profile import BRAND_ICON, SERVICE_LABEL
from utils.datetime_utils import format_date_ru
from utils.ui import card, kv


def appointment_card(
    name: str,
    username: str | None,
    phone: str,
    appointment_date: date,
    slot_time: str,
    service_name: str,
    service_price: int,
) -> str:
    safe_name = html.escape(name)
    safe_service = html.escape(service_name)
    username_view = f"@{html.escape(username)}" if username else "<i>без username</i>"
    return card(
        "Новая запись",
        [
            kv(SERVICE_LABEL, f"{safe_service} ({service_price}₽)"),
            kv("Клиент", f"{safe_name} ({username_view})"),
            kv("Телефон", f"<code>{phone}</code>"),
            kv("Дата", format_date_ru(appointment_date)),
            kv("Время", slot_time),
        ],
        icon=BRAND_ICON,
    )
