from __future__ import annotations

import calendar
import html
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from business_profile import BRAND_ICON, SERVICE_LABEL
from config import Config
from database import Database
from keyboards import (
    admin_calendar_keyboard,
    admin_cancel_booking_keyboard,
    admin_delete_slots_keyboard,
    admin_menu_keyboard,
    admin_portfolio_link_back_keyboard,
    admin_products_back_keyboard,
    admin_products_list_keyboard,
    admin_products_menu_keyboard,
    admin_slot_time_keyboard,
    back_to_admin_keyboard,
)
from services import ReminderService
from states import AdminStates
from utils.datetime_utils import format_date, get_booking_window, parse_date
from utils.ui import card, kv, price_rub

router = Router(name="admin")


ACTION_STATE_MAP = {
    "add_day": AdminStates.waiting_add_day_date,
    "add_slot_date": AdminStates.waiting_add_slot_date,
    "del_slot_date": AdminStates.waiting_delete_slot_date,
    "close_day": AdminStates.waiting_close_day_date,
    "view_schedule": AdminStates.waiting_view_schedule_date,
    "cancel_booking_date": AdminStates.waiting_cancel_booking_date,
}


ACTION_TITLES = {
    "add_day": card("Добавление рабочего дня", ["Выберите дату:"], icon="🛠"),
    "add_slot_date": card("Добавление слота", ["Выберите дату:"], icon="🛠"),
    "del_slot_date": card("Удаление слота", ["Выберите дату:"], icon="🛠"),
    "close_day": card("Полное закрытие дня", ["Выберите дату:"], icon="🛠"),
    "view_schedule": card("Просмотр расписания", ["Выберите дату:"], icon="🛠"),
    "cancel_booking_date": card("Отмена записи клиента", ["Выберите дату:"], icon="🛠"),
}


def _safe_int(value: str) -> int | None:
    if not value.isdigit():
        return None
    return int(value)


async def _ensure_admin(call: CallbackQuery, config: Config) -> bool:
    if call.from_user.id != config.admin_id:
        await call.answer("Нет доступа", show_alert=True)
        return False
    return True


async def _show_admin_calendar(
    call: CallbackQuery,
    state: FSMContext,
    action_code: str,
    db: Database,
    config: Config,
    *,
    year: int | None = None,
    month: int | None = None,
) -> None:
    min_date, max_date = get_booking_window(config.timezone)
    if year is None or month is None:
        data = await state.get_data()
        year = data.get("admin_cal_year", min_date.year)
        month = data.get("admin_cal_month", min_date.month)

    try:
        current_first_day = datetime(year, month, 1).date()
    except ValueError:
        year, month = min_date.year, min_date.month
        current_first_day = datetime(year, month, 1).date()

    min_month = datetime(min_date.year, min_date.month, 1).date()
    max_month = datetime(max_date.year, max_date.month, 1).date()
    if current_first_day < min_month:
        year, month = min_date.year, min_date.month
    if current_first_day > max_month:
        year, month = max_date.year, max_date.month

    await state.update_data(admin_cal_year=year, admin_cal_month=month)

    first_day = datetime(year, month, 1).date()
    _, days_in_month = calendar.monthrange(year, month)
    last_day = first_day.replace(day=days_in_month)
    status_rows = await db.get_work_days_in_range(format_date(first_day), format_date(last_day))
    day_statuses = {item["work_date"]: int(item["is_closed"]) for item in status_rows}

    try:
        await call.message.edit_text(
            ACTION_TITLES[action_code],
            reply_markup=admin_calendar_keyboard(
                action_code=action_code,
                year=year,
                month=month,
                min_date=min_date,
                max_date=max_date,
                day_statuses=day_statuses,
            ),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


def _render_products_list_text(services: list[dict]) -> str:
    if not services:
        return card("Товары и прайсы", ["Список пуст."], icon="🛠")

    lines: list[str] = []
    for idx, item in enumerate(services, start=1):
        status = "активен" if item["is_active"] else "скрыт"
        safe_name = html.escape(item["name"])
        lines.append(f"{idx}. {safe_name} - {price_rub(item['price'])} ({status})")

    return card("Товары и прайсы", lines, icon="🛠")


async def _show_products_menu(state: FSMContext, db: Database, message_obj, *, edit: bool) -> None:
    services = await db.get_all_services()
    await state.set_state(AdminStates.waiting_products_menu)
    text = _render_products_list_text(services)
    markup = admin_products_menu_keyboard()
    if edit:
        await message_obj.edit_text(text, reply_markup=markup)
    else:
        await message_obj.answer(text, reply_markup=markup)


async def _process_add_day(call: CallbackQuery, work_date: str, state: FSMContext, db: Database) -> None:
    await db.add_work_day(work_date)
    await state.clear()
    date_obj = parse_date(work_date)
    await call.message.edit_text(
        card("Готово", [f"Рабочий день <b>{date_obj.strftime('%d.%m.%Y')}</b> добавлен."], icon="✅"),
        reply_markup=back_to_admin_keyboard(),
    )


async def _process_add_slot_date(call: CallbackQuery, work_date: str, state: FSMContext) -> None:
    date_obj = parse_date(work_date)
    await state.set_state(AdminStates.waiting_add_slot_time)
    await state.update_data(selected_admin_date=work_date)
    await call.message.edit_text(
        card(
            "Добавление слота",
            [kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"), "Выберите время:"],
            icon="🛠",
        ),
        reply_markup=admin_slot_time_keyboard(),
    )


async def _process_delete_slot_date(call: CallbackQuery, work_date: str, state: FSMContext, db: Database) -> None:
    free_slots = await db.get_free_slots_for_date(work_date)
    if not free_slots:
        await call.answer("Нет свободных активных слотов для удаления", show_alert=True)
        return

    date_obj = parse_date(work_date)
    await state.set_state(AdminStates.waiting_delete_slot_choice)
    await state.update_data(selected_admin_date=work_date)
    await call.message.edit_text(
        card(
            "Удаление слота",
            [kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"), "Выберите слот для удаления:"],
            icon="🛠",
        ),
        reply_markup=admin_delete_slots_keyboard(free_slots),
    )


async def _process_close_day(
    call: CallbackQuery,
    work_date: str,
    state: FSMContext,
    db: Database,
    bot: Bot,
    reminder_service: ReminderService,
) -> None:
    if not await db.get_work_day_exists(work_date):
        await db.add_work_day(work_date)

    await db.set_day_closed(work_date, True)
    cancelled = await db.cancel_active_appointments_by_date(work_date)

    for appointment in cancelled:
        reminder_service.remove_for_appointment(int(appointment["id"]))
        try:
            appointment_date = parse_date(appointment["work_date"]).strftime("%d.%m.%Y")
            service_name = html.escape(appointment.get("service_name") or SERVICE_LABEL)
            service_price = appointment.get("service_price") or 0
            await bot.send_message(
                appointment["user_id"],
                card(
                    "Запись отменена администратором",
                    [
                        kv(SERVICE_LABEL, f"<b>{service_name}</b> ({service_price}₽)"),
                        kv("Дата", f"<b>{appointment_date}</b>"),
                        kv("Время", f"<b>{appointment['slot_time']}</b>"),
                        "День полностью закрыт.",
                    ],
                    icon=BRAND_ICON,
                ),
            )
        except Exception:
            pass

    await state.clear()
    date_obj = parse_date(work_date)
    await call.message.edit_text(
        card(
            "День закрыт",
            [
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Отменено записей", f"<b>{len(cancelled)}</b>"),
            ],
            icon="🔴",
        ),
        reply_markup=back_to_admin_keyboard(),
    )


async def _process_view_schedule(call: CallbackQuery, work_date: str, state: FSMContext, db: Database) -> None:
    day = await db.get_work_day(work_date)
    slots = await db.get_all_slots_for_date(work_date)
    date_obj = parse_date(work_date)

    if not day:
        await state.clear()
        await call.message.edit_text(
            card(
                "Расписание на дату",
                [f"<b>{date_obj.strftime('%d.%m.%Y')}</b>", "Рабочий день не создан."],
                icon="🛠",
            ),
            reply_markup=back_to_admin_keyboard(),
        )
        return

    lines = [
        kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
        kv("Статус дня", "🔴 закрыт" if day["is_closed"] else "🟢 открыт"),
        "",
    ]

    if not slots:
        lines.append("Слоты еще не добавлены.")
    else:
        for slot in slots:
            slot_time = slot["slot_time"]
            if not slot["is_active"]:
                lines.append(f"❌ {slot_time} - удален")
            elif slot["is_booked"]:
                client = html.escape(slot["client_name"] or "Без имени")
                phone = html.escape(slot["phone"] or "-")
                username_raw = slot.get("username")
                username_view = f"@{html.escape(username_raw)}" if username_raw else "без username"
                service_name = html.escape(slot.get("service_name") or SERVICE_LABEL)
                service_price = slot.get("service_price") or 0
                lines.append(
                    f"🔒 {slot_time} - {client} ({phone}, {username_view})\n"
                    f"   ↳ {service_name} ({service_price}₽)"
                )
            else:
                lines.append(f"🟢 {slot_time} - свободно")

    selected_day = parse_date(work_date)
    first_day = selected_day.replace(day=1)
    _, days_in_month = calendar.monthrange(selected_day.year, selected_day.month)
    last_day = selected_day.replace(day=days_in_month)
    work_days = await db.get_work_days_in_range(format_date(first_day), format_date(last_day))
    status_by_date = {item["work_date"]: item["is_closed"] for item in work_days}

    lines.append("")
    lines.append(f"<b>Календарь месяца {selected_day.strftime('%m.%Y')}</b>")
    for day_num in range(1, days_in_month + 1):
        day_obj = selected_day.replace(day=day_num)
        day_iso = format_date(day_obj)
        if day_iso not in status_by_date:
            lines.append(f"⚪ {day_obj.strftime('%d.%m')} - выходной")
        elif status_by_date[day_iso]:
            lines.append(f"🔴 {day_obj.strftime('%d.%m')} - закрыт")
        else:
            lines.append(f"🟢 {day_obj.strftime('%d.%m')} - рабочий")

    await state.clear()
    await call.message.edit_text(
        card("Расписание", lines, icon="🛠", tip="Легенда: 🟢 рабочий, 🔴 закрыт, ⚪ выходной"),
        reply_markup=back_to_admin_keyboard(),
    )


async def _process_cancel_booking_date(call: CallbackQuery, work_date: str, state: FSMContext, db: Database) -> None:
    appointments = await db.get_active_appointments_by_date(work_date)
    if not appointments:
        await call.answer("На эту дату нет активных записей", show_alert=True)
        return

    date_obj = parse_date(work_date)
    await state.set_state(AdminStates.waiting_cancel_booking_choice)
    await state.update_data(selected_admin_date=work_date)
    await call.message.edit_text(
        card(
            "Отмена записи клиента",
            [kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"), "Выберите запись:"],
            icon="🛠",
        ),
        reply_markup=admin_cancel_booking_keyboard(appointments),
    )


@router.callback_query(F.data == "admin|add_day")
async def admin_add_day(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_add_day_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "add_day", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|add_slot")
async def admin_add_slot(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_add_slot_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "add_slot_date", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|del_slot")
async def admin_del_slot(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_delete_slot_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "del_slot_date", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|close_day")
async def admin_close_day(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_close_day_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "close_day", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|view_schedule")
async def admin_view_schedule(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_view_schedule_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "view_schedule", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|cancel_booking")
async def admin_cancel_booking(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(AdminStates.waiting_cancel_booking_date)
    await state.update_data(admin_cal_year=min_date.year, admin_cal_month=min_date.month)
    await _show_admin_calendar(call, state, "cancel_booking_date", db, config)
    await call.answer()


@router.callback_query(F.data == "admin|products")
async def admin_products_menu(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    if not await _ensure_admin(call, config):
        return
    await _show_products_menu(state, db, call.message, edit=True)
    await call.answer()


@router.callback_query(F.data == "admin|prod_add", AdminStates.waiting_products_menu)
async def admin_product_add_start(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_add_product_name)
    await call.message.edit_text(
        card("Добавление товара", ["Введите название:"], icon="🛠"),
        reply_markup=admin_products_back_keyboard(),
    )
    await call.answer()


@router.message(AdminStates.waiting_add_product_name)
async def admin_product_add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 60:
        await message.answer(card("Ошибка", ["Название должно быть от 2 до 60 символов."], icon="⚠"))
        return
    await state.update_data(new_product_name=name)
    await state.set_state(AdminStates.waiting_add_product_price)
    await message.answer(
        card("Цена товара", ["Введите цену в рублях (только число):"], icon="🛠"),
        reply_markup=admin_products_back_keyboard(),
    )


@router.message(AdminStates.waiting_add_product_price)
async def admin_product_add_price(message: Message, state: FSMContext, db: Database) -> None:
    price_raw = (message.text or "").strip()
    if not price_raw.isdigit():
        await message.answer(card("Ошибка", ["Цена должна быть числом, например: 1500"], icon="⚠"))
        return
    price = int(price_raw)
    if price <= 0 or price > 100000:
        await message.answer(card("Ошибка", ["Укажите цену от 1 до 100000"], icon="⚠"))
        return
    data = await state.get_data()
    name = data["new_product_name"]
    await db.add_service(name=name, price=price)
    await message.answer(card("Готово", ["Товар добавлен."], icon="✅"))
    await _show_products_menu(state, db, message, edit=False)


@router.callback_query(F.data == "admin|prod_edit_name", AdminStates.waiting_products_menu)
async def admin_product_edit_name_choose(call: CallbackQuery, db: Database) -> None:
    services = await db.get_active_services()
    if not services:
        await call.answer("Нет активных товаров", show_alert=True)
        return
    await call.message.edit_text(
        card("Изменение названия", ["Выберите товар:"], icon="🛠"),
        reply_markup=admin_products_list_keyboard(services, mode="name"),
    )
    await call.answer()


@router.callback_query(F.data == "admin|prod_edit_price", AdminStates.waiting_products_menu)
async def admin_product_edit_price_choose(call: CallbackQuery, db: Database) -> None:
    services = await db.get_active_services()
    if not services:
        await call.answer("Нет активных товаров", show_alert=True)
        return
    await call.message.edit_text(
        card("Изменение цены", ["Выберите товар:"], icon="🛠"),
        reply_markup=admin_products_list_keyboard(services, mode="price"),
    )
    await call.answer()


@router.callback_query(F.data == "admin|prod_delete", AdminStates.waiting_products_menu)
async def admin_product_delete_choose(call: CallbackQuery, db: Database) -> None:
    services = await db.get_active_services()
    if not services:
        await call.answer("Нет активных товаров", show_alert=True)
        return
    await call.message.edit_text(
        card("Удаление товара", ["Выберите товар:"], icon="🛠"),
        reply_markup=admin_products_list_keyboard(services, mode="delete"),
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin|prod_pick|"))
async def admin_product_pick(call: CallbackQuery, state: FSMContext, db: Database, config: Config) -> None:
    if not await _ensure_admin(call, config):
        return

    parts = call.data.split("|")
    if len(parts) != 4:
        await call.answer("Некорректная команда", show_alert=True)
        return

    mode = parts[2]
    service_id = _safe_int(parts[3])
    if service_id is None:
        await call.answer("Некорректный товар", show_alert=True)
        return

    service = await db.get_service_by_id(service_id)
    if not service or not service["is_active"]:
        await call.answer("Товар недоступен", show_alert=True)
        return

    if mode == "name":
        await state.set_state(AdminStates.waiting_edit_product_name)
        await state.update_data(edit_service_id=service_id)
        await call.message.edit_text(
            card(
                "Новое название",
                [kv("Текущий товар", html.escape(service["name"])), "Введите новое название:"],
                icon="🛠",
            ),
            reply_markup=admin_products_back_keyboard(),
        )
        await call.answer()
        return

    if mode == "price":
        await state.set_state(AdminStates.waiting_edit_product_price)
        await state.update_data(edit_service_id=service_id)
        await call.message.edit_text(
            card(
                "Новая цена",
                [kv("Текущий товар", html.escape(service["name"])), "Введите новую цену (число):"],
                icon="🛠",
            ),
            reply_markup=admin_products_back_keyboard(),
        )
        await call.answer()
        return

    if mode == "delete":
        if len(await db.get_active_services()) <= 1:
            await call.answer("Нельзя удалить последний активный товар", show_alert=True)
            return
        if not await db.disable_service(service_id):
            await call.answer("Не удалось удалить", show_alert=True)
            return
        await _show_products_menu(state, db, call.message, edit=True)
        await call.answer("Товар удален")
        return

    await call.answer("Неизвестный режим", show_alert=True)


@router.message(AdminStates.waiting_edit_product_name)
async def admin_product_edit_name_save(message: Message, state: FSMContext, db: Database) -> None:
    new_name = (message.text or "").strip()
    if len(new_name) < 2 or len(new_name) > 60:
        await message.answer(card("Ошибка", ["Название должно быть от 2 до 60 символов."], icon="⚠"))
        return
    data = await state.get_data()
    service_id = int(data["edit_service_id"])
    await db.update_service_name(service_id, new_name)
    await message.answer(card("Готово", ["Название обновлено."], icon="✅"))
    await _show_products_menu(state, db, message, edit=False)


@router.message(AdminStates.waiting_edit_product_price)
async def admin_product_edit_price_save(message: Message, state: FSMContext, db: Database) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer(card("Ошибка", ["Введите цену числом."], icon="⚠"))
        return
    price = int(raw)
    if price <= 0 or price > 100000:
        await message.answer(card("Ошибка", ["Укажите цену от 1 до 100000"], icon="⚠"))
        return
    data = await state.get_data()
    service_id = int(data["edit_service_id"])
    await db.update_service_price(service_id, price)
    await message.answer(card("Готово", ["Цена обновлена."], icon="✅"))
    await _show_products_menu(state, db, message, edit=False)


@router.callback_query(F.data == "admin|portfolio_link")
async def admin_edit_portfolio_link_start(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
) -> None:
    if not await _ensure_admin(call, config):
        return

    current_url = await db.get_portfolio_url()
    await state.set_state(AdminStates.waiting_edit_portfolio_link)
    await call.message.edit_text(
        card(
            "Ссылка портфолио",
            [
                f"Текущая: <code>{html.escape(current_url)}</code>",
                "Отправьте новую ссылку (http:// или https://).",
            ],
            icon="🛠",
        ),
        reply_markup=admin_portfolio_link_back_keyboard(),
    )
    await call.answer()


@router.message(AdminStates.waiting_edit_portfolio_link)
async def admin_edit_portfolio_link_save(message: Message, state: FSMContext, db: Database) -> None:
    url = (message.text or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        await message.answer(card("Ошибка", ["Ссылка должна начинаться с http:// или https://"], icon="⚠"))
        return

    await db.set_portfolio_url(url)
    await state.clear()
    await message.answer(
        card(
            "Готово",
            [f"Новая ссылка сохранена: <code>{html.escape(url)}</code>"],
            icon="✅",
        ),
        reply_markup=back_to_admin_keyboard(),
    )


@router.callback_query(F.data.startswith("admcal|"))
async def admin_calendar_router(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
    bot: Bot,
    reminder_service: ReminderService,
) -> None:
    if call.data == "admcal|noop":
        await call.answer()
        return

    if not await _ensure_admin(call, config):
        return

    parts = call.data.split("|")
    if len(parts) != 4:
        await call.answer("Некорректные данные", show_alert=True)
        return

    _, action_code, mode, payload = parts
    expected_state = ACTION_STATE_MAP.get(action_code)
    if expected_state is None:
        await call.answer("Неизвестное действие", show_alert=True)
        return

    if await state.get_state() != expected_state.state:
        await call.answer("Это действие уже неактуально", show_alert=True)
        return

    if mode == "m":
        try:
            year_str, month_str = payload.split("-")
            year, month = int(year_str), int(month_str)
        except ValueError:
            await call.answer("Некорректный месяц", show_alert=True)
            return

        await state.update_data(admin_cal_year=year, admin_cal_month=month)
        await _show_admin_calendar(call, state, action_code, db, config)
        await call.answer()
        return

    if mode != "d":
        await call.answer("Некорректная команда", show_alert=True)
        return

    work_date = payload
    try:
        selected_date = parse_date(work_date)
    except ValueError:
        await call.answer("Некорректная дата", show_alert=True)
        return

    min_date, max_date = get_booking_window(config.timezone)
    if selected_date < min_date or selected_date > max_date:
        await call.answer("Дата вне доступного окна", show_alert=True)
        return

    if action_code == "add_day":
        await _process_add_day(call, work_date, state, db)
    elif action_code == "add_slot_date":
        await _process_add_slot_date(call, work_date, state)
    elif action_code == "del_slot_date":
        await _process_delete_slot_date(call, work_date, state, db)
    elif action_code == "close_day":
        await _process_close_day(call, work_date, state, db, bot, reminder_service)
    elif action_code == "view_schedule":
        await _process_view_schedule(call, work_date, state, db)
    elif action_code == "cancel_booking_date":
        await _process_cancel_booking_date(call, work_date, state, db)
    await call.answer()


@router.callback_query(F.data.startswith("admin|pick_add_slot_time|"), AdminStates.waiting_add_slot_time)
async def admin_pick_add_slot_time(call: CallbackQuery, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    work_date = data.get("selected_admin_date")
    if not work_date:
        await state.clear()
        await call.message.edit_text(
            card("Сессия истекла", ["Вернитесь в админ-панель."], icon="⚠"),
            reply_markup=back_to_admin_keyboard(),
        )
        await call.answer()
        return

    slot_time = call.data.rsplit("|", maxsplit=1)[1].replace("-", ":")
    await db.add_slot(work_date, slot_time)
    date_obj = parse_date(work_date)
    await call.message.edit_text(
        card(
            "Слот добавлен",
            [
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{slot_time}</b>"),
                "Можно добавить еще слоты на эту дату.",
            ],
            icon="✅",
        ),
        reply_markup=admin_slot_time_keyboard(),
    )
    await call.answer("Слот сохранен")


@router.callback_query(F.data == "admin|change_add_slot_date", AdminStates.waiting_add_slot_time)
async def admin_change_add_slot_date(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
) -> None:
    await state.set_state(AdminStates.waiting_add_slot_date)
    await _show_admin_calendar(call, state, "add_slot_date", db, config)
    await call.answer()


@router.callback_query(F.data.startswith("admin|delete_slot_time|"), AdminStates.waiting_delete_slot_choice)
async def admin_delete_slot_time(call: CallbackQuery, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    work_date = data.get("selected_admin_date")
    if not work_date:
        await state.clear()
        await call.message.edit_text(
            card("Сессия истекла", ["Вернитесь в админ-панель."], icon="⚠"),
            reply_markup=back_to_admin_keyboard(),
        )
        await call.answer()
        return

    slot_time = call.data.rsplit("|", maxsplit=1)[1].replace("-", ":")
    deleted = await db.remove_slot(work_date, slot_time)
    if not deleted:
        await call.answer("Удалить нельзя: слот занят или уже удален", show_alert=True)
        return

    free_slots = await db.get_free_slots_for_date(work_date)
    date_obj = parse_date(work_date)

    if not free_slots:
        await state.clear()
        await call.message.edit_text(
            card(
                "Слот удален",
                [
                    kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                    kv("Время", f"<b>{slot_time}</b>"),
                    "Больше свободных слотов для удаления нет.",
                ],
                icon="✅",
            ),
            reply_markup=back_to_admin_keyboard(),
        )
        await call.answer("Готово")
        return

    await call.message.edit_text(
        card(
            "Слот удален",
            [
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{slot_time}</b>"),
                "Выберите следующий слот:",
            ],
            icon="✅",
        ),
        reply_markup=admin_delete_slots_keyboard(free_slots),
    )
    await call.answer("Готово")


@router.callback_query(F.data == "admin|change_delete_slot_date", AdminStates.waiting_delete_slot_choice)
async def admin_change_delete_slot_date(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
) -> None:
    await state.set_state(AdminStates.waiting_delete_slot_date)
    await _show_admin_calendar(call, state, "del_slot_date", db, config)
    await call.answer()


@router.callback_query(F.data.startswith("admin|cancel_appt_id|"), AdminStates.waiting_cancel_booking_choice)
async def admin_cancel_appointment(
    call: CallbackQuery,
    state: FSMContext,
    db: Database,
    bot: Bot,
    reminder_service: ReminderService,
) -> None:
    appointment_id = _safe_int(call.data.rsplit("|", maxsplit=1)[1])
    if appointment_id is None:
        await call.answer("Некорректный ID", show_alert=True)
        return

    appointment = await db.cancel_appointment_by_id(appointment_id)
    if not appointment:
        await call.answer("Запись уже отменена или не найдена", show_alert=True)
        return

    reminder_service.remove_for_appointment(int(appointment["id"]))
    appointment_date = parse_date(appointment["work_date"]).strftime("%d.%m.%Y")
    service_name = html.escape(appointment.get("service_name") or SERVICE_LABEL)
    service_price = appointment.get("service_price") or 0

    try:
        await bot.send_message(
            appointment["user_id"],
            card(
                "Запись отменена администратором",
                [
                    kv(SERVICE_LABEL, f"<b>{service_name}</b> ({service_price}₽)"),
                    kv("Дата", f"<b>{appointment_date}</b>"),
                    kv("Время", f"<b>{appointment['slot_time']}</b>"),
                ],
                icon=BRAND_ICON,
            ),
        )
    except Exception:
        pass

    data = await state.get_data()
    selected_date = data.get("selected_admin_date")
    if not selected_date:
        await state.clear()
        await call.message.edit_text(card("Готово", ["Запись отменена."], icon="✅"), reply_markup=back_to_admin_keyboard())
        await call.answer("Готово")
        return

    remaining = await db.get_active_appointments_by_date(selected_date)
    if not remaining:
        await state.clear()
        await call.message.edit_text(
            card("Запись отменена", ["На выбранную дату больше нет активных записей."], icon="✅"),
            reply_markup=back_to_admin_keyboard(),
        )
        await call.answer("Готово")
        return

    date_obj = parse_date(selected_date)
    await call.message.edit_text(
        card(
            "Запись отменена",
            [kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"), "Выберите следующую запись:"],
            icon="✅",
        ),
        reply_markup=admin_cancel_booking_keyboard(remaining),
    )
    await call.answer("Готово")


@router.callback_query(F.data == "admin|change_cancel_booking_date", AdminStates.waiting_cancel_booking_choice)
async def admin_change_cancel_booking_date(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
) -> None:
    await state.set_state(AdminStates.waiting_cancel_booking_date)
    await _show_admin_calendar(call, state, "cancel_booking_date", db, config)
    await call.answer()


@router.callback_query(F.data.startswith("admin|"))
async def admin_unknown(call: CallbackQuery, config: Config) -> None:
    if call.from_user.id != config.admin_id:
        await call.answer("Нет доступа", show_alert=True)
        return
    await call.answer("Команда недоступна", show_alert=True)
