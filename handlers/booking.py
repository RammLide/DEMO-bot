from __future__ import annotations

import html
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from business_profile import BRAND_ICON, REQUIRE_CHANNEL_SUBSCRIPTION, SERVICE_LABEL
from config import Config
from database import BookingError, Database
from keyboards import (
    back_to_menu_keyboard,
    booking_calendar_keyboard,
    booking_confirm_keyboard,
    cancel_own_confirm_keyboard,
    decode_callback_time,
    main_menu_keyboard,
    name_phone_cancel_keyboard,
    services_keyboard,
    subscription_required_keyboard,
    time_pick_keyboard,
)
from services import ReminderService
from services.subscription import is_user_subscribed
from states import BookingStates
from utils.datetime_utils import get_booking_window, parse_date
from utils.messages import appointment_card
from utils.ui import card, kv
from utils.validators import is_valid_phone, normalize_phone

router = Router(name="booking")


async def _show_subscription_gate(
    target_message,
    channel_link: str,
    as_edit: bool = True,
) -> None:
    text = card(
        "Требуется подписка",
        ["Для записи необходимо подписаться на канал."],
        icon=BRAND_ICON,
    )
    markup = subscription_required_keyboard(channel_link)
    if as_edit:
        try:
            await target_message.edit_text(text, reply_markup=markup)
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    else:
        await target_message.answer(text, reply_markup=markup)


async def _render_booking_calendar(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    # Берем только реально доступные даты в ближайшие 30 дней.
    available_dates = await db.get_available_dates(config.timezone)
    min_date, max_date = get_booking_window(config.timezone)

    data = await state.get_data()
    current_year = data.get("calendar_year", min_date.year)
    current_month = data.get("calendar_month", min_date.month)

    try:
        visible_first_day = datetime(current_year, current_month, 1).date()
    except ValueError:
        current_year, current_month = min_date.year, min_date.month
        visible_first_day = datetime(current_year, current_month, 1).date()
    if visible_first_day < datetime(min_date.year, min_date.month, 1).date():
        current_year, current_month = min_date.year, min_date.month
    if visible_first_day > datetime(max_date.year, max_date.month, 1).date():
        current_year, current_month = max_date.year, max_date.month

    await state.update_data(calendar_year=current_year, calendar_month=current_month)
    try:
        await call.message.edit_text(
            card(
                "Шаг 2/5 • Выбор даты",
                [
                    "Доступные даты отмечены обычными числами.",
                    "Недоступные помечены как <code>x</code>.",
                ],
                icon=BRAND_ICON,
            ),
            reply_markup=booking_calendar_keyboard(
                available_dates=available_dates,
                year=current_year,
                month=current_month,
                min_date=min_date,
                max_date=max_date,
            ),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


@router.callback_query(F.data == "menu|book")
async def start_booking(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
    bot: Bot,
) -> None:
    if REQUIRE_CHANNEL_SUBSCRIPTION:
        subscribed = await is_user_subscribed(bot, config.channel_id, call.from_user.id)
        if not subscribed:
            await state.clear()
            await _show_subscription_gate(call.message, config.channel_link, as_edit=True)
            await call.answer()
            return

    if await db.user_has_active_appointment(call.from_user.id):
        await call.message.edit_text(
            card(
                "У вас уже есть запись",
                ["Сначала отмените текущую, чтобы выбрать новую."],
                icon=BRAND_ICON,
            ),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    services = await db.get_active_services()
    if not services:
        await call.message.edit_text(
            card(
                "Запись недоступна",
                ["Администратор еще не добавил товары/услуги."],
                icon=BRAND_ICON,
            ),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    await state.set_state(BookingStates.waiting_for_service)
    await call.message.edit_text(
        card("Шаг 1/5 • Выбор услуги", ["Выберите услугу:"], icon=BRAND_ICON),
        reply_markup=services_keyboard(services),
    )
    await call.answer()


@router.callback_query(F.data == "sub|check")
async def check_subscription(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    bot: Bot,
) -> None:
    if not REQUIRE_CHANNEL_SUBSCRIPTION:
        await state.clear()
        is_admin = call.from_user.id == config.admin_id
        await call.message.edit_text(
            card("Подписка отключена", ["Можно записываться без подписки."], icon=BRAND_ICON),
            reply_markup=main_menu_keyboard(is_admin=is_admin),
        )
        await call.answer("Готово")
        return

    subscribed = await is_user_subscribed(bot, config.channel_id, call.from_user.id)
    if not subscribed:
        await call.answer("Подписка не найдена", show_alert=True)
        await _show_subscription_gate(call.message, config.channel_link, as_edit=True)
        return

    await state.clear()
    is_admin = call.from_user.id == config.admin_id
    await call.message.edit_text(
        card("Подписка подтверждена", ["Теперь можно записаться."], icon=BRAND_ICON),
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )
    await call.answer("Готово")


@router.callback_query(F.data == "book|refresh_cal", BookingStates.waiting_for_date)
async def refresh_calendar(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    await _render_booking_calendar(call, state, config, db)
    await call.answer("Календарь обновлен")


@router.callback_query(F.data.startswith("book|service|"), BookingStates.waiting_for_service)
async def pick_service(
    call: CallbackQuery,
    state: FSMContext,
    config: Config,
    db: Database,
) -> None:
    service_id_raw = call.data.rsplit("|", maxsplit=1)[1]
    if not service_id_raw.isdigit():
        await call.answer("Некорректная услуга", show_alert=True)
        return

    service = await db.get_service_by_id(int(service_id_raw))
    if not service or not service["is_active"]:
        await call.answer("Услуга недоступна", show_alert=True)
        services = await db.get_active_services()
        await call.message.edit_reply_markup(reply_markup=services_keyboard(services))
        return

    min_date, _ = get_booking_window(config.timezone)
    await state.set_state(BookingStates.waiting_for_date)
    await state.update_data(
        selected_service_id=service["id"],
        selected_service_name=service["name"],
        selected_service_price=service["price"],
        calendar_year=min_date.year,
        calendar_month=min_date.month,
    )
    await _render_booking_calendar(call, state, config, db)
    await call.answer("Услуга выбрана")


@router.callback_query(F.data.startswith("book|month|"), BookingStates.waiting_for_date)
async def switch_calendar_month(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    try:
        _, _, month_code = call.data.split("|")
        year_str, month_str = month_code.split("-")
        year, month = int(year_str), int(month_str)
        selected_month = datetime(year, month, 1).date()
    except (ValueError, IndexError):
        await call.answer("Некорректный месяц", show_alert=True)
        return

    min_date, max_date = get_booking_window(config.timezone)
    min_month = datetime(min_date.year, min_date.month, 1).date()
    max_month = datetime(max_date.year, max_date.month, 1).date()

    if selected_month < min_month or selected_month > max_month:
        await call.answer("Этот месяц вне окна записи", show_alert=True)
        return

    await state.update_data(calendar_year=year, calendar_month=month)
    await _render_booking_calendar(call, state, config, db)
    await call.answer()


@router.callback_query(F.data.startswith("book|date|"), BookingStates.waiting_for_date)
async def pick_date(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    try:
        _, _, date_str = call.data.split("|", maxsplit=2)
        date_obj = parse_date(date_str)
    except (ValueError, IndexError):
        await call.answer("Некорректная дата", show_alert=True)
        return

    min_date, max_date = get_booking_window(config.timezone)
    if date_obj < min_date or date_obj > max_date:
        await call.answer("Можно выбрать только дату в пределах 1 месяца", show_alert=True)
        return

    slots = await db.get_available_slots(date_str, config.timezone)
    if not slots:
        await call.answer("На эту дату нет свободных слотов", show_alert=True)
        return

    await state.set_state(BookingStates.waiting_for_time)
    await state.update_data(selected_date=date_str)
    data = await state.get_data()
    service_name = data.get("selected_service_name", "Услуга")
    service_price = data.get("selected_service_price", 0)
    await call.message.edit_text(
        card(
            "Шаг 3/5 • Выбор времени",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                "Выберите время:",
            ],
            icon=BRAND_ICON,
        ),
        reply_markup=time_pick_keyboard(slots),
    )
    await call.answer()


@router.callback_query(F.data == "book|back_dates", BookingStates.waiting_for_time)
async def back_to_dates(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    await state.set_state(BookingStates.waiting_for_date)
    await _render_booking_calendar(call, state, config, db)
    await call.answer()


@router.callback_query(F.data.startswith("book|time|"), BookingStates.waiting_for_time)
async def pick_time(
    call: CallbackQuery,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    _, _, encoded_time = call.data.split("|", maxsplit=2)
    selected_time = decode_callback_time(encoded_time)

    data = await state.get_data()
    selected_date = data.get("selected_date")
    if not selected_date:
        await state.clear()
        await call.message.edit_text(
            card("Сессия устарела", ["Начните запись заново."], icon=BRAND_ICON),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    slots = await db.get_available_slots(selected_date, config.timezone)
    if selected_time not in slots:
        await call.answer("Это время уже занято, выберите другое", show_alert=True)
        try:
            await call.message.edit_reply_markup(reply_markup=time_pick_keyboard(slots))
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
        return

    await state.set_state(BookingStates.waiting_for_name)
    await state.update_data(selected_time=selected_time)
    data = await state.get_data()
    service_name = data.get("selected_service_name", "Услуга")
    service_price = data.get("selected_service_price", 0)
    date_obj = datetime.strptime(selected_date, "%Y-%m-%d").date()
    await call.message.edit_text(
        card(
            "Шаг 4/5 • Данные клиента",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{selected_time}</b>"),
                "Введите ваше имя:",
            ],
            icon=BRAND_ICON,
        ),
        reply_markup=name_phone_cancel_keyboard(),
    )
    await call.answer()


@router.message(BookingStates.waiting_for_name)
async def input_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 50:
        await message.answer(card("Ошибка", ["Введите корректное имя (2-50 символов)."], icon="⚠"))
        return

    await state.set_state(BookingStates.waiting_for_phone)
    await state.update_data(client_name=name)
    data = await state.get_data()
    service_name = data.get("selected_service_name", "Услуга")
    service_price = data.get("selected_service_price", 0)
    date_obj = datetime.strptime(data["selected_date"], "%Y-%m-%d").date()
    time_str = data["selected_time"]
    await message.answer(
        card(
            "Шаг 5/5 • Телефон",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{time_str}</b>"),
                kv("Имя", f"<b>{html.escape(name)}</b>"),
                "Введите номер телефона.",
                "Пример: <code>+79991234567</code>",
            ],
            icon=BRAND_ICON,
        ),
        reply_markup=name_phone_cancel_keyboard(),
    )


@router.message(BookingStates.waiting_for_phone)
async def input_phone(message: Message, state: FSMContext) -> None:
    phone = normalize_phone((message.text or "").strip())
    if not is_valid_phone(phone):
        await message.answer(
            card("Ошибка", ["Введите корректный номер телефона (10-15 цифр)."], icon="⚠")
        )
        return

    data = await state.get_data()
    service_name = data.get("selected_service_name", "Услуга")
    service_price = data.get("selected_service_price", 0)
    date_str = data["selected_date"]
    time_str = data["selected_time"]
    client_name = data["client_name"]
    date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()

    await state.set_state(BookingStates.waiting_for_confirmation)
    await state.update_data(phone=phone)
    await message.answer(
        card(
            "Подтверждение записи",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{date_obj.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{time_str}</b>"),
                kv("Имя", f"<b>{html.escape(client_name)}</b>"),
                kv("Телефон", f"<code>{phone}</code>"),
            ],
            icon=BRAND_ICON,
            tip="Проверьте данные и подтвердите запись.",
        ),
        reply_markup=booking_confirm_keyboard(),
    )


@router.callback_query(F.data == "book|confirm", BookingStates.waiting_for_confirmation)
async def confirm_booking(
    call: CallbackQuery,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
    reminder_service: ReminderService,
) -> None:
    # Финально проверяем слот в транзакции и создаем запись.
    data = await state.get_data()
    service_id = int(data["selected_service_id"])
    service_name = data.get("selected_service_name", "Услуга")
    service_price = int(data.get("selected_service_price", 0))
    date_str = data["selected_date"]
    time_str = data["selected_time"]
    client_name = data["client_name"]
    phone = data["phone"]

    try:
        appointment = await db.create_appointment(
            user_id=call.from_user.id,
            work_date=date_str,
            slot_time=time_str,
            service_id=service_id,
            client_name=client_name,
            phone=phone,
            tz_name=config.timezone,
        )
    except BookingError as exc:
        await state.clear()
        await call.message.edit_text(
            card("Не удалось создать запись", [str(exc)], icon="⚠"),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    await reminder_service.schedule_for_appointment(appointment)
    appointment_date = datetime.strptime(date_str, "%Y-%m-%d").date()

    admin_text = appointment_card(
        name=client_name,
        username=call.from_user.username,
        phone=phone,
        appointment_date=appointment_date,
        slot_time=time_str,
        service_name=service_name,
        service_price=service_price,
    )

    try:
        await bot.send_message(chat_id=config.admin_id, text=admin_text)
    except Exception:
        pass

    await state.clear()
    is_admin = call.from_user.id == config.admin_id
    await call.message.edit_text(
        card(
            "Запись создана",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{appointment_date.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{time_str}</b>"),
            ],
            icon=BRAND_ICON,
            tip="Спасибо за запись!",
        ),
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )
    await call.answer()


@router.callback_query(F.data == "menu|cancel_my")
async def ask_cancel_my_booking(call: CallbackQuery, state: FSMContext, db: Database) -> None:
    appointment = await db.get_user_active_appointment(call.from_user.id)
    if not appointment:
        await call.message.edit_text(
            card("Отмена записи", ["У вас нет активной записи для отмены."], icon=BRAND_ICON),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    appointment_date = datetime.strptime(appointment["work_date"], "%Y-%m-%d").date()
    service_name = appointment.get("service_name") or "Услуга"
    service_price = appointment.get("service_price") or 0
    await state.set_state(BookingStates.waiting_cancel_own_confirmation)
    await call.message.edit_text(
        card(
            "Подтвердите отмену",
            [
                kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
                kv("Дата", f"<b>{appointment_date.strftime('%d.%m.%Y')}</b>"),
                kv("Время", f"<b>{appointment['slot_time']}</b>"),
            ],
            icon=BRAND_ICON,
        ),
        reply_markup=cancel_own_confirm_keyboard(),
    )
    await call.answer()


@router.callback_query(F.data == "book|cancel_my_no", BookingStates.waiting_cancel_own_confirmation)
async def cancel_my_no(call: CallbackQuery, state: FSMContext, config: Config) -> None:
    await state.clear()
    is_admin = call.from_user.id == config.admin_id
    await call.message.edit_text(
        card("Отмена", ["Запись оставлена без изменений."], icon=BRAND_ICON),
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )
    await call.answer()


@router.callback_query(F.data == "book|cancel_my_yes", BookingStates.waiting_cancel_own_confirmation)
async def cancel_my_yes(
    call: CallbackQuery,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
    reminder_service: ReminderService,
) -> None:
    appointment = await db.cancel_appointment_by_user(call.from_user.id)
    await state.clear()

    if not appointment:
        await call.message.edit_text(
            card("Отмена", ["Активная запись не найдена."], icon=BRAND_ICON),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    reminder_service.remove_for_appointment(int(appointment["id"]))
    appointment_date = datetime.strptime(appointment["work_date"], "%Y-%m-%d").date()
    service_name = appointment.get("service_name") or "Услуга"
    service_price = appointment.get("service_price") or 0

    await bot.send_message(
        config.admin_id,
        "<b>Клиент отменил запись</b>\n"
        f"Услуга: <b>{service_name}</b> ({service_price}₽)\n"
        f"Клиент: <b>{html.escape(call.from_user.full_name)}</b> "
        f"({'@' + call.from_user.username if call.from_user.username else '<i>без username</i>'})\n"
        f"ID клиента: <code>{call.from_user.id}</code>\n"
        f"Дата: <b>{appointment_date.strftime('%d.%m.%Y')}</b>\n"
        f"Время: <b>{appointment['slot_time']}</b>",
    )

    is_admin = call.from_user.id == config.admin_id
    await call.message.edit_text(
        card(
            "Запись отменена",
            ["Слот снова доступен для бронирования."],
            icon=BRAND_ICON,
        ),
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )
    await call.answer("Готово")


@router.callback_query(F.data == "book|noop")
async def noop_callback(call: CallbackQuery) -> None:
    await call.answer()
