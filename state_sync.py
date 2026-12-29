"""💾 همگام‌سازی state با شاخهٔ state در گیت‌هاب + قفل تک‌زنجیره‌ای.

دو وظیفه دارد:
1) ماندگاری داده: دیتابیس بازی (snapshot سازگار) و heartbeat هر
   PUSH_INTERVAL ثانیه به شاخهٔ state در مخزن push می‌شود و در شروع
   هر چرخهٔ اجرا (روی رنر تازه) بازیابی می‌شود.
2) قفل تک‌زنجیره‌ای: heartbeat تازه یعنی یک زنجیرهٔ دیگر فعال است؛
   این نسخه به‌عنوان یدکی گرم منتظر می‌ماند و اگر heartbeat بیش از
   STALE_AFTER ثانیه کهنه شود، نقش زنجیرهٔ فعال را تصاحب می‌کند.

همهٔ عملیات fail-soft هستند: اگر git/توکن در دسترس نباشد (مثلاً اجرای
محلی)، بازی بدون همگام‌سازی ادامه می‌یابد و هیچ خطایی ربات را نمی‌بندد.
"""

import json
import os
import random
import shutil
import sqlite3
import subprocess
import threading
import time

DATA_DIR = "data"
STATE_BRANCH = "state"
HEARTBEAT_FILE = "heartbeat.json"
SNAPSHOT_FILE = "snapshot.db"
STOP_FLAG = ".stop-chain"

PUSH_INTERVAL = 5 * 60      # فاصلهٔ push های state (همان نبض زنجیرهٔ فعال)
STALE_AFTER = 20 * 60       # نبض کهنه‌تر از این یعنی زنجیرهٔ فعال مرده است


class StateSync:
    def __init__(self, cwd=".", run_id=None, repo=None, token=None,
                 db_source=None, log=print):
        self.cwd = cwd
        self.run_id = run_id or os.environ.get("GITHUB_RUN_ID", "local")
        self.repo = repo or os.environ.get("GITHUB_REPOSITORY")
        self.token = token or os.environ.get("GITHUB_TOKEN")
        self.db_source = db_source
        self.log = log
        self.is_active = False
        self._lock = threading.Lock()
        self._stop = threading.Event()

        self.git_ok = bool(shutil.which("git")) and self._has_origin()
        if self.git_ok and self.repo and self.token:
            # احراز هویت push داخل Actions (الگوی استاندارد x-access-token)
            self._git(
                "remote", "set-url", "origin",
                "https://x-access-token:%s@github.com/%s.git" % (self.token, self.repo),
            )
        elif self.git_ok:
            self.log("ℹ️ GITHUB_TOKEN/GITHUB_REPOSITORY تنظیم نشده؛ از ریموت موجود استفاده می‌شود.")

    # ---------------- ابزارهای پایه ----------------

    def _has_origin(self):
        try:
            r = self._git("remote", "get-url", "origin")
            return r.returncode == 0
        except Exception:
            return False

    def _git(self, *args, **kwargs):
        timeout = kwargs.pop("timeout", 90)
        text = kwargs.pop("text", True)
        return subprocess.run(
            ["git"] + list(args),
            cwd=self.cwd,
            capture_output=True,
            text=text,
            timeout=timeout,
        )

    def _data_path(self, name):
        return os.path.join(self.cwd, DATA_DIR, name)

    # ---------------- heartbeat و قفل ----------------

    def remote_heartbeat(self):
        """خواندن heartbeat شاخهٔ state.

        خروجی: {"status": "ok"|"missing"|"error", "heartbeat": dict|None}
        """
        if not self.git_ok:
            return {"status": "error", "heartbeat": None, "reason": "git unavailable"}
        try:
            r = self._git("fetch", "origin", STATE_BRANCH, timeout=60)
        except subprocess.TimeoutExpired:
            return {"status": "error", "heartbeat": None, "reason": "fetch timeout"}
        if r.returncode != 0:
            err = (r.stderr or "").lower()
            if "find remote ref" in err or "not found" in err:
                return {"status": "missing", "heartbeat": None}
            return {"status": "error", "heartbeat": None, "reason": (r.stderr or "")[:200]}
        try:
            r = self._git(
                "show", "FETCH_HEAD:%s/%s" % (DATA_DIR, HEARTBEAT_FILE),
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            return {"status": "error", "heartbeat": None, "reason": "show timeout"}
        if r.returncode != 0:
            # شاخه هست ولی heartbeat هنوز نوشته نشده
            return {"status": "missing", "heartbeat": None}
        try:
            return {"status": "ok", "heartbeat": json.loads(r.stdout)}
        except Exception:
            return {"status": "error", "heartbeat": None, "reason": "bad heartbeat json"}

    def should_be_active(self, status, heartbeat, now=None):
        """تصمیم نقش بر اساس heartbeat ریموت.

        خروجی: True (فعال) / False (یدکی) / None (نامشخص — خطا)
        """
        if status == "missing":
            return True
        if status == "error":
            return None
        try:
            if heartbeat.get("run_id") == self.run_id:
                return True  # ری‌استارت داخل همان job خودمان
            now = now if now is not None else time.time()
            age = now - float(heartbeat.get("ts", 0))
            return age >= STALE_AFTER
        except Exception:
            return None

    def acquire_role(self, standby_check_interval=30):
        """مسدودکننده: تا وقتی زنجیرهٔ فعال دیگری زنده است، به‌عنوان یدکی می‌ماند.

        خروجی همیشه True است (پس از تصاحب/تأیید نقش فعال).
        """
        result = self.remote_heartbeat()
        decision = self.should_be_active(result["status"], result["heartbeat"])
        if decision is True or decision is None:
            if decision is None:
                self.log("⚠️ وضعیت heartbeat نامشخص است؛ به‌عنوان زنجیرهٔ فعال ادامه می‌دهیم.")
            self.is_active = True
            return True

        self.log("🟡 زنجیرهٔ فعال دیگری در حال اجراست؛ این نسخه به‌عنوان یدکی گرم می‌ایستد.")
        self.mark_standby()
        while True:
            time.sleep(standby_check_interval + random.uniform(0, 10))
            result = self.remote_heartbeat()
            decision = self.should_be_active(result["status"], result["heartbeat"])
            if decision is True:
                self.log("🟢 نبض زنجیرهٔ قبلی قطع شده است؛ تصاحب نقش فعال...")
                self.clear_standby()
                self.is_active = True
                return True
            # decision None یعنی خطای گذرا — به انتظار ادامه می‌دهیم

    def mark_standby(self):
        try:
            with open(os.path.join(self.cwd, STOP_FLAG), "w", encoding="utf-8") as f:
                f.write("standby\n")
        except OSError as exc:
            self.log("⚠️ ساخت فایل stop-flag ناموفق بود: %s" % exc)

    def clear_standby(self):
        try:
            path = os.path.join(self.cwd, STOP_FLAG)
            if os.path.exists(path):
                os.remove(path)
        except OSError as exc:
            self.log("⚠️ حذف stop-flag ناموفق بود: %s" % exc)

    # ---------------- بازیابی و ذخیرهٔ state ----------------

    def pull(self):
        """بازیابی snapshot دیتابیس از شاخهٔ state (در صورت وجود)."""
        if not self.git_ok:
            return False
        with self._lock:
            r = self._git("fetch", "origin", STATE_BRANCH, timeout=60)
            if r.returncode != 0:
                self.log("ℹ️ شاخهٔ state در ریموت وجود ندارد (اولین اجرا).")
                return False
            os.makedirs(os.path.join(self.cwd, DATA_DIR), exist_ok=True)
            restored = False
            r = self._git("show", "FETCH_HEAD:%s/%s" % (DATA_DIR, SNAPSHOT_FILE),
                          timeout=30, text=False)
            if r.returncode == 0 and r.stdout:
                with open(self._data_path(SNAPSHOT_FILE), "wb") as f:
                    f.write(r.stdout)
                with open(self._data_path("bot.db"), "wb") as f:
                    f.write(r.stdout)
                restored = True
            if restored:
                self.log("📥 state از شاخهٔ state بازیابی شد.")
            return restored

    def push(self):
        """ذخیرهٔ snapshot دیتابیس + heartbeat روی شاخهٔ state."""
        if not self.git_ok:
            self.log("⚠️ همگام‌سازی state در دسترس نیست (اجرا در محیط بدون git/ریموت).")
            return False
        with self._lock:
            os.makedirs(os.path.join(self.cwd, DATA_DIR), exist_ok=True)

            # snapshot سازگار از دیتابیس (backup API ؛ حتی وسط تراکنش هم سالم است)
            if self.db_source and os.path.exists(self.db_source):
                try:
                    src = sqlite3.connect(self.db_source)
                    dst = sqlite3.connect(self._data_path(SNAPSHOT_FILE))
                    with dst:
                        src.backup(dst)
                    dst.close()
                    src.close()
                except Exception as exc:
                    self.log("⚠️ ساخت snapshot ناموفق بود: %s" % exc)
                    return False

            heartbeat = {"run_id": self.run_id, "ts": time.time()}
            with open(self._data_path(HEARTBEAT_FILE), "w", encoding="utf-8") as f:
                json.dump(heartbeat, f)

            to_add = [os.path.join(DATA_DIR, HEARTBEAT_FILE)]
            if os.path.exists(self._data_path(SNAPSHOT_FILE)):
                to_add.append(os.path.join(DATA_DIR, SNAPSHOT_FILE))
            self._git("add", "-f", *to_add, timeout=30)

            commit = self._git(
                "-c", "user.name=github-actions[bot]",
                "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit", "-m", "chore: sync bot state [skip ci]",
                timeout=60,
            )
            if commit.returncode != 0:
                out = (commit.stdout or "") + (commit.stderr or "")
                if "nothing to commit" in out:
                    return True
                self.log("⚠️ commit ناموفق: %s" % (commit.stderr or "")[:200])
                return False

            push = self._git(
                "push", "--force", "origin", "HEAD:%s" % STATE_BRANCH, timeout=180
            )
            if push.returncode != 0:
                self.log("⚠️ push ناموفق: %s" % (push.stderr or "")[:200])
                return False
            self.log("💾 state روی شاخهٔ state ذخیره شد.")
            return True

    # ---------------- تایمر دوره‌ای ----------------

    def start_periodic_push(self):
        def _loop():
            while not self._stop.wait(PUSH_INTERVAL):
                try:
                    self.push()
                except Exception as exc:
                    self.log("⚠️ خطای دوره‌ای push: %s" % exc)

        t = threading.Thread(target=_loop, name="state-push", daemon=True)
        t.start()
        return t

    def stop(self):
        self._stop.set()
