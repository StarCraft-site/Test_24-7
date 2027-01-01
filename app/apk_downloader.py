import asyncio
import logging
import re
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import aiohttp
from aiogram import Router, F
from aiogram.types import Message, FSInputFile

router = Router(name="play_store_apk_bot")
log = logging.getLogger(__name__)

OWNER_ID = 5910048772
ALLOWED_GROUP_ID = -1004290199351
MAX_DOWNLOAD_BYTES = 49 * 1024 * 1024
# APKPure exposes separate endpoints for a standalone APK and an XAPK bundle.
# Deliberately request APK, never XAPK.
DOWNLOAD_URL = "https://d.apkpure.com/b/APK/{package}?version=latest"

PACKAGE_RE = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")


def extract_package(text: str) -> str | None:
    if not text:
        return None
    candidates = re.findall(
        r"(?:https?://)?play\.google\.com/store/apps/details\?[^\s<>]+|"
        r"market://details\?[^\s<>]+",
        text,
        flags=re.IGNORECASE,
    )
    for candidate in candidates:
        candidate = candidate.rstrip(".,);]}>")
        if candidate.lower().startswith("market://"):
            package = parse_qs(urlparse(candidate).query).get("id", [None])[0]
        else:
            if not candidate.lower().startswith(("http://", "https://")):
                candidate = "https://" + candidate
            parsed = urlparse(candidate)
            if parsed.hostname not in {"play.google.com", "www.play.google.com"}:
                continue
            package = parse_qs(parsed.query).get("id", [None])[0]
        if package and PACKAGE_RE.fullmatch(package):
            return package
    return None


def validate_single_apk(path: Path) -> None:
    """Reject HTML, corrupt archives and XAPK/APKS bundles masquerading as APK."""
    if not zipfile.is_zipfile(path):
        raise RuntimeError("منبع به‌جای APK یک فایل نامعتبر یا غیرقابل نصب برگرداند.")
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "AndroidManifest.xml" not in names:
                # XAPK is a container with nested APKs, not a directly installable APK.
                if any(name.lower().endswith(".apk") for name in names):
                    raise RuntimeError("این برنامه فقط به‌صورت بسته چندبخشی ارائه شده و APK تکی قابل نصب ندارد.")
                raise RuntimeError("فایل دریافتی ساختار APK معتبر ندارد.")
            if "manifest.json" in names and any(name.lower().endswith(".apk") for name in names):
                raise RuntimeError("منبع فایل XAPK ارائه کرده؛ برای جلوگیری از ارسال فایل غیرقابل نصب، رد شد.")
            bad = archive.testzip()
            if bad:
                raise RuntimeError("فایل APK ناقص یا خراب دانلود شده است.")
    except zipfile.BadZipFile as exc:
        raise RuntimeError("فایل APK خراب است.") from exc


async def download_app(package: str, destination: Path) -> int:
    timeout = aiohttp.ClientTimeout(total=240, connect=20, sock_read=60)
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    }
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.get(DOWNLOAD_URL.format(package=package), allow_redirects=True) as response:
            response.raise_for_status()
            final_host = (urlparse(str(response.url)).hostname or "").lower()
            if not (final_host == "apkpure.com" or final_host.endswith(".apkpure.com")):
                raise RuntimeError("منبع دانلود معتبر تشخیص داده نشد.")
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" in content_type or "application/json" in content_type:
                raise RuntimeError("لینک دانلود مستقیم APK ارائه نشد؛ احتمالاً برنامه در منبع موجود نیست.")
            length = response.content_length
            if length is not None and length > MAX_DOWNLOAD_BYTES:
                raise RuntimeError("حجم فایل از محدودیت ارسال تلگرام بیشتر است.")
            total = 0
            with destination.open("wb") as output:
                async for chunk in response.content.iter_chunked(256 * 1024):
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise RuntimeError("حجم فایل از محدودیت ارسال تلگرام بیشتر است.")
                    output.write(chunk)
            if total < 1024 or not destination.exists():
                raise RuntimeError("فایل دریافتی معتبر یا کامل نیست.")
            validate_single_apk(destination)
            return total


async def process_link(message: Message, package: str) -> None:
    status = await message.answer(f"در حال دریافت APK تکی…\nشناسه: <code>{package}</code>")
    try:
        with tempfile.TemporaryDirectory(prefix="play_app_") as temp_dir:
            path = Path(temp_dir) / f"{package}.apk"
            size = await download_app(package, path)
            await message.answer_document(
                FSInputFile(path, filename=f"{package}.apk"),
                caption=(
                    f"📦 فایل APK آماده است\n"
                    f"شناسه: <code>{package}</code>\n"
                    f"حجم: {size / (1024 * 1024):.1f} MB\n"
                    f"منبع دریافت: APKPure"
                ),
            )
        await status.delete()
    except asyncio.TimeoutError:
        await status.edit_text("دریافت فایل بیش از حد طول کشید. بعداً دوباره امتحان کن.")
    except aiohttp.ClientResponseError as exc:
        log.warning("APK source returned HTTP %s for %s", exc.status, package)
        await status.edit_text("نسخه APK تکی این برنامه از منبع فعلی قابل دریافت نیست؛ ممکن است برنامه موجود یا رایگان نباشد.")
    except Exception as exc:
        log.exception("Could not fetch APK for %s", package)
        await status.edit_text(f"APK تکی و قابل نصب پیدا نشد.\nعلت: {str(exc)[:250]}")


@router.message(F.chat.type == "private", F.from_user.id == OWNER_ID)
async def owner_private(message: Message):
    package = extract_package(message.text or message.caption or "")
    if package:
        await process_link(message, package)


@router.message(F.chat.id == ALLOWED_GROUP_ID)
async def allowed_group(message: Message):
    package = extract_package(message.text or message.caption or "")
    if package:
        await process_link(message, package)
