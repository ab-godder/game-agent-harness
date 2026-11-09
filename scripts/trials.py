#!/usr/bin/env python3
"""Run the same experiment N times and count every way it can end, not only success.

A trial passes only if the step exits 0 within the timeout, the game stays alive, its progress
counter keeps moving while the step runs, and every probe passes afterwards. Anything else is
a named failure: died, stalled, timeout, step-failed, probe-failed:<name>.

    trials.py --trials 8 --step "./leave_level.sh" \
        --alive "pgrep -f MyGame.exe" \
        --progress "./client.py clock" --stall 20 \
        --probe "bridge=./client.py ping" \
        --probe "menu=./client.py screen | grep -q main_menu" \
        --before "./enter_level.sh" --restore "./restore_saves.sh" --log trials.jsonl

Commands run through the shell. --progress must print a number (a game clock, a frame
counter); if it stays the same for --stall seconds while the step runs, the game is frozen
even though its process is alive. --restore runs once at the end, also after Ctrl-C.
A step that fails is killed with everything it started, so launch the game in --before (not
killed), not in the step, unless a failed trial should also end the game.
Exit code: 0 if every trial passed, 1 otherwise, 2 for bad usage. POSIX and Windows (cmd.exe).
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import time

import _proc


def sh(cmd, timeout=30):
    """(exit code, last output lines) of a shell command; 124 on timeout. Output goes through a
    file, so a command that starts something in the background (a launch) can't hang us."""
    with tempfile.TemporaryFile("w+") as out:
        p = _proc.start(cmd, shell=True, stdout=out, stderr=subprocess.STDOUT)
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            _proc.stop_group(p.pid)
            return 124, f"(no answer in {timeout} s)"
        out.seek(0)
        return code, tail(out.read())


def stop(proc):
    """End a step and everything it started, so the next trial starts clean."""
    _proc.stop_group(proc.pid)
    proc.wait()


def tail(text, n=5):
    return "\n".join(text.strip().splitlines()[-n:])


def number(text):
    m = re.search(r"-?\d+(\.\d+)?", text or "")
    return float(m.group()) if m else None


def trial(a, i):
    """One trial: returns (outcome, detail)."""
    if a.before:
        code, out = sh(a.before, a.timeout)
        if code:
            return "before-failed", out
    start = time.time()
    # Output goes to a file, not a pipe: a step that leaves the game running in the background
    # hands it the pipe, and reading the pipe would then wait for the game to exit.
    out_file = tempfile.TemporaryFile("w+")
    step = _proc.start(a.step, shell=True, stdout=out_file, stderr=subprocess.STDOUT, text=True)
    last_value, last_change = None, time.time()
    while step.poll() is None:
        now = time.time()
        if now - start > a.timeout:
            stop(step)
            return "timeout", f"step still running after {a.timeout} s"
        if a.alive and sh(a.alive)[0]:
            stop(step)
            return "died", f"--alive failed {now - start:.0f} s into the step"
        if a.progress:
            value = number(sh(a.progress)[1])
            if value is not None and value != last_value:
                last_value, last_change = value, now
            elif now - last_change > a.stall:
                stop(step)
                return "stalled", f"progress stuck at {last_value} for {now - last_change:.0f} s"
        time.sleep(a.interval)
    out_file.seek(0)
    out = tail(out_file.read())
    if step.returncode:
        return "step-failed", f"exit {step.returncode}: {out}"
    if a.alive and sh(a.alive)[0]:
        return "died", "--alive failed after the step"
    for probe in a.probe:
        name, _, cmd = probe.partition("=")
        code, pout = sh(cmd)
        if code:
            return f"probe-failed:{name}", pout
    return "pass", out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trials", type=int, default=8)
    ap.add_argument("--step", required=True, help="the experiment itself; must exit 0")
    ap.add_argument("--before", help="run before each trial (put the game in the starting state)")
    ap.add_argument("--alive", help="exits 0 while the game process is alive")
    ap.add_argument("--progress", help="prints a number that keeps changing while the game runs")
    ap.add_argument("--stall", type=float, default=20, help="seconds without progress that count as a freeze")
    ap.add_argument("--probe", action="append", default=[], metavar="NAME=CMD",
                    help="after the step, must exit 0 (one per layer: bridge, daemon, screen...)")
    ap.add_argument("--timeout", type=float, default=300, help="seconds per step")
    ap.add_argument("--interval", type=float, default=2, help="seconds between checks while the step runs")
    ap.add_argument("--restore", help="run once at the end, even after Ctrl-C (put the user's state back)")
    ap.add_argument("--stop-on-fail", action="store_true", help="stop at the first failed trial")
    ap.add_argument("--log", help="append one JSON line per trial here")
    a = ap.parse_args()
    if any("=" not in p for p in a.probe):
        ap.error("--probe takes NAME=CMD")

    counts, log = {}, open(a.log, "a") if a.log else None
    try:
        for i in range(1, a.trials + 1):
            t0 = time.time()
            outcome, detail = trial(a, i)
            counts[outcome] = counts.get(outcome, 0) + 1
            print(f"trial {i}/{a.trials}: {outcome} ({time.time() - t0:.0f} s)" +
                  (f"\n    {detail.replace(chr(10), chr(10) + '    ')}" if outcome != "pass" and detail else ""),
                  flush=True)
            if log:
                log.write(json.dumps({"t": t0, "trial": i, "outcome": outcome, "detail": detail,
                                      "seconds": round(time.time() - t0, 1)}) + "\n")
                log.flush()
            if outcome != "pass" and a.stop_on_fail:
                break
    except KeyboardInterrupt:
        print("interrupted", flush=True)
    finally:
        if a.restore:
            code, out = sh(a.restore, a.timeout)
            print("restore: " + ("ok" if code == 0 else f"FAILED (exit {code}): {out}"), flush=True)
    ran = sum(counts.values())
    if not ran:
        print("no trial finished")
        sys.exit(1)
    print(f"{counts.get('pass', 0)} of {ran} passed: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    sys.exit(0 if counts.get("pass", 0) == ran else 1)


if __name__ == "__main__":
    main()
