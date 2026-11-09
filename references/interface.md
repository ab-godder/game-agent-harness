# The player's interface

What the model sees, what it can do, and the document that tells it so.

## The screen inventory

Before writing observations, list every screen the game can show. For each, record how the daemon detects it, what `look` reports, which buttons exist, and how to leave it. Include the screens that are easy to forget: title, menus, options, loading, cutscenes, tutorials and their prompts, dialogs (confirm, quit, continue a saved game), pause, results and awards, game over, credits. A screen that isn't in the inventory is where the player will get stuck, and where it will leave a level the way you didn't plan.

Treat an unrecognized screen as data, not an error: `{"screen": "unknown", "text": [...], "buttons": [...]}`. Then the player can still read and leave it, and the log shows you what to add.

## Observations

- **Name the screen first,** from the inventory's fixed list.
- **Say what a person would see:** resources, timers, the board or map, units with positions and health where a person could see them, on-screen text, buttons by label, and any open dialog with its title, text and buttons.
- **Make location and progress explicit:** level or area, wave or turn, the game clock. When location was implicit, Claude Plays Pokémon invented transitions that never happened.
- **Use the game's own words** for tutorials, dialogs, item text and encyclopedia pages, rendered the way the game draws them (formatting tags hidden). The game teaches its rules through this text.
- **Hide what a person can't see.** Apply a visibility model for fog, darkness, line of sight and off-screen enemies. Mark partly seen things (for example "dim": what it is, not its health; "faint": only that something is there). Add a `view` field saying what limits sight, and `sounds` for what can be heard but not seen. Calibrate the model against what the user actually sees on screen.
- **Keep it small.** Observations are most of the input on every request. Leave out what never changes (or offer it through its own command), round numbers sensibly, and measure the token count of a busy observation. One real game's busy observation was about 900 tokens.
- **Allow unknown fields.** Tell the player that a field the rules don't describe is still real game data.

## Actions

- **One tool per human action:** for example `move`, `click`, `press "<label>"`, `select <item>`, `place <item> <cell>`, `pause`, `wait`, `quit`. Each turns into the inputs a person would make.
- **Validate, then act.** Check resources, cooldowns, legal targets and open dialogs, and refuse with `{"ok": false, "error": "<plain reason>"}`. A refused action must change nothing, so a retry after a fresh look is always safe.
- **Return the outcome.** `wait` returns a fresh observation. Don't let the model send long blind input sequences: Claude Plays Pokémon lost track of state with too many presses per turn.
- **Waits that end on events** ("wait until a new enemy appears, a wave starts, or 10 s pass") replace polling loops. That cuts requests, and every request re-reads the whole context.
- **Require a `thought` on every command:** one plain line saying what and why. Add a `think` command for talking without acting.
- **Enforce the user's constraints in code:** a pause budget (pauses per attempt, seconds per pause, automatic resume), `quit` only when told, no next level after a stop request. The prompt explains them, and the daemon or harness enforces them.
- **Real-time games:** state the clock rate and what a turn costs in game time. Pause only within the budget. Screens where the game waits (menus, loadout, results) are where long thinking belongs.
- **Detect loops.** When the same command gets the same result K times in a row, add a note to the next result saying so.

## The capability boundary

- Give the model only your custom tools, through the Messages API. A general agent runtime (an SDK or CLI with its own shell, web or file tools) breaks the "nothing else is available" guarantee.
- File tools work only inside the notes folder. Resolve paths, refuse `..` and absolute paths, and cap file size so the player summarizes instead of appending forever.
- Developer commands (jump to a level, raw memory, teleport) are for you, never player tools.
- List deliberate deviations from human-equivalence in the rules, with the reason. For example, "items are collected for you", or "the encyclopedia can be read from anywhere".

## The player's rules document (its system prompt)

Write it to the player, in plain words. Keep it frozen during a run, because changing it throws away the cache. An outline that worked:

1. **What you're playing and how you see and act:** structured data instead of pixels; each command is one human action; what is done for you and what is rationed.
2. **No outside knowledge.** Play from what the game shows. If you notice you're using memorized facts, reason from observation instead.
3. **The goal:** how a typical level is won and lost, and the deeper goal (finish the mode, understand the game).
4. **Not every level is the same game:** win conditions, resources, controls and the map can change. On anything new: read everything, write a theory with how you'd find out it's wrong, and test it cheaply.
5. **Seeing:** an example observation (numbers marked as made up) and what each field means.
6. **Acting:** a table of commands and the human action each stands for, the result format, and "nothing else is available".
7. **Time:** the clock, the pause budget, and where the game waits for you.
8. **Messages from the person running you:** follow instructions, weigh hints as evidence and note where they came from, answer through `think`.
9. **Between levels and stopping:** only the operator ends a run; ending your turn doesn't stop the game; here's what each stop message means.
10. **Notes:** the workspace below, and the method. Measure, then model, then predict before acting. Keep refuted theories. Keep observation separate from inference.
11. **How to work:** look before each decision; after a failure, read the error and look again instead of repeating the command.

## The notes workspace

The notes outlast the player's context: a fresh player continues from them alone. A layout that worked:

| Path | Contents |
|---|---|
| `handoff.md` | Where things stand right now: screen, level, what it's in the middle of, the plan, worries. Short, and overwritten each time. |
| `notation.md` | Its own names and notation, defined. |
| `observations.md` or `data/` | Raw facts with where and when, no interpretation. |
| `experiments.md` | Question, setup, what each outcome would mean (written beforehand), result. |
| `theories/` | One file per subject: model, predictions, evidence for and against, status. |
| `solutions/` | Methods for classes of situations, pointing to the theories behind them. |
| `log.md` | One entry per attempt: what was tried, the result, lessons. |

Optional memory gets underused, so make the key writes mandatory at fixed points: the handoff at every level end, every loadout choice and every change of plan. Writing belongs on screens where the game waits. Keep blank templates apart from the live notes, so starting over is a copy, and dry runs get a fresh copy of their own.
