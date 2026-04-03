from aiogram import Dispatcher

from .admin import router as admin_router
from .booking import router as booking_router
from .common import router as common_router


def setup_routers(dispatcher: Dispatcher) -> None:
    dispatcher.include_router(common_router)
    dispatcher.include_router(booking_router)
    dispatcher.include_router(admin_router)
