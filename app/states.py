from aiogram.fsm.state import State, StatesGroup


class ProjectFlow(StatesGroup):
    visual = State()
    audio_source = State()
    mode = State()
    trim_range = State()
    trim_confirm = State()
    effects = State()
