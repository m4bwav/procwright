# 2026-12-19 crossword (0.61.0)

- op: build. New `crossword` command in pcg.py: symmetric blocks (runs split to 3..5, all legal split cells tried in seeded order, restart when stuck), then MRV backtracking fill with forward checking from a bundled ~2800-word two-tier list; `crossword_stats` re-checks and scores (fill score, weak words, block share).
- Measured: 9x9 `--range 20`: 20/20, 0 breaks, block share p50 0.35, nodes p50 90; 11x11 `--range 10`: 10/10, nodes p50 ~10k, up to 6 tries; 13x13 fails about half the time with the bundled list.
- Dead ends: picking one random long run and one random split cell got stuck on edge blocks (0/10 patterns at 7x7); trying every legal split cell plus restarts fixed it (10/10). Open 5x5 and max-len 7 never fill: the bundled list has no 6-7 letter words and too few 5-letter words for a dense square.
- Speed: candidate lists scanned per slot per node timed out (>2 min); returning sets (index intersection minus used) and sorting only the chosen slot's candidates made 9x9 0.03 s.
- Eval: trigger-45 with 1.00 (3/3), without 0.00 (0/3), delta +1.00, 538 s, $1.40. Released v0.61.0 (PR #105), installed copy updated.
