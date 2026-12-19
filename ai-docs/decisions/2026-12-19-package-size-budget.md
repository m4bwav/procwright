# Package size budget for procwright (2026-12-19)

Measured on origin/main at 0.64.0:

| Item | Size | Budget |
|---|---|---|
| SKILL.md description | 1018 chars | 1024 (loader limit), 6 to spare |
| SKILL.md body (loaded on fire) | 11.7 k chars | 16 k |
| scripts/pcg.py (never loaded whole; grepped) | 527 KB, 11,131 lines, 327 top-level defs | split at 650 KB |
| scripts/planet.py | 137 KB | - |

Decision: no split now. pcg.py is big but agents read it by grep and line
ranges, never whole, so it costs no context. A split today would conflict with
every sibling chain session editing pcg.py in parallel (one long chain is
running). `tests/test_size.py` fails when the description passes 1024, the body
passes 16 k, or pcg.py passes 650 KB; that failure is the split trigger.

The description has 6 chars of headroom: any new trigger phrase must replace one.

Split plan when triggered (run it in a quiet window, no other pcg.py PRs open):
`pcg.py` stays the CLI and re-exports everything (`from pcg_levels import *` etc.)
so `import pcg` and tests keep working; move generators into `pcg_core.py`
(rng, hash, noise, grid utils), `pcg_levels.py` (dungeons, caves, puzzles),
`pcg_text.py` (grammar, markov, verse, conlang, dialogue), `pcg_sim.py`
(life, ecosim, forest, history). Proof: golden outputs of every subcommand
over seeds 1..3 hashed before and after must match byte for byte, plus all tests.
