import asyncio
from pathlib import Path
from typing import Awaitable, Callable


ProgressCallback = Callable[[float], Awaitable[None]]


async def run_ffmpeg(
    args: list[str],
    *,
    duration_ms: int,
    stderr_path: Path,
    on_progress: ProgressCallback | None = None,
    cancel_event: asyncio.Event | None = None,
) -> None:
    command = [
        "ffmpeg", "-progress", "pipe:1", "-nostats",
        *args,
    ]
    with stderr_path.open("wb") as error_log:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=error_log,
        )
        try:
            while True:
                if cancel_event and cancel_event.is_set():
                    raise asyncio.CancelledError
                line = await proc.stdout.readline()
                if not line:
                    break
                key, sep, value = line.decode(errors="ignore").strip().partition("=")
                if sep and key == "out_time_ms" and duration_ms > 0 and on_progress:
                    try:
                        # FFmpeg's progress out_time_ms is expressed in microseconds.
                        percent = min(99.0, int(value) / (duration_ms * 1000) * 100)
                        await on_progress(percent)
                    except (ValueError, ZeroDivisionError):
                        pass
            return_code = await proc.wait()
            if return_code:
                tail = stderr_path.read_text(errors="replace")[-1800:]
                raise RuntimeError(tail or f"FFmpeg exited with code {return_code}")
        except BaseException:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=4)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            raise
