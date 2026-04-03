from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Добавить рабочий день", callback_data="admin|add_day")],
            [InlineKeyboardButton(text="Добавить слот", callback_data="admin|add_slot")],
            [InlineKeyboardButton(text="Удалить слот", callback_data="admin|del_slot")],
            [InlineKeyboardButton(text="Отменить запись клиента", callback_data="admin|cancel_booking")],
            [InlineKeyboardButton(text="Закрыть день", callback_data="admin|close_day")],
            [InlineKeyboardButton(text="Просмотреть расписание", callback_data="admin|view_schedule")],
            [InlineKeyboardButton(text="Товары и прайсы", callback_data="admin|products")],
            [InlineKeyboardButton(text="Изменить ссылку портфолио", callback_data="admin|portfolio_link")],
            [InlineKeyboardButton(text="В главное меню", callback_data="nav|main")],
        ]
    )


def back_to_admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")]]
    )


def admin_slot_time_keyboard() -> InlineKeyboardMarkup:
    slots: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for hour in range(9, 22):
        for minute in (0, 30):
            slot_time = f"{hour:02d}:{minute:02d}"
            row.append(
                InlineKeyboardButton(
                    text=slot_time,
                    callback_data=f"admin|pick_add_slot_time|{slot_time.replace(':', '-')}",
                )
            )
            if len(row) == 4:
                slots.append(row)
                row = []

    if row:
        slots.append(row)

    slots.append([InlineKeyboardButton(text="Сменить дату", callback_data="admin|change_add_slot_date")])
    slots.append([InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")])
    return InlineKeyboardMarkup(inline_keyboard=slots)


def admin_delete_slots_keyboard(free_slots: list[str]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for slot_time in free_slots:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Удалить {slot_time}",
                    callback_data=f"admin|delete_slot_time|{slot_time.replace(':', '-')}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="Сменить дату", callback_data="admin|change_delete_slot_date")])
    rows.append([InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_cancel_booking_keyboard(appointments: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for appointment in appointments:
        service_name = appointment.get("service_name") or "Услуга"
        username = appointment.get("username")
        username_view = f"@{username}" if username else "без username"
        title = (
            f"{appointment['slot_time']} - {appointment['client_name']} "
            f"({username_view}, {service_name})"
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text=title,
                    callback_data=f"admin|cancel_appt_id|{appointment['id']}",
                )
            ]
        )

    rows.append(
        [InlineKeyboardButton(text="Сменить дату", callback_data="admin|change_cancel_booking_date")]
    )
    rows.append([InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_products_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Добавить товар", callback_data="admin|prod_add")],
            [InlineKeyboardButton(text="Изменить название", callback_data="admin|prod_edit_name")],
            [InlineKeyboardButton(text="Изменить цену", callback_data="admin|prod_edit_price")],
            [InlineKeyboardButton(text="Удалить товар", callback_data="admin|prod_delete")],
            [InlineKeyboardButton(text="↩ В админ-панель", callback_data="nav|admin")],
        ]
    )


def admin_products_list_keyboard(services: list[dict], mode: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for service in services:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{service['name']} ({service['price']}₽)",
                    callback_data=f"admin|prod_pick|{mode}|{service['id']}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="↩ Назад", callback_data="admin|products")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_products_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="↩ Назад к товарам", callback_data="admin|products")]]
    )


def admin_portfolio_link_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="↩ Назад в админ-панель", callback_data="nav|admin")]]
    )
