import subprocess
import sys
import time
import signal

RUN_TIME = 225 * 60
RESTART_DELAY = 15

end_time = time.time() + RUN_TIME
process = None

try:
    while time.time() < end_time:

        remaining = end_time - time.time()

        print("Starting Telegram bot...")

        process = subprocess.Popen(
            [sys.executable, "main.py"]
        )

        try:
            process.wait(timeout=remaining)

        except subprocess.TimeoutExpired:
            print("Scheduled shutdown.")
            process.terminate()

            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

            break

        if time.time() < end_time:
            print("Bot stopped. Restarting...")
            time.sleep(min(RESTART_DELAY, max(0, end_time - time.time())))

finally:
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
