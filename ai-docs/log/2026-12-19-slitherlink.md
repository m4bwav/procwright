# 2026-12-19 slitherlink (0.59.0)

- op: build. New `slitherlink` command in pcg.py on the shared `search_count`. Region growth keeps outside connected and forbids diagonal 2x2, so the boundary is one loop; clues removed while uniqueness holds; grade easy/medium/hard by propagation-only solve and nodes per cell.
- Measured: 7x7 range 10 all made, 0 breaks, givens p50 17, 4 medium / 6 hard, ~0.6 s each. 10x10 range 5 all made, ~50 s each (nodes near the 20k cap).
- Dead end to know: with only cell/vertex/loop propagation nothing grades easy; pattern rules (3-3, corners, 0) are the follow-up for speed and a technique grade.
- Eval trigger-43: with 1.00 (3/3), without 0.00 (0/3), delta +1.00. Release https://github.com/m4bwav/procwright/releases/tag/v0.59.0 (PR #100).
