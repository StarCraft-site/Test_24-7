"""رانر تست‌ها — اجرای همهٔ تست‌ها بدون اتصال به تلگرام و با گیت محلی.

اجرا:  python3 tests/run_tests.py
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from telebot_stub import install  # noqa: E402 — باید قبل از import های بازی باشد

install()

import test_game  # noqa: E402
import test_state_sync  # noqa: E402


def t_main_smoke_test():
    """import کامل main.py با شبیه‌ساز telebot: ثبت هندلرها و ورود به polling."""
    os.environ["BOT_TOKEN"] = "123:TEST_TOKEN"
    import main  # noqa: F401 — اجرا در import انجام می‌شود
    assert main.bot.polled is True
    commands = [h["commands"] for h in main.bot._message_handlers if h["commands"]]
    assert "start" in commands[0]
    assert {"rps", "game", "بازی"} == set(commands[1])
    assert len(main.bot._callback_handlers) == 1


ALL_TESTS = []
for mod in (test_game, test_state_sync):
    for name in sorted(dir(mod)):
        if name.startswith("t_"):
            ALL_TESTS.append((mod.__name__, name, getattr(mod, name)))
ALL_TESTS.append(("run_tests", "t_main_smoke_test", t_main_smoke_test))

passed, failed = 0, []
for mod_name, name, fn in ALL_TESTS:
    try:
        fn()
        print("✅ PASS  %s.%s" % (mod_name, name))
        passed += 1
    except Exception:
        tb = traceback.format_exc()
        print("❌ FAIL  %s.%s\n%s" % (mod_name, name, tb))
        failed.append((mod_name, name))

print("\n──────────────────────────────")
print("نتیجه: %d موفق، %d ناموفق (مجموع %d)" % (passed, len(failed), len(ALL_TESTS)))
if failed:
    for mod_name, name in failed:
        print("  ❌ %s.%s" % (mod_name, name))
    sys.exit(1)
