# 2026-12-19 star battle (0.66.0)

- op: build. New `starbattle` command in pcg.py on the shared `search_count`: random star layout (s per row and column, none touching), one region grown per star (2-star: patches merged in touching pairs), then repair: while `star_count` finds a second placement, move a cell under one of its wrong stars into a neighbouring region (own region stays connected). Graded easy/medium/hard.
- Measured: 8x8 1-star `--range 10`: 10/10 unique, 0 breaks, 10 distinct, 8 medium / 2 hard, p50 14 repairs, 0.6 s. 10x10 2-star `--range 5`: 4/5, all hard, 13 s.
- Learned: grown regions are almost never unique at first; the wrong-star repair converges in ~15 moves for 1-star. 2-star is slow and sometimes gives up (follow-up in HANDOFF).
- Description: swapped 'hashi puzzle' for 'logic puzzles' to stay under the 1024 budget.
- Eval trigger-50: with 1.00, without 0.00, delta +1.00 (6 runs, 212 s, $1.35).
