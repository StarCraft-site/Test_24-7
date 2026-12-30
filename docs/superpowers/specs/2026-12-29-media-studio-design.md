# Media Studio Bot — Design Specification

## Intent
Replace the prototype in `StarCraft-site/Test_24-7` with a reliable Persian Telegram media studio for combining video/GIF visuals with music, including audio extracted from a second video. The product should prioritize predictable output, clear guided steps, and safe FFmpeg execution over a large collection of unrelated features.

## Goals
- Accept a primary video or GIF, then accept either an audio file or a second video containing an audio stream without asking the user to choose the source type.
- Support replacing original video audio or mixing original audio with music; keep original audio at its native level in mix mode.
- Convert GIF to MP4 and loop the visual source when it is shorter than the chosen audio timeline.
- Offer an independent loop-until-end choice whenever either side is shorter: repeat audio when audio is shorter than the visual, or repeat video/GIF when the visual is shorter than audio.
- Trim the selected audio source by manually entered start/end timestamps with centisecond precision (e.g. `00:12.35`), independent of duration synchronization.
- Validate timestamps against the source duration and allow correction before rendering.
- Provide a minimal inline music-volume panel with exactly four volume presets: 50%, 100%, 150%, and 200%, plus a return-to-summary control.
- Handle missing audio streams, malformed media, FFmpeg errors, Telegram limits, and concurrent requests safely.

## Non-goals
- No unrelated media editing features, filters, stickers, captions, or social integrations.
- No frame-by-frame visual editor or interactive audio scrubber.
- No promise of permanent 24/7 hosting through GitHub Actions.

## User-facing flow
1. `/start` presents a concise main menu and begins a new project.
2. User sends a primary video or GIF.
3. Prompt the user to send the desired sound source. Detect the media automatically: use an audio-only file directly, or extract the first audio stream from a video. Do not display a source-selection menu.
4. User chooses the audio operation: replace, mix, keep original, or mute (GIF always requires an audio track).
5. User enters audio trim start and end as `HH:MM:SS.xx` or `MM:SS.xx`. The default is the full source audio. Start/end are validated and can be edited before continuing.
6. If durations differ, show only the relevant independent synchronization choice:
   - audio shorter: use once / repeat audio until visual ends;
   - visual shorter: use once / repeat visual until audio ends.
   These controls are not part of trimming.
7. User may choose 50%, 100%, 150%, or 200% music volume in a minimal inline panel; original-video audio stays at its native level.
8. Show a final summary and explicit render confirmation.
9. Render with FFmpeg, update real progress, support `/cancel`, send MP4, and remove temporary files.

## Architecture
- Python 3.11+, aiogram 3.x, FFmpeg/ffprobe.
- Modular package: configuration, Telegram handlers/states/keyboards, media probing and validation, FFmpeg command construction/execution, and tests.
- Each user has an isolated temporary workspace and at most one active render. Per-user FSM state is authoritative for the project; active process/task handles are tracked separately.
- FFmpeg commands use argument arrays (never shell strings), explicit stream mapping, safe filter construction from validated numeric values, and stderr redirected to a temporary log file to avoid pipe deadlocks.
- Probe format and stream metadata separately. Preserve the true source extension for reliable demuxer detection.
- Rendering uses explicit duration rules. Looping the audio or visual source is controlled by a distinct synchronization selection and never silently enabled.
- GIF input is looped/encoded as H.264 MP4 with AAC audio; video input is normalized to broadly compatible MP4 output.
- Progress is parsed from FFmpeg's machine-readable progress stream; Telegram edits are throttled.
- Cancellation terminates FFmpeg, waits, escalates to kill if needed, and performs idempotent cleanup.

## Defaults and implementation calls
- Persian UI, concise labels, inline buttons, and no required slash commands except `/start` and `/cancel`.
- Timestamp format accepts `HH:MM:SS.xx` and `MM:SS.xx`; output values are validated and represented as integer milliseconds internally.
- Default music volume: 100%; the inline volume panel offers only 50%, 100%, 150%, and 200%; original-video audio in mix mode remains at native level.
- Callback-driven steps edit the current bot message instead of sending a new chat message. During rendering, the status message is updated in place and then removed after the output video is sent.
- Default synchronization: do not repeat; user must explicitly choose looping when prompted.
- Default output: MP4, H.264 video, AAC audio, yuv420p, faststart; quality preset configurable by environment.
- Telegram Bot API hosted file transfer limits apply; configurable input cap defaults conservatively to 20 MB, and output is capped below 50 MB. These are platform limits, not FFmpeg limits.
- GitHub Actions workflow remains manual-session hosting only; it is not marketed as 24/7.

## Approaches considered
1. Keep all logic in one large `main.py`: least file overhead, but mixes Telegram state, media probing, process control, and rendering, making regressions difficult to isolate.
2. Modular application with focused FFmpeg service and tests (chosen): slightly more files, but boundaries make media logic testable without Telegram and reduce failure coupling.
3. Use a web service/job queue: more scalable, but requires infrastructure and is unnecessary for this single-bot GitHub Actions deployment.

## Acceptance criteria
- Valid video + audio can render in replace and mix modes; original audio can be kept or muted.
- GIF + audio produces a playable MP4 with the chosen duration policy.
- Audio from a second video is detected and extracted automatically without a source-selection menu.
- Audio-only files are accepted directly without a source-selection menu.
- Inline volume controls contain exactly 50%, 100%, 150%, and 200%, with ASCII digits.
- Callback-driven stage transitions edit the existing bot message; they do not create additional bot messages.
- A 1.67-second clip or any valid short media is not treated as duration zero solely due to metadata layout; stream durations are used as fallback.
- Trimming rejects malformed, negative, reversed, empty, or out-of-range intervals.
- Looping behavior is explicit and independent of trimming.
- Missing audio stream, unsupported file, size/duration limit, and FFmpeg failure produce understandable Persian messages.
- Cancellation kills the subprocess and removes the workspace without racing a second render.
- Automated tests cover timestamp parsing, duration policy, command construction, and failure cases; CI runs tests and syntax checks.
