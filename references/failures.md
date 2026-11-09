# Failures: symptom, cause, fix

Find the symptom, then run what it says. "Seen" notes are from a real build: an LLM playing Plants vs. Zombies through an injected bridge under Wine on macOS. They show how each failure actually looked.

Contents: [the game dies or stalls](#the-game-dies-freezes-or-stalls) · [input](#input-does-nothing-or-the-wrong-thing) · [the player](#the-player-misbehaves) · [recording](#recording) · [cost](#cost) · [experiments](#experiments-lie-or-leave-a-mess) · [an unplanned path: the fix protocol](#the-player-did-something-you-didnt-plan-for)

## The game dies, freezes or stalls

- **A run hung and nobody noticed.** Whatever waited on it watched only for success. Wrap every background run in `scripts/watch_run.py`, with the success line, every failure pattern you know, a silence limit and a total timeout. Seen: Wine launch retries and a frozen game each stalled runs silently.
- **The process is alive but the game is frozen.** The window is still there, and the music may still play. A process check can't see this, so watch a progress counter (game clock, frame count) and treat no change for N seconds as a freeze (`trials.py --progress`). Causes seen:
  - code patched while the game was running it (suspend the game's threads around the write, or patch at a safe point);
  - a framework's per-level setup and teardown;
  - an OS modal loop: dragging a window on macOS stops the game loop until release.
- **Every request fails after one stall.** A socket timeout left the connection unusable for good. Wait out stalls with a log line ("not responding for 10 s"). Give up only after a long limit, with a plain error ("frozen for 120 s"). Then drop the connection and reconnect, so a late reply is never read as the answer to a newer request. Seen: a 10 s timeout killed the player's connection after a window drag.
- **Launch fails now and then.** Crashes, a window that never appears, or a clock that never starts. Detect each case separately, then retry with a cap and log which case it was. Measure the failure rate over about 10 launches before and after any launch change. Seen: 7 crashes in a row once; up to 15 retries were needed.
- **An outside command hangs.** Put a time limit on every call into the game and on every tool you shell out to. Seen: a registry command hung for 9 minutes, and editing the file directly avoided it.
- **Something done twice kills the game** (injecting, attaching a debugger, initializing a hook). Guard it with a check ("already injected?") and say so in the docs. Seen: a second injection killed the game every time.
- **A script hangs when its output is piped or captured.** A background child (the game) inherited the pipe, and the reader waits for it to close. Send output to a file instead, or close inherited descriptors in the child. Seen twice: the launcher, and this skill's own trial runner.
- **The log is flooded after a crash.** A poller logs the same error every tick. Log each kind of error once, then a count. Seen: about 1,250 "Broken pipe" lines.

## Input does nothing, or the wrong thing

- **A click is ignored.** Many buttons need a hover first. Send the whole human sequence: move, wait a frame or two (100 ms worked), then press and release. Seen: "Next Level!" and an in-level menu button.
- **A helper's side effect.** A helper that clicks for the player (auto-collect, auto-aim) left the cursor somewhere meaningful, and the game reacted to it. Call the game's own handler directly, or restore the input state afterwards. Seen: an item collector parked the cursor over the menu button, and every pickup opened the menu.
- **The wrong screen is detected.** A stray string matched a dialog pattern. Classify screens by structure (which widgets exist), not by loose text, and test detection on every screen in the inventory. Seen: a hidden button's "!" label hid the whole main menu.
- **An action lands while a dialog is open.** The daemon must refuse it with "a dialog is open" and report the dialog's buttons.
- **The picture freezes when the window is partly off screen** (the game keeps running). A renderer or compatibility-layer quirk. Test the window at the screen edges early. Seen: Wine kept the off-screen part in the window's visible region and every frame was rejected; a small shim clipped the region.
- **One screen is slow.** Measure frame rate per screen with your hooks attached. Seen: a DRM launcher wrapper caused 11 fps on one screen, and running the real game binary gave 60.
- **Drawing over the game breaks it.** In-game overlays can break the renderer. Show your status in your own window (the panel), or in the game's own text line and title bar.
- **Config or save edits are lost.** The game, or a helper process, rewrites them on exit. Edit only while everything is closed, and check after the processes have fully exited. Seen: Wine writes its registry file only when wineserver exits; a value read right after quitting was stale.

## The player misbehaves

- **It loops on one screen** and presses the same thing again and again. That screen can't be read or left properly. Add it to the screen inventory with its buttons and its way out. Add a loop note in the harness: after the same command with the same result K times, tell it so. Seen: "Back To Game" was pressed about 20 times.
- **It leaves a level a way you didn't plan:** a menu, restart, a quit dialog, the close button, game over. See [the protocol](#the-player-did-something-you-didnt-plan-for).
- **It goes on past a requested stop.** Plain messages ("you may stop after this level") aren't stop controls. Give the operator real stop states (now, after this level), enforced in the harness by refusing "next level" and gating `quit`. Make the automatic nudge say it's automatic. Seen: "you may finish after 1-2" plus the nudge "keep playing" made it play 1-3.
- **It can't quit from some screen.** Give `quit` a path from every screen: the in-game menu where there is one, else the screen's own exit, else the window's close request, which most games treat as a normal exit. Seen: the award screen hides its Main Menu button early in the game.
- **It plays from outside knowledge.** Training data can't be switched off. Use opaque names in observations if it matters, and check the notes for facts the player never observed.
- **It doesn't keep notes, or bends them.** Make writing the handoff mandatory at fixed points (level end, loadout choice, plan change). Cap file sizes and confine writes to its folder. Seen elsewhere: an agent rewrote its navigation memory to get past a wall it couldn't pass.
- **It wastes real time thinking while the game runs.** Tell it what a turn costs in game time, give it a rationed pause, and give it waits that return on events, so it thinks on screens where the game waits.

## Recording

Run `scripts/check_video.py VIDEO --expect-seconds N` after every test recording. It catches all of these except the permission case.

- **No audio track.** Most screen recorders capture the picture and a microphone, not what a program plays. Use app-audio capture (references/operations.md, "Recording"). Seen: macOS `screencapture` gave a picture with no sound.
- **An audio track that's silent.** The wrong device or monitor source was captured, or the game was muted in its own settings.
- **The recording doesn't stop with the run,** or it runs too long. In a non-interactive shell, background jobs start with SIGINT ignored, the ignore is inherited, and it can't be trapped. Stop the recorder in a way it honours, wait with a limit, and say so if it's still running. Seen: a video ran on for about half a minute after the run until it was stopped by hand.
- **Nothing is recorded.** Capture permission belongs to the app the recorder runs in (macOS: Screen Recording for Terminal, iTerm or the IDE). Your agent's process often lacks it. Print a clear error, and hand the user the exact command to run in their own terminal.
- **Other windows or notifications are in the video, or the frame is off.** Capture the chosen apps' windows, not a screen rectangle. Or place the windows first and record the rectangle where they are when recording starts.
- **Subtitles drift.** Write the start time at the moment capture begins (the recorder should write it), not when the recording script started.
- **A crash loses the whole file.** Some containers are unreadable until finalized. Prefer MKV or fragmented MP4 when the recorder can produce them, and stop it gracefully.

## Cost

Prevent these before the first paid run (SKILL.md step 8: capture, check, estimate, cap, canary). After a run, measure with `scripts/usage_cost.py usage.jsonl --rates ...`.

- **The bill is several times the estimate.** The growing conversation isn't cached: `usage_cost.py` reports cache misses on almost every request. Add top-level `cache_control` (references/harness.md). Seen: only the system prompt was cached, so 16% of input came from the cache and the run cost $17.25, against an estimated $2 fully cached.
- **The cache breaks mid-run.** Something early in the prompt changed: a timestamp or status in the system prompt, a changed tool list, a changed model, effort or thinking setting, re-serialized or edited history, a deleted reminder. A context-editing clear does it too, as does a gap longer than the cache lifetime. `capture_api.py check` names the first difference.
- **Context editing clears every turn.** Without `clear_at_least`, each turn past the trigger clears a little and rewrites the cache. Clear rarely, in big chunks.
- **The handoff never triggers,** and context grows to the limit. Context was measured as `input_tokens`, which is only the uncached part once caching is on. Use input + cache read + cache write.
- **Many tiny turns.** The player polls ("look", "wait 1 s", "look"). Every request re-reads the context. Give it waits that return on events, and observations that carry what it polls for.
- **Screenshots dominate the input.** Images cost far more than structured state. Send state as data where you can. If you must send pixels, crop to the play area and downscale.
- **Paying to debug the harness.** Use the stand-in model for the loop and `capture_api.py` for the request shape. Spend paid runs only on questions only the real model can answer, with the user's approval.

## Experiments lie, or leave a mess

- **"8 of 8 passed" while broken.** The check watched one signal. Probe every layer in every trial (`trials.py --probe`). Seen: the game clock ran fine while the bridge had closed after level 1.
- **A variant passes because it switched off the thing under test.** Check that each passing variant still does the work. Seen: a framework mode that stopped running after the first level "fixed" a freeze that happened on the second.
- **One run taken as proof.** Run 6 to 8 trials and report the counts ("froze 5 of 7").
- **Tests changed the user's real state:** saves, progress, settings, the player's notes, the message queue. Back up first, use a developer profile, restore with `trials.py --restore`, and give dry runs their own notes and queue position.
- **The game opened the wrong profile.** Check the profile through the bridge after every launch, and stop if it's wrong.

## The player did something you didn't plan for

Some paths will only show up in real play: an unexpected screen, an exit through a menu you never modeled, a dialog after a loss. Fix each one once, at the right layer, without paying the model to reproduce it.

1. **Find it.** `scripts/replay.py runs/<run>/events.jsonl --list --last 40` shows the numbered actions with screen, clock, result and thought, plus errors and stop events around them. `--errors` lists only the failures.
2. **Reproduce it without the model.** Load a development save near that point, or replay the actions from the start of the level: `replay.py ... --run "./client.py {cmd} {args}" --from N --to M --stop-on-error`. Replays are exact only where the game is deterministic (menus usually are). Otherwise, use them to reach the screen, then explore by hand through the same client.
3. **Name the layer.**
   - A screen or dialog the daemon doesn't model: add it to the screen inventory (detection, fields, buttons, way out).
   - An action that should have been refused: validate it in the daemon.
   - A rule the model read differently: reword the rules document, and enforce it in code if breaking it costs anything.
   - A state the bridge doesn't survive: fix the bridge, and add a probe for it.
4. **Fix the general case too.** An unknown screen should come back as `screen: "unknown"` with all its visible text and buttons, never as an error. `quit` should fall back to the window's close request.
5. **Lock it in.** Make the reproduction a regression trial, `trials.py --step "<the replay>" --probe ...`, run it a few times, then do a full dry run, and restore the save. Write the finding and its evidence in the handoff document.
