# استودیوی ترکیب صدا، ویدئو و استیکر

ربات تلگرام فارسی برای ترکیب ویدئو، GIF و استیکرهای تلگرام با موسیقی یا ویس. صدا از ویدئوی دوم به‌صورت خودکار استخراج می‌شود و پردازش رسانه با FFmpeg انجام می‌شود.

## راه‌اندازی
1. در مخزن GitHub از مسیر Settings → Secrets and variables → Actions یک Repository Secret با نام `BOT_TOKEN` بساز.
2. از Actions، workflow با نام **Run bot (manual session)** را اجرا کن.
3. ربات در طول اجرای job فعال است. GitHub Actions هاست دائمی 24/7 نیست و هر اجرا محدودیت زمانی دارد.

## جریان کار
1. ویدئو، GIF یا استیکر تلگرام را ارسال کن. استیکر ثابت، متحرک و ویدئویی پشتیبانی می‌شود.
2. فایل موسیقی، ویس تلگرام یا یک ویدئوی دیگر را مستقیماً بفرست؛ ویس به قالب استاندارد تبدیل می‌شود و صدای ویدئوی دوم نیز خودکار استخراج می‌شود.
3. اگر ویدئوی اصلی صدا داشته باشد، حالت جایگزینی یا میکس را انتخاب کن؛ اگر صدایی نداشته باشد، جایگزینی به‌صورت خودکار انجام می‌شود.
4. بازه صدا را در یک پیام مشخص کن: `0` برای کل فایل، یا دو خط جدا برای شروع و پایان؛ نمونه `1:00.00` و در خط بعد `2:00.00`.
5. اگر طول دو بخش متفاوت باشد، ربات گزینه مستقل تکرار موسیقی یا تکرار تصویر تا پایان طرف دیگر را نشان می‌دهد. این گزینه به برش موسیقی وابسته نیست.
6. بلندی موسیقی را در صورت نیاز از پنل تنظیم کن، خلاصه پروژه را بررسی و ساخت خروجی را تأیید کن.

## تنظیمات اختیاری
- بلندی موسیقی از پنل ساده با چهار مقدار 50%، 100%، 150% و 200% قابل تنظیم است. مقدار پیش‌فرض 100% است.
- در حالت میکس، صدای ویدئوی اصلی با بلندی عادی حفظ می‌شود و تنظیم جداگانه‌ای برای آن وجود ندارد.
- `/cancel` — لغو پروژه یا پردازش.

## فرمت‌های ورودی
MP3، WAV، OGG/OGA/OPUS، M4A، AAC، FLAC، MP4، MKV، MOV، WEBM، GIF، M4V و استیکرهای WEBP/TGS.

## محدودیت‌ها
- محدودیت پیش‌فرض ورودی ۲۰ مگابایت برای هر فایل است؛ این مقدار با `MAX_FILE_MB` قابل تنظیم است.
- حداکثر مدت هر ورودی ۱۵ دقیقه است؛ با `MAX_SECONDS` قابل تنظیم است.
- خروجی پیش‌فرض حداکثر ۴۹ مگابایت است؛ با `MAX_OUTPUT_MB` قابل تنظیم است.
- محدودیت دانلود فایل از Telegram Bot API ممکن است با سقف‌های معمول ارسال متفاوت باشد؛ افزایش متغیرها محدودیت خود تلگرام را حذف نمی‌کند.
- برای اجرا، `ffmpeg` و `ffprobe` باید روی سیستم موجود باشند. Workflow آن‌ها را نصب می‌کند.

## تست
```bash
pip install -r requirements-dev.txt
pytest -q
python -m py_compile main.py app/*.py app/media/*.py
```


استیکر ثابت برای مدت بخش صوتی به یک تصویر ویدیویی با پس‌زمینه سفید تبدیل می‌شود؛ استیکر متحرک TGS به GIF و استیکر ویدیویی WEBM مستقیماً به ویدئو تبدیل می‌شود.


## Cinematic visual effects

The project summary is sent as the caption of a single preview-photo message. The first video frame is extracted and rendered with the selected look; selecting another look refreshes that same photo and caption. The effect menu contains six looks (Midnight Blue, Vintage Film, Dreamy Blur, Cinematic Teal & Dark, Slow Shutter / Motion Blur, and Bleach Bypass / Silver Screen), plus **None** to return to the unfiltered source. The same FFmpeg filter implementation is used for preview and final video rendering. The effects are mutually exclusive and have no intensity controls. The effects screen includes a back button to return to the project summary.
