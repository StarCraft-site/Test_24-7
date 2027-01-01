from aiogram.fsm.state import State, StatesGroup


class ProjectFlow(StatesGroup):
    menu = State()
    separation_audio = State()
    separation_choice = State()
    visual = State()
    audio_source = State()
    mode = State()
    trim_range = State()
    trim_confirm = State()
    subtitle_choice = State()
    subtitle_review = State()
    subtitle_edit = State()\n    subtitle_position = State()
