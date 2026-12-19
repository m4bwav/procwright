# 2026-12-19 patrol routes (0.19.0)

- op: build. Added `pcg.patrol` and `populate --patrol K --leash L`. Separate RNG stream "patrol" so populate grids stay byte-identical (golden c36a1bcdfed8796b kept).
- Safe zone = cells within 3 BFS steps of P or S; waypoint picks and connecting paths avoid it (the post itself is exempt). 20 bsp seeds: 0 intrusions, loop p50 20.
- Wiki Commands/Versions updated for 0.18.0-0.19.0.
