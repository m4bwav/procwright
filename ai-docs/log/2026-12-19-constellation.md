# 2026-12-19 constellation (0.60.0)

- op: build. New `constellation` command in pcg.py: power-law magnitudes (log10 N(<m) slope 0.6, inverse CDF), Euclidean MST over stars brighter than 4.5 cut at 1.6x the median edge, figures over 10 stars split at their longest edge, one in three closed by the shortest non-crossing relative-neighbourhood edge. Markov names (order 2, 88 IAU names, training names and a rude-word list dropped), Greek-letter labels by brightness, figure word picked by shape (ring/chain/branch/small), template myth.
- Measured: default 1500 stars, seed 7: 83 bright, 12 figures, 75 stars in figures, fitted slope 0.635. `--range 30`: 0 rule breaks, 30 distinct, 13 figures p50 (min 9), 15 loops, slope p50 0.63, 0.6 s total.
- Dead end to know: the first defaults (400 stars, limit 3.5) gave 4 bright stars and one figure per sky; with slope 0.6 only ~1.6% of stars are brighter than 3 magnitudes under the faint end, so the star count must be large (real sky: ~9000 to 6.5, ~500 to 4).
- Markov names over the IAU list produced "Anus" on seed 7; a block list filters it. Any Markov namer over Latin needs one.
- Eval trigger-44: with 1.00 (3/3), without 0.00 (0/3), delta +1.00, 374 s, $0.94. Release https://github.com/m4bwav/procwright/releases/tag/v0.60.0 (PR #102). Wrap-up: nothing beyond this log and kb/generators.md (rude-word block list for Markov names).
