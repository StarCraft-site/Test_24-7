from aiogram.fsm.state import State, StatesGroup


class ProjectFlow(StatesGroup):
    visual = State()
    audio_source = State()
    audio_file = State()
    source_video = State()
    mode = State()
    trim_start = State()
    trim_end = State()
    trim_confirm = State()
