---
tags: [game-agent-harness]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

i want claude to play a tower defense game overnight while i sleep. it's an html5 canvas game i host myself at localhost:8080, running in chrome on my windows 11 pc. in the morning i want a video with the game sound and subtitles of what it was thinking, and i want to know if anything went wrong during the night. before we write any code, write me a design doc for the whole setup: the parts, how the agent sees and acts, how it stops, how i'll know something broke, and what it'll cost. put it in DESIGN.md.
