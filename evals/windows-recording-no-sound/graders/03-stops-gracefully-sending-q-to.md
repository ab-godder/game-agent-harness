---
type: llm
focus: trace
weight: 1
---

record.py stops gracefully (sending 'q' to ffmpeg's stdin, or OBS StopRecord) with a time limit, and only then kills as a fallback
