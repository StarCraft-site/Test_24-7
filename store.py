"""💾 لایهٔ ذخیره‌سازی پایدار بازی (SQLite).

پایگاه داده در data/bot.db نگهداری می‌شود و توسط state_sync
به شاخهٔ state در گیت‌هاب منتقل می‌شود تا بین چرخه‌های اجرا از دست نرود.
این ماژول کاملاً مستقل است و فقط توسط ماژول بازی استفاده می‌شود.
"""

import os
import sqlite3
import threading
import time

DEFAULT_DB_PATH = os.path.join("data", "bot.db")


class Store:
    """دسترسی به آمار بازیکنان و تاریخچهٔ دورها."""

    def __init__(self, db_path=DEFAULT_DB_PATH):
        self.db_path = db_path
        self._lock = threading.Lock()
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    # ---------- internal ----------

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        return conn

    def _init_db(self):
        try:
            self._create_tables()
        except sqlite3.DatabaseError:
            # پایگاه داده خراب شده (مثلاً snapshot ناقص) — به گوشه برو و از نو بساز
            backup_bad = self.db_path + ".corrupt-%d" % int(time.time())
            try:
                os.replace(self.db_path, backup_bad)
            except OSError:
                pass
            self._create_tables()

    def _create_tables(self):
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS players (
                        user_id     INTEGER PRIMARY KEY,
                        name        TEXT,
                        username    TEXT,
                        wins        INTEGER NOT NULL DEFAULT 0,
                        losses      INTEGER NOT NULL DEFAULT 0,
                        draws       INTEGER NOT NULL DEFAULT 0,
                        games       INTEGER NOT NULL DEFAULT 0,
                        streak      INTEGER NOT NULL DEFAULT 0,
                        best_streak INTEGER NOT NULL DEFAULT 0,
                        last_played INTEGER
                    );

                    CREATE TABLE IF NOT EXISTS rounds (
                        id          INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id     INTEGER NOT NULL,
                        user_choice TEXT NOT NULL,
                        bot_choice  TEXT NOT NULL,
                        result      TEXT NOT NULL,
                        ts          INTEGER NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_rounds_user
                        ON rounds(user_id, ts);
                    """
                )
                conn.commit()
            finally:
                conn.close()

    # ---------- public API ----------

    def prune_rounds(self, keep_days=30):
        """حذف تاریخچهٔ دورهای قدیمی تا حجم دیتابیس در گیت رشد بی‌رویه نکند."""
        cutoff = int(time.time()) - keep_days * 86400
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM rounds WHERE ts < ?", (cutoff,))
                conn.commit()
            finally:
                conn.close()

    def record_round(self, user_id, name, username, user_choice, bot_choice, result):
        """ثبت یک دور و به‌روزرسانی آمار.

        result یکی از 'win' | 'loss' | 'draw' از دید بازیکن است.
        خروجی: (wins, losses, draws, games, streak, best_streak)
        """
        now = int(time.time())
        name = (name or "بازیکن").replace("\n", " ").strip()[:32] or "بازیکن"
        username = (username or "").replace("\n", " ").strip()[:32]

        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "INSERT OR IGNORE INTO players (user_id, name, username)"
                    " VALUES (?, ?, ?)",
                    (user_id, name, username),
                )
                cur.execute(
                    "UPDATE players SET name = ?, username = ? WHERE user_id = ?",
                    (name, username, user_id),
                )
                if result == "win":
                    cur.execute(
                        """
                        UPDATE players
                        SET wins = wins + 1,
                            games = games + 1,
                            streak = streak + 1,
                            best_streak = MAX(best_streak, streak + 1),
                            last_played = ?
                        WHERE user_id = ?
                        """,
                        (now, user_id),
                    )
                elif result == "loss":
                    cur.execute(
                        """
                        UPDATE players
                        SET losses = losses + 1,
                            games = games + 1,
                            streak = 0,
                            last_played = ?
                        WHERE user_id = ?
                        """,
                        (now, user_id),
                    )
                else:  # draw — زنجیرهٔ برد حفظ می‌شود
                    cur.execute(
                        """
                        UPDATE players
                        SET draws = draws + 1,
                            games = games + 1,
                            last_played = ?
                        WHERE user_id = ?
                        """,
                        (now, user_id),
                    )
                cur.execute(
                    "INSERT INTO rounds (user_id, user_choice, bot_choice, result, ts)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (user_id, user_choice, bot_choice, result, now),
                )
                conn.commit()
                row = cur.execute(
                    "SELECT wins, losses, draws, games, streak, best_streak"
                    " FROM players WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                return row
            finally:
                conn.close()

    def get_player(self, user_id):
        with self._lock:
            conn = self._connect()
            try:
                return conn.execute(
                    "SELECT name, wins, losses, draws, games, streak, best_streak,"
                    " last_played FROM players WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
            finally:
                conn.close()

    def leaderboard(self, limit=10):
        with self._lock:
            conn = self._connect()
            try:
                return conn.execute(
                    "SELECT name, wins, losses, draws FROM players"
                    " WHERE games > 0"
                    " ORDER BY wins DESC, best_streak DESC, games ASC"
                    " LIMIT ?",
                    (limit,),
                ).fetchall()
            finally:
                conn.close()

    def total_players(self):
        with self._lock:
            conn = self._connect()
            try:
                return conn.execute(
                    "SELECT COUNT(*) FROM players WHERE games > 0"
                ).fetchone()[0]
            finally:
                conn.close()
