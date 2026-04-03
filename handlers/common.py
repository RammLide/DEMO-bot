from __future__ import annotations

import html
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from business_profile import BRAND_ICON, BRAND_NAME, MASTER_ROLE, SERVICE_LABEL
from config import Config
from database import Database
from keyboards import (
    admin_menu_keyboard,
    back_to_menu_keyboard,
    main_menu_keyboard,
    portfolio_keyboard,
)
from states import AdminStates, BookingStates
from utils.ui import card, kv, price_rub


def _format_services_text(services: list[dict]) -> str:
    if not services:
        return card(
            "Прайс",
            ["Сейчас товары не добавлены."],
            icon=BRAND_ICON,
            tip="Обратитесь к мастеру за актуальной информацией.",
        )

    lines: list[str] = []
    for idx, service in enumerate(services, start=1):
        name = html.escape(service["name"])
        lines.append(f"{idx}. <b>{name}</b> — {price_rub(service['price'])}")
    return card("Прайс", lines, icon=BRAND_ICON)

router = Router(name="common")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, config: Config, db: Database) -> None:
    await db.add_or_update_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )
    await state.clear()

    is_admin = message.from_user.id == config.admin_id
    text = card(
        f"{BRAND_NAME}",
        [
            f"Онлайн-запись к мастеру ({html.escape(MASTER_ROLE)}).",
            "Выберите нужный раздел в меню ниже.",
        ],
        icon=BRAND_ICON,
    )
    await message.answer(text, reply_markup=main_menu_keyboard(is_admin=is_admin))


@router.callback_query(F.data == "nav|main")
async def nav_main(call: CallbackQuery, state: FSMContext, config: Config, db: Database) -> None:
    await db.add_or_update_user(
        user_id=call.from_user.id,
        username=call.from_user.username,
        full_name=call.from_user.full_name,
    )
    await state.clear()
    is_admin = call.from_user.id == config.admin_id
    await call.message.edit_text(
        card(
            "Главное меню",
            ["Выберите нужный раздел."],
            icon=BRAND_ICON,
        ),
        reply_markup=main_menu_keyboard(is_admin=is_admin),
    )
    await call.answer()


@router.callback_query(F.data == "menu|prices")
async def show_prices(call: CallbackQuery, db: Database) -> None:
    services = await db.get_active_services()
    text = _format_services_text(services)
    await call.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await call.answer()


@router.callback_query(F.data == "menu|portfolio")
async def show_portfolio(call: CallbackQuery, db: Database) -> None:
    portfolio_url = await db.get_portfolio_url()
    await call.message.edit_text(
        card(
            "Портфолио",
            ["Нажмите кнопку ниже, чтобы посмотреть работы."],
            icon=BRAND_ICON,
        ),
        reply_markup=portfolio_keyboard(portfolio_url),
    )
    await call.answer()


@router.callback_query(F.data == "menu|my")
async def show_my_appointment(call: CallbackQuery, db: Database) -> None:
    appointment = await db.get_user_active_appointment(call.from_user.id)
    if not appointment:
        await call.message.edit_text(
            card(
                "Моя запись",
                ["У вас пока нет активной записи."],
                icon=BRAND_ICON,
            ),
            reply_markup=back_to_menu_keyboard(),
        )
        await call.answer()
        return

    appointment_date = datetime.strptime(appointment["work_date"], "%Y-%m-%d").date()
    service_name = appointment.get("service_name") or "Услуга"
    service_price = appointment.get("service_price") or 0
    text = card(
        "Моя запись",
        [
            kv(SERVICE_LABEL, f"<b>{html.escape(service_name)}</b> ({service_price}₽)"),
            kv("Дата", f"<b>{appointment_date.strftime('%d.%m.%Y')}</b>"),
            kv("Время", f"<b>{appointment['slot_time']}</b>"),
            kv("Имя", f"<b>{html.escape(appointment['client_name'])}</b>"),
            kv("Телефон", f"<code>{appointment['phone']}</code>"),
        ],
        icon=BRAND_ICON,
    )
    await call.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await call.answer()


@router.callback_query(F.data == "nav|admin")
async def nav_admin(call: CallbackQuery, state: FSMContext, config: Config) -> None:
    if call.from_user.id != config.admin_id:
        await call.answer("Нет доступа", show_alert=True)
        return

    await state.clear()
    await call.message.edit_text(
        card("Админ-панель", ["Выберите действие."], icon="🛠"),
        reply_markup=admin_menu_keyboard(),
    )
    await call.answer()


@router.callback_query(F.data == "menu|admin")
async def open_admin(call: CallbackQuery, state: FSMContext, config: Config) -> None:
    if call.from_user.id != config.admin_id:
        await call.answer("Нет доступа", show_alert=True)
        return

    await state.clear()
    await call.message.edit_text(
        card("Админ-панель", ["Выберите действие."], icon="🛠"),
        reply_markup=admin_menu_keyboard(),
    )
    await call.answer()


@router.callback_query(F.data == "book|cancel_flow")
async def cancel_any_flow(call: CallbackQuery, state: FSMContext, config: Config) -> None:
    current = await state.get_state()
    if current in {
        BookingStates.waiting_for_service.state,
        BookingStates.waiting_for_date.state,
        BookingStates.waiting_for_time.state,
        BookingStates.waiting_for_name.state,
        BookingStates.waiting_for_phone.state,
        BookingStates.waiting_for_confirmation.state,
        BookingStates.waiting_cancel_own_confirmation.state,
        AdminStates.waiting_add_day_date.state,
        AdminStates.waiting_add_slot_date.state,
        AdminStates.waiting_add_slot_time.state,
        AdminStates.waiting_delete_slot_date.state,
        AdminStates.waiting_delete_slot_choice.state,
        AdminStates.waiting_close_day_date.state,
        AdminStates.waiting_view_schedule_date.state,
        AdminStates.waiting_cancel_booking_date.state,
        AdminStates.waiting_cancel_booking_choice.state,
        AdminStates.waiting_products_menu.state,
        AdminStates.waiting_add_product_name.state,
        AdminStates.waiting_add_product_price.state,
        AdminStates.waiting_edit_product_name.state,
        AdminStates.waiting_edit_product_price.state,
        AdminStates.waiting_edit_portfolio_link.state,
    }:
        await state.clear()
        is_admin = call.from_user.id == config.admin_id
        await call.message.edit_text(
            card("Отмена", ["Действие отменено."], icon=BRAND_ICON),
            reply_markup=main_menu_keyboard(is_admin=is_admin),
        )
    await call.answer()
