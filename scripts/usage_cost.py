#!/usr/bin/env python3
"""A run's API bill, where its cache broke, and what full conversation caching would cost.

Reads a usage log with one JSON object per API request. Field names can be short (input,
output, cache_read, cache_write) or the API's (input_tokens, output_tokens,
cache_read_input_tokens, cache_creation_input_tokens). Optional: "t" (Unix seconds) to find
gaps longer than the cache lifetime, and "player" (or "agent") to mark fresh starts.

    usage_cost.py runs/latest/usage.jsonl --rates 4,0.20,5,20

--rates is dollars per million tokens: input, cache read, cache write (for the TTL you use),
output. Look them up for your model; prices change and this script knows none of them.

It reports:
  - tokens and cost as run, and the share of input read from the cache;
  - cache misses: requests that should have reused the previous request's context but read
    much less of it (a changed prefix, an expired entry, a context edit);
  - a fully-cached estimate: each request re-reads the previous request's context and writes
    only what's new. It's an estimate, not a bill.
"""
import argparse
import json


def field(row, *names):
    for n in names:
        if row.get(n) is not None:
            return row[n]
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--rates", required=True, help="in,cache_read,cache_write,out in $ per million tokens")
    ap.add_argument("--ttl", type=float, default=300, help="cache lifetime in seconds (default 300; 3600 for 1h)")
    a = ap.parse_args()
    r_in, r_read, r_write, r_out = (float(x) / 1e6 for x in a.rates.split(","))

    rows = [json.loads(line) for line in open(a.log) if line.strip()]
    tot = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
    cached_cost, prev_ctx, prev_t, prev_agent = 0.0, 0, None, None
    misses, long_gaps, reusable = [], [], 0
    for n, row in enumerate(rows, 1):
        i = field(row, "input", "input_tokens")
        o = field(row, "output", "output_tokens")
        cr = field(row, "cache_read", "cache_read_input_tokens")
        cw = field(row, "cache_write", "cache_creation_input_tokens")
        for k, v in zip(tot, (i, cr, cw, o)):
            tot[k] += v
        ctx = i + cr + cw  # the whole context; "input" alone is only its uncached part
        t, agent = row.get("t"), row.get("player", row.get("agent"))
        fresh = n == 1 or agent != prev_agent or ctx < prev_ctx
        if t is not None and prev_t is not None and t - prev_t > a.ttl:
            long_gaps.append(round(t - prev_t))
            fresh = True
        if not fresh:
            reusable += 1
            if cr < 0.8 * prev_ctx:
                misses.append(n)
        reused = 0 if fresh else prev_ctx
        cached_cost += reused * r_read + (ctx - reused) * r_write + o * r_out
        prev_ctx, prev_t, prev_agent = ctx, t, agent

    cost = tot["input"] * r_in + tot["cache_read"] * r_read + tot["cache_write"] * r_write + tot["output"] * r_out
    context = tot["input"] + tot["cache_read"] + tot["cache_write"]
    print(f"{len(rows)} requests")
    print("tokens: " + ", ".join(f"{k} {v:,}" for k, v in tot.items()))
    if context:
        print(f"read from cache: {tot['cache_read'] / context:.0%} of all input")
    print(f"cost as run: ${cost:.2f}")
    print(f"fully cached (estimate): ${cached_cost:.2f}")
    if reusable:
        print(f"cache misses: {len(misses)} of {reusable} requests that could have reused the previous context"
              + (f" (requests {misses[:12]}{' ...' if len(misses) > 12 else ''})" if misses else ""))
        if len(misses) > 0.8 * reusable:
            print("  -> the conversation itself is probably not cached: add top-level cache_control "
                  "or a breakpoint on the last message")
    if long_gaps:
        print(f"{len(long_gaps)} gaps longer than the cache lifetime ({a.ttl:.0f} s): {long_gaps[:10]} s "
              "-> consider the 1-hour TTL")


if __name__ == "__main__":
    main()
