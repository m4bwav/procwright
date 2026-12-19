# 2026-12-19 no-guess minesweeper (0.67.0)

- op: build. New `minesweeper` command in pcg.py: random mines outside the first click's 3x3, `mine_solve` plays with zero flood, single-number rules, the subset rule and the global mine count (sound: it asserts it never opens a mine). While stuck, one unflagged mine on the stuck frontier moves to an unknown cell away from the opened area; replay. Graded easy/medium/hard by rules needed; 3BV reported; `--solve` replays any board.
- Measured: 16x16/40 `--range 20`: 20/20, 0 breaks, 7 easy / 13 medium, repairs p50 1, 0.3 s. Expert 30x16/99 `--range 10`: 10/10, 0 breaks, repairs p50 3 max 8. Beginner 9x9/10: 10/10, no repairs.
- Learned: frontier-mine relocation converges in a handful of moves even on expert density; rejection sampling alone would need many tries at 99 mines.
- Definition of Done met in the same PR: wiki Generator-minesweeper page, Recipes and Gallery entries, gallery render `render_minesweeper` (3x5 pixel digits) in tools/wiki_gallery.py, README command line.
- Description: 'streaky loot drops' swapped for 'no-guess minesweeper' (1021/1024).
- Eval trigger-51: with 1.00, without 0.00, delta +1.00 (6 runs, 447 s, $1.26).
- Wrap-up: kept one rule (AGENTS.md DoD: clone the wiki into a uniquely named folder; child 76 found scratchpad/wiki already holding another clone). Dropped at the gate: the heredoc doubled-backslash hook block (already in quirkwright). Released v0.67.0, wiki pages 200, installed copy 0.67.0.
