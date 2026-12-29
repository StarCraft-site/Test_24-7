# Media Studio Bot Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the prototype with a tested Persian Telegram bot for video/GIF and audio composition, extraction, trimming, and explicit duration synchronization.

**Architecture:** Split Telegram orchestration from media probing, FFmpeg command generation, and subprocess lifecycle. Keep per-user workspaces isolated and make duration/trim decisions pure functions that can be unit tested.

**Tech Stack:** Python 3.11, aiogram 3.22+, FFmpeg/ffprobe, pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-media-studio-design.md`

## Global Constraints
- Use FFmpeg argument arrays; never invoke a shell.
- Preserve input file suffixes and validate stream presence with ffprobe.
- Timestamp precision is one hundredth of a second; store times as integer milliseconds.
- Synchronization loop controls remain independent from audio trimming.
- Never claim GitHub Actions provides permanent 24/7 hosting.
- Never expose bot tokens or log their values.

## Review Focus
- Short/odd media containers with duration missing at format level: test stream-duration fallback.
- Audio-only or video-only files in the wrong input role: test validation errors.
- User-supplied timestamp injection or malformed time strings: test strict parser.
- Cancellation during FFmpeg execution: test termination and cleanup.
- Longer source mismatch: test both repeat-audio and repeat-visual policies.

---

### Task 1: Media domain and validation

**Files:**
- Create: `app/media/models.py`
- Create: `app/media/probe.py`
- Create: `app/media/timing.py`
- Test: `tests/test_timing.py`
- Test: `tests/test_probe.py`

**Interfaces:**
- `parse_timestamp(value: str) -> int` returns milliseconds.
- `resolve_timeline(visual_ms: int, audio_ms: int, sync_mode: str) -> tuple[str, int]`.
- `probe_media(path: Path) -> MediaInfo` returns format duration, video/audio presence, and stream durations.

- [ ] Write failing tests for timestamp formats, invalid values, interval bounds, and timeline loop policies.
- [ ] Run `pytest -q` and verify the new tests fail for missing functions.
- [ ] Implement models, strict timestamp parser, interval validator, and duration policy.
- [ ] Add ffprobe JSON parsing with stream-duration fallback and explicit missing-stream errors.
- [ ] Run focused tests and verify pass.

### Task 2: FFmpeg command builder and process runner

**Files:**
- Create: `app/media/commands.py`
- Create: `app/media/runner.py`
- Test: `tests/test_commands.py`

**Interfaces:**
- `build_render_command(project: ProjectConfig, output: Path) -> RenderPlan`.
- `run_process(args: list[str], *, duration_ms: int, on_progress, cancel_event) -> None`.

- [ ] Write tests for GIF-to-MP4, replace, mix, keep, mute, trim, fades, repeat-audio, repeat-visual.
- [ ] Run tests and verify expected failures.
- [ ] Implement deterministic command generation with explicit maps, filter graphs, codecs, output duration, and sync behavior.
- [ ] Implement progress parsing from stdout and stderr log-file capture; cancellation escalates terminate to kill.
- [ ] Run tests and verify pass.

### Task 3: Telegram bot flow

**Files:**
- Create: `app/config.py`
- Create: `app/bot.py`
- Create: `app/states.py`
- Create: `app/keyboards.py`
- Create: `app/handlers.py`
- Modify: `main.py`
- Test: `tests/test_handlers_helpers.py`

**Interfaces:**
- Wizard flow: primary visual → audio source → operation → trim start/end → duration sync → volume/fades → summary → render.
- Support audio upload and second-video audio extraction.
- Provide correction/back/cancel actions where they do not risk losing uploaded files.
- Keep a per-user active job registry and isolate temporary directories.

- [ ] Add unit tests for input-role classification and duration-choice visibility.
- [ ] Implement aiogram routers and FSM transitions with Persian copy.
- [ ] Implement file downloads with suffix preservation and configured size checks.
- [ ] Add safe audio extraction path for the second video and reject videos without audio.
- [ ] Add render task, throttled progress, upload, cancellation, and idempotent cleanup.
- [ ] Run tests and static syntax checks.

### Task 4: CI, deployment docs, and cleanup

**Files:**
- Modify: `requirements.txt`
- Modify: `.github/workflows/validate.yml`
- Modify: `.github/workflows/run-bot.yml`
- Modify: `README.md`
- Modify: `.gitignore`
- Create: `tests/conftest.py`

- [ ] Add pinned runtime and test dependencies.
- [ ] Run pytest and compile checks in CI.
- [ ] Keep manual Actions session bounded and document that it is not 24/7 hosting.
- [ ] Document setup, supported inputs, flow, Telegram limits, and commands.
- [ ] Run full local test suite and verify FFmpeg/ffprobe availability.
