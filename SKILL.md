---
name: game-agent-harness
description: Build, run and debug the harness that lets an LLM agent play a video game. It covers access to the game, the player's observation and action tools, the model loop with notes and handoffs, operator controls (live panel, messages, stop), recording with the game's sound, logs, and getting API cost right before the first paid run. It brings scripts that catch crashes, freezes, silent stalls and soundless videos, and that check caching and estimate a run's cost for free. Use it whenever someone wants Claude or another LLM to play, test or study a game ("make an agent play X", "Claude plays ...", "hook the game up to the API", "record the agent playing"), on any game, engine or OS. Use it too when such a setup misbehaves: the agent loops, stops or exits a level oddly, the game freezes under it, a run hangs, a recording has no sound, or runs cost too much. Not for making games, NPC AI inside a game, or RL training.
license: MIT
---

# Game agent harness

You are the developer, not the player. Build everything around a model so that it plays a game the way the user wants, safely and observably for hours, and prove that each piece works. The user's rules come first. The rest of this file is the build order, the disciplines that keep it honest, and pointers to detail you load only when you reach that step.

```
model loop (harness)  <->  player daemon  <->  bridge  <->  game
   notes, handoffs          screens, rules,     in or next to
   operator messages        validated actions,  the game process
   stop states, cost        the event log
                 ^ operator: one start command, live panel, messages, stop, recording
```

- **The bridge** reads the game's state and sends input, and knows nothing about rules.
- **The daemon** turns state into what a person would see and commands into what a person would do. It enforces the user's rules and logs every action. Put rules in code here, since a model can talk itself past a prompt but not past a refusal.
- **The harness** is a thin loop around the model: lean on the model's judgment and keep the loop simple.
- Each layer runs and is tested on its own.

Use this file by situation:

- **Building:** follow steps 1 to 8 and open each step's reference when you reach it.
- **Reviewing a harness someone else built,** or about to make its first paid run: step 8, then the preflight list. Do this even if they only ask "anything to check before I start?"
- **Something went wrong:** open `references/failures.md`, find the symptom, and run what it says.

## 1. Get the user's rules before code

These are the user's decisions. Ask about anything the request leaves open, then write the answers down.

- **Fairness:** human-equivalent input and output? structured state or pixels? outside knowledge allowed?
- **Time:** real time or turn-based? pausing, how often, how long?
- **Conduct:** how it starts, pauses and quits (for example "through the menus, never by killing the process"), and what it must never do.
- **Goal:** finish a mode, learn the game, beat one level?
- **Money:** a budget for the run, and who approves a paid run with which model and effort. Never start one without that approval and the estimate from step 8.
- **Watching:** live, on video, or from logs? Where on the screen?

The player's rules become its system prompt (outline in `references/interface.md`). Your developer rules head a handoff document that every later session reads first. Check each change against both. Don't optimize away a rule that looks cosmetic: it's the user's. Tell the user early that a model may know a popular game from training, and no instruction removes that. Offer opaque names if it matters.

## 2. Get reliable access to the game → `references/access.md`

Take the most direct path that exists: a mod or scripting API, then emulator scripting or browser automation, then memory reading with input injection, and screenshots only as a last resort. Take names, numbers and text from the game's own tables, never from your memory of the game. Put a time limit on every call. Run the day-one platform probes in that file before building on top.

## 3. Design what the player sees and does → `references/interface.md`

Write a screen inventory first: every screen, how it's detected, its buttons, and how to leave it. Then give the player one `look` that names the screen and states position and progress explicitly, and one tool per human action. Validate each action, refuse with a plain sentence, and make a refusal change nothing. Every command carries a one-line thought. Expose only custom tools through the Messages API, and confine file tools to the notes folder.

## 4. Build the model loop cheap by design → `references/harness.md`

Cost is decided by the loop's shape, so build it in from the first line rather than tuning it after a bill. Every request re-reads the whole context, so the bill is roughly requests × context, and the cache decides how much of that is paid at full price.

- Cache the system prompt **and the growing conversation**. Seen: caching only the system prompt cost $17.25 for a run that would have cost about $2 cached.
- Keep the prompt prefix byte-identical: no timestamps or live state in the system prompt; tools, model, effort and thinking fixed for the run; history only ever appended to.
- Keep observations small, and make waits end on events instead of polling: these set context per request and the number of requests.
- Clear old tool results rarely and in big chunks. Measure context as input + cache read + cache write, and hand off to a fresh player at a threshold after it writes its notes.
- Put a hard spending cap in the harness: add up each request's cost from its usage, and stop the way the user's rules say (notes, then quit) when it's reached.
- Deliver operator messages and stop notes with the next tool results.
- Write a stand-in model so the whole stack runs for free.

## 5. Give the operator control, and record with sound → `references/operations.md`

The operator needs:

- one start command with retries, `--dry-run` and `--record`;
- a live panel with thoughts, status, a message box and stop buttons;
- stop after this level, stop now, two-stage Ctrl-C, and an emergency kill;
- the game started in its own process group.

Record the game and the panel **with the game's sound**. Most screen recorders capture no program audio. The operations reference has a working method per OS. Have the recorder confirm at start that frames and sound are both arriving, and have its stop path run `scripts/check_video.py` on the finished file.

## 6. Run experiments as if everything can fail

Most of the time goes here. Every claim that something is stable or fixed needs repeated, automated trials.

- **`scripts/trials.py` runs N trials.** One passes only if the step succeeds, the game stays alive, its clock keeps moving, and every layer answers afterwards. Anything else is a named failure. One signal gives false passes. Seen: "8 of 8 fine" came from a build whose bridge had died after level 1, because only the game clock was watched.
- **Every terminal state counts:** crash, freeze, message box, dead bridge, stalled launch, timeout.
- **`scripts/watch_run.py` wraps every background run.** It ends on success, on a failure pattern, on exit, on silence or on a timeout, and says which. Wait on it instead of polling.
- **Bisect with variants,** 6 to 8 trials each, and report the counts. Check that a passing variant still does the thing under test.
- **Restore the user's state** after experiments: saves, profiles, settings, the player's notes, whether the game is running. Back up first, and keep a developer profile separate from the player's.
- **Debug the harness with the stand-in model.** Spend paid runs only on questions the real model must answer.

## 7. Log everything

- **`events.jsonl`:** every action with its thought, screen and game clock; every result; reasoning summaries, operator messages, stops and errors.
- **`usage.jsonl`:** one line per request with uncached input, cache read, cache write and output.
- One folder per run, and each kind of error logged once.

The schema is in `references/harness.md`. Logs feed the panel, `scripts/subtitles.py`, `scripts/replay.py` and `scripts/usage_cost.py`. Keep "verified" and "not verified" lists with reasons. If you can't check something yourself (a permission your process lacks), say so and give the user the exact command.

## 8. Prove the cost before the first paid run

Getting the cost right after a bill is too late. Before any paid call, and whether or not anyone mentions cost:

1. **Capture the real request shape for free.** Run the harness against `scripts/capture_api.py serve` (point the SDK's base URL at it) for 20 or more turns, with realistic observations from the game or the stand-in game.
2. **`capture_api.py check`** must report the conversation cached, the history append-only, and nothing changing between requests. Fix every finding.
3. **`capture_api.py estimate --rates ... --per-hour N --hours H`** projects the run from the captured shape, and shows it fully cached and uncached for comparison. Take the run model's current prices from the provider's pricing page, or from the `claude-api` skill if it's installed. Failing both, use the rates in `references/harness.md`, and tell the user their date. Don't swap in another model's rates. Use the requests per hour the game really produces: count them in a dry run's event log, adding the real model's few seconds per turn. Two things multiply the bill, so fix them in the harness and capture again before going on:
   - **Observations:** anything static resent on every look (a map, a legend, rules). Send it once, or only what changed.
   - **Polling:** a look / short-wait cycle. Make waits end on events, or longer.
4. **Show the user the number,** $ per hour and $ for the whole run, with the model and effort. Set the harness's spending cap from it, and get their approval. Suggest a spend limit on the API key's workspace in the Anthropic Console as a backstop that doesn't depend on your code.
5. **Run a short canary first:** 10 to 15 minutes, paid. `scripts/usage_cost.py` on its usage log should show nearly all input read from the cache after the first few requests, and a cost per hour near the estimate. Only then start the long run.

## When the player does something you didn't plan for

Some paths only appear in real play: an unexpected screen, a level exit through a menu you never modeled, a dialog after a loss. Don't pay the model to reproduce it.

1. Find the moment with `scripts/replay.py events.jsonl --list --last 40`.
2. Replay the path through your own client on a developer save.
3. Fix it at the right layer. Then make that whole class of screen safe, and lock the fix in with a trial.
4. Deliver every fix as code, even one that belongs in a file you weren't given (the harness, the bridge). Write it as a drop-in module with its own test, and give the one line that wires it in. A sketch in the notes leaves the user to finish the fix.

The steps are in `references/failures.md`, under "The player did something you didn't plan for".

## Preflight before a long or paid run

- [ ] A full `--dry-run` passes end to end and leaves the player's notes and inbox untouched.
- [ ] `trials.py` has passed N of N on the risky transitions (level exits, restarts, the quit path) with every layer probed.
- [ ] Every screen in the inventory can be read and left, and `quit` works from each.
- [ ] Stop after this level, stop now and Ctrl-C each work, and the game survives a Ctrl-C.
- [ ] A test recording passes `check_video.py`: picture, sound, the right length, and it stopped by itself.
- [ ] Step 8 is done: `capture_api.py check` is clean, the estimate is shown and approved, a spending cap is set, and a canary's `usage_cost.py` report matches the estimate.
- [ ] The game opens the player's own profile, and the machine won't sleep, lock or throttle the game during the run.
- [ ] Every background process has a watchdog, and the user's state was restored after testing.

## Scripts

All are Python 3.9+ with no dependencies, and run on macOS, Linux and Windows. Run them with `--help`; read the source only to change it. When your work tells the user to run one, copy it into their project first (for example into `tools/`), with `_proc.py` beside `trials.py` and `watch_run.py`, which import it. The user doesn't have this skill's folder. Anything you deliver for the user to run (a test, a tool, a script) comes with the exact command to run it, in the notes you hand them.

| Script | What it does |
|---|---|
| `scripts/trials.py` | N trials with alive, progress and per-layer probes, and a restore at the end |
| `scripts/watch_run.py` | Waits on a long run and ends on its first terminal state, whatever it is |
| `scripts/replay.py` | Shows an event log's timeline, and replays actions through your client |
| `scripts/capture_api.py` | A local stand-in for the Messages API; checks captured requests are cacheable, and estimates a run's cost from them |
| `scripts/usage_cost.py` | A run's bill, its cache misses, and a fully-cached estimate (you supply prices) |
| `scripts/check_video.py` | Picture, sound, silence and length of a recording |
| `scripts/subtitles.py` | Thoughts and operator messages as an .srt for a recording |
| `scripts/macos/record_apps.swift` | macOS 15+: records chosen apps' windows with only their sound |
