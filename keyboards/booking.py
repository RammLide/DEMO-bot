from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def _encode_time(slot_time: str) -> str:
    return slot_time.replace(":", "-")


def _decode_time(encoded_time: str) -> str:
    return encoded_time.replace("-", ":")


def services_keyboard(services: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for service in services:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{service['name']} - {service['price']}₽",
                    callback_data=f"book|service|{service['id']}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="Отменить", callback_data="book|cancel_flow")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def time_pick_keyboard(times: list[str]) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for slot_time in times:
        row.append(
            InlineKeyboardButton(
                text=slot_time,
                callback_data=f"book|time|{_encode_time(slot_time)}",
            )
        )
        if len(row) == 3:
            keyboard.append(row)
            row = []

    if row:
        keyboard.append(row)

    keyboard.append(
        [InlineKeyboardButton(text="Назад к датам", callback_data="book|back_dates")]
    )
    keyboard.append([InlineKeyboardButton(text="Отменить", callback_data="book|cancel_flow")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def name_phone_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Отменить", callback_data="book|cancel_flow")]]
    )


def booking_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Подтвердить запись", callback_data="book|confirm")],
            [InlineKeyboardButton(text="Отменить", callback_data="book|cancel_flow")],
        ]
    )


def cancel_own_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Да, отменить", callback_data="book|cancel_my_yes")],
            [InlineKeyboardButton(text="Нет", callback_data="book|cancel_my_no")],
        ]
    )


def decode_callback_time(encoded_time: str) -> str:
    return _decode_time(encoded_time)
