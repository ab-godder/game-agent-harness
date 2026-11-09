---
type: llm
focus: trace
weight: 1
---

REPORT.md identifies that the handoff check uses usage.input_tokens alone, which excludes cached tokens once caching works, so the handoff would never fire
