import asyncio
import html
import logging
import mimetypes
import shutil
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from app.config import Config
from app.keyboards import (audio_source_keyboard, confirm_keyboard, keyboard, mode_keyboard,
                           rain_audio_keyboard, rain_visual_keyboard, rain_intensity_keyboard,
                           trim_confirm_keyboard)
from app.media.commands import build_render_command
from app.media.models import RenderSettings
from app.media.probe import probe_media
from app.media.runner import run_ffmpeg
from app.media.timing import parse_timestamp, validate_trim
from app.states import ProjectFlow

log = logging.getLogger("media-studio")
router = Router()
active_jobs: dict[int, asyncio.Task] = {}
ALLOWED_SUFFIXES = {
    ".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac",
    ".mp4", ".mkv", ".mov", ".webm", ".gif", ".m4v",
}


def _file_info(message: Message):
    if message.video:
        item, default = message.video, "video.mp4"
    elif message.animation:
        item, default = message.animation, "animation.mp4"
    elif message.audio:
        item, default = message.audio, "audio.mp3"
    elif message.document:
        item, default = message.document, "media.bin"
    else:
        raise ValueError("این نوع فایل پشتیبانی نمی‌شود. ویدئو، GIF، MP3 یا فایل صوتی بفرست.")
    name = getattr(item, "file_name", None) or default
    suffix = Path(name).suffix.lower()
    mime = getattr(item, "mime_type", None) or ""
    if not suffix:
        suffix = mimetypes.guess_extension(mime) or ".bin"
    if suffix not in ALLOWED_SUFFIXES and mime not in {"image/gif", "video/mp4"}:
        raise ValueError("فرمت فایل پشتیبانی نمی‌شود.")
    return item.file_id, name, suffix, getattr(item, "file_size", 0) or 0, mime


async def _download(message: Message, destination: Path, config: Config):
    file_id, name, suffix, size, mime = _file_info(message)
    if size and size > config.max_file_mb * 1024 * 1024:
        raise ValueError(f"حجم فایل بیشتر از {config.max_file_mb} مگابایت است.")
    target = destination.with_suffix(suffix)
    tg_file = await message.bot.get_file(file_id)
    await message.bot.download_file(tg_file.file_path, destination=target)
    return target, name, mime


def _is_gif(message: Message, name: str, mime: str) -> bool:
    return bool(message.animation or name.lower().endswith(".gif") or mime == "image/gif")


async def _extract_audio(video_path: Path, output_path: Path):
    log_path = output_path.with_suffix(".extract.log")
    with log_path.open("wb") as error_log:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(video_path), "-map", "0:a:0", "-vn", "-c:a", "aac",
            "-b:a", "192k", "-movflags", "+faststart", str(output_path),
            stdout=asyncio.subprocess.DEVNULL, stderr=error_log,
        )
        try:
            await proc.wait()
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=4)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            raise
    if proc.returncode:
        detail = log_path.read_text(errors="replace")[-500:]
        raise ValueError("استخراج صدا از ویدئوی دوم ناموفق بود: " + detail)


def _workspace(data):
    path = data.get("workspace")
    return Path(path) if path else None


def _project_complete(data: dict) -> bool:
    required = ("visual", "audio", "mode")
    return all(data.get(key) is not None for key in required)


async def _cleanup(state: FSMContext, uid: int):
    data = await state.get_data()
    folder = _workspace(data)
    if folder:
        shutil.rmtree(folder, ignore_errors=True)
    await state.clear()
    active_jobs.pop(uid, None)


async def _stop_active(uid: int):
    task = active_jobs.get(uid)
    if task and task is not asyncio.current_task():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def _ask_trim_start(message: Message, state: FSMContext):
    await state.set_state(ProjectFlow.trim_start)
    await message.answer(
        "زمان شروع بخش موردنظر موسیقی را وارد کن.\n"
        "نمونه: <code>00:12.35</code> یا <code>01:02:03.45</code>\n"
        "برای استفاده از کل فایل، عدد <code>0</code> را بفرست."
    )


async def _ask_mode(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("visual_is_gif") or not data.get("visual_info", {}).get("has_audio"):
        await state.update_data(mode="replace")
        await _after_audio_selection(message, state)
    else:
        await state.set_state(ProjectFlow.mode)
        await message.answer("صدای ویدئوی اصلی چطور مدیریت شود؟", reply_markup=mode_keyboard())


async def _after_audio_selection(message: Message, state: FSMContext):
    data = await state.get_data()
    visual_ms = data["visual_info"]["duration_ms"]
    audio_ms = data["trim_end_ms"] - data["trim_start_ms"]
    if audio_ms < visual_ms:
        await state.set_state(ProjectFlow.audio_source)
        await message.answer(
            "فایل صوتی از ویدئو کوتاه‌تر است. اگر بخواهی، صدا تا پایان ویدئو تکرار می‌شود.",
            reply_markup=keyboard(
                [("تکرار صدا تا پایان ویدئو", "sync_repeat_audio")],
                [("بدون تکرار", "sync_once")],
            ),
        )
    elif audio_ms > visual_ms:
        await state.set_state(ProjectFlow.audio_source)
        await message.answer(
            "ویدئو/GIF از فایل صوتی کوتاه‌تر است. اگر بخواهی، تصویر از ابتدا تکرار می‌شود تا صدا تمام شود.",
            reply_markup=keyboard(
                [("تکرار ویدئو/GIF تا پایان صدا", "sync_repeat_visual")],
                [("بدون تکرار", "sync_once")],
            ),
        )
    else:
        await state.update_data(sync_mode="once")
        await _show_summary(message, state)


async def _show_summary(message: Message, state: FSMContext):
    data = await state.get_data()
    mode_labels = {
        "replace": "جایگزینی صدای اصلی با موسیقی",
        "mix": "میکس صدای اصلی و موسیقی",
    }
    sync_labels = {
        "once": "بدون تکرار",
        "repeat_audio": "تکرار موسیقی تا پایان تصویر",
        "repeat_visual": "تکرار تصویر تا پایان موسیقی",
    }
    await message.answer(
        "📋 <b>خلاصه پروژه</b>\n"
        f"حالت صدا: {mode_labels[data['mode']]}\n"
        f"تشخیص صدا: {'صدای ویدئو موجود است' if data.get('visual_info', {}).get('has_audio') else 'ویدئو صدای اصلی ندارد'}\n"
        f"بازه موسیقی: {_format_timestamp(data.get('trim_start_ms', 0))} تا {_format_timestamp(data.get('trim_end_ms', data.get('audio_duration_ms', 0)))}\n"
        f"هماهنگی مدت: {sync_labels[data.get('sync_mode', 'once')]}\n"
        + (f"بلندی موسیقی: {data.get('music_volume', 1.0)*100:.0f}%  (/musicvol 80 برای تغییر)\n"
           if data["mode"] in {"replace", "mix"} else "")
        + (f"بلندی صدای ویدئو: {data.get('original_volume', 1.0)*100:.0f}%  (/videovol 80 برای تغییر)\n"
           if data["mode"] == "mix" and data.get("visual_info", {}).get("has_audio") else "")
        + f"\nافکت بصری باران: {data.get('rain_visual_label', 'خاموش')} | شدت {data.get('rain_visual_intensity', 3)}"
        + f"\nافکت صوتی باران: {data.get('rain_audio_label', 'خاموش')} | شدت {data.get('rain_audio_intensity', 3)}"
        + "\n\nبرای ساخت خروجی تأیید کن.",
        reply_markup=confirm_keyboard(),
    )


async def _refresh_summary_if_ready(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("mode") and data.get("audio_duration_ms") is not None:
        await _show_summary(message, state)


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, config: Config):
    await _stop_active(message.from_user.id)
    old = await state.get_data()
    folder = _workspace(old)
    if folder:
        shutil.rmtree(folder, ignore_errors=True)
    await state.clear()
    await state.set_state(ProjectFlow.visual)
    await message.answer(
        "🎬 <b>استودیوی ترکیب صدا و ویدئو</b>\n"
        "ابتدا ویدئو یا GIF اصلی را بفرست. سپس می‌توانی فایل موسیقی جداگانه یا ویدئوی دوم را برای استخراج صدا ارسال کنی.\n\n"
        f"حداکثر حجم ورودی: {config.max_file_mb} مگابایت | حداکثر مدت: {config.max_seconds//60} دقیقه"
    )


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    uid = message.from_user.id
    await _stop_active(uid)
    await _cleanup(state, uid)
    await message.answer("پروژه یا پردازش لغو شد و فایل‌های موقت پاک شدند. برای شروع دوباره /start را بزن.")


@router.message(Command("musicvol"))
async def music_volume(message: Message, state: FSMContext):
    try:
        value = int(message.text.split(maxsplit=1)[1])
        if not 0 <= value <= 200:
            raise ValueError
        await state.update_data(music_volume=value / 100)
        await message.answer(f"بلندی موسیقی روی {value}% تنظیم شد.")
        await _refresh_summary_if_ready(message, state)
    except (ValueError, IndexError):
        await message.answer("فرمت: <code>/musicvol 80</code> (از ۰ تا ۲۰۰)")


@router.message(Command("videovol"))
async def original_volume(message: Message, state: FSMContext):
    try:
        value = int(message.text.split(maxsplit=1)[1])
        data = await state.get_data()
        if not 0 <= value <= 200 or not data.get("visual_info", {}).get("has_audio"):
            raise ValueError
        await state.update_data(original_volume=value / 100)
        await message.answer(f"بلندی صدای اصلی روی {value}% تنظیم شد.")
        await _refresh_summary_if_ready(message, state)
    except (ValueError, IndexError):
        await message.answer("فرمت: <code>/videovol 100</code> (از ۰ تا ۲۰۰؛ فقط وقتی ویدئوی اصلی صدا دارد)")


@router.message(ProjectFlow.visual)
async def receive_visual(message: Message, state: FSMContext, config: Config):
    if message.audio or message.voice:
        await message.answer("در این مرحله فقط ویدئو یا GIF بفرست؛ موسیقی را در مرحله بعد ارسال کن.")
        return
    if message.document:
        filename = (message.document.file_name or "").lower()
        mime = (message.document.mime_type or "").lower()
        if Path(filename).suffix in {".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac"} or mime.startswith("audio/"):
            await message.answer("در این مرحله فقط ویدئو یا GIF بفرست؛ موسیقی را در مرحله بعد ارسال کن.")
            return
    folder = Path(tempfile.mkdtemp(prefix="media_studio_"))
    try:
        path, name, mime = await _download(message, folder / "visual", config)
        info = await probe_media(path)
        if not info.has_video:
            raise ValueError("فایل اول باید ویدئو یا GIF باشد.")
        visual_duration_ms = info.video_duration_ms or info.duration_ms
        if visual_duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت تصویر بیشتر از {config.max_seconds//60} دقیقه است.")
        await state.update_data(
            workspace=str(folder), visual=str(path), visual_name=name,
            visual_is_gif=_is_gif(message, name, mime),
            visual_info={"duration_ms": visual_duration_ms, "has_audio": info.has_audio},
            music_volume=1.0, original_volume=1.0,
            rain_visual="", rain_visual_intensity=3,
            rain_audio="", rain_audio_intensity=3,
            rain_visual_label="خاموش", rain_audio_label="خاموش",
        )
        await state.set_state(ProjectFlow.audio_source)
        await message.answer("ویدئو/GIF دریافت شد. منبع صدا را انتخاب کن:", reply_markup=audio_source_keyboard())
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        await message.answer(f"دریافت فایل ناموفق بود: <code>{html.escape(str(exc)[:500])}</code>")


@router.callback_query(F.data.in_({"source_audio", "source_video"}))
async def choose_source(callback: CallbackQuery, state: FSMContext):
    if callback.data == "source_audio":
        await state.set_state(ProjectFlow.audio_file)
        await callback.message.edit_text("فایل موسیقی را بفرست (MP3، WAV، M4A، OGG و فرمت‌های پشتیبانی‌شده).")
    else:
        await state.set_state(ProjectFlow.source_video)
        await callback.message.edit_text("ویدئوی دوم را بفرست. صدای اولین ترک صوتی آن استخراج می‌شود.")
    await callback.answer()


@router.message(ProjectFlow.audio_file)
async def receive_audio(message: Message, state: FSMContext, config: Config):
    data = await state.get_data()
    try:
        path, name, _ = await _download(message, _workspace(data) / "audio", config)
        info = await probe_media(path)
        if not info.has_audio:
            raise ValueError("فایل انتخاب‌شده ترک صوتی ندارد.")
        audio_duration_ms = info.audio_duration_ms or info.duration_ms
        if audio_duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت موسیقی بیشتر از {config.max_seconds//60} دقیقه است.")
        await state.update_data(audio=str(path), audio_name=name, audio_duration_ms=audio_duration_ms,
                               trim_start_ms=0, trim_end_ms=audio_duration_ms)
        await _ask_trim_start(message, state)
    except Exception as exc:
        await message.answer(f"دریافت موسیقی ناموفق بود: <code>{html.escape(str(exc)[:500])}</code>")


@router.message(ProjectFlow.source_video)
async def receive_source_video(message: Message, state: FSMContext, config: Config):
    uid = message.from_user.id
    task = asyncio.current_task()
    if uid in active_jobs:
        await message.answer("یک عملیات دیگر برای شما در حال اجراست؛ ابتدا /cancel را بزن.")
        return
    active_jobs[uid] = task
    try:
        data = await state.get_data()
        path, name, _ = await _download(message, _workspace(data) / "source_video", config)
        info = await probe_media(path)
        if not info.has_video or not info.has_audio:
            raise ValueError("ویدئوی دوم باید تصویر و حداقل یک ترک صوتی داشته باشد.")
        if info.duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت فایل بیشتر از {config.max_seconds//60} دقیقه است.")
        audio_path = _workspace(data) / "extracted_audio.m4a"
        await _extract_audio(path, audio_path)
        audio_info = await probe_media(audio_path)
        await state.update_data(
            audio=str(audio_path), audio_name=f"صدای استخراج‌شده از {name}",
            audio_duration_ms=audio_info.audio_duration_ms or audio_info.duration_ms,
            trim_start_ms=0,
            trim_end_ms=audio_info.audio_duration_ms or audio_info.duration_ms,
        )
        await _ask_trim_start(message, state)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        await message.answer(f"استخراج صدا ناموفق بود: <code>{html.escape(str(exc)[:500])}</code>")
    finally:
        if active_jobs.get(uid) is task:
            active_jobs.pop(uid, None)


def _format_timestamp(milliseconds: int) -> str:
    total_cs = milliseconds // 10
    hours, remainder = divmod(total_cs, 360000)
    minutes, remainder = divmod(remainder, 6000)
    seconds, centiseconds = divmod(remainder, 100)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"
    return f"{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


@router.message(ProjectFlow.trim_start)
async def receive_trim_start(message: Message, state: FSMContext):
    data = await state.get_data()
    try:
        start_ms = parse_timestamp((message.text or "").strip())
        if start_ms >= data["audio_duration_ms"]:
            raise ValueError("زمان شروع باید از مدت فایل کمتر باشد.")
        await state.update_data(trim_start_ms=start_ms)
        await state.set_state(ProjectFlow.trim_end)
        await message.answer(
            f"زمان شروع ثبت شد: {_format_timestamp(start_ms)}\n"
            "حالا زمان پایان بخش موسیقی را وارد کن."
        )
    except ValueError as exc:
        await message.answer(f"زمان معتبر نیست: {html.escape(str(exc))}\nنمونه: <code>00:12.35</code>")


@router.message(ProjectFlow.trim_end)
async def receive_trim_end(message: Message, state: FSMContext):
    data = await state.get_data()
    try:
        end_ms = parse_timestamp((message.text or "").strip())
        start_ms = int(data.get("trim_start_ms", 0))
        validate_trim(start_ms, end_ms, int(data["audio_duration_ms"]))
        await state.update_data(trim_end_ms=end_ms)
        await state.set_state(ProjectFlow.trim_confirm)
        duration = end_ms - start_ms
        await message.answer(
            "بازه انتخاب‌شده موسیقی:\n"
            f"شروع: <code>{_format_timestamp(start_ms)}</code>\n"
            f"پایان: <code>{_format_timestamp(end_ms)}</code>\n"
            f"مدت قطعه: <b>{_format_timestamp(duration)}</b>\n\n"
            "این بازه را تأیید می‌کنی؟",
            reply_markup=trim_confirm_keyboard(),
        )
    except ValueError as exc:
        await message.answer(
            f"زمان پایان معتبر نیست: {html.escape(str(exc))}\n"
            "زمان باید بعد از شروع و داخل مدت فایل باشد. نمونه: <code>01:24.80</code>"
        )


@router.callback_query(F.data == "trim_edit_start")
async def edit_trim_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectFlow.trim_start)
    await callback.message.edit_text("زمان شروع جدید را وارد کن؛ نمونه: <code>00:12.35</code>")
    await callback.answer()


@router.callback_query(F.data == "trim_edit_end")
async def edit_trim_end(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectFlow.trim_end)
    data = await state.get_data()
    await callback.message.edit_text(
        f"زمان شروع فعلی: <code>{_format_timestamp(data.get('trim_start_ms', 0))}</code>\n"
        "زمان پایان جدید را وارد کن؛ نمونه: <code>01:24.80</code>"
    )
    await callback.answer()


@router.callback_query(F.data == "trim_confirm")
async def confirm_trim(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("بازه زمانی موسیقی تأیید شد.")
    await _ask_mode(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("mode_"))
async def choose_mode(callback: CallbackQuery, state: FSMContext):
    mode = callback.data[5:]
    if mode not in {"replace", "mix"}:
        await callback.answer("حالت نامعتبر است.", show_alert=True)
        return
    data = await state.get_data()
    if mode == "mix" and not data.get("visual_info", {}).get("has_audio"):
        await callback.answer("ویدئوی اصلی صدایی ندارد؛ حالت جایگزینی را انتخاب کن.", show_alert=True)
        return
    await state.update_data(mode=mode)
    await callback.message.edit_text("حالت انتخاب شد.")
    await _after_audio_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("sync_"))
async def choose_sync(callback: CallbackQuery, state: FSMContext):
    mapping = {
        "sync_once": "once",
        "sync_repeat_audio": "repeat_audio",
        "sync_repeat_visual": "repeat_visual",
    }
    mode = mapping.get(callback.data)
    if not mode:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    await state.update_data(sync_mode=mode)
    await callback.message.edit_text("تنظیم هماهنگی مدت‌زمان ثبت شد.")
    await _show_summary(callback.message, state)
    await callback.answer()





RAIN_VISUAL_LABELS = {
    "soft": "باران ملایم", "normal": "باران معمولی", "heavy": "باران شدید",
    "torrential": "باران سیل‌آسا", "cinematic": "باران سینمایی",
}
RAIN_AUDIO_LABELS = {
    "soft": "باران ملایم", "normal": "باران معمولی", "heavy": "باران شدید",
    "torrential": "باران سیل‌آسا", "roof": "باران روی سقف",
    "thunder": "باران و رعدوبرق",
}


@router.callback_query(F.data == "rain_audio_menu")
async def open_rain_audio(callback: CallbackQuery):
    await callback.message.edit_text("🔊 نوع افکت صوتی باران را انتخاب کن:", reply_markup=rain_audio_keyboard())
    await callback.answer()


@router.callback_query(F.data == "rain_visual_menu")
async def open_rain_visual(callback: CallbackQuery):
    await callback.message.edit_text("🌧 نوع افکت تصویری باران را انتخاب کن:", reply_markup=rain_visual_keyboard())
    await callback.answer()


@router.callback_query(F.data.in_({"rain_audio_off", "rain_audio_soft", "rain_audio_normal", "rain_audio_heavy", "rain_audio_torrential", "rain_audio_roof", "rain_audio_thunder"}))
async def choose_rain_audio(callback: CallbackQuery, state: FSMContext):
    choice = callback.data.removeprefix("rain_audio_")
    if choice == "off":
        await state.update_data(rain_audio="", rain_audio_label="خاموش")
        await callback.message.edit_text("افکت صوتی باران خاموش شد.")
        await _show_summary(callback.message, state)
    elif choice in RAIN_AUDIO_LABELS:
        await state.update_data(rain_audio=choice, rain_audio_label=RAIN_AUDIO_LABELS[choice])
        await callback.message.edit_text(f"شدت {RAIN_AUDIO_LABELS[choice]} را انتخاب کن:", reply_markup=rain_intensity_keyboard("audio"))
    else:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.in_({"rain_visual_off", "rain_visual_soft", "rain_visual_normal", "rain_visual_heavy", "rain_visual_torrential", "rain_visual_cinematic"}))
async def choose_rain_visual(callback: CallbackQuery, state: FSMContext):
    choice = callback.data.removeprefix("rain_visual_")
    if choice == "off":
        await state.update_data(rain_visual="", rain_visual_label="خاموش")
        await callback.message.edit_text("افکت تصویری باران خاموش شد.")
        await _show_summary(callback.message, state)
    elif choice in RAIN_VISUAL_LABELS:
        await state.update_data(rain_visual=choice, rain_visual_label=RAIN_VISUAL_LABELS[choice])
        await callback.message.edit_text(f"شدت {RAIN_VISUAL_LABELS[choice]} را انتخاب کن:", reply_markup=rain_intensity_keyboard("visual"))
    else:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("rain_audio_intensity_"))
async def set_rain_audio_intensity(callback: CallbackQuery, state: FSMContext):
    value = int(callback.data.rsplit("_", 1)[1])
    await state.update_data(rain_audio_intensity=value)
    await callback.message.edit_text(f"شدت افکت صوتی روی {value} از ۵ تنظیم شد.")
    await _show_summary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("rain_visual_intensity_"))
async def set_rain_visual_intensity(callback: CallbackQuery, state: FSMContext):
    value = int(callback.data.rsplit("_", 1)[1])
    await state.update_data(rain_visual_intensity=value)
    await callback.message.edit_text(f"شدت افکت تصویری روی {value} از ۵ تنظیم شد.")
    await _show_summary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "rain_back")
async def rain_back(callback: CallbackQuery, state: FSMContext):
    await _show_summary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "cancel_project")
async def cancel_project(callback: CallbackQuery, state: FSMContext):
    await _stop_active(callback.from_user.id)
    await _cleanup(state, callback.from_user.id)
    await callback.message.edit_text("پروژه لغو شد و فایل‌های موقت پاک شدند.")
    await callback.answer()


@router.callback_query(F.data == "render")
async def render(callback: CallbackQuery, state: FSMContext, bot, config: Config):
    uid = callback.from_user.id
    if uid in active_jobs:
        await callback.answer("برای شما پردازش دیگری در حال اجراست.", show_alert=True)
        return
    data = await state.get_data()
    if not _project_complete(data):
        await callback.answer("اطلاعات پروژه ناقص است؛ /start را بزن.", show_alert=True)
        return
    folder = _workspace(data)
    output = folder / "result.mp4"
    visual_info = data["visual_info"]
    settings = RenderSettings(
        visual=Path(data["visual"]), audio=Path(data["audio"]), output=output,
        mode=data["mode"], visual_is_gif=data["visual_is_gif"],
        visual_duration_ms=visual_info["duration_ms"],
        audio_duration_ms=data["audio_duration_ms"],
        trim_start_ms=0, trim_end_ms=data["audio_duration_ms"],
        sync_mode=data.get("sync_mode", "once"),
        music_volume=float(data.get("music_volume", 1)),
        original_volume=float(data.get("original_volume", 1)),
        original_has_audio=visual_info["has_audio"],
        rain_visual=data.get("rain_visual", ""),
        rain_visual_intensity=int(data.get("rain_visual_intensity", 3)),
        rain_audio=data.get("rain_audio", ""),
        rain_audio_intensity=int(data.get("rain_audio_intensity", 3)),
    )
    status = callback.message
    current_task = asyncio.current_task()
    active_jobs[uid] = current_task
    try:
        await callback.answer()
        await status.edit_text("در حال آماده‌سازی دستور پردازش…")
        command = build_render_command(settings)
        duration_ms = (
            data["trim_end_ms"] - data["trim_start_ms"]
            if data.get("sync_mode") == "repeat_visual"
            else visual_info["duration_ms"]
        )
        last_percent = -10

        async def progress(percent):
            nonlocal last_percent
            if percent - last_percent >= 5:
                try:
                    await status.edit_text(f"در حال ساخت ویدئو… {percent:.0f}%")
                    last_percent = percent
                except Exception:
                    pass

        await run_ffmpeg(
            command, duration_ms=duration_ms,
            stderr_path=folder / "ffmpeg.log", on_progress=progress,
        )
        if not output.exists() or output.stat().st_size == 0:
            raise RuntimeError("FFmpeg خروجی خالی تولید کرد.")
        if output.stat().st_size > config.max_output_mb * 1024 * 1024:
            raise ValueError(
                f"حجم خروجی بیشتر از {config.max_output_mb} مگابایت شد. "
                "برای خروجی سبک‌تر، مدت ویدئو را کوتاه‌تر کن یا فایل ورودی سبک‌تری بفرست."
            )
        await status.edit_text("پردازش تمام شد؛ در حال ارسال فایل…")
        await bot.send_video(
            callback.message.chat.id, FSInputFile(output),
            caption="✅ خروجی آماده شد.", supports_streaming=True,
        )
        await status.delete()
    except asyncio.CancelledError:
        try:
            await status.edit_text("پردازش لغو شد.")
        except Exception:
            pass
        raise
    except Exception as exc:
        log.exception("render failed")
        try:
            await status.edit_text(f"ساخت خروجی ناموفق بود:\n<code>{html.escape(str(exc)[-900:])}</code>")
        except Exception:
            await callback.message.answer(f"ساخت خروجی ناموفق بود: <code>{html.escape(str(exc)[:700])}</code>")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        active_jobs.pop(uid, None)
        await state.clear()


@router.message()
async def fallback(message: Message):
    await message.answer(
        "برای ساخت پروژه /start را بزن.\n"
        "تنظیم بلندی صدا: <code>/musicvol 80</code>، <code>/videovol 100</code>، "
        "لغو: <code>/cancel</code>"
    )
