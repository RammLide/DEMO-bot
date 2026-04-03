from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def subscription_required_keyboard(channel_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Подписаться", url=channel_link)],
            [InlineKeyboardButton(text="Проверить подписку", callback_data="sub|check")],
            [InlineKeyboardButton(text="В главное меню", callback_data="nav|main")],
        ]
    )
