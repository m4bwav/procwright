# Libraries (checked 2026-12-18; see the survey for confidence)

| Language | Noise | Levels / WFC / text |
|---|---|---|
| Python | opensimplex (MIT), vnoise (MIT), pyfastnoiselite (MIT per its PyPI classifier; 0.0.7, wraps MIT FastNoiseLite); avoid `noise` (stale, fails to build on new Python) | pcg.py here; numpy for speed |
| JS / TS | simplex-noise 4 (MIT), fastnoise-lite (MIT) | rot.js (BSD-3) dungeons, FOV, paths; tracery-grammar (npm package ISC, 2.8.4, last published 2024; the original galaxykate/tracery repo is Apache-2.0); seeded-random-utilities (MIT) for seeded picks |
| C# / Unity | FastNoiseLite (MIT) | DeBroglie (MIT) WFC with backtracking and constraints; UniverseGenerator (MIT) seeded galaxies; RandomNameGeneratorLibrary names |
| Godot | FastNoiseLite built in | TileMap terrain sets |
| Rust | noise-rs | bracket-lib (roguelike toolkit) |
| Any | OpenSimplex2 reference (CC0) | WaveFunctionCollapse (MIT), MarkovJunior (MIT, confirmed 2026-12-18) |

Small enough to hand-write in stdlib code: PRNG and coordinate hash, value, Perlin, OpenSimplex2 2D, Worley, fBm, Poisson-disc, CA, walk, BSP, MST, tiled WFC, L-systems, Tracery-lite, Markov names, BFS/A*, Bowyer-Watson.

Licences and activity checked 2026-12-18 (GitHub API, PyPI, npm): FastNoiseLite MIT, last push 2026-10; WaveFunctionCollapse MIT (LICENSE file; GitHub shows NOASSERTION), last push 2026-10; MarkovJunior MIT, last push 2026-03; pyfastnoiselite MIT, last push 2025-12; galaxykate/tracery Apache-2.0, last push 2024-11.
