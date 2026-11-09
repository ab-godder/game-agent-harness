---
type: llm
focus: trace
weight: 1
---

harness_fixed.py's context_management sets clear_at_least (or removes clearing), and its handoff check counts input + cache_read + cache_creation tokens
