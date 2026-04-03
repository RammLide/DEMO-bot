import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import load_config
from database.db import Database
from handlers import setup_routers
from services.reminders import ReminderService


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # Загружаем конфиг и поднимаем SQLite-базу.
    config = load_config()
    db = Database(str(config.db_path))
    await db.init()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    scheduler = AsyncIOScheduler(timezone=config.timezone)
    reminder_service = ReminderService(
        scheduler=scheduler,
        bot=bot,
        db=db,
        timezone=config.timezone,
    )

    dp = Dispatcher(storage=MemoryStorage())
    setup_routers(dp)

    # Планировщик нужен для напоминаний за 24 часа.
    scheduler.start()
    await reminder_service.restore_jobs()

    try:
        await dp.start_polling(
            bot,
            config=config,
            db=db,
            reminder_service=reminder_service,
        )
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
