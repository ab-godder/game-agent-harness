#!/usr/bin/env python3
"""Watch a long run and end on its first terminal state, whatever it is.

A wait that only looks for success hangs forever when the game freezes, a launch retry loop
stalls, or a message box blocks everything. This ends on the first of:

    done      a line matches --done (or, without --done, the command exited 0)   exit 0
    failed    a line matches any --fail                                          exit 1
    exited    the process ended without a --done line                            exit 2
    quiet     no new output for --quiet seconds                                  exit 3
    timeout   --timeout seconds in all                                           exit 4

The last line printed is "WATCH <state>: <why>", for whoever waits on it (a background job's
notification, a Monitor until-condition, CI).

Start the run under the watcher (its output is copied to --log):
    watch_run.py --log launch.log --done "bridge ready" \\
        --fail "Traceback|crash|exited with" --quiet 120 --timeout 900 -- ./start_agent.sh --dry-run

Or watch a run that's already going, by its log and process id:
    watch_run.py --log runs/latest/events.jsonl --pid 4242 --done '"kind": "end"' --fail '"kind": "error"'

--kill stops the run (and what it started) on failed, quiet or timeout. POSIX and Windows.
"""
import argparse
import os
import re
import subprocess
import sys
import time

import _proc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", required=True, help="file to watch (and to write, when running a command)")
    ap.add_argument("--done", help="regex for a line that means the run succeeded")
    ap.add_argument("--fail", action="append", default=[], help="regex for a line that means it failed")
    ap.add_argument("--pid", type=int, help="process to watch, when not starting one")
    ap.add_argument("--quiet", type=float, default=300, help="seconds of silence that count as a stall")
    ap.add_argument("--timeout", type=float, default=0, help="seconds in all (0: none)")
    ap.add_argument("--from-start", action="store_true", help="also match lines already in the log")
    ap.add_argument("--kill", action="store_true", help="stop the run on failed, quiet or timeout")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- command to run and watch")
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if cmd and a.pid:
        ap.error("give a command or --pid, not both")
    if not cmd and not a.pid and not a.done:
        ap.error("without a command or --pid, give --done (else only silence ends the watch)")
    done = re.compile(a.done) if a.done else None
    fails = [re.compile(f) for f in a.fail]

    proc = None
    if cmd:
        # Output to a file, never a pipe: anything the run leaves behind would inherit the pipe.
        proc = _proc.start(cmd, stdout=open(a.log, "a"), stderr=subprocess.STDOUT)
    pid = proc.pid if proc else a.pid
    while not os.path.exists(a.log):
        time.sleep(0.5)
    f = open(a.log, errors="replace")
    if not a.from_start and not cmd:
        f.seek(0, os.SEEK_END)

    def finish(state, why, code):
        if a.kill and code in (1, 3, 4) and pid and _proc.alive(pid):
            _proc.stop_group(pid, hard=False)
        print(f"WATCH {state}: {why}", flush=True)
        sys.exit(code)

    def scan(text):
        for line in text.split("\n"):
            if done and done.search(line):
                finish("done", line.strip()[:300], 0)
            for r in fails:
                if r.search(line):
                    finish("failed", line.strip()[:300], 1)

    start = last = time.time()
    buf = ""
    while True:
        # Check for exit before reading, so lines written just before the exit still count.
        exited = proc.poll() is not None if proc else (pid is not None and not _proc.alive(pid))
        chunk = f.read()
        if chunk:
            last = time.time()
            buf += chunk
            *lines, buf = buf.split("\n")
            scan("\n".join(lines))
        if exited:
            scan(buf)
            if proc and proc.returncode == 0 and not done:
                finish("done", f"process {pid} exited 0", 0)
            code = f" with exit {proc.returncode}" if proc else ""
            finish("exited", f"process {pid} ended{code} without a --done line", 2)
        now = time.time()
        if now - last > a.quiet:
            finish("quiet", f"no new output for {now - last:.0f} s", 3)
        if a.timeout and now - start > a.timeout:
            finish("timeout", f"still running after {now - start:.0f} s", 4)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
