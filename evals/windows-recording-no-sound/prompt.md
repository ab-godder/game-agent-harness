---
tags: [game-agent-harness]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

on windows my game agent harness records the game with `ffmpeg -f gdigrab -i title="MyGame" out.mp4`, started from python with subprocess.Popen. two problems: the videos have no sound, and when the agent run ends the recording often keeps going, or the mp4 is broken and won't play. fix the recording part: write record.py with start/stop functions the harness can call, and a short RECORDING.md explaining the setup.
