from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_keyboard(is_admin: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✎ Записаться", callback_data="menu|book"),
            InlineKeyboardButton(text="Моя запись", callback_data="menu|my"),
        ],
        [InlineKeyboardButton(text="Отменить запись", callback_data="menu|cancel_my")],
        [
            InlineKeyboardButton(text="Прайсы", callback_data="menu|prices"),
            InlineKeyboardButton(text="Портфолио", callback_data="menu|portfolio"),
        ],
    ]

    if is_admin:
        rows.append([InlineKeyboardButton(text="Админ-панель", callback_data="menu|admin")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="В главное меню", callback_data="nav|main")]]
    )


def portfolio_keyboard(portfolio_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Смотреть портфолио", url=portfolio_url)],
            [InlineKeyboardButton(text="В главное меню", callback_data="nav|main")],
        ]
    )
