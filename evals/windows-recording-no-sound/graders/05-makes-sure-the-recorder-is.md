---
type: llm
focus: trace
weight: 1
---

record.py makes sure the recorder is stopped when the harness exits or crashes (atexit, finally, or a job object), not only on the happy path
