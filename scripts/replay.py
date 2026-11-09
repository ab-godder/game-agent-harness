#!/usr/bin/env python3
"""Find what the player did before something went wrong, and replay it without the model.

Reads an events.jsonl log (one JSON object per line). It uses action events, meaning any event
with a "cmd": kind "action" or "thought", "args" (list), and "thought" or "text". It also uses
the matching "result" events ("cmd", plus "ok"/"error" or a JSON "text"), "screen" and
"clock" when present, and "error", "stop" and "operator" events as markers.

List the timeline (numbered actions, results, errors), around a moment or only the failures:
    replay.py runs/latest/events.jsonl --list --last 40
    replay.py runs/latest/events.jsonl --list --errors

Replay actions 120..160 through your own client, so you reproduce the path for free on a
development save:
    replay.py runs/latest/events.jsonl --run "./client.py {cmd} {args}" --from 120 --to 160 \\
        --skip look,think --delay real --stop-on-error

{cmd} is the command, {args} its arguments shell-quoted, {thought} its thought. --delay is
"real" (the original spacing, capped at --max-gap), a number of seconds, or 0. Replaying is
only exact for deterministic games or deterministic menus. Use it to reach a screen or a
path, not to repeat a fight.
"""
import argparse
import json
import shlex
import subprocess
import sys
import time


def load(path):
    events, actions = [], []
    for line in open(path, errors="replace"):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        e["_t"] = float(e.get("epoch") or e.get("t") or 0)
        events.append(e)
        if e.get("cmd") and e.get("kind") in ("action", "thought"):
            e["_n"] = len(actions) + 1
            actions.append(e)
        elif e.get("kind") == "result" and e.get("cmd"):
            for act in reversed(actions):  # the latest action of that command without a result
                if act["cmd"] == e["cmd"] and "_result" not in act:
                    act["_result"] = result_of(e)
                    break
    return events, actions


def result_of(e):
    if "ok" in e:
        return {"ok": e["ok"], "error": e.get("error")}
    try:
        r = json.loads(e.get("text") or "{}")
        return {"ok": r.get("ok", True), "error": r.get("error")} if isinstance(r, dict) else {"ok": True}
    except ValueError:
        return {"ok": True}


def args_of(a):
    args = a.get("args") or []
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = [args]
    return [str(x) for x in args]


def show(events, actions, a):
    picked = actions[a.start - 1:a.end] if a.end else actions[a.start - 1:]
    if a.last:
        picked = picked[-a.last:]
    if a.errors:
        picked = [x for x in picked if not x.get("_result", {}).get("ok", True)]
    if not picked:
        print("no actions")
        return
    t0 = actions[0]["_t"]
    lo, hi = picked[0]["_t"], picked[-1]["_t"]
    marks = [e for e in events if e.get("kind") in ("error", "stop", "stop_request", "operator", "agent")
             and lo <= e["_t"] <= hi + 60]
    rows = [(x["_t"], "a", x) for x in picked] + [(e["_t"], "m", e) for e in marks]
    for t, kind, x in sorted(rows, key=lambda r: r[0]):
        if kind == "m":
            print(f"{'':>5} {t - t0:8.1f}s   -- {x['kind']}: {str(x.get('text', ''))[:100]}")
            continue
        r = x.get("_result")
        status = "?" if r is None else "ok" if r["ok"] else f"FAILED: {r.get('error')}"
        where = " ".join(str(x[k]) for k in ("screen", "clock") if x.get(k) not in (None, "None"))
        print(f"{x['_n']:>5} {t - t0:8.1f}s [{where}] {x['cmd']} {' '.join(args_of(x))}  -> {status}")
        thought = x.get("thought") or x.get("text")
        if thought and not a.quiet:
            print(f"{'':>17}\"{str(thought)[:110]}\"")


def run(actions, a):
    skip = set(filter(None, (a.skip or "").split(",")))
    picked = [x for x in (actions[a.start - 1:a.end] if a.end else actions[a.start - 1:]) if x["cmd"] not in skip]
    prev_t = None
    for x in picked:
        if prev_t is not None:
            gap = min(x["_t"] - prev_t, a.max_gap) if a.delay == "real" else float(a.delay)
            time.sleep(max(0.0, gap))
        prev_t = x["_t"]
        cmd = (a.run.replace("{cmd}", x["cmd"])
               .replace("{args}", " ".join(shlex.quote(s) for s in args_of(x)))
               .replace("{thought}", shlex.quote(str(x.get("thought") or x.get("text") or ""))))
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        out = (p.stdout + p.stderr).strip().replace("\n", " ")[:200]
        then = x.get("_result")
        print(f"{x['_n']:>5} {x['cmd']} {' '.join(args_of(x))}: exit {p.returncode} {out}"
              + (f"   (originally {'ok' if then['ok'] else 'failed: ' + str(then.get('error'))})" if then else ""))
        if a.stop_on_error and (p.returncode or '"ok":false' in out.replace(" ", "")):
            print("stopped at the first error")
            return 1
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("events")
    ap.add_argument("--list", action="store_true", help="print the timeline")
    ap.add_argument("--errors", action="store_true", help="with --list: only failed actions")
    ap.add_argument("--last", type=int, help="with --list: only the last N actions of the range")
    ap.add_argument("--quiet", action="store_true", help="with --list: leave out thoughts")
    ap.add_argument("--run", help="client command template: {cmd} {args} {thought}")
    ap.add_argument("--from", dest="start", type=int, default=1, help="first action number")
    ap.add_argument("--to", dest="end", type=int, help="last action number")
    ap.add_argument("--skip", help="commands not to replay, comma-separated (e.g. look,think)")
    ap.add_argument("--delay", default="real", help='"real", seconds, or 0')
    ap.add_argument("--max-gap", type=float, default=10, help="cap on a real gap, in seconds")
    ap.add_argument("--stop-on-error", action="store_true")
    a = ap.parse_args()
    events, actions = load(a.events)
    print(f"{len(actions)} actions in {a.events}", file=sys.stderr)
    if a.run:
        sys.exit(run(actions, a))
    show(events, actions, a)


if __name__ == "__main__":
    main()
