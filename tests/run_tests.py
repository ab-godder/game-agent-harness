#!/usr/bin/env python3
"""Tests for the scripts, with fakes instead of a game or the API. No dependencies.

    python3 tests/run_tests.py            (about a minute)

The capture_api test also drives the real Anthropic SDK if it's installed.
"""
import json
import os
import shlex
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
PY = sys.executable
FAKE = os.path.join(HERE, "fake_game.py")


def q(*parts):
    return " ".join(shlex.quote(p) if os.name != "nt" else f'"{p}"' for p in parts)


def script(name, *args, timeout=120):
    p = subprocess.run([PY, os.path.join(SCRIPTS, name), *args], capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr


def test_trials(tmp):
    """Each failure class is named, the background 'game' doesn't hang the runner, restore runs."""
    modes = ["ok", "freeze", "crash", "bridge", "fail", "ok"]
    open(os.path.join(tmp, "modes"), "w").write("\n".join(modes))
    step = q(PY, "-c", "import sys,subprocess;d=sys.argv[1];n=int(open(d+'/n').read()) if __import__('os')"
             ".path.exists(d+'/n') else 0;open(d+'/n','w').write(str(n+1));m=open(d+'/modes').read().split()[n];"
             "sys.exit(subprocess.call([sys.executable,sys.argv[2],'step',d,m]))", tmp, FAKE)
    code, out = script("trials.py", "--trials", "6", "--before", q(PY, "-c", f"open({tmp!r}+'/running','w')"),
                       "--step", step, "--alive", q(PY, FAKE, "alive", tmp), "--progress", q(PY, FAKE, "clock", tmp),
                       "--stall", "1.5", "--interval", "0.3", "--timeout", "30",
                       "--probe", "bridge=" + q(PY, FAKE, "bridge", tmp),
                       "--restore", q(PY, "-c", f"import os;os.remove({tmp!r}+'/running')"),
                       "--log", os.path.join(tmp, "t.jsonl"), timeout=150)
    outcomes = [json.loads(line)["outcome"] for line in open(os.path.join(tmp, "t.jsonl"))]
    assert outcomes == ["pass", "stalled", "died", "probe-failed:bridge", "step-failed", "pass"], (outcomes, out)
    assert code == 1 and "restore: ok" in out, out


def test_trials_timeout_kills_children(tmp):
    marker = os.path.join(tmp, "child_alive")
    child = q(PY, "-c", f"import time\nwhile True: open({marker!r},'w'); time.sleep(0.2)")
    code, out = script("trials.py", "--trials", "1", "--timeout", "2", "--interval", "0.3", "--step",
                       q(PY, "-c", f"import subprocess,time;subprocess.Popen({child!r},shell=True);time.sleep(60)"))
    assert code == 1 and "timeout" in out, out
    time.sleep(0.5)
    os.remove(marker)
    time.sleep(0.6)
    assert not os.path.exists(marker), "the step's child kept running after the timeout"


def test_watch(tmp):
    log = lambda n: os.path.join(tmp, f"w{n}.log")
    sleep = lambda s: f"time.sleep({s})"
    cases = [
        (["--done", "READY", "--quiet", "5", "--", PY, "-c", f"import time;print('READY',flush=True);{sleep(20)}"], 0, "done"),
        (["--done", "READY", "--fail", "Traceback", "--quiet", "5", "--", PY, "-c",
          f"import time;print('Traceback x',flush=True);{sleep(20)}"], 1, "failed"),
        (["--done", "READY", "--quiet", "5", "--", PY, "-c", "import sys;sys.exit(3)"], 2, "exited"),
        (["--done", "READY", "--quiet", "5", "--", PY, "-c", "print('READY',end='')"], 0, "done"),
        (["--done", "READY", "--quiet", "1.5", "--kill", "--", PY, "-c", f"import time;print('hi',flush=True);{sleep(20)}"], 3, "quiet"),
        (["--quiet", "30", "--timeout", "2", "--kill", "--", PY, "-c",
          "import time\nwhile True: print('tick',flush=True); time.sleep(0.2)"], 4, "timeout"),
    ]
    for i, (args, want, state) in enumerate(cases):
        code, out = script("watch_run.py", "--log", log(i), *args, timeout=60)
        assert code == want and f"WATCH {state}" in out, (i, code, out)
    open(log("pid"), "w").close()
    bg = subprocess.Popen([PY, "-c", f"import time;time.sleep(1.5);open({log('pid')!r},'a').write('DONE\\n');time.sleep(2)"])
    code, out = script("watch_run.py", "--log", log("pid"), "--pid", str(bg.pid), "--done", "DONE", "--quiet", "10")
    bg.wait()
    assert code == 0 and "WATCH done" in out, out


def test_usage(tmp):
    def run(rows):
        path = os.path.join(tmp, "u.jsonl")
        open(path, "w").write("\n".join(json.dumps(r) for r in rows))
        return script("usage_cost.py", path, "--rates", "4,0.2,5,20")
    t0 = 1_000_000.0
    uncached = [{"t": t0 + i, "player": 1, "input": 10_000 + 1000 * i, "output": 50, "cache_read": 2000, "cache_write": 0}
                for i in range(20)]
    code, out = run(uncached)
    assert code == 0 and "cache misses: 19 of 19" in out and "probably not cached" in out, out
    cached = [{"t": t0 + i, "player": 1, "input": 100, "output": 50, "cache_read": 10_000 + 1000 * (i - 1) if i else 0,
               "cache_write": 1000 if i else 10_000} for i in range(20)]
    code, out = run(cached)
    assert "cache misses: 0 of 19" in out, out
    gap = [dict(r, t=t0 + i * 400) for i, r in enumerate(cached)]
    code, out = run(gap)
    assert "gaps longer than the cache lifetime" in out, out


def test_replay(tmp):
    path = os.path.join(tmp, "events.jsonl")
    ev = [{"epoch": 100.0, "kind": "action", "cmd": "look", "args": [], "thought": "first look", "screen": "menu"},
          {"epoch": 100.1, "kind": "result", "cmd": "look", "ok": True},
          {"epoch": 101.0, "kind": "action", "cmd": "press", "args": ["Start Game"], "thought": "start", "screen": "menu"},
          {"epoch": 101.1, "kind": "result", "cmd": "press", "ok": False, "error": "a dialog is open"},
          {"epoch": 101.5, "kind": "error", "text": "watcher: timed out"},
          {"epoch": 102.0, "kind": "thought", "cmd": "place", "args": "[1, 3, 4]", "text": "old-style event", "clock": 50},
          {"epoch": 102.1, "kind": "result", "cmd": "place", "text": "{\"ok\": true}"}]
    open(path, "w").write("\n".join(json.dumps(e) for e in ev))
    code, out = script("replay.py", path, "--list")
    assert "FAILED: a dialog is open" in out and "-- error: watcher: timed out" in out and "place 1 3 4" in out, out
    code, out = script("replay.py", path, "--list", "--errors", "--quiet")
    assert "press Start Game" in out and "look" not in out.split("actions in")[1], out
    echo = q(PY, "-c", "import sys;print(' '.join(sys.argv[1:]))") + " {cmd} {args}"
    code, out = script("replay.py", path, "--run", echo, "--delay", "0", "--skip", "look")
    assert code == 0 and "press 'Start Game'" not in out and "Start Game" in out and "place 1 3 4" in out, out
    fail = q(PY, "-c", "print('{\"ok\": false}')")
    code, out = script("replay.py", path, "--run", fail, "--delay", "0", "--stop-on-error")
    assert code == 1 and "stopped at the first error" in out, out


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def post(port, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/messages", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_capture(tmp):
    def serve(out):
        port = free_port()
        p = subprocess.Popen([PY, os.path.join(SCRIPTS, "capture_api.py"), "serve", "--out", out, "--port", str(port),
                              "--tool", "look", "--input", '{"thought": "t"}', "--turns", "2"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                return p, port
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("stand-in didn't start")

    def loop(port, system, top_level):
        msgs = [{"role": "user", "content": "play"}]
        for i in range(3):
            body = {"model": "m", "max_tokens": 10, "system": system(i), "messages": msgs,
                    "tools": [{"name": "look", "input_schema": {"type": "object"}}]}
            if top_level:
                body["cache_control"] = {"type": "ephemeral"}
            r = post(port, body)
            msgs = msgs + [{"role": "assistant", "content": r["content"]}]
            calls = [b for b in r["content"] if b["type"] == "tool_use"]
            if not calls:
                break
            msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": b["id"], "content": "ok"}
                                                     for b in calls]})

    good, bad = os.path.join(tmp, "good.jsonl"), os.path.join(tmp, "bad.jsonl")
    p, port = serve(good)
    try:
        loop(port, lambda i: [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}], True)
    finally:
        p.terminate()
    code, out = script("capture_api.py", "check", good)
    assert code == 0 and "ok: the conversation is cached" in out, out
    p, port = serve(bad)
    try:
        loop(port, lambda i: f"rules, time {i}", False)
    finally:
        p.terminate()
    code, out = script("capture_api.py", "check", bad)
    assert code == 1 and "isn't cached" in out and "'system' changed" in out, out

    est = lambda f: script("capture_api.py", "estimate", f, "--rates", "4,0.2,5,20", "--per-hour", "240", "--hours", "8")
    code, out = est(good)
    assert "caching as captured: conversation cached" in out and "fix caching" not in out, out
    cost = lambda label: float(next(l for l in out.splitlines() if l.strip().startswith(label)).split("$")[1].split()[0].replace(",", ""))
    assert cost("nothing cached") > 5 * cost("conversation cached"), out
    code, out = est(bad)
    assert "caching as captured: nothing cached" in out and "fix caching before the first paid run" in out, out

    try:
        import anthropic
    except ImportError:
        print("    (anthropic SDK not installed: SDK round trip skipped)")
        return
    sdk = os.path.join(tmp, "sdk.jsonl")
    p, port = serve(sdk)
    try:
        c = anthropic.Anthropic(base_url=f"http://127.0.0.1:{port}", api_key="dummy")
        tools = [{"name": "look", "description": "look", "input_schema": {"type": "object"}}]
        r = c.messages.create(model="m", max_tokens=10, tools=tools, messages=[{"role": "user", "content": "x"}])
        assert r.stop_reason == "tool_use" and r.content[0].name == "look"
        with c.messages.stream(model="m", max_tokens=10, tools=tools, messages=[{"role": "user", "content": "x"}]) as s:
            m = s.get_final_message()
        assert m.content[0].type == "tool_use" and m.content[0].input == {"thought": "t"}, m
    finally:
        p.terminate()


def box(kind, payload):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def track(handler, seconds):
    mdhd = box(b"mdhd", b"\0" * 12 + struct.pack(">II", 1000, int(seconds * 1000)) + b"\0" * 4)
    hdlr = box(b"hdlr", b"\0" * 8 + handler + b"\0" * 12 + b"\0")
    data_handler = box(b"hdlr", b"\0" * 8 + b"alis" + b"\0" * 13)  # QuickTime's second handler
    return box(b"trak", box(b"mdia", mdhd + hdlr + box(b"minf", data_handler)))


def movie(path, seconds, tracks):
    mvhd = box(b"mvhd", b"\0" * 12 + struct.pack(">II", 600, int(seconds * 600)) + b"\0" * 80)
    open(path, "wb").write(box(b"ftyp", b"qt  \0\0\0\0") + box(b"mdat", b"\0" * 64)
                           + box(b"moov", mvhd + b"".join(track(h, seconds) for h in tracks)))


def test_check_video(tmp):
    both, mute = os.path.join(tmp, "both.mov"), os.path.join(tmp, "mute.mov")
    movie(both, 120, [b"vide", b"soun"])
    movie(mute, 155, [b"vide"])
    code, out = script("check_video.py", both, "--expect-seconds", "121")
    if "ffprobe" not in out:  # with ffmpeg installed the fake file isn't decodable; the parser test is the point
        assert code == 0 and "2 tracks (video, audio)" in out, out
    code, out = script("check_video.py", mute, "--expect-seconds", "120")
    assert code == 1 and "no audio track" in out and "kept going after the run" in out, out
    junk = os.path.join(tmp, "junk.txt")
    open(junk, "w").write("not a video")
    code, out = script("check_video.py", junk)
    assert code == 2, out


def test_subtitles(tmp):
    video = os.path.join(tmp, "v.mov")
    open(video, "w").close()
    open(video + ".start", "w").write("100.0")
    ev = [{"epoch": 101.0, "kind": "action", "cmd": "look", "thought": "Looking first", "clock": 5},
          {"epoch": 103.0, "kind": "operator", "text": "try the left lane"},
          {"epoch": 104.0, "kind": "result", "cmd": "look", "ok": True}]
    open(os.path.join(tmp, "events.jsonl"), "w").write("\n".join(json.dumps(e) for e in ev))
    code, out = script("subtitles.py", video)
    srt = open(os.path.join(tmp, "v.srt")).read()
    assert code == 0 and "00:00:01,000 --> 00:00:03,000\n[5] Looking first" in srt and "You: try the left lane" in srt, srt


def main():
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        t0 = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                fn(tmp)
                print(f"PASS {name} ({time.time() - t0:.0f} s)", flush=True)
            except Exception:
                failed += 1
                print(f"FAIL {name}\n" + traceback.format_exc(), flush=True)
    print(f"{len(tests) - failed} of {len(tests)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
