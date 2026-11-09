# The model loop, its cost, and its logs

A thin loop: send the conversation, run the tool calls, append the results with any notes, repeat. The code below is Python with the Anthropic SDK. It is the shape of a harness that ran real sessions, but API parameters drift, so check each one against the current docs before relying on it: prompt caching, context editing and tool use on platform.claude.com. If the `claude-api` skill is installed, it has the current shapes. The principles carry over to other providers, but the parameter names don't.

## The request

```python
r = client.beta.messages.create(
    model=cfg["model"], max_tokens=cfg["max_tokens"],
    system=[{"type": "text", "text": PLAYER_RULES, "cache_control": {"type": "ephemeral"}}],
    tools=TOOLS,                                   # custom tools only, in a fixed order
    messages=messages,
    thinking={"type": "adaptive", "display": "summarized"},   # readable summaries for the panel
    output_config={"effort": cfg["effort"]},
    cache_control={"type": "ephemeral"},           # caches the conversation up to its last block
    context_management={"edits": [{"type": "clear_tool_uses_20250919",
        "trigger": {"type": "input_tokens", "value": 100_000},
        "clear_at_least": {"type": "input_tokens", "value": 40_000}}]},
    betas=["context-management-2025-06-27"],
)
```

## Cost: what decides the bill

Every request re-reads the whole context, so the bill is mostly input tokens times the number of requests. In order of impact:

1. **Cache the conversation, not just the system prompt.** The harness only appends, so each request can read everything up to the new turn from the cache. Cached reads cost a small fraction of fresh input. Seen: a 106-request run with only the system prompt cached read 16% of its input from the cache and cost $17.25. Fully cached, the estimate was about $2.
2. **Keep the prefix byte-identical.** Changing anything early invalidates everything after it:
   - no timestamps or live status in the system prompt;
   - no tool list changes, and no model, effort or thinking changes mid-run;
   - no editing, reordering or re-serializing past messages;
   - no deleting reminders you injected earlier.

   Deliver per-turn notes as text blocks after the `tool_result` blocks of the next user message, and leave them there.
3. **Clear old tool results rarely and in big chunks.** Each context-editing clear rewrites the cached conversation. A trigger without `clear_at_least` clears a little on every turn past the trigger, and caching then saves nothing. Set the trigger well below the handoff point, and make `clear_at_least` large.
4. **Mind the cache lifetime.** The default is 5 minutes, measured from the start of the request that wrote or read the entry. If the player regularly waits longer between requests (operator pauses, long in-game waits), use the 1-hour TTL (`"ttl": "1h"` on the markers), which costs more per write.
5. **Fewer, better requests.** Use waits that return on events instead of polling, observations that answer what the player would poll for, and no screenshots when structured state exists.
6. **Effort and model** are the quality dials. Choose them with the user before the run, and keep them fixed during it.

Prove all of this before spending anything (SKILL.md step 8). `scripts/capture_api.py serve` stands in for the API. `capture_api.py check` reports whether the conversation is cached, whether the requests are append-only, and what changed between requests. `capture_api.py estimate` projects the run's cost from the captured requests. After the paid canary, `scripts/usage_cost.py` gives the bill, the cache misses and a fully-cached estimate.

### A spending cap

```python
RATES = {"input": 4e-6, "cache_read": 0.2e-6, "cache_write": 5e-6, "output": 20e-6}  # $/token, Claude Opus 5.5, Nov 2026 (5-min cache writes)

def request_cost(u):
    return (u.input_tokens * RATES["input"] + (u.cache_read_input_tokens or 0) * RATES["cache_read"]
            + (u.cache_creation_input_tokens or 0) * RATES["cache_write"] + u.output_tokens * RATES["output"])

spent += request_cost(r.usage)
if spent > cfg["budget_usd"] and not stop_requested():
    write_stop_file("now")        # the normal stop path: the player writes its notes, then quits
    log("stop", f"budget of ${cfg['budget_usd']} reached")
```

Leave headroom for the stop itself (the notes and the quit take a few requests), and log `spent` so the panel can show it.

## Tools

Each player command is one tool, with a required `thought` string next to its arguments. Results go back as `tool_result` blocks with the daemon's JSON, plus `is_error: true` when `ok` is false. The notes tools (`notes_list`, `notes_read`, `notes_write`, `notes_append`) are handled in the harness, confined to the notes folder and capped in size.

## One player session

```python
def session(n):
    messages = [{"role": "user", "content": f"You are player #{n}. Read all of your notes first, then play."}]
    handoff_asked, nudges = False, 0
    for _ in range(max_turns):
        r = request(messages)
        log_usage(r.usage, r.stop_reason, player=n)
        log_reasoning_and_text(r.content)
        if r.stop_reason == "refusal":
            return "refusal"
        messages.append({"role": "assistant", "content": r.content})
        if r.stop_reason == "pause_turn":
            continue
        calls = [b for b in r.content if b.type == "tool_use"]
        results = [tool_result(c, run_tool(c)) for c in calls]
        notes = [x for x in [stop_note(), loop_note(calls, results)] if x] + operator_messages()
        if context_tokens(r.usage) > handoff_tokens and not handoff_asked:
            handoff_asked = True
            notes.append("Your context is nearly full; another player will take over from your notes. "
                         "Update handoff.md now, then reply DONE.")
        if not calls:                              # the model ended its turn
            if handoff_asked or told_to_quit:
                return "handoff" if handoff_asked else "stopped"
            nudges += 1
            if nudges > 3:
                return "idle"
            messages.append({"role": "user", "content": "\n\n".join(notes + [NUDGE])})
            continue
        messages.append({"role": "user", "content": results + [{"type": "text", "text": t} for t in notes]})
    return "max_turns"
```

- **Context size** is `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`. With caching on, `input_tokens` alone is only the uncached part, and a handoff keyed on it never fires.
- **Handoffs.** The outer loop starts player 1, 2, 3 ... until a stop, a refusal or an idle ending. Each new player starts cold from the notes. That bounds context and cost and forces good notes. Server-side compaction (a separate beta) is an alternative way to bound context. The build behind this skill used handoffs.
- **The nudge** is what the harness says when the model ends its turn without a tool call. Make it say that it's automatic, and that only the operator ends a run. Seen: without that, "keep playing" read as permission to start the next level after the operator typed "you may stop after this one".
- **Refusals** end the session cleanly, logged. Don't retry blindly.
- **Streaming.** Stream when `max_tokens` is large, to avoid request timeouts.

## Operator messages

The panel appends `{"id", "time", "text"}` lines to an inbox file. The harness keeps a read position on disk, so messages typed while no player runs reach the next one. It delivers new lines as text blocks starting "Message from the person running you:". Log a `delivered` event so the panel can show "read". A dry run starts its own position at the inbox's end and records the ids it took, so real players skip them.

## Stop states

A stop file, written by the panel or a CLI, holds `now` or `level`. The harness tells the player each state once:

- `now`: write your handoff, then `quit`.
- `level` during a level: finish this level, don't start the next, and wait to be told. When the daemon reports the level is over, tell it to quit.
- Refuse `quit` until the player has been told to quit, and refuse the next-level button after any stop request, with errors that say why.
- After a successful `quit` the game is closed. Stop querying the daemon, and stop its watcher, or both will log connection errors.
- In the terminal, the first Ctrl-C writes `now` and the second ends the harness at once. The game stays open either way.

## The stand-in model

A `--dry-run` client returns scripted responses shaped like the SDK's: a reasoning block, a `look`, a `think`, a few waits, then an ending. With it, the whole stack runs end to end at no cost: launch, attach, daemon, panel, inbox, stop states and recording. It must use a scratch copy of the notes and its own inbox position. Run it after every harness change.

## The logs

One folder per run (`runs/<date-time>/`) with a `latest` link. Each file holds one JSON object per line, flushed as written.

`events.jsonl` (the panel, subtitles, `replay.py` and post-run analysis read it):

| kind | fields besides `epoch` (Unix seconds) and `kind` |
|---|---|
| `action` | `cmd`, `args` (list), `thought`, `screen`, `clock` (game time), `player` |
| `result` | `cmd`, `args`, `ok`, `error` |
| `reasoning`, `text` | `text`, `player` |
| `operator`, `delivered` | `text`, `id` |
| `stop_request`, `stop` | `text` (`when`: now or level) |
| `agent` | `text` (a player started or ended, and why) |
| `notes` | `text` (which file, how much) |
| `error` | `text` (log each kind once) |

`usage.jsonl`: one line per request, with `t`, `player`, `stop` (stop reason), `input`, `cache_read`, `cache_write` and `output`. That is what `usage_cost.py` reads.
