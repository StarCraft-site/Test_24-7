"""تست‌های همگام‌سازی state با گیت واقعی (bare repo محلی به‌جای GitHub)."""

import os
import subprocess
import tempfile
import time

from state_sync import StateSync, STALE_AFTER
from store import Store


def _git(cwd, *args, check=True):
    r = subprocess.run(["git"] + list(args), cwd=cwd,
                       capture_output=True, text=True)
    if check:
        assert r.returncode == 0, (args, r.stdout, r.stderr)
    return r


def make_env():
    tmp = tempfile.mkdtemp()
    origin = os.path.join(tmp, "origin.git")
    worka = os.path.join(tmp, "workA")
    workb = os.path.join(tmp, "workB")

    _git(tmp, "init", "--bare", origin)
    _git(tmp, "clone", origin, worka, check=False)  # clone مخزن خالی → هشدار می‌دهد
    with open(os.path.join(worka, "seed.txt"), "w") as f:
        f.write("seed\n")
    _git(worka, "add", "seed.txt")
    _git(worka, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "seed")
    _git(tmp, "clone", origin, workb, check=False)
    with open(os.path.join(workb, "seed.txt"), "w") as f:
        f.write("seed\n")
    _git(workb, "add", "seed.txt")
    _git(workb, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "seed")
    return origin, worka, workb


def t_no_heartbeat_means_active():
    origin, worka, workb = make_env()
    sync = StateSync(cwd=worka, run_id="run-A")
    assert sync.git_ok is True
    r = sync.remote_heartbeat()
    assert r["status"] == "missing"
    assert sync.should_be_active(r["status"], r["heartbeat"]) is True


def t_push_creates_state_branch_with_fresh_heartbeat():
    origin, worka, workb = make_env()
    sync = StateSync(cwd=worka, run_id="run-A")
    assert sync.push() is True
    out = _git(origin, "show", "state:data/heartbeat.json").stdout
    assert '"run_id": "run-A"' in out.replace(" ", " ") or "run-A" in out


def t_fresh_other_heartbeat_means_standby():
    origin, worka, workb = make_env()
    a = StateSync(cwd=worka, run_id="run-A")
    a.push()
    b = StateSync(cwd=workb, run_id="run-B")
    r = b.remote_heartbeat()
    assert r["status"] == "ok"
    assert b.should_be_active(r["status"], r["heartbeat"]) is False


def t_stale_heartbeat_means_takeover():
    origin, worka, workb = make_env()
    a = StateSync(cwd=worka, run_id="run-A")
    a.push()
    # نبض را کهنه می‌کنیم و دستی push می‌کنیم
    import json
    hb_path = os.path.join(worka, "data", "heartbeat.json")
    with open(hb_path, "w") as f:
        json.dump({"run_id": "run-A", "ts": time.time() - (STALE_AFTER + 60)}, f)
    _git(worka, "add", "-f", "data/heartbeat.json")
    _git(worka, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "old hb")
    _git(worka, "push", "--force", "origin", "HEAD:state")

    b = StateSync(cwd=workb, run_id="run-B")
    r = b.remote_heartbeat()
    assert b.should_be_active(r["status"], r["heartbeat"]) is True


def t_same_run_id_restart_is_active():
    origin, worka, workb = make_env()
    a = StateSync(cwd=worka, run_id="run-A")
    a.push()
    a2 = StateSync(cwd=worka, run_id="run-A")  # همان job پس از ری‌استارت main.py
    r = a2.remote_heartbeat()
    assert a2.should_be_active(r["status"], r["heartbeat"]) is True


def t_error_status_is_unknown():
    sync = StateSync(cwd=tempfile.mkdtemp(), run_id="x")  # بدون git repo → git_ok False
    assert sync.git_ok is False
    assert sync.should_be_active("error", None) is None
    assert sync.should_be_active("missing", None) is True


def t_standby_flag_lifecycle():
    origin, worka, workb = make_env()
    sync = StateSync(cwd=worka, run_id="run-A")
    flag = os.path.join(worka, ".stop-chain")
    sync.mark_standby()
    assert os.path.exists(flag)
    sync.clear_standby()
    assert not os.path.exists(flag)


def t_end_to_end_database_persistence():
    origin, worka, workb = make_env()
    db_path = os.path.join(worka, "data", "bot.db")
    store_a = Store(db_path=db_path)
    store_a.record_round(OWNER := 42, "علی", "ali", "rock", "scissors", "win")
    store_a.record_round(OWNER, "علی", "ali", "paper", "rock", "win")

    a = StateSync(cwd=worka, run_id="run-A", db_source=db_path)
    assert a.push() is True

    b = StateSync(cwd=workb, run_id="run-B")
    r = b.remote_heartbeat()
    assert b.should_be_active(r["status"], r["heartbeat"]) is False  # هنوز زنده است
    assert b.pull() is True

    store_b = Store(db_path=os.path.join(workb, "data", "bot.db"))
    row = store_b.get_player(OWNER)
    assert row is not None and row[1] == 2 and row[3] == 0
    top = store_b.leaderboard()
    assert top[0][0] == "علی" and top[0][1] == 2


def t_snapshot_without_store_still_pushes_heartbeat():
    origin, worka, workb = make_env()
    sync = StateSync(cwd=worka, run_id="run-A", db_source=None)
    assert sync.push() is True
    out = _git(origin, "show", "state:data/heartbeat.json").stdout
    assert "run-A" in out


def t_push_without_git_fails_soft():
    sync = StateSync(cwd=tempfile.mkdtemp(), run_id="x")
    assert sync.push() is False  # بدون ریموت: fail-soft، نه crash
