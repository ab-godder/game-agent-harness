#!/usr/bin/env python3
"""Turn the player's thoughts and the operator's messages into an .srt next to a recording.

    subtitles.py runs/latest/video.mov [--events runs/latest/events.jsonl] [--start EPOCH]

The recording's start time comes from --start, or from VIDEO.start (a file holding the Unix
time capture began, which the recorder should write the moment it starts). Thoughts are the
"thought" (or "text") of action events (any event with a "cmd"), and operator messages are
"operator" events. Each line shows until the next one, for at least 1.5 s and at most 8 s.
VLC and IINA load VIDEO.srt automatically, and ffmpeg can mux it in or burn it in.
"""
import argparse
import json
from pathlib import Path


def stamp(sec):
    sec = max(0.0, sec)
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02}:{m:02}:{s:02},{int((sec % 1) * 1000):03}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--events", help="default: events.jsonl beside the video")
    ap.add_argument("--start", type=float, help="Unix time the recording started (default: VIDEO.start)")
    a = ap.parse_args()
    video = Path(a.video)
    start = a.start if a.start is not None else float((video.parent / (video.name + ".start")).read_text())
    events_path = Path(a.events) if a.events else video.parent / "events.jsonl"
    lines = []
    for raw in events_path.read_text(errors="replace").splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        t = float(e.get("epoch") or 0) - start
        if e.get("kind") == "operator":
            lines.append((t, "You: " + str(e.get("text", ""))))
        elif e.get("cmd") and e.get("kind") in ("action", "thought"):
            text = e.get("thought") or e.get("text")
            if text:
                clock = e.get("clock")
                lines.append((t, (f"[{clock}] " if clock not in (None, "None") else "") + str(text)))
    out = []
    for i, (t, text) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else t + 8
        end = min(max(nxt, t + 1.5), t + 8)
        if end > 0:
            out.append(f"{len(out) + 1}\n{stamp(t)} --> {stamp(end)}\n{text}\n")
    srt = video.with_suffix(".srt")
    srt.write_text("\n".join(out))
    print(f"{len(out)} subtitles -> {srt}")


if __name__ == "__main__":
    main()
