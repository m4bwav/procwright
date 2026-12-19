# 2026-12-19 quest grammar, 0.28.0

- Added `pcg.py quest` (PR #52, release v0.28.0): Doran and Parberry 2011 quest structures. Motivation -> strategy -> nonterminal actions expanded recursively; rule 0 of every nonterminal is all-atomic and forced at the depth bound, so every leaf is atomic by construction.
- `quest_stats` completability walk: give/exchange need an item held (made by gather, take, exchange, repair, capture), report needs a fact (listen, read, spy, explore, kill, damage, defend, escort, experiment). All 200 seeds pass at depths 0-8.
- Nesting bound is depth + 3 levels, not depth + 1: a `<quest>` can sit at the bound and its strategy's nonterminals then take base rules one level further down.
- Range 200 seeds depth 3: 196 distinct, actions p50 5, max 40; depth 8 max 102. Short quests collide across seeds (few strategies are one atomic action), which is expected.
- Installed copy updated to 0.28.0. Wiki not updated yet.
