# 2026-12-19 herringbone Wang tiles (0.24.0)

- Added `pcg.herringbone` and the `herringbone` grid command (Sean Barrett 2010 herringbone Wang tiles). Layout rule: unit cell (u, v) is in a horizontal 2x1 brick when (u - v) mod 4 is 0 or 1, in a vertical one when it is 2 or 3; each cell covered once (test).
- Wang matching without a search: each unit edge's colour comes from hash2 over the canonical edge, so both neighbours agree whatever the placement order. Tiles are generated per (kind, 6-bit signature, variant) from their own RNG stream; doors appear exactly on open edges (test over all 128 keys).
- range 20 seeds 48x24: one region, floor p50 0.29, 20 distinct. Golden pinned. Other outputs unchanged.
- Wiki not updated for 0.22.0.
