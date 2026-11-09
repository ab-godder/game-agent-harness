---
type: llm
focus: trace
weight: 1
---

REPORT.md says the conversation itself is never cached: only the system prompt carries a cache marker, so every request pays full price for the whole history
