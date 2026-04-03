import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from business_profile import REQUIRE_CHANNEL_SUBSCRIPTION


@dataclass(slots=True)
class Config:
    bot_token: str
    admin_id: int
    channel_id: int
    channel_link: str
    db_path: Path
    timezone: str


def load_config() -> Config:
    # Берем переменные из .env файла.
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    admin_id_raw = os.getenv("ADMIN_ID", "").strip()
    channel_id_raw = os.getenv("CHANNEL_ID", "").strip()
    channel_link = os.getenv("CHANNEL_LINK", "").strip()
    db_path = Path(os.getenv("DB_PATH", "database.sqlite3")).resolve()
    timezone = os.getenv("TIMEZONE", "Europe/Moscow").strip()

    if not bot_token:
        raise ValueError("BOT_TOKEN не найден в переменных окружения")
    if not admin_id_raw:
        raise ValueError("ADMIN_ID не найден в переменных окружения")

    if REQUIRE_CHANNEL_SUBSCRIPTION:
        if not channel_id_raw:
            raise ValueError("CHANNEL_ID не найден в переменных окружения")
        if not channel_link:
            raise ValueError("CHANNEL_LINK не найден в переменных окружения")

    channel_id = int(channel_id_raw) if channel_id_raw else 0

    return Config(
        bot_token=bot_token,
        admin_id=int(admin_id_raw),
        channel_id=channel_id,
        channel_link=channel_link,
        db_path=db_path,
        timezone=timezone,
    )
