---
runs: 1
max_turns: 6
timeout_seconds: 420
tags: [outcome]
allowed_tools: [Skill, Read, Glob, Grep]
---

Review this code: seed = hash(player_name); rng = random.Random(seed); for chunk in loaded_chunks: chunk.trees = rng.randint(0, 9)
