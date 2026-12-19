# Libraries (checked 2026-12-18; see the survey for confidence)

| Language | Noise | Levels / WFC / text |
|---|---|---|
| Python | opensimplex (MIT), vnoise (MIT), pyfastnoiselite (wraps MIT FastNoiseLite; licence unconfirmed); avoid `noise` (stale, fails to build on new Python) | pcg.py here; numpy for speed |
| JS / TS | simplex-noise 4 (MIT), fastnoise-lite (MIT) | rot.js (BSD-3) dungeons, FOV, paths; tracery-grammar (npm says ISC, upstream Apache-2.0); seeded-random-utilities (MIT) for seeded picks |
| C# / Unity | FastNoiseLite (MIT) | DeBroglie (MIT) WFC with backtracking and constraints; UniverseGenerator (MIT) seeded galaxies; RandomNameGeneratorLibrary names |
| Godot | FastNoiseLite built in | TileMap terrain sets |
| Rust | noise-rs | bracket-lib (roguelike toolkit) |
| Any | OpenSimplex2 reference (CC0) | WaveFunctionCollapse (MIT), MarkovJunior (MIT, unconfirmed) |

Small enough to hand-write in stdlib code: PRNG and coordinate hash, value, Perlin, OpenSimplex2 2D, Worley, fBm, Poisson-disc, CA, walk, BSP, MST, tiled WFC, L-systems, Tracery-lite, Markov names, BFS/A*, Bowyer-Watson.
