import os
import sys
import time
import signal
import subprocess
import urllib.request
import urllib.error
import json

RUN_SECONDS = 330 * 60
RESTART_DELAY = 15

STOP_FLAG = ".stop-chain"

start_time = time.monotonic()
end_time = start_time + RUN_SECONDS

process = None


def start_next_workflow():
    token = os.environ["GITHUB_TOKEN"]
    repository = os.environ["GITHUB_REPOSITORY"]

    url = (
        f"https://api.github.com/repos/{repository}"
        "/actions/workflows/bot.yml/dispatches"
    )

    data = json.dumps({
        "ref": "main"
    }).encode()

    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        print("Next workflow started:", response.status)


def should_start_next_workflow():
    """اگر این نسخه یدکی بوده (زنجیرهٔ فعال دیگری وجود داشته)،
    زنجیره را ادامه نده تا تعداد زنجیره‌های موازی افزایش پیدا نکند."""
    return not os.path.exists(STOP_FLAG)


try:
    while time.monotonic() < end_time:

        remaining = end_time - time.monotonic()

        print("Starting bot...")

        process = subprocess.Popen(
            [sys.executable, "main.py"]
        )

        try:
            process.wait(timeout=remaining)

        except subprocess.TimeoutExpired:
            print("Scheduled restart.")

            process.terminate()

            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

            break

        if time.monotonic() < end_time:
            print("Bot crashed or stopped. Restarting...")
            time.sleep(min(RESTART_DELAY, max(
                0, end_time - time.monotonic()
            )))

finally:
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


print("Requesting next workflow...")

if should_start_next_workflow():
    start_next_workflow()
    print("Next workflow successfully queued.")
else:
    print("Stop flag present — this run was a standby; chain continues by the active instance.")
