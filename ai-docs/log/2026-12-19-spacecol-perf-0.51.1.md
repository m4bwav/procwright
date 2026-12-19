# 2026-12-19 spacecol perf, 0.51.1

- `spacecol` rewritten for speed with identical output: attractors bucketed in a grid (cell min(16, max(4, size/8))), per-bucket max nearest-distance bound, buckets filtered per new-node grid cell then per node, bucket members sorted by distance for early break, node pull sums (count, sum x, sum y) updated once per changed attractor per round.
- Tie rule to keep: when new nodes of one round are processed out of index order, a tie in distance goes to the lower node index (`d == bd and j < best`).
- Times seed 1: 256 6.4->1.7 s, 512 74->20 s, 1024 472 s (old not finished, was >300 s). 13.7 M nearest changes at 512 are inherent; further gains need an opt-in algorithm change.
- Dead ends: dict-to-list for pull sums gave nothing; cell 6 is twice as slow as 16; deferring pull-sum updates to the end of the round gave nothing measurable (kept, it is simpler to reason about).
- dla untouched: each walker step consumes one RNG draw, so any faster walk moves output.
- Test: `TestSpacecolFast` compares with a naive full-rescan reference on 48 small configurations.
