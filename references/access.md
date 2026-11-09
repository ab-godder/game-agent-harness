# Access: getting state out and input in

## Pick the access path

Take the most direct, stable path the game offers. Each step down this list costs more reliability and more work.

| Kind of game | State | Input | Starting points |
|---|---|---|---|
| Has a mod or scripting API | The API | The API, or the game's own input events | Minecraft (Mineflayer, Fabric/Forge mods), Factorio (Lua mods, RCON), Stardew Valley (SMAPI), Unity games (BepInEx, MelonLoader plugins) |
| Runs in an emulator | Emulated memory, through the emulator's scripting | Emulated controller | BizHawk (Lua), mGBA (scripting), PyBoy (Game Boy, Python), stable-retro |
| Runs in a browser | DOM and page JavaScript; hooks into canvas games | Real input events through the browser automation | Playwright, Chrome DevTools Protocol |
| Text or interactive fiction | The text itself, plus interpreter state | Typed commands | Jericho, Frotz-based interpreters |
| Native PC game, no mod support | Memory reading with a community memory map, a decompilation or your own dumps; or an injected DLL | Window messages or OS input, or the game's own handlers from inside | Community trainers and TAS tools, decompilation projects |
| Nothing else works | Screenshots | OS-level mouse and keyboard | Last resort: costly in tokens and fragile; see below |

Search for the community's work first: memory maps, decompilations, speedrun and TAS tools. A game with a speedrun or modding scene usually has its structures documented already.

## Rules that hold for every path

- **Read state from the game's structures, then filter it to what a person sees.** Exact data beats inferring from pixels, and the filter keeps play fair (references/interface.md).
- **Send input along the path a person's input takes,** or through the game's own handlers. Then hovers, cooldowns and refusals still apply. Internal shortcuts skip the rules the player is supposed to face.
- **Take names, numbers and text from the game:** its data tables, its string files. Never use your own memory of the game, which is unreliable and is the outside knowledge the player isn't supposed to have.
- **Put a time limit on every call** into the game and on every outside tool, and make each request's reply unmistakably its own (an id, or a fresh connection after any timeout).
- **Guard one-time operations** (inject, attach, hook) with a check, because doing one twice often kills the game.
- **Never write game memory or code while the game runs it.** Suspend its threads around the write, or do it at a safe point such as a frame hook.
- **Edit configs and saves only with the game closed,** and only after its helper processes have exited too. Read them back to confirm.
- **When a framework's lifecycle fights you, own the thin layer you need.** Keep its stateless helpers (memory accessors, game-function calls) and replace the part that manages state. A long bisection inside someone else's lifecycle code is usually the expensive path.

## Probe the platform on day one

Run each of these and write the result down with its evidence. Each one was a separate multi-hour surprise somewhere.

- [ ] **Launch reliability:** about 10 launches, with each failure kind counted.
- [ ] **Focus:** does it keep running and rendering in the background? Many games pause on focus loss, and the user will use other windows while the agent plays.
- [ ] **Window states:** partly off screen, minimized, dragged, another window on top.
- [ ] **What kills it:** a second attach or inject, a debugger, sleep and wake.
- [ ] **Frame rate on every screen** with your hooks attached.
- [ ] **Config and save timing:** when it reads them and when it writes them.
- [ ] **Sound:** which process plays it and which device. A recorder needs to know.
- [ ] **Exits:** can every screen be left, including through the window's close request?

## Compatibility layers (Wine, Proton, CrossOver)

These add their own failure modes: flaky startup, renderer choice (OpenGL, Vulkan, GDI each behave differently), window-region quirks, and focus handling. They also add a trick. Windows APIs called from a helper running inside the same prefix (moving the window with SetWindowPos, for example) need no host permissions. Keep a note of the exact layer version, since behaviour changes between releases.

## When only pixels will do

- Crop to the play area and downscale to the smallest size that still reads. Image tokens grow with pixel count.
- Do the parts code can do in code: OCR for numbers, template matching for known sprites, and a coordinate grid overlay so actions name cells instead of guessed pixels.
- Still detect the screen kind in code, and refuse actions that make no sense on that screen.
- Check click coordinates against the window's real position and scale (Retina and HiDPI scaling breaks naive pixel math).
