from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    waiting_for_service = State()
    waiting_for_date = State()
    waiting_for_time = State()
    waiting_for_name = State()
    waiting_for_phone = State()
    waiting_for_confirmation = State()
    waiting_cancel_own_confirmation = State()
