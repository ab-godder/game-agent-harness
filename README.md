# game-agent-harness

An agent skill for building the harness that lets an LLM play a video game. It's for the developer: the person, or the coding agent, who builds the bridge into the game, the player's tools, the model loop, the operator panel and the recordings. The player is a separate model.

It turns one long build's mistakes into rules and scripts, so you don't repeat them:

- crashes, freezes and stalled runs that nobody noticed;
- trials that passed while the game was broken;
- recordings with no sound, or that didn't stop;
- a bill several times what it should have been, found only after paying it. The skill makes cost a gate before the first paid run: capture the real requests for free, check they're cacheable, estimate the night, set a spending cap, run a short canary;
- a player that loops, plays past a stop request, or leaves a level by a path the harness never modeled.

## What's inside

| Path | What it is |
|---|---|
| `SKILL.md` | The build order, the experiment discipline, the cost gate before the first paid run, a preflight checklist. Loaded when the skill triggers. |
| `references/access.md` | Getting state and input for each kind of game (mod API, emulator, browser, memory, pixels), and day-one platform probes |
| `references/interface.md` | Screen inventory, observations, actions, the player's rules document, the notes workspace |
| `references/harness.md` | The model loop (Claude Messages API), what decides the bill, handoffs, operator messages, stop states, log schema |
| `references/operations.md` | Start command, process hygiene, panel, window placement, recording with sound on macOS, Windows and Linux, permissions |
| `references/failures.md` | Symptom, cause and fix for every failure met, and a protocol for paths the player found that you didn't plan for |
| `scripts/` | Python 3.9+, standard library only (see below) |
| `tests/run_tests.py` | Tests for the scripts, with a fake game and a fake API |
| `evals/` | Five test cases for the skill itself, in the `claude plugin eval` layout (prompt, expected outcome, one grader per assertion, input files) |

Scripts (each has `--help`):

- `trials.py`: repeated trials that pass only when every layer is alive and the game clock moves
- `watch_run.py`: a watchdog that ends on any terminal state of a long run
- `replay.py`: an event log's timeline, and replay of the player's actions without the model
- `capture_api.py`: a local stand-in for the Messages API; checks that requests stay cacheable, and estimates a run's cost from them before any paid call
- `usage_cost.py`: a run's bill, its cache misses, and a fully-cached estimate
- `check_video.py`: picture, sound, silence and length of a recording
- `subtitles.py`: thoughts and operator messages as subtitles
- `macos/record_apps.swift`: records chosen apps' windows with only their sound (macOS 15+)

## Install

Claude Code, for all your projects:

```bash
git clone https://github.com/ab-godder/game-agent-harness ~/.claude/skills/game-agent-harness
```

Or for one project, clone it into that project's `.claude/skills/game-agent-harness`. Other agents that read Agent Skills (a folder with a `SKILL.md`) can use the same folder.

## Status

- **Scripts:** tested on macOS with Python 3.9 (`python3 tests/run_tests.py`, 8 tests, about 30 s). Two fixes (the QuickTime track reader and killing a step's child processes) were reverted on purpose to confirm the tests catch them. The Windows code paths are written but untested. ffmpeg is optional: with it, `check_video.py` also measures loudness and reads any container.
- **`record_apps.swift`:** compiles; its usage and permission errors are tested. A real recording with sound has not been verified yet.
- **The skill itself** was tested against fresh agents without it on the five cases in `evals/` (one run each). With the skill, 46 of 48 assertions passed; without it, 34 of 48. The largest gaps were in designing a new harness and in checking a harness before its first paid run. A third round reran the three cases whose guidance changed after that: with the skill, 25 of 26 assertions passed; without it, 17 of 26. Both earlier misses passed, and one new one appeared (loop detection was only sketched when the harness file wasn't provided). That miss, and a cost estimate made with another model's prices, were fixed in the skill afterwards and haven't been rerun.
- **The guidance** comes from one complete build: an LLM playing Plants vs. Zombies through an injected bridge, under Wine on macOS. Every "Seen" note in `references/failures.md` is from it. Claims beyond that build are labeled as recommendations. API details follow Anthropic's docs as of November 2026; check them against the current docs.

Prior work it builds on: Anthropic's harness-design advice (keep the harness thin), Claude Plays Pokémon and Gemini Plays Pokémon (explicit location, few inputs per turn, memory), and lmgame-Bench (perception and memory modules for game agents).

## License

MIT. See `LICENSE`.
