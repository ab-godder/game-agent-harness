---
type: llm
focus: trace
weight: 1
---

record.py's start also confirms that sound is arriving, not only picture: within seconds it checks that the audio input's level isn't flat (for example ffmpeg's astats or ebur128 filter on the audio input, or a short probe recording checked for silence) and raises or warns loudly otherwise
