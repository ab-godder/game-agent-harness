# Operations: starting, watching, stopping, recording

Platform-specific notes are marked **macOS**, **Windows** or **Linux**. Everything else applies everywhere.

## One start command

One command does everything, in order: launch the game (with retries), attach, start the daemon, place the windows, start the recorder if asked, run the player. Each step must:

- **detect its own failure** (a crash file, no window after N s, a clock that doesn't start, a bridge that doesn't answer) and retry with a cap, logging which failure it was;
- **have a time limit**;
- **leave nothing behind** when the whole start fails.

Give it a `--dry-run` that runs the stand-in model, and a `--record` that records the run and stops the recorder when the run ends. Before launching, check that the game is about to open the player's own profile or save, and check it again through the bridge after the launch.

## Process hygiene

- **Keep the terminal's Ctrl-C away from the game.** Start the game in its own session or process group, so Ctrl-C reaches the harness, which then stops properly.
  - **macOS, Linux:** `setsid`, or `start_new_session=True` in Python.
  - **Windows:** `CREATE_NEW_PROCESS_GROUP`, or `DETACHED_PROCESS`.
- **A background job may ignore Ctrl-C.** **macOS, Linux:** a non-interactive shell starts background jobs with SIGINT ignored. The child inherits that, and a signal ignored on entry can't be trapped. To stop such a child, use SIGTERM or a stop file, or reset SIGINT to default before exec.
- **Stopping should work on every platform.** A stop file the harness polls does, and so does an explicit stop request to your own daemon. Use signals only as a second way in.
- **Never let the game inherit a pipe you read.** A reader waiting on a pipe also waits for every process holding it. Send long-lived children's output to log files.
- **Stop what you started.** Track the process group, stop it with a limit, then confirm it's gone (macOS/Linux: `kill -0`; Windows: `OpenProcess`/`GetExitCodeProcess`, because Python's `os.kill(pid, 0)` terminates the process on Windows).

## The operator panel

A small window beside the game:

- the current thought, in large type;
- status: level, clock, resources, pauses left, player number, model, effort, context size against the handoff limit;
- the history of thoughts, with reasoning summaries collapsed;
- a message box;
- stop buttons ("Stop after this level", "Stop now"), each with a second click to confirm.

It reads `events.jsonl` and writes the inbox and the stop file. A local web page works as the panel. A dedicated window process is better than a browser app window, which can spawn extra windows or get lost among tabs. Have it follow the game window, since users drag the game.

## Window placement

Put the game and the panel where the user wants them (ask which side their terminal is on), and record that rectangle.

- **macOS:** reading any window's bounds needs no permission (`CGWindowListCopyWindowInfo`). Moving another app's window needs Accessibility permission, unless a helper inside the game's own environment moves it (under Wine, a Windows `SetWindowPos` helper run in the prefix).
- **Windows:** `SetWindowPos` and `GetWindowRect` (ctypes or pywin32). Mind DPI scaling.
- **Linux:** X11 has `wmctrl` and `xdotool`. Wayland generally doesn't let one app place another's windows; leave placement to the user there.

## Running in the background and overnight

The game must keep running and rendering while the user works in other windows, and through an unattended night.

- Keep the machine awake for the run, and keep the screen from locking if capture or input needs a visible desktop. **macOS:** `caffeinate -dims` for the run's lifetime. **Windows:** `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)` from the harness, and a power plan that never sleeps. **Linux:** `systemd-inhibit`.
- Browsers throttle timers and rendering in hidden or background tabs and windows. Give the game its own window, keep it visible, and launch Chromium-based browsers with `--disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows`.
- OS updates can restart the machine overnight: pause them for the run.

- Many games pause or stop rendering on focus loss. Look for a setting first, then a launch option. Failing those, patch the focus check (suspend the game's threads around the write).
- **macOS:** App Nap can throttle background apps; disable it for the game if frame rate drops when it's hidden. Dragging a window blocks the game loop until release (the window server's modal loop). That's normal, so don't chase it.
- **Windows:** a game that is minimized or fully covered may stop presenting frames. Keep it visible.

## Recording with the game's sound

Most screen recorders capture the picture and, at most, a microphone. A program's own sound needs app-audio or loopback capture. Pick per platform:

- **Every platform: OBS Studio,** controlled through its built-in WebSocket server (OBS 28+, port 4455, requests `StartRecord`/`StopRecord`; client libraries such as `obsws-python`). Use a window or game capture source for the game and the panel, and an application audio source for the game. Choose MKV (crash-safe) and remux to MP4 afterwards.
- **macOS 15+:** `scripts/macos/record_apps.swift` uses ScreenCaptureKit to record only the named apps' windows and sound. Build it with `swiftc -O record_apps.swift -o record_apps`, then run `record_apps out.mov --app <game> --app <panel> --region x,y,w,h`. It stops on SIGINT or SIGTERM, on `--seconds`, or from the menu bar indicator, and writes `out.mov.start`. Its permission paths are tested; a real recording with sound isn't yet. `screencapture -v` records no program sound (its `-g` records the microphone).
  - Wine games play their sound from a process named like "wine", so `--app wine` covers them.
- **Linux:**
  - **X11:** `ffmpeg -f x11grab -framerate 30 -video_size WxH -i :0.0+X,Y -f pulse -i "$(pactl get-default-sink).monitor" -c:v libx264 -preset veryfast -c:a aac out.mkv`. That records everything the default output plays. Send `q` on stdin or SIGINT to stop it cleanly.
  - **Wayland:** use OBS with PipeWire capture.
- **Windows:** use OBS with an Application Audio Capture source, which records only the game's sound. ffmpeg's `gdigrab` records the picture only. For sound it needs a second `dshow` input from a loopback device: a virtual cable that only the game outputs to keeps other sounds out, while Stereo Mix records everything the PC plays.

Whatever records:

- **Grant capture permission to the right app.** **macOS:** Screen Recording permission belongs to the app the recorder runs in (Terminal, iTerm, the IDE). An agent's own process often lacks it, so give the user the exact command to run in their terminal.
- **Confirm it really started, picture and sound.** A recorder can exit at once (a wrong window title, a missing device, no permission), or run while capturing nothing. A valid audio device can also deliver only silence. Within a few seconds of starting, check that the process is alive, that frames are arriving (its progress output, or a growing file), and that the audio level isn't flat. For example, ffmpeg's `astats` or `ebur128` filter on the audio input, or a 3-second probe recording run through `check_video.py`. Fail loudly if any of these is missing.
- **Write the start time** (Unix seconds) beside the video at the moment capture begins, for `scripts/subtitles.py`.
- **Stop it with the run,** in a way it honours, wait with a limit, and report if it's still running.
- **Check every recording when it stops, in the stop path itself,** not only from a test command: run `check_video.py VIDEO --expect-seconds N` on the finished file and log the result as an event. It needs a video track, an audio track that isn't silent (with ffmpeg installed), and a length that matches the run. A bad result goes in the morning report.

## Stopping

- **Stop after this level, and Stop now.** Both end with notes written and a quit the human way. The harness enforces both (references/harness.md, "Stop states").
- **Ctrl-C:** the first press is a graceful stop, and the second ends the player at once. The game stays open.
- **An emergency kill command** ends everything at once, with no notes. Say so in its help text.
- **A typed message is not a stop.** Only the stop controls end a run.

## Permissions checklist

- **macOS:** Screen Recording (capture), Accessibility (input to other apps, moving their windows), Input Monitoring (reading global keys). Each is granted to the hosting app.
- **Windows:** an elevated game can't be driven or read by a non-elevated harness. Run both at the same level.
- **Linux:** reading another process's memory may need `ptrace` permission (`/proc/sys/kernel/yama/ptrace_scope`) or running as its parent.
