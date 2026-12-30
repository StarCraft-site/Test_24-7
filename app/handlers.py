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
from aiogram.types import CallbackQuery, FSInputFile, InputMediaPhoto, Message
from PIL import Image

from app.config import Config
from app.keyboards import (confirm_keyboard, effect_keyboard, keyboard, mode_keyboard,
                           music_volume_keyboard, trim_confirm_keyboard)
from app.media.commands import build_render_command
from app.media.effects import EFFECT_LABELS, visual_filter
from app.media.models import RenderSettings
from app.media.probe import probe_media
from app.media.runner import run_ffmpeg
from app.media.timing import parse_timestamp, parse_trim_range, validate_trim
from app.states import ProjectFlow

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


async def _make_preview(data: dict) -> Path:
    folder = _workspace(data)
    preview = folder / "preview.jpg"
    source = Path(data["visual"])
    args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if not data.get("visual_is_still"):
        args += ["-ss", "0.15"]
    args += ["-i", str(source), "-frames:v", "1"]
    vf = visual_filter(data.get("visual_effect", "none"))
    filters = [item for item in (vf, "scale=960:-2:force_original_aspect_ratio=decrease") if item]
    if filters:
        args += ["-vf", ",".join(filters)]
    args += ["-q:v", "3", str(preview)]
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
    )
    _, error = await proc.communicate()
    if proc.returncode or not preview.exists() or preview.stat().st_size == 0:
        raise RuntimeError("ساخت پیش‌نمایش ناموفق بود: " + error.decode(errors="replace")[-500:])
    return preview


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
    volume = round(float(data.get("music_volume", 1.0)) * 100)
    trim_start = int(data.get("trim_start_ms", 0))
    trim_end = int(data.get("trim_end_ms", data.get("audio_duration_ms", 0)))
    audio_duration = int(data.get("audio_duration_ms", 0))
    trim_label = "کل صدا" if trim_start == 0 and trim_end == audio_duration else (
        f"{_format_timestamp(trim_start)} تا {_format_timestamp(trim_end)}"
    )
    effect = data.get("visual_effect", "none")
    caption = (
        "📋 <b>خلاصه پروژه</b>\n"
        f"حالت صدا: {mode_labels[data['mode']]}\n"
        f"منبع موسیقی: {html.escape(data.get('audio_name', 'فایل انتخاب‌شده'))}\n"
        f"بازه موسیقی: {trim_label}\n"
        f"هماهنگی مدت: {sync_labels[data.get('sync_mode', 'once')]}\n"
        f"بلندی موسیقی: <b>{volume}%</b>  {_volume_meter(volume)}\n"
        f"افکت تصویر: <b>{EFFECT_LABELS.get(effect, 'هیچ‌کدام')}</b>\n\n"
        "برای انتخاب افکت یا تغییر بلندی موسیقی از دکمه‌ها استفاده کن."
    )
    preview = await _make_preview(data)
    photo = FSInputFile(preview)
    if message.photo:
        await message.edit_media(
            media=InputMediaPhoto(media=photo, caption=caption, parse_mode="HTML"),
            reply_markup=confirm_keyboard(),
        )
    else:
        sent = await message.answer_photo(photo=photo, caption=caption, reply_markup=confirm_keyboard())
        try:
            await message.delete()
        except Exception:
            pass
        return sent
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
    await state.set_state(ProjectFlow.visual)
    await message.answer(
        "🎬 <b>استودیوی ترکیب صدا و ویدئو</b>\n"
        "ابتدا ویدئو، GIF یا استیکر (ثابت یا متحرک) را بفرست. سپس فایل موسیقی، ویس یا ویدئویی را که صدایش را می‌خواهی ارسال کن؛ اگر ویدئو بفرستی، صدا به‌صورت خودکار استخراج می‌شود.\n\n"
        f"حداکثر حجم ورودی: {config.max_file_mb} مگابایت | حداکثر مدت: {config.max_seconds//60} دقیقه"
    )


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    uid = message.from_user.id
    await _stop_active(uid)
    await _cleanup(state, uid)
    await message.answer("پروژه یا پردازش لغو شد و فایل‌های موقت پاک شدند. برای شروع دوباره /start را بزن.")


@router.callback_query(F.data == "effects_menu")
async def open_effects(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ProjectFlow.effects)
    await callback.message.edit_caption(
        caption="🎞 <b>انتخاب افکت تصویری</b>\n\nیکی از افکت‌ها را انتخاب کن؛ برای خروجی عادی «هیچ‌کدام» را بزن.",
        reply_markup=effect_keyboard(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("effect_"))
async def choose_effect(callback: CallbackQuery, state: FSMContext):
    effect = callback.data.removeprefix("effect_")
    if effect not in EFFECT_LABELS:
        await callback.answer("افکت نامعتبر است.", show_alert=True)
        return
    await state.update_data(visual_effect=effect)
    await _show_summary(callback.message, state)
    await callback.answer(f"افکت: {EFFECT_LABELS[effect]}")


@router.callback_query(F.data == "effects_back")
async def back_from_effects(callback: CallbackQuery, state: FSMContext):
    await _show_summary(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "music_volume_menu")
async def open_music_volume(callback: CallbackQuery, state: FSMContext):
    await _show_music_volume(callback.message, state)
    await callback.answer()


async def _show_music_volume(message: Message, state: FSMContext):
    data = await state.get_data()
    value = max(0, min(200, round(float(data.get("music_volume", 1.0)) * 100)))
    await message.edit_caption(
        caption=f"🎚 <b>بلندی موسیقی</b>\n\n<b>{value}%</b>",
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
            music_volume=1.0, visual_effect="none",
        )
        await state.set_state(ProjectFlow.audio_source)
        await message.answer(
            "ویدئو/GIF/استیکر دریافت شد.\n"
            "حالا فایل موسیقی، ویس تلگرام یا ویدئویی را که صدایش را می‌خواهی بفرست. "
            "اگر ویدئو بفرستی، صدای آن به‌صورت خودکار استخراج می‌شود."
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
        visual_effect=data.get("visual_effect", "none"),
    )
    status = callback.message
    current_task = asyncio.current_task()
    active_jobs[uid] = current_task
    try:
        await callback.answer()
        await status.edit_caption("در حال آماده‌سازی دستور پردازش…")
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
                    await status.edit_caption(f"در حال ساخت ویدئو… {percent:.0f}%")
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
        await status.edit_caption("پردازش تمام شد؛ در حال ارسال فایل…")
        await bot.send_video(
            callback.message.chat.id, FSInputFile(output),
            caption="✅ خروجی آماده شد.", supports_streaming=True,
        )
        await status.delete()
    except asyncio.CancelledError:
        try:
            await status.edit_caption("پردازش لغو شد.")
        except Exception:
            pass
        raise
    except Exception as exc:
        log.exception("render failed")
        try:
            await status.edit_caption(f"ساخت خروجی ناموفق بود:\n<code>{html.escape(str(exc)[-900:])}</code>")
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
        "برای تنظیم بلندی موسیقی از دکمه تنظیم صدا در خلاصه پروژه استفاده کن. "
        "لغو: <code>/cancel</code>"
    )
