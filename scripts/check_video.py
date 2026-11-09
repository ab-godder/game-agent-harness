#!/usr/bin/env python3
"""Check a recording the way a viewer would notice its problems: is there a picture, is there
sound, is the sound more than silence, and is it as long as the run?

    check_video.py runs/latest/video.mov --expect-seconds 735 --tolerance 15

Tracks and durations of .mov/.mp4/.m4v/.m4a files are read without dependencies. With ffprobe
and ffmpeg on PATH it also handles any container (.mkv, .webm, ...) and measures loudness, so
it can tell an audio track that holds only silence (the wrong device was captured) from real
game sound.

Exit code: 0 if everything checked is fine, 1 if a problem was found, 2 if it can't check.
"""
import argparse
import json
import re
import shutil
import struct
import subprocess
import sys

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts", b"udta"}


def boxes(f, start, end):
    """(type, payload start, payload end) for each box between start and end."""
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        size, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            head = 16
        elif size == 0:
            size = end - pos
        if size < head:
            return
        yield kind, pos + head, pos + size
        pos += size


def duration_box(f, start):
    """(timescale, duration) from an mvhd or mdhd payload."""
    f.seek(start)
    version = f.read(1)[0]
    f.seek(start + (20 if version == 1 else 12))
    if version == 1:
        scale, dur = struct.unpack(">IQ", f.read(12))
    else:
        scale, dur = struct.unpack(">II", f.read(8))
    return scale, dur


def probe_mp4(path):
    """{'duration': s, 'streams': [{'type': 'video'|'audio'|..., 'duration': s}]} or None."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        moov = next(((s, e) for k, s, e in boxes(f, 0, size) if k == b"moov"), None)
        if not moov:
            return None
        info = {"duration": None, "streams": []}
        for kind, s, e in boxes(f, *moov):
            if kind == b"mvhd":
                scale, dur = duration_box(f, s)
                info["duration"] = dur / scale if scale else None
            elif kind == b"trak":
                track = {"type": None, "duration": None}
                stack = [(s, e)]
                while stack:
                    for k, s2, e2 in boxes(f, *stack.pop()):
                        if k in CONTAINERS:
                            stack.append((s2, e2))
                        elif k == b"hdlr":
                            f.seek(s2 + 8)
                            h = f.read(4)
                            # QuickTime adds a data-reference handler ('alis', 'url ') in minf; the
                            # media handler in mdia is the one that says what the track is.
                            if track["type"] is None and h not in (b"alis", b"url ", b"\0\0\0\0"):
                                track["type"] = {b"vide": "video", b"soun": "audio"}.get(h, h.decode("latin-1"))
                        elif k == b"mdhd":
                            scale, dur = duration_box(f, s2)
                            track["duration"] = dur / scale if scale else None
                info["streams"].append(track)
        return info


def probe_ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration:format=duration",
                          "-of", "json", path], capture_output=True, text=True)
    if out.returncode:
        return None
    j = json.loads(out.stdout)
    num = lambda v: float(v) if v not in (None, "N/A") else None
    return {"duration": num(j.get("format", {}).get("duration")),
            "streams": [{"type": s.get("codec_type"), "duration": num(s.get("duration"))} for s in j.get("streams", [])]}


def loudness(path):
    """Max volume of the first audio track in dB, or None if ffmpeg can't tell."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-map", "0:a:0", "-af", "volumedetect",
                          "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", out.stderr)
    return None if not m else (-999.0 if m.group(1) == "-inf" else float(m.group(1)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--expect-seconds", type=float, help="how long the run was")
    ap.add_argument("--tolerance", type=float, default=10, help="allowed difference in seconds")
    ap.add_argument("--silence-db", type=float, default=-60, help="max volume at or below this counts as silent")
    ap.add_argument("--no-audio-ok", action="store_true", help="a recording without sound is expected")
    a = ap.parse_args()

    have_ff = shutil.which("ffprobe") is not None
    try:
        info = probe_ffprobe(a.video) if have_ff else probe_mp4(a.video)
    except (OSError, struct.error, IndexError) as e:
        print(f"can't read {a.video}: {e}")
        sys.exit(2)
    if info is None:
        print(f"can't read {a.video}: " + ("ffprobe failed" if have_ff else
                                           "not an MP4/MOV file (install ffmpeg to check other containers)"))
        sys.exit(2)

    problems = []
    kinds = [s["type"] for s in info["streams"]]
    dur = info["duration"]
    print(f"{a.video}: {len(kinds)} tracks ({', '.join(map(str, kinds)) or 'none'}), "
          f"{'%.1f s' % dur if dur else 'unknown length'}")
    if "video" not in kinds:
        problems.append("no video track")
    if "audio" not in kinds:
        if not a.no_audio_ok:
            problems.append("no audio track: the recorder captured no sound (a screen-only recorder, "
                            "or app audio capture is off)")
    elif shutil.which("ffmpeg"):
        vol = loudness(a.video)
        if vol is None:
            print("audio: couldn't measure loudness")
        elif vol <= a.silence_db:
            problems.append(f"audio track is silent (max {vol:.1f} dB): the wrong source was captured, "
                            "or the game's sound was muted")
        else:
            print(f"audio: max volume {vol:.1f} dB")
    else:
        print("audio: track present; loudness not checked (ffmpeg not found)")
    if a.expect_seconds and dur is not None and abs(dur - a.expect_seconds) > a.tolerance:
        problems.append(f"length {dur:.0f} s, expected about {a.expect_seconds:.0f} s: the recording "
                        + ("stopped early" if dur < a.expect_seconds else "kept going after the run"))
    for p in problems:
        print("PROBLEM: " + p)
    print("ok" if not problems else f"{len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
