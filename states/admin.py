from aiogram.fsm.state import State, StatesGroup


class AdminStates(StatesGroup):
    waiting_add_day_date = State()

    waiting_add_slot_date = State()
    waiting_add_slot_time = State()

    waiting_delete_slot_date = State()
    waiting_delete_slot_choice = State()

    waiting_close_day_date = State()

    waiting_view_schedule_date = State()

    waiting_cancel_booking_date = State()
    waiting_cancel_booking_choice = State()

    waiting_products_menu = State()
    waiting_add_product_name = State()
    waiting_add_product_price = State()
    waiting_edit_product_name = State()
    waiting_edit_product_price = State()

    waiting_edit_portfolio_link = State()
