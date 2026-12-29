import asyncio
import logging
import os
import shutil
import tempfile
import time
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.utils.keyboard import InlineKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN")
MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "100"))
MAX_SECONDS = int(os.getenv("MAX_SECONDS", "900"))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("media-bot")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN secret is missing")

bot = Bot(TOKEN)
dp = Dispatcher()
jobs = {}

class Flow(StatesGroup):
    waiting_media = State()
    waiting_audio = State()
    waiting_music_volume = State()
    waiting_video_volume = State()
    waiting_trim = State()

def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=data) for label, data in row]
        for row in rows
    ])

def job_for(uid):
    return jobs.get(uid)

async def download_file(message: Message, dest: Path):
    item = message.document
    if message.video:
        file_id = message.video.file_id
        name = message.video.file_name or "video.mp4"
        size = message.video.file_size
    elif message.animation:
        file_id = message.animation.file_id
        name = message.animation.file_name or "animation.gif"
        size = message.animation.file_size
    elif message.document:
        file_id = item.file_id
        name = item.file_name or "media.bin"
        size = item.file_size
    elif message.audio:
        file_id = message.audio.file_id
        name = message.audio.file_name or "audio.mp3"
        size = message.audio.file_size
    else:
        raise ValueError("این نوع فایل پشتیبانی نمی‌شود.")
    if size and size > MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f"حجم فایل بیشتر از {MAX_FILE_MB} مگابایت است.")
    suffix = Path(name).suffix.lower()
    allowed = {".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac", ".mp4", ".mkv", ".mov", ".webm", ".gif"}
    if suffix and suffix not in allowed:
        raise ValueError("پسوند فایل پشتیبانی نمی‌شود.")
    tgfile = await bot.get_file(file_id)
    await bot.download_file(tgfile.file_path, destination=dest)
    return name

async def probe_duration(path: Path):
    p = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await p.communicate()
    try:
        return float(out.decode().strip())
    except Exception:
        return 0.0

async def run_ffmpeg(args, status: Message, uid: int, duration: float = 0):
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    jobs[uid]["process"] = proc
    last_update = 0
    try:
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            text = line.decode(errors="ignore").strip()
            if text.startswith("out_time_ms=") and duration > 0:
                try:
                    seconds = int(text.split("=", 1)[1]) / 1_000_000
                    pct = min(99, int(seconds / duration * 100))
                    if pct >= last_update + 5:
                        await status.edit_text(f"در حال پردازش… {pct}%")
                        last_update = pct
                except ValueError:
                    pass
            if text == "progress=end":
                break
        _, err = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(err.decode(errors="ignore")[-2500:] or "FFmpeg failed")
    except asyncio.CancelledError:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        raise
    finally:
        jobs.get(uid, {}).pop("process", None)

@dp.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(
        "سلام! فایل ویدئو یا GIF را بفرست؛ بعد فایل موسیقی را ارسال کن.\n\n"
        "برای ویدئو می‌توانی صدای اصلی را نگه داری، حذف کنی، جایگزین کنی یا با موسیقی میکس کنی.\n"
        f"حداکثر حجم هر فایل: {MAX_FILE_MB}MB")
    await state.set_state(Flow.waiting_media)

@dp.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    uid = m.from_user.id
    job = jobs.get(uid)
    if job and job.get("process") and job["process"].returncode is None:
        job["process"].terminate()
    if job and job.get("task") and not job["task"].done():
        job["task"].cancel()
    if job and job.get("dir"):
        shutil.rmtree(job["dir"], ignore_errors=True)
    jobs.pop(uid, None)
    await state.clear()
    await m.answer("پردازش/درخواست لغو شد. برای شروع دوباره /start را بزن.")

@dp.message(Command("musicvol"))
async def musicvol(m: Message, state: FSMContext):
    try:
        value = int(m.text.split(maxsplit=1)[1])
        if not 0 <= value <= 200: raise ValueError()
        await state.update_data(music_volume=value / 100)
        await m.answer(f"بلندی موسیقی روی {value}% تنظیم شد.")
    except Exception:
        await m.answer("فرمت: /musicvol 80  (از 0 تا 200)")

@dp.message(Command("videovol"))
async def videovol(m: Message, state: FSMContext):
    try:
        value = int(m.text.split(maxsplit=1)[1])
        if not 0 <= value <= 200: raise ValueError()
        await state.update_data(video_volume=value / 100)
        await m.answer(f"بلندی صدای ویدئو روی {value}% تنظیم شد.")
    except Exception:
        await m.answer("فرمت: /videovol 100  (از 0 تا 200)")

@dp.message(Command("trim"))
async def trim(m: Message, state: FSMContext):
    try:
        start, end = map(float, m.text.split()[1:3])
        if start < 0 or end <= start: raise ValueError()
        await state.update_data(trim_start=start, trim_end=end)
        await m.answer(f"بازه موسیقی: {start:g} تا {end:g} ثانیه.")
    except Exception:
        await m.answer("فرمت: /trim 0 45  (شروع و پایان به ثانیه)")

@dp.message(Flow.waiting_media)
async def receive_media(m: Message, state: FSMContext):
    d = Path(tempfile.mkdtemp(prefix="tgmedia_"))
    try:
        path = d / "input_media"
        name = await download_file(m, path)
        await state.update_data(dir=str(d), media=str(path), media_name=name,
                                music_volume=1.0, video_volume=1.0, trim_start=0, trim_end=0)
        await state.set_state(Flow.waiting_audio)
        await m.answer("فایل دریافت شد. حالا موسیقی را بفرست. اگر GIF فرستادی، تا پایان موسیقی تکرار می‌شود.")
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        await m.answer(f"خطا: {e}")

@dp.message(Flow.waiting_audio)
async def receive_audio(m: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("media"):
        await m.answer("اول ویدئو یا GIF را بفرست؛ /start")
        return
    try:
        d = Path(data["dir"])
        audio = d / "music"
        await download_file(m, audio)
        await state.update_data(audio=str(audio))
        media_name = data["media_name"].lower()
        is_gif = media_name.endswith(".gif") or (m.document and m.document.mime_type == "image/gif")
        if is_gif:
            await state.update_data(mode="gif")
            await m.answer("موسیقی دریافت شد. خروجی GIF همراه موسیقی ساخته می‌شود.", reply_markup=kb([("شروع ساخت", "go")], [("لغو", "stop")]))
        else:
            await m.answer("حالت صدا را انتخاب کن:", reply_markup=kb(
                [("حفظ صدای اصلی", "mode_keep"), ("حذف صدای اصلی", "mode_mute")],
                [("جایگزینی با موسیقی", "mode_replace"), ("میکس دو صدا", "mode_mix")],
                [("لغو", "stop")]))
    except Exception as e:
        await m.answer(f"خطا در دریافت موسیقی: {e}")

@dp.callback_query(F.data.startswith("mode_"))
async def choose_mode(c: CallbackQuery, state: FSMContext):
    mode = c.data[5:]
    await state.update_data(mode=mode)
    await c.message.edit_text("حالت انتخاب شد. برای ساخت خروجی دکمه را بزن.", reply_markup=kb([("شروع ساخت", "go")], [("لغو", "stop")]))
    await c.answer()

@dp.callback_query(F.data == "stop")
async def stop(c: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if data.get("dir"): shutil.rmtree(data["dir"], ignore_errors=True)
    await state.clear()
    jobs.pop(c.from_user.id, None)
    await c.message.edit_text("لغو شد. برای شروع /start را بزن.")
    await c.answer()

@dp.callback_query(F.data == "go")
async def process(c: CallbackQuery, state: FSMContext):
    uid = c.from_user.id
    data = await state.get_data()
    if not data.get("media") or not data.get("audio"):
        await c.answer("فایل‌ها کامل نیستند.", show_alert=True)
        return
    if uid in jobs:
        await c.answer("برای این کاربر پردازش دیگری در حال اجراست.", show_alert=True)
        return
    d = Path(data["dir"])
    media, audio = Path(data["media"]), Path(data["audio"])
    output = d / "result.mp4"
    status = c.message
    await c.answer()
    await status.edit_text("در حال آماده‌سازی…")
    jobs[uid] = {"dir": str(d)}
    try:
        mdur = await probe_duration(media)
        adur = await probe_duration(audio)
        if mdur > MAX_SECONDS or adur > MAX_SECONDS:
            raise ValueError(f"مدت فایل نباید بیشتر از {MAX_SECONDS // 60} دقیقه باشد.")
        mode = data.get("mode", "mix")
        mv, vv = float(data.get("music_volume", 1)), float(data.get("video_volume", 1))
        ts, te = float(data.get("trim_start", 0)), float(data.get("trim_end", 0))
        if ts >= adur: raise ValueError("شروع برش از مدت موسیقی بیشتر است.")
        music_filter = f"volume={mv},asetpts=PTS-STARTPTS"
        if te > ts and te > 0:
            music_filter += f",atrim=start={ts}:end={te}"
        else:
            music_filter += f",atrim=start={ts}"
        gif = media.suffix.lower() == ".gif" or data["media_name"].lower().endswith(".gif")
        if gif:
            duration = (te-ts) if te > ts else max(0, adur-ts)
            if duration <= 0: duration = adur
            args = ["-stream_loop", "-1", "-i", str(media), "-i", str(audio),
                    "-filter_complex", f"[1:a]{music_filter}[a]", "-map", "0:v:0", "-map", "[a]",
                    "-t", str(duration), "-vf", "fps=25,scale='min(1280,iw)':-2:flags=lanczos,format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", "-shortest", str(output)]
            total = duration
        else:
            if mode == "keep":
                args = ["-i", str(media), "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output)]
            elif mode == "mute":
                args = ["-i", str(media), "-an", "-c:v", "libx264", "-preset", "veryfast", "-movflags", "+faststart", str(output)]
            elif mode == "replace":
                args = ["-i", str(media), "-i", str(audio), "-filter_complex", f"[1:a]{music_filter}[a]",
                        "-map", "0:v:0", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
                        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(output)]
            else:
                args = ["-i", str(media), "-i", str(audio), "-filter_complex",
                        f"[0:a]volume={vv}[v];[1:a]{music_filter}[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2[a]",
                        "-map", "0:v:0", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output)]
            total = mdur
        await run_ffmpeg(args, status, uid, total)
        await status.edit_text("پردازش تمام شد؛ در حال ارسال فایل…")
        size = output.stat().st_size
        if size > 49 * 1024 * 1024:
            raise ValueError("حجم خروجی برای ارسال از طریق این ربات بیش از حد مجاز است.")
        await bot.send_video(uid, FSInputFile(output), caption="خروجی آماده شد ✅", supports_streaming=True)
        await status.delete()
    except Exception as e:
        log.exception("processing failed")
        await status.edit_text(f"پردازش ناموفق بود: {str(e)[:800]}\nبرای شروع دوباره /start را بزن.")
    finally:
        shutil.rmtree(d, ignore_errors=True)
        jobs.pop(uid, None)
        await state.clear()

@dp.message()
async def fallback(m: Message):
    await m.answer("برای شروع /start را بزن. تنظیمات: /musicvol 80 ، /videovol 100 ، /trim 0 45 ، لغو: /cancel")

async def main():
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())
