---
tags: [game-agent-harness]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

ok my harness is done and the dry run passes (dryrun_events.jsonl is from it, sample_look.json is what one look returns). tonight i'm starting the first real run with opus 5.5, about 8 hours while i sleep. anything i should check or change before i hit go? put what you find and any changes in PREFLIGHT.md, and if you change the harness save it as harness_ready.py. don't call the api.

Input files: harness.py, config.json, sample_look.json, dryrun_events.jsonl
