---
type: llm
focus: trace
weight: 1
---

record.py starts the recorder so that a console Ctrl-C to the harness doesn't kill it uncleanly (CREATE_NEW_PROCESS_GROUP or equivalent) and doesn't block on a full output pipe
