import asyncio
import html
import logging
import mimetypes
import re
import shutil
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message
from PIL import Image

from app.config import Config
from app.keyboards import (confirm_keyboard, keyboard, main_menu_keyboard,
                           mode_keyboard, music_volume_keyboard,
                           separation_choice_keyboard, trim_confirm_keyboard, subtitle_choice_keyboard, subtitle_review_keyboard)
from app.media.commands import build_render_command
from app.media.models import RenderSettings
from app.media.probe import probe_media
from app.media.runner import run_ffmpeg
from app.media.timing import parse_timestamp, parse_trim_range, validate_trim
from app.states import ProjectFlow
from app.media.subtitles import transcribe_farsi, write_ass_subtitles

log = logging.getLogger("media-studio")
router = Router()
active_jobs: dict[int, asyncio.Task] = {}
ALLOWED_SUFFIXES = {
    ".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac",
    ".mp4", ".mkv", ".mov", ".webm", ".gif", ".m4v", ".webp", ".tgs",
}


def _file_info(message: Message):
    if message.sticker:
        item = message.sticker
        if item.is_video:
            default = "video_sticker.webm"
        elif item.is_animated:
            default = "animated_sticker.tgs"
        else:
            default = "static_sticker.webp"
    elif message.video:
        item, default = message.video, "video.mp4"
    elif message.animation:
        item, default = message.animation, "animation.mp4"
    elif message.audio:
        item, default = message.audio, "audio.mp3"
    elif message.voice:
        item, default = message.voice, "voice.ogg"
    elif message.video_note:
        item, default = message.video_note, "video_note.mp4"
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
        raise ValueError("تبدیل صدای فایل ناموفق بود: " + detail)


def _convert_static_sticker_to_png(source: Path, destination: Path):
    """Flatten a transparent static WebP sticker onto a clean white canvas."""
    with Image.open(source) as image:
        image.seek(0)
        rgba = image.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        canvas.convert("RGB").save(destination, format="PNG", optimize=True)


def _convert_tgs_sticker_to_gif(source: Path, destination: Path):
    """Render Telegram's Lottie-based TGS sticker as an animated GIF."""
    from rlottie_python import LottieAnimation

    with LottieAnimation.from_tgs(str(source)) as animation:
        animation.save_animation(str(destination))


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


async def _ask_trim_range(message: Message, state: FSMContext):
    await state.set_state(ProjectFlow.trim_range)
    await message.answer(
        "بازه موردنظر از صدا را در <b>یک پیام</b> بفرست:\n\n"
        "برای استفاده از کل صدا، فقط <code>0</code> را بفرست.\n"
        "برای انتخاب شروع و پایان، هر زمان را در یک خط بنویس؛ مثلاً:\n"
        "<code>1:00.00\n2:00.00</code>\n\n"
        "زمان‌ها تا صدم ثانیه قابل تنظیم‌اند."
    )


async def _ask_mode(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("visual_is_gif") or not data.get("visual_info", {}).get("has_audio"):
        await state.update_data(mode="replace")
        await _after_audio_selection(message, state)
    else:
        await state.set_state(ProjectFlow.mode)
        await message.edit_text("صدای ویدئوی اصلی چطور مدیریت شود؟", reply_markup=mode_keyboard())


async def _after_audio_selection(message: Message, state: FSMContext):
    data = await state.get_data()
    visual_ms = data["visual_info"]["duration_ms"]
    audio_ms = data["trim_end_ms"] - data["trim_start_ms"]
    if data.get("visual_is_still"):
        visual_info = dict(data["visual_info"])
        visual_info["duration_ms"] = audio_ms
        await state.update_data(visual_info=visual_info, sync_mode="once")
        await _show_summary(message, state)
        return
    if audio_ms < visual_ms:
        await state.set_state(ProjectFlow.audio_source)
        await message.edit_text(
            "فایل صوتی از ویدئو کوتاه‌تر است. اگر بخواهی، صدا تا پایان ویدئو تکرار می‌شود.",
            reply_markup=keyboard(
                [("🔁 تکرار صدا تا پایان ویدئو", "sync_repeat_audio", "success")],
                [("⏭ بدون تکرار", "sync_once", "primary")],
            ),
        )
    elif audio_ms > visual_ms:
        await state.set_state(ProjectFlow.audio_source)
        await message.edit_text(
            "ویدئو/GIF از فایل صوتی کوتاه‌تر است. اگر بخواهی، تصویر از ابتدا تکرار می‌شود تا صدا تمام شود.",
            reply_markup=keyboard(
                [("🔁 تکرار ویدئو/GIF تا پایان صدا", "sync_repeat_visual", "success")],
                [("⏭ بدون تکرار", "sync_once", "primary")],
            ),
        )
    else:
        await state.update_data(sync_mode="once")
        await _show_summary(message, state)


def _volume_meter(value: int) -> str:
    filled = max(0, min(10, round(value / 20)))
    return "▰" * filled + "▱" * (10 - filled)


async def _show_summary(message: Message, state: FSMContext):
    data = await state.get_data()
    mode_labels = {
        "replace": "جایگزینی صدای اصلی",
        "mix": "ترکیب صدای اصلی با موسیقی",
    }
    sync_labels = {
        "once": "بدون تکرار",
        "repeat_audio": "تکرار موسیقی تا پایان تصویر",
        "repeat_visual": "تکرار تصویر تا پایان موسیقی",
    }
    volume = round(float(data.get("music_volume", 1.0)) * 100)
    trim_start = int(data.get("trim_start_ms", 0))
    trim_end = int(data.get("trim_end_ms", data.get("audio_duration_ms", 0)))
    audio_duration = int(data.get("audio_duration_ms", 0))
    trim_label = "کل فایل صوتی" if trim_start == 0 and trim_end == audio_duration else (
        f"{_format_timestamp(trim_start)} تا {_format_timestamp(trim_end)}"
    )
    visual_name = html.escape(data.get("visual_name", "فایل انتخاب‌شده"))
    audio_name = html.escape(data.get("audio_name", "فایل انتخاب‌شده"))
    text = (
        "📋 <b>خلاصه پروژه</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🎞 <b>فایل تصویر</b>\n"
        f"<code>{visual_name}</code>\n\n"
        "🎵 <b>منبع صدا</b>\n"
        f"<code>{audio_name}</code>\n\n"
        "⚙️ <b>تنظیمات خروجی</b>\n"
        f"• حالت صدا: <b>{mode_labels[data['mode']]}</b>\n"
        f"• بازه صدا: <b>{trim_label}</b>\n"
        f"• هماهنگی مدت: <b>{sync_labels.get(data.get('sync_mode', 'once'), 'بدون تکرار')}</b>\n"
        f"• بلندی موسیقی: <b>{volume}%</b>\n\n"
        "برای تغییر بلندی موسیقی یا ساخت خروجی، از دکمه‌های زیر استفاده کن."
    )
    if message.photo:
        # Older in-flight sessions may still have a photo summary; replace it with clean text.
        await message.delete()
        return await message.answer(text, reply_markup=confirm_keyboard(), parse_mode="HTML")
    await message.edit_text(text, reply_markup=confirm_keyboard(), parse_mode="HTML")
    return message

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
    await state.set_state(ProjectFlow.menu)
    await message.answer(
        "🎛 <b>استودیوی رسانه</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "از منوی زیر ابزار موردنظرت رو انتخاب کن.",
        reply_markup=main_menu_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "menu_clip")
async def open_clip_project(callback: CallbackQuery, state: FSMContext, config: Config):
    await state.clear()
    await state.set_state(ProjectFlow.visual)
    await callback.message.edit_text(
        "🎬 <b>ساخت کلیپ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>۱. فایل تصویر</b>\n"
        "ابتدا ویدئو، GIF یا استیکر (ثابت یا متحرک) رو بفرست.\n\n"
        "<b>۲. منبع صدا</b>\n"
        "سپس فایل موسیقی، ویس تلگرام یا یک ویدئوی دیگه رو ارسال کن.\n\n"
        f"حداکثر حجم هر فایل: <b>{config.max_file_mb} مگابایت</b>\n"
        f"حداکثر مدت هر فایل: <b>{config.max_seconds//60} دقیقه</b>",
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "menu_separate")
async def open_separation(callback: CallbackQuery, state: FSMContext, config: Config):
    await state.clear()
    await state.update_data(
        separation_prompt_id=callback.message.message_id,
        separation_chat_id=callback.message.chat.id,
    )
    await state.set_state(ProjectFlow.separation_audio)
    await callback.message.edit_text(
        "🎵 <b>جداسازی صدا</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "فایل موسیقی یا ویدئوی دارای صدا رو بفرست.\n\n"
        "بعد از دریافت فایل، می‌تونی انتخاب کنی صدای خواننده جدا بشه یا موسیقیِ بدون خواننده.\n\n"
        f"حداکثر حجم فایل: <b>{config.max_file_mb} مگابایت</b> | "
        f"حداکثر مدت: <b>{config.max_seconds//60} دقیقه</b>",
        parse_mode="HTML",
    )
    await callback.answer()
@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    uid = message.from_user.id
    await _stop_active(uid)
    await _cleanup(state, uid)
    await message.answer("پروژه یا پردازش لغو شد و فایل‌های موقت پاک شدند. برای شروع دوباره /start را بزن.")


@router.callback_query(F.data == "music_volume_menu")
async def open_music_volume(callback: CallbackQuery, state: FSMContext):
    await _show_music_volume(callback.message, state)
    await callback.answer()


async def _show_music_volume(message: Message, state: FSMContext):
    data = await state.get_data()
    value = max(0, min(200, round(float(data.get("music_volume", 1.0)) * 100)))
    await message.edit_text(
        text=f"🔊 <b>بلندی موسیقی</b>\n\nمقدار فعلی: <b>{value}%</b>\n\nمیزان دلخواهت را انتخاب کن.",
        reply_markup=music_volume_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("music_volume_"))
async def change_music_volume(callback: CallbackQuery, state: FSMContext):
    action = callback.data.removeprefix("music_volume_")
    data = await state.get_data()
    current = round(float(data.get("music_volume", 1.0)) * 100)
    if action.isdigit() and int(action) in {50, 100, 150, 200}:
        value = int(action)
    elif action == "back":
        await _show_summary(callback.message, state)
        await callback.answer()
        return
    else:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    await state.update_data(music_volume=value / 100)
    await _show_music_volume(callback.message, state)
    await callback.answer(f"بلندی موسیقی: {value}%")


@router.message(ProjectFlow.visual)
async def receive_visual(message: Message, state: FSMContext, config: Config):
    if message.audio or message.voice:
        await message.answer("در این مرحله ویدئو، GIF یا استیکر بفرست؛ صدا را در مرحله بعد ارسال کن.")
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
        visual_is_still = False
        visual_is_gif = _is_gif(message, name, mime)
        if message.sticker and message.sticker.is_video:
            info = await probe_media(path)
        elif message.sticker and message.sticker.is_animated:
            converted = folder / "sticker-animation.gif"
            await asyncio.to_thread(_convert_tgs_sticker_to_gif, path, converted)
            path = converted
            visual_is_gif = True
            info = await probe_media(path)
        elif message.sticker:
            converted = folder / "sticker-static.png"
            await asyncio.to_thread(_convert_static_sticker_to_png, path, converted)
            path = converted
            visual_is_still = True
            info = None
        else:
            info = await probe_media(path)

        if not visual_is_still and not info.has_video:
            raise ValueError("فایل اول باید ویدئو، GIF یا استیکر معتبر باشد.")
        visual_duration_ms = 0 if visual_is_still else (info.video_duration_ms or info.duration_ms)
        if visual_duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت تصویر بیشتر از {config.max_seconds//60} دقیقه است.")
        await state.update_data(
            workspace=str(folder), visual=str(path), visual_name=name,
            visual_is_gif=visual_is_gif, visual_is_still=visual_is_still,
            visual_info={"duration_ms": visual_duration_ms, "has_audio": False if visual_is_still else info.has_audio},
            music_volume=1.0,
        )
        await state.set_state(ProjectFlow.audio_source)
        await message.answer(
            "✓ <b>فایل تصویر دریافت شد</b>\n\n"
            "حالا منبع صدا را بفرست:\n"
            "• فایل موسیقی\n"
            "• ویس تلگرام\n"
            "• یک ویدئو برای استخراج خودکار صدا\n\n"
            "<i>با ارسال ویدئو، صدای آن به‌صورت خودکار استخراج می‌شود.</i>",
            parse_mode="HTML"
        )
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        await message.answer(f"دریافت فایل ناموفق بود: <code>{html.escape(str(exc)[:500])}</code>")


@router.message(ProjectFlow.audio_source)
async def receive_audio_source(message: Message, state: FSMContext, config: Config):
    uid = message.from_user.id
    task = asyncio.current_task()
    if uid in active_jobs:
        await message.answer("یک عملیات دیگر برای شما در حال اجراست؛ ابتدا /cancel را بزن.")
        return
    active_jobs[uid] = task
    try:
        data = await state.get_data()
        path, name, _ = await _download(message, _workspace(data) / "source_media", config)
        if message.voice:
            normalized_voice = _workspace(data) / "voice-normalized.m4a"
            await _extract_audio(path, normalized_voice)
            path = normalized_voice
            name = "ویس تلگرام"
        info = await probe_media(path)

        if info.has_video:
            if not info.has_audio:
                raise ValueError("این ویدئو ترک صوتی ندارد؛ فایل موسیقی یا ویدئوی دارای صدا بفرست.")
            if info.duration_ms > config.max_seconds * 1000:
                raise ValueError(f"مدت فایل بیشتر از {config.max_seconds//60} دقیقه است.")
            audio_path = _workspace(data) / "extracted_audio.m4a"
            await _extract_audio(path, audio_path)
            audio_info = await probe_media(audio_path)
            audio_duration_ms = audio_info.audio_duration_ms or audio_info.duration_ms
            audio_name = f"صدای استخراج‌شده از {name}"
        elif info.has_audio:
            audio_path = path
            audio_duration_ms = info.audio_duration_ms or info.duration_ms
            audio_name = name
        else:
            raise ValueError("فایل ارسالی نه صدای قابل‌استفاده دارد و نه ویدئوی دارای صداست.")

        if audio_duration_ms <= 0:
            raise ValueError("مدت صدای فایل قابل تشخیص نیست.")
        if audio_duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت موسیقی بیشتر از {config.max_seconds//60} دقیقه است.")

        await state.update_data(
            audio=str(audio_path), audio_name=audio_name,
            audio_duration_ms=audio_duration_ms,
            trim_start_ms=0, trim_end_ms=audio_duration_ms,
        )
        await _ask_trim_range(message, state)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        await message.answer(f"دریافت منبع صدا ناموفق بود: <code>{html.escape(str(exc)[:500])}</code>")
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


@router.message(ProjectFlow.trim_range)
async def receive_trim_range(message: Message, state: FSMContext):
    data = await state.get_data()
    try:
        start_ms, end_ms = parse_trim_range(
            message.text or "", int(data["audio_duration_ms"])
        )
        await state.update_data(trim_start_ms=start_ms, trim_end_ms=end_ms)
        await state.set_state(ProjectFlow.trim_confirm)
        duration = end_ms - start_ms
        selected = "کل فایل صوتی" if start_ms == 0 and end_ms == data["audio_duration_ms"] else (
            f"شروع: <code>{_format_timestamp(start_ms)}</code>\n"
            f"پایان: <code>{_format_timestamp(end_ms)}</code>"
        )
        await message.answer(
            f"بازه انتخاب‌شده موسیقی:\n{selected}\n"
            f"مدت قطعه: <b>{_format_timestamp(duration)}</b>\n\n"
            "این بازه را تأیید می‌کنی؟",
            reply_markup=trim_confirm_keyboard(),
        )
    except ValueError as exc:
        await message.answer(
            f"بازه زمانی معتبر نیست: {html.escape(str(exc))}\n\n"
            "برای کل صدا <code>0</code> را بفرست، یا دو خط شامل زمان شروع و پایان؛ نمونه:\n"
            "<code>1:00.00\n2:00.00</code>"
        )


@router.callback_query(F.data == "trim_edit_range")
async def edit_trim_range(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectFlow.trim_range)
    await callback.message.edit_text(
        "بازه موردنظر از صدا را در یک پیام بفرست:\n\n"
        "برای کل صدا <code>0</code> را بفرست، یا زمان شروع و پایان را در دو خط بنویس؛ نمونه:\n"
        "<code>1:00.00\n2:00.00</code>"
    )
    await callback.answer()


@router.callback_query(F.data == "trim_confirm")
async def confirm_trim(callback: CallbackQuery, state: FSMContext):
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
    await state.set_state(ProjectFlow.subtitle_choice)
    await callback.message.edit_text("📝 <b>زیرنویس خودکار فارسی</b>\n\nمی‌خوای متن آهنگ به‌صورت جمله‌به‌جمله روی کلیپ نمایش داده بشه؟", reply_markup=subtitle_choice_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "subtitle_no")
async def subtitle_skip(callback: CallbackQuery, state: FSMContext, bot, config: Config):
    await _render_project(callback, state, bot, config)


@router.callback_query(F.data == "subtitle_yes")
async def subtitle_start(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    folder = _workspace(data)
    status = callback.message
    await callback.answer()
    await status.edit_text("🎧 در حال آماده‌سازی فایل صوتی و تشخیص گفتار فارسی...")
    try:
        trimmed = folder / "subtitle_audio.wav"
        start_ms = int(data.get("trim_start_ms", 0))
        end_ms = int(data.get("trim_end_ms", data["audio_duration_ms"]))
        proc = await asyncio.create_subprocess_exec("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{start_ms/1000:.3f}", "-i", str(data["audio"]), "-t", f"{(end_ms-start_ms)/1000:.3f}", "-vn", "-ac", "1", "-ar", "16000", str(trimmed), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        if proc.returncode: raise RuntimeError(err.decode(errors="replace")[-700:])
        lines, cues = await transcribe_farsi(trimmed, folder, 0, end_ms-start_ms)
        if not lines: raise ValueError("گفتار قابل تشخیصی در بازه انتخاب‌شده پیدا نشد.")
        await state.update_data(subtitle_lines=lines, subtitle_cues=cues)
        preview = "\n".join(f"{i+1}. {line}" for i,line in enumerate(lines))
        if len(preview) > 3600: preview = preview[:3500] + "\n… متن طولانی است؛ تعداد خطوط را حفظ کن."
        await state.set_state(ProjectFlow.subtitle_review)
        await status.edit_text("📝 <b>متن تشخیص‌داده‌شده</b>\n\n" + html.escape(preview) + "\n\nمتن را تأیید کن یا اصلاحش کن. تعداد خط‌ها را تغییر نده تا زمان‌بندی حفظ شود.", reply_markup=subtitle_review_keyboard(), parse_mode="HTML")
    except Exception as exc:
        log.exception("subtitle transcription failed")
        await status.edit_text("⚠️ تشخیص گفتار ناموفق بود. می‌تونی بدون زیرنویس ادامه بدی.\n<code>" + html.escape(str(exc)[-700:]) + "</code>", reply_markup=subtitle_choice_keyboard(), parse_mode="HTML")


@router.callback_query(F.data == "subtitle_edit")
async def subtitle_edit_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectFlow.subtitle_edit)
    await callback.message.edit_text("متن اصلاح‌شده را بفرست؛ هر جمله را در یک خط بنویس و تعداد خط‌ها را تغییر نده.")
    await callback.answer()


@router.message(ProjectFlow.subtitle_edit)
async def subtitle_edit_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    lines = [line.strip() for line in (message.text or "").splitlines() if line.strip()]
    expected = len(data.get("subtitle_cues", []))
    if len(lines) != expected:
        await message.answer(f"تعداد جمله‌ها باید دقیقاً {expected} خط باشد. متن را دوباره بفرست.")
        return
    await state.update_data(subtitle_lines=lines)
    await state.set_state(ProjectFlow.subtitle_review)
    preview = "\n".join(f"{i+1}. {line}" for i,line in enumerate(lines))
    await message.answer("📝 <b>متن اصلاح‌شده</b>\n\n" + html.escape(preview), reply_markup=subtitle_review_keyboard(), parse_mode="HTML")


@router.callback_query(F.data == "subtitle_accept")
async def subtitle_accept(callback: CallbackQuery, state: FSMContext, bot, config: Config):
    data = await state.get_data()
    ass_path = _workspace(data) / "subtitles.ass"
    try:
        write_ass_subtitles(ass_path, data["subtitle_lines"], data["subtitle_cues"])
        await state.update_data(subtitle_path=str(ass_path))
    except Exception as exc:
        await callback.answer(f"ساخت زیرنویس ناموفق بود: {str(exc)[:150]}", show_alert=True)
        return
    await _render_project(callback, state, bot, config)


async def _render_project(callback: CallbackQuery, state: FSMContext, bot, config: Config):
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
        visual_is_still=bool(data.get("visual_is_still")),
        audio_duration_ms=data["audio_duration_ms"],
        trim_start_ms=int(data.get("trim_start_ms", 0)),
        trim_end_ms=int(data.get("trim_end_ms", data["audio_duration_ms"])),
        sync_mode=data.get("sync_mode", "once"),
        music_volume=float(data.get("music_volume", 1)),
        original_has_audio=visual_info["has_audio"],
        subtitle_path=Path(data["subtitle_path"]) if data.get("subtitle_path") else None,
    )
    status = callback.message
    current_task = asyncio.current_task()
    active_jobs[uid] = current_task
    try:
        await callback.answer()
        await status.edit_text("⏳ <b>در حال آماده‌سازی پردازش...</b>", parse_mode="HTML")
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
                    filled = max(0, min(10, round(percent / 10)))
                    bar = "▰" * filled + "▱" * (10 - filled)
                    await status.edit_text(f"⏳ <b>در حال ساخت خروجی</b>\n\n<b>{percent:.0f}%</b> {bar}", parse_mode="HTML")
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
        await status.edit_text("✓ <b>پردازش کامل شد؛ در حال ارسال خروجی...</b>", parse_mode="HTML")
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




@router.message(ProjectFlow.separation_audio)
async def receive_separation_audio(message: Message, state: FSMContext, config: Config, bot):
    uid = message.from_user.id
    if uid in active_jobs:
        await message.answer("پردازش دیگری برای شما در حال اجراست؛ ابتدا /cancel رو بزن.")
        return
    data = await state.get_data()
    folder = Path(tempfile.mkdtemp(prefix="audio_separation_"))
    try:
        source, name, _ = await _download(message, folder / "source", config)
        info = await probe_media(source)
        if info.has_video:
            if not info.has_audio:
                raise ValueError("این ویدئو ترک صوتی نداره؛ فایل موسیقی بفرست.")
            source_audio = folder / "source_audio.m4a"
            await _extract_audio(source, source_audio)
            source = source_audio
            info = await probe_media(source)
        if not info.has_audio or (info.audio_duration_ms or info.duration_ms) <= 0:
            raise ValueError("فایل صوتی معتبر نیست؛ یک فایل موسیقی بفرست.")
        duration_ms = info.audio_duration_ms or info.duration_ms
        if duration_ms > config.max_seconds * 1000:
            raise ValueError(f"مدت فایل بیشتر از {config.max_seconds//60} دقیقه است.")

        await state.update_data(
            separation_workspace=str(folder),
            separation_source=str(source),
            separation_source_name=name,
        )
        await state.set_state(ProjectFlow.separation_choice)
        text = (
            "✓ <b>فایل دریافت شد</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "کدوم بخش رو می‌خوای جدا کنم؟"
        )
        status = await message.answer(text, reply_markup=separation_choice_keyboard(), parse_mode="HTML")
        await state.update_data(separation_status_id=status.message_id, separation_status_chat_id=status.chat.id)
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        detail = html.escape(str(exc)[:450])
        prompt_id = data.get("separation_prompt_id")
        chat_id = data.get("separation_chat_id")
        if prompt_id and chat_id:
            try:
                await bot.edit_message_text(
                    f"⚠️ دریافت فایل ناموفق بود: <code>{detail}</code>\n\nدوباره فایل موسیقی رو بفرست.",
                    chat_id=chat_id, message_id=prompt_id, parse_mode="HTML",
                )
            except Exception:
                await message.answer(f"دریافت فایل ناموفق بود: <code>{detail}</code>", parse_mode="HTML")
        else:
            await message.answer(f"دریافت فایل ناموفق بود: <code>{detail}</code>", parse_mode="HTML")


async def _run_demucs(source: Path, output_dir: Path, log_path: Path, on_progress=None):
    command = [
        "python", "-m", "demucs",
        "-n", "htdemucs_ft",
        "--two-stems", "vocals",
        "--device", "cpu",
        "--shifts", "1",
        "--mp3",
        "--mp3-bitrate", "320",
        "-o", str(output_dir),
        str(source),
    ]
    with log_path.open("wb") as error_log:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        tail = b""
        last_percent = -1
        try:
            while True:
                chunk = await process.stderr.read(256)
                if not chunk:
                    break
                error_log.write(chunk)
                tail = (tail + chunk)[-4096:]
                match = re.search(rb"(\\d{1,3})%", tail)
                if match and on_progress:
                    percent = min(99, int(match.group(1)))
                    if percent != last_percent:
                        last_percent = percent
                        await on_progress(percent)
            return_code = await process.wait()
        except asyncio.CancelledError:
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=8)
                except asyncio.TimeoutError:
                    process.kill()
                    await process.wait()
            raise
    if return_code:
        detail = log_path.read_text(errors="replace")[-1200:]
        raise RuntimeError(detail or f"Demucs با کد {return_code} متوقف شد.")
    stem_folder = output_dir / "htdemucs_ft" / source.stem
    vocals = stem_folder / "vocals.mp3"
    instrumental = stem_folder / "no_vocals.mp3"
    if not vocals.is_file() or not instrumental.is_file():
        raise RuntimeError("مدل اجرا شد اما فایل‌های خروجی کامل ساخته نشدند.")
    return vocals, instrumental


@router.callback_query(F.data.in_({"separate_vocals", "separate_instrumental"}))
async def choose_separation(callback: CallbackQuery, state: FSMContext, bot, config: Config):
    uid = callback.from_user.id
    if uid in active_jobs:
        await callback.answer("پردازش دیگری در حال اجراست.", show_alert=True)
        return
    data = await state.get_data()
    source_value = data.get("separation_source")
    folder_value = data.get("separation_workspace")
    if not source_value or not folder_value:
        await callback.answer("فایل ورودی پیدا نشد؛ دوباره از منوی جداسازی صدا شروع کن.", show_alert=True)
        return
    source = Path(source_value)
    folder = Path(folder_value)
    want_vocals = callback.data == "separate_vocals"
    label = "صدای خواننده" if want_vocals else "موسیقی بدون خواننده"
    status = callback.message
    task = asyncio.current_task()
    active_jobs[uid] = task
    try:
        await callback.answer()
        await status.edit_text(
            "🎧 <b>در حال جداسازی حرفه‌ای صدا...</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"بخش انتخاب‌شده: <b>{label}</b>\n\n"
            "مدل هوش مصنوعی در حال تحلیل و تفکیک لایه‌های صوتیه.\n"
            "این مرحله ممکنه چند دقیقه طول بکشه؛ لطفاً منتظر بمون.",
            parse_mode="HTML",
        )
        last_percent = -10
        async def separation_progress(percent):
            nonlocal last_percent
            if percent - last_percent >= 3:
                last_percent = percent
                filled = max(0, min(10, round(percent / 10)))
                bar = "▰" * filled + "▱" * (10 - filled)
                await status.edit_text(
                    "🎧 <b>در حال جداسازی صدا</b>\n"
                    f"بخش انتخاب‌شده: <b>{label}</b>\n\n"
                    f"<b>{percent}%</b> {bar}", parse_mode="HTML",
                )
        vocals, instrumental = await _run_demucs(
            source, folder / "separated", folder / "demucs.log", on_progress=separation_progress
        )
        output = vocals if want_vocals else instrumental
        if not output.exists() or output.stat().st_size == 0:
            raise RuntimeError("فایل خروجی خالیه.")
        if output.stat().st_size > config.max_output_mb * 1024 * 1024:
            raise ValueError(f"حجم خروجی از سقف {config.max_output_mb} مگابایت بیشتر شد.")
        await status.edit_text("✓ <b>جداسازی کامل شد؛ در حال ارسال فایل...</b>", parse_mode="HTML")
        await bot.send_audio(
            callback.message.chat.id,
            FSInputFile(output, filename="vocal.mp3" if want_vocals else "instrumental.mp3"),
            caption=f"✅ {label} آماده شد.",
            title=label,
        )
        await status.delete()
    except asyncio.CancelledError:
        try:
            await status.edit_text("⏹ پردازش لغو شد.")
        except Exception:
            pass
        raise
    except Exception as exc:
        log.exception("audio separation failed")
        detail = html.escape(str(exc)[-1000:])
        try:
            await status.edit_text(
                "⚠️ <b>جداسازی صدا ناموفق بود.</b>\n"
                f"<code>{detail}</code>\n\n"
                "می‌تونی دوباره فایل رو ارسال کنی و تلاش کنی.",
                parse_mode="HTML",
            )
        except Exception:
            pass
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        active_jobs.pop(uid, None)
        await state.clear()


@router.message()
async def fallback(message: Message):
    await message.answer(
        "برای دیدن ابزارها /start رو بزن.\nلغو پردازش: <code>/cancel</code>"
    )
