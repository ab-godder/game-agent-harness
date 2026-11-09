#!/usr/bin/env python3
"""See exactly what your harness sends to the Claude API, for free, and check it can be cached.

1. Serve a local stand-in for the Messages API. It records every request body and answers with
   a minimal valid reply (streaming or not):
       capture_api.py serve --out requests.jsonl --tool look --input '{"thought": "capture"}' --turns 5
   Then run your harness against it, e.g. ANTHROPIC_BASE_URL=http://127.0.0.1:8899 (any dummy
   API key). With --tool, it calls that tool for --turns replies and then ends its turn. Without
   it, it always answers "ok" and ends its turn.

2. Check the captured requests:
       capture_api.py check requests.jsonl
   It reports whether the conversation is cached (a top-level cache_control or a marker on the
   last message), whether every request repeats the previous one as an exact prefix (the
   append-only rule that caching depends on), and anything that changed between requests and
   so throws the cache away: model, system prompt, tools, thinking or effort settings.
   Exit code: 0 if nothing was found, 1 otherwise.

3. Estimate what a real run will cost, before the first paid call:
       capture_api.py estimate requests.jsonl --rates 4,0.20,5,20 --per-hour 240 --hours 8
   From the captured requests it measures the fixed part (system prompt and tools), the size of
   each tool result (your observations), and how much the conversation grows per turn. It adds
   --reply-tokens per turn for the model's real replies, which the stand-in doesn't produce,
   and projects the run with handoffs at --handoff tokens: as captured (with the caching it
   detected), fully cached, and uncached. Tokens are estimated as characters / --chars-per-token
   (default 3.0). Calibrate it once with the API's count_tokens endpoint on one captured request.
   The projection ignores context editing, so it is a little high when clearing is on.
"""
import argparse
import json
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def reply_blocks(a, n):
    if a.tool and n <= a.turns:
        return [{"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:20], "name": a.tool,
                 "input": json.loads(a.input)}], "tool_use"
    return [{"type": "text", "text": "ok"}], "end_turn"


def serve(a):
    count = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
            count["n"] += 1
            with open(a.out, "a") as f:
                f.write(json.dumps({"path": self.path, "beta": self.headers.get("anthropic-beta"), "body": body}) + "\n")
            print(f"request {count['n']}: {len(body.get('messages', []))} messages", flush=True)
            blocks, stop = reply_blocks(a, count["n"])
            msg = {"id": "msg_" + uuid.uuid4().hex[:20], "type": "message", "role": "assistant",
                   "model": body.get("model", "stand-in"), "content": blocks, "stop_reason": stop,
                   "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1,
                                                    "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}
            if body.get("stream"):
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for event in stream_events(msg):
                    self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            else:
                data = json.dumps(msg).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"stand-in API on http://127.0.0.1:{a.port}; requests go to {a.out}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def stream_events(msg):
    head = dict(msg, content=[], stop_reason=None)
    yield {"type": "message_start", "message": head}
    for i, b in enumerate(msg["content"]):
        if b["type"] == "text":
            yield {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}
            yield {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}
        else:
            yield {"type": "content_block_start", "index": i, "content_block": dict(b, input={})}
            yield {"type": "content_block_delta", "index": i,
                   "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}
        yield {"type": "content_block_stop", "index": i}
    yield {"type": "message_delta", "delta": {"stop_reason": msg["stop_reason"], "stop_sequence": None},
           "usage": {"output_tokens": 1}}
    yield {"type": "message_stop"}


def strip(x):
    """The value without cache_control markers (they move between requests by design)."""
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k != "cache_control"}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def has_marker(x):
    if isinstance(x, dict):
        return "cache_control" in x or any(has_marker(v) for v in x.values())
    if isinstance(x, list):
        return any(has_marker(v) for v in x)
    return False


def check(a):
    reqs = [json.loads(line)["body"] for line in open(a.file) if line.strip()]
    problems = []
    print(f"{len(reqs)} requests")
    if not reqs:
        sys.exit(1)
    for n, r in enumerate(reqs, 1):
        msgs = r.get("messages") or []
        conv = "cache_control" in r or (msgs and has_marker(msgs[-1]))
        if not conv and len(reqs) > 1:
            problems.append(f"request {n}: the conversation isn't cached (no top-level cache_control, "
                            "no marker on the last message)")
            break
    if not has_marker(reqs[0].get("system")) and "cache_control" not in reqs[0]:
        problems.append("the system prompt has no cache marker")
    keys = ("model", "system", "tools", "thinking", "output_config", "tool_choice", "context_management")
    for n in range(1, len(reqs)):
        prev, cur = reqs[n - 1], reqs[n]
        for k in keys:
            if json.dumps(strip(prev.get(k))) != json.dumps(strip(cur.get(k))):
                problems.append(f"request {n + 1}: '{k}' changed from the previous request, which "
                                + ("can invalidate" if k in ("tool_choice", "context_management") else "invalidates")
                                + " the cache")
        pm, cm = strip(prev.get("messages") or []), strip(cur.get("messages") or [])
        if len(cm) < len(pm) or (cm and pm and json.dumps(cm[0]) != json.dumps(pm[0])):
            print(f"request {n + 1}: a new conversation starts (a fresh player, or history trimmed "
                  "client-side); its cache starts over")
            continue
        for j, (x, y) in enumerate(zip(pm, cm)):
            if json.dumps(x) != json.dumps(y):
                problems.append(f"request {n + 1}: message {j + 1} differs from the previous request's, so "
                                "everything after it is re-read uncached (an edited, reordered or re-serialized message)")
                break
    for p in problems:
        print("PROBLEM: " + p)
    if not problems:
        print("ok: the conversation is cached and append-only; nothing that invalidates the cache changed")
    sys.exit(1 if problems else 0)


def estimate(a):
    reqs = [json.loads(line)["body"] for line in open(a.file) if line.strip()]
    if not reqs:
        sys.exit("no requests")
    r_in, r_read, r_write, r_out = (float(x) / 1e6 for x in a.rates.split(","))
    tok = lambda x: len(json.dumps(strip(x))) / a.chars_per_token
    static = tok(reqs[0].get("system")) + tok(reqs[0].get("tools"))
    sizes = [static + tok(r.get("messages")) for r in reqs]
    seen = {}
    for r in reqs:
        for m in r.get("messages") or []:
            for b in m.get("content") if isinstance(m.get("content"), list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    seen[b.get("tool_use_id")] = tok(b.get("content"))
    results = list(seen.values())
    growth = [b - a_ for a_, b in zip(sizes, sizes[1:]) if b > a_]
    per_turn = (sum(growth) / len(growth) if growth else 0) + a.reply_tokens

    conv = all("cache_control" in r or (r.get("messages") and has_marker(r["messages"][-1])) for r in reqs)
    sys_stable = all(json.dumps(strip(r.get("system"))) == json.dumps(strip(reqs[0].get("system"))) and
                     json.dumps(strip(r.get("tools"))) == json.dumps(strip(reqs[0].get("tools"))) for r in reqs)
    sys_cached = sys_stable and (has_marker(reqs[0].get("system")) or "cache_control" in reqs[0])
    append = True
    for p, c in zip(reqs, reqs[1:]):
        pm, cm = strip(p.get("messages") or []), strip(c.get("messages") or [])
        if len(cm) >= len(pm) and json.dumps(cm[:len(pm)]) != json.dumps(pm):
            append = False
    shape = "full" if conv and append and sys_stable else "system" if sys_cached else "none"

    def project(mode):
        base, ctx, prev, cost, turns = sizes[0], sizes[0], None, 0.0, int(a.per_hour * a.hours)
        for _ in range(turns):
            if mode == "full":
                reused = prev if prev is not None else 0
                cost += reused * r_read + (ctx - reused) * r_write
            elif mode == "system":
                cost += static * r_read + (ctx - static) * r_in
            else:
                cost += ctx * r_in
            cost += a.output_tokens * r_out
            prev, ctx = ctx, ctx + per_turn
            if ctx > a.handoff:
                prev, ctx = None, base
        return cost

    hours = a.hours
    names = {"full": "conversation cached", "system": "only the system prompt cached", "none": "nothing cached"}
    print(f"{len(reqs)} captured requests; caching as captured: {names[shape]}"
          + ("" if append else " (history is not append-only: the cache breaks every turn)"))
    print(f"fixed part (system + tools): ~{static:,.0f} tokens; first request ~{sizes[0]:,.0f}")
    if results:
        print(f"tool results (observations): mean ~{sum(results) / len(results):,.0f}, largest ~{max(results):,.0f} tokens")
    print(f"growth per turn: ~{per_turn:,.0f} tokens (incl. {a.reply_tokens} assumed for the model's reply)")
    print(f"projection: {a.per_hour:g} requests/hour for {hours:g} h, handoff at {a.handoff:,} tokens")
    for mode in ("as captured", "full", "none"):
        m = shape if mode == "as captured" else mode
        c = project(m)
        label = f"as captured ({names[shape]})" if mode == "as captured" else names[m]
        print(f"  {label:45} ${c:,.2f} total, ${c / hours:,.2f}/hour")
    if 3600 / a.per_hour > a.ttl:
        print(f"note: requests come every {3600 / a.per_hour:.0f} s on average, longer than the cache lifetime "
              f"({a.ttl:.0f} s): use the 1-hour TTL or the cache expires between requests")
    if shape != "full":
        print("-> fix caching before the first paid run (capture_api.py check says what's wrong)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--out", default="requests.jsonl")
    s.add_argument("--port", type=int, default=8899)
    s.add_argument("--tool", help="tool to call in replies")
    s.add_argument("--input", default="{}", help="JSON input for that tool call")
    s.add_argument("--turns", type=int, default=5, help="replies that call the tool before ending the turn")
    c = sub.add_parser("check")
    c.add_argument("file")
    e = sub.add_parser("estimate")
    e.add_argument("file")
    e.add_argument("--rates", required=True, help="in,cache_read,cache_write,out in $ per million tokens")
    e.add_argument("--per-hour", type=float, required=True, help="expected requests per hour")
    e.add_argument("--hours", type=float, default=1)
    e.add_argument("--handoff", type=int, default=150_000, help="context size at which a fresh player starts")
    e.add_argument("--reply-tokens", type=int, default=300, help="tokens a real reply adds to the history")
    e.add_argument("--output-tokens", type=int, default=300, help="output tokens billed per request")
    e.add_argument("--chars-per-token", type=float, default=3.0)
    e.add_argument("--ttl", type=float, default=300)
    a = ap.parse_args()
    {"serve": serve, "check": check, "estimate": estimate}[a.mode](a)


if __name__ == "__main__":
    main()
