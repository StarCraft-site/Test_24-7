# Telegram Media Mixer Bot

ربات تبدیل GIF/ویدئو همراه موسیقی با FFmpeg و aiogram.

## تنظیم
1. در GitHub repository secret با نام `BOT_TOKEN` بسازید.
2. از Actions، workflow با نام `Run bot (manual session)` را اجرا کنید.
3. ربات در زمان اجرای job به پیام‌ها پاسخ می‌دهد. این روش هاست دائمی 24/7 نیست؛ اجرای GitHub-hosted runner محدود به زمان job است.

## دستورات
- `/start` شروع
- `/musicvol 80` بلندی موسیقی (۰ تا ۲۰۰ درصد)
- `/videovol 100` بلندی صدای اصلی (۰ تا ۲۰۰ درصد)
- `/trim 0 45` برش موسیقی از ثانیه ۰ تا ۴۵
- `/cancel` لغو

فایل‌های ورودی پشتیبانی‌شده: MP3, WAV, OGG, M4A, AAC, FLAC, MP4, MKV, MOV, WEBM, GIF.

محدودیت‌های فعلی: حجم ورودی پیش‌فرض ۱۰۰ مگابایت، مدت هر فایل ۱۵ دقیقه و حجم خروجی ارسالی حدود ۴۹ مگابایت.
