# Procedural generation survey for procwright (2026-12-18)

Research for a new public agent-skill plugin, **procwright**: procedural content generation (PCG) for games and art.

Confidence key:
- **V**: checked at the primary source today (2026-12-18).
- **H**: canonical, well-established fact taken from the named primary source. The URL is stable but the page was not refetched in this pass.
- **M**: likely correct; recheck before it goes into a skill as a hard rule.

Every row has "checked 2026-12-18" unless it says otherwise. The next refresh should turn the H/M rows that matter into V, starting with the licence rows.

## 0. Already known (carried in)

| # | Claim | Source | Conf |
|---|---|---|---|
| F1 | The skills.sh `procedural-gen` skill (gamedev-skills/awesome-gamedev-agent-skills) has about 28K installs and is Apache-2.0. It covers seeded RNG, dungeons, WFC, noise, loot and reachability checks. No evals were seen. procwright has to go deeper: technique canon, determinism tests, expressive range, contact sheets and scripts. | https://skills.sh (gamedev-skills/awesome-gamedev-agent-skills) | V (earlier pass) |
| F2 | Two related skills exist: godot-procedural-generation (thedivergentai) and alphaonedev procedural-generation. No procgen MCP server was found. | GitHub search | V (earlier pass) |
| F3 | The PCG Benchmark (Khalifa et al., FDG 2025) has 12 problems scored on quality, diversity and controllability. | https://arxiv.org/abs/2503.21474 | V (earlier pass) |
| F4 | One line of work has LLMs write the generators themselves. Another has LLM agents set the parameters of existing procgen tools. | https://arxiv.org/abs/2412.04057 , https://arxiv.org/abs/2512.10501 | V (earlier pass) |
| F5 | FastNoiseLite is MIT. The 3D simplex patent (US 6,867,776) expired in January 2022. | https://github.com/Auburn/FastNoiseLite | V (earlier pass) |

## 1. Technique canon, and the gotchas agents get wrong

### 1.1 Randomness and determinism
| Claim | Source | Conf |
|---|---|---|
| Never use a global or unseeded RNG (`Math.random`, the module-level `random` in Python, `UnityEngine.Random` shared state). Pass an explicit RNG object, and give each subsystem its own stream (terrain, loot, names) so that adding a call in one place does not reshuffle everything downstream. | Common practice; Red Blob Games https://www.redblobgames.com/ ; PCG book ch.1 https://www.pcgbook.com/ | H |
| For infinite or chunked worlds, derive values by **hashing coordinates with the seed**, as in `hash(seed, cx, cy)`, rather than walking a sequential RNG. Chunks then come out the same whatever order they are generated in. Good hashes include SquirrelNoise5 (Squirrel Eiserloh, GDC 2017, "Noise-Based RNG"), xxHash and PCG-hash. Avoid `hash()` in Python, which is salted per process for str (PYTHONHASHSEED), and C# `GetHashCode`, which is randomised per process for strings in .NET Core. | GDC Vault "Math for Game Programmers: Noise-Based RNG" https://www.gdcvault.com/play/1024365/ ; Python docs https://docs.python.org/3/reference/datamodel.html#object.__hash__ | H |
| PRNG choice: PCG family (O'Neill, https://www.pcg-random.org/), xoshiro/xoroshiro (https://prng.di.unimi.it/) or splitmix64 for seeding. Python's `random.Random(seed)` is Mersenne Twister, and it is reproducible across platforms for the same Python version when seeded with an int. Seeding with str/bytes changed in 3.9+ semantics, so seed with ints. `random.Random` also does not promise a stable sequence across versions for methods such as `randrange` and `choice`. Python docs: only `random()` is guaranteed reproducible. | https://docs.python.org/3/library/random.html#notes-on-reproducibility | H |
| Float determinism across platforms is not guaranteed. FMA contraction, x87 compared with SSE, `-ffast-math`, transcendental functions (`sin`, `exp`) that differ between libm builds, and GPU shaders all diverge. For lockstep or shared seeds, use integer or fixed-point maths in the generation path. Otherwise, quantise outputs before hashing them in tests. | Gaffer On Games "Floating Point Determinism" https://gafferongames.com/post/floating_point_determinism/ | H |
| Iterating a `dict` or `set`: str/object sets in Python iterate in a hash-dependent order. Sort before you consume randomness over them. The same applies to C# `HashSet` and JS object key order with numeric-like keys. | Python docs | H |

### 1.2 Noise
| Claim | Source | Conf |
|---|---|---|
| Classic Perlin gradient noise is 0 at integer lattice points and shows axis-aligned and diagonal artefacts. Its range is not [-1,1] exactly (about ±0.7 in 2D for the improved version). Normalise empirically, or use a known bound. Do not assume the range. | Perlin 2002 "Improving Noise" https://mrl.cs.nyu.edu/~perlin/paper445.pdf ; Red Blob Games terrain-from-noise https://www.redblobgames.com/maps/terrain-from-noise/ | H |
| OpenSimplex2 (KdotJPG) is **CC0-1.0**, with some files Unlicense. It is the safe, patent-free simplex-style noise. | https://github.com/KdotJPG/OpenSimplex2 | V |
| Value noise is cheap and blocky. Worley/cellular noise (Worley 1996) gives F1, F2 and F2−F1 for cells, cracks and stones. | Worley SIGGRAPH 1996 https://dl.acm.org/doi/10.1145/237170.237267 | H |
| fBm sums octaves: frequency *= lacunarity (about 2.0), amplitude *= gain (about 0.5). Divide by the sum of amplitudes to keep the range. With gain at 0.5, H≈1. Ridged = 1−|n|, squared and weighted by the previous octave. Billow = |n|. | Inigo Quilez "fBm" https://iquilezles.org/articles/fbm/ | H |
| Domain warping: f(p + fbm(p + fbm(p))). It gives the organic swirls. The offsets must be decorrelated, which is why IQ uses constant vectors such as (5.2,1.3). | https://iquilezles.org/articles/warp/ | H |
| Redistribution: elevation = pow(e, exponent) flattens valleys. Map elevation and moisture to biomes with a Whittaker-style table. Islands come from mixing with a distance-from-centre shaping function. | https://www.redblobgames.com/maps/terrain-from-noise/ | H |

### 1.3 Constraint and grammar methods
| Claim | Source | Conf |
|---|---|---|
| WFC (Gumin 2016, **MIT**). The *overlapping* model learns NxN patterns from a sample bitmap. The *simple tiled* model uses explicit tile adjacencies. It observes the minimum-entropy cell (Shannon entropy with a small random noise tiebreak), collapses that cell, and propagates by arc consistency. The original restarts on contradiction and does not backtrack. | https://github.com/mxgmn/WaveFunctionCollapse ; LICENSE checked | V |
| Model synthesis (Merrell 2007/2009) came before WFC. It contributes "modify in blocks", which re-solves sub-regions and avoids global contradictions on large maps. Merrell's 2021 comparison paper relates the two. | https://paulmerrell.org/model-synthesis/ ; Merrell 2021 "Comparing Model Synthesis and Wave Function Collapse" | H |
| Boris the Brave's DeBroglie (C#, MIT) adds backtracking and global constraints: path/connectivity, count, border, symmetry and mirror. Use it, or its ideas, whenever reachability must hold. A lot of the useful WFC writing is at boristhebrave.com ("WFC explained", "WFC tips and tricks", "Constraint-based tile generators"). | https://github.com/BorisTheBrave/DeBroglie ; https://www.boristhebrave.com/ | H |
| WFC research has continued: arXiv 2509.09919 (2025) and CEUR-WS Vol-4090 paper 11 include WFC variants and evaluation. | https://arxiv.org/html/2509.09919v2 ; https://ceur-ws.org/Vol-4090/paper11.pdf | M |
| MarkovJunior (Gumin) is a probabilistic language of rewrite rules applied on grids, with Markov/sequence nodes plus constraint propagation and inference. It is good for dungeons, mazes and buildings from tiny rule files. Licence: MIT (aggregator; confirm the LICENSE file). | https://github.com/mxgmn/MarkovJunior | M |
| L-systems: deterministic, stochastic (rule probabilities) and parametric (conditions on parameters). Turtle interpretation uses brackets for branching. Space colonisation (Runions et al. 2007) grows trees toward attractor points and gives more natural crowns than L-systems. | Prusinkiewicz & Lindenmayer, *The Algorithmic Beauty of Plants* http://algorithmicbotany.org/papers/#abop ; Runions 2007 http://algorithmicbotany.org/papers/colonization.egwnp2007.html | H |
| CGA shape grammars (Müller et al. SIGGRAPH 2006): split, repeat and component-split rules on building mass models. They are the basis of CityEngine. | https://dl.acm.org/doi/10.1145/1141911.1141931 | H |
| Dormans: mission graphs (the order of locks, keys and goals) are generated by graph grammars and then turned into space by shape grammars. This is the lock-and-key structure behind Zelda-like dungeons. Keys must be placed before their locks in a topological order of the mission graph. | Dormans 2010 "Adventures in Level Design" PCG workshop; PCG book ch.5 https://www.pcgbook.com/ | H |
| Tracery (Kate Compton) is a JSON text grammar with `#symbol#`, modifiers and push/pop actions. Upstream is Apache-2.0. The npm `tracery-grammar` package.json says ISC, so check the licence before vendoring. | https://github.com/galaxykate/tracery | V/M |
| Markov chains for names and text: order 2–3 over characters. Seed several starting n-grams, filter outputs that copy the training words, and cap length. | Common practice | H |

### 1.4 Dungeons, caves and placement
| Claim | Source | Conf |
|---|---|---|
| BSP dungeons split the space recursively and put a room in each leaf. Corridors join sibling leaves, so the result is always connected. Rooms-and-corridors uses random placement with overlap rejection, then connects the rooms with an MST plus a few extra edges for loops (e.g. a Delaunay graph, then MST, then about 15% of the edges added back, as in TinyKeep). | RogueBasin https://www.roguebasin.com/ ; PCG book ch.3 | H |
| Cellular automata caves: fill about 45%, then 4–5 iterations of "wall if ≥5 of the 8 neighbours are walls" (the 4-5 rule). Then **flood fill and keep the largest region, or connect the regions**. Agents skip this step, and that produces disconnected caves. | Johnson, Yannakakis, Togelius 2010 "Cellular automata for real-time generation of infinite cave levels"; RogueBasin CA article | H |
| Drunkard walk (random walk carving): set a floor-percentage target and a max steps limit. Bias the walk for corridors. | RogueBasin | H |
| Poisson-disc sampling (Bridson 2007) works in O(n) with a background grid of cell r/√2 and k≈30 attempts. Use it for natural placement of trees and loot instead of uniform random, which clumps. | Bridson SIGGRAPH 2007 sketch https://www.cs.ubc.ca/~rbridson/docs/bridson-siggraph07-poissondisk.pdf | H |
| Voronoi, Delaunay and Lloyd relaxation: 1–2 Lloyd iterations even out polygon sizes. Red Blob's polygon map generation uses Voronoi cells, elevation by distance from the coast, rivers downhill and moisture from fresh water. | https://www.redblobgames.com/maps/mapgen2/ ; http://www-cs-students.stanford.edu/~amitp/game-programming/polygon-map-generation/ | H |
| Hydraulic erosion: particle droplets carry sediment, capacity ∝ speed·slope, then erode or deposit. Thermal erosion moves material when the slope is above the talus angle. Run erosion *after* fBm. It is the biggest realism gain for terrain. | Musgrave et al. 1989; Mei et al. 2007 "Fast Hydraulic Erosion Simulation on GPU"; Lague's droplet implementation https://github.com/SebLague/Hydraulic-Erosion | H |
| Spelunky: a 4x4 grid of rooms with a guaranteed solution path chosen first (room types L/R, drop, landing), then room templates with probabilistic tile chunks. The lesson: **guarantee structure, then randomise detail**. | Derek Yu, *Spelunky* (Boss Fight Books 2016); Darius Kazemi "Spelunky Generator Lessons" https://tinysubversions.com/spelunkyGen/ | H |

### 1.5 Search, solvers, evaluation theory
| Claim | Source | Conf |
|---|---|---|
| Search-based PCG (Togelius et al. 2011, IEEE TCIAIG): a representation plus an evaluation function plus a search such as evolution. Fitness can be direct, simulation-based or interactive. | https://doi.org/10.1109/TCIAIG.2011.2148116 | H |
| ASP for PCG (Adam Smith & Mateas 2011): declare the design space and its constraints, and let the solver (clingo) enumerate valid artefacts. Constraints are hard guarantees. | https://doi.org/10.1109/TCIAIG.2011.2158545 ; https://potassco.org/clingo/ | H |
| MAP-Elites (Mouret & Clune 2015) keeps an archive of the best solution per behaviour cell, so you get quality *and* diversity across chosen axes. | https://arxiv.org/abs/1504.04909 | H |
| Expressive range analysis (Smith & Whitehead, PCG workshop 2010): generate many artefacts, score each on two metrics (e.g. linearity and leniency), and plot a 2D histogram or heatmap. It shows bias and holes in the generator's space. | https://doi.org/10.1145/1814256.1814260 | H |
| Kate Compton: "10,000 bowls of oatmeal". Each output can be different and still feel the same. *Perceptual* uniqueness matters, not mathematical uniqueness. Her generator advice: list the artefacts you want, the constraints, and what "good" means, before you choose a method. | Compton, "So you want to build a generator" https://galaxykatedesign.com/generativeart/ (also in the Procedural Generation in Game Design book, Short & Adams eds., CRC 2017) | H |
| Design lessons from shipped games. Caves of Qud generates history with "sultans" and rationalises it into lore, which is narrative coherence by after-the-fact justification (Grinblat & Bucklew, FDG 2017). Dwarf Fortress simulates history and then the world follows from it. No Man's Sky shows that a huge seed space does not bring variety; players notice when components repeat (Sean Murray GDC 2017). Townscaper (Stålberg) runs WFC on an irregular relaxed quad grid with a hand-made rule set. The player places, and the generator decorates, so the player keeps control. | Grinblat & Bucklew https://dl.acm.org/doi/10.1145/3102071.3110574 ; Stålberg talks (e.g. "Wave Function Collapse in Bad North", 2018) | M |
| PCGML (Summerville et al. 2018) and LLM-era work (F4) are complements. LLMs are good at *writing or tuning* generators and weak at holding exact global constraints, so pair them with validators. | https://arxiv.org/abs/1702.00539 | H |

## 2. Libraries (licence, maintenance)
| Lib | Lang | Licence | Notes | Conf |
|---|---|---|---|---|
| noise (caseman) | Py | MIT | C extension. Stale (last release about 2015) and hard to build on new Python. Avoid. | M |
| opensimplex | Py | MIT (the algorithm is public domain) | Pure Python plus numpy arrays, active through 0.4.x. | V |
| vnoise | Py | MIT | Pure numpy Perlin, a vectorised port of `noise`. | V |
| pyfastnoiselite | Py | Not confirmed on PyPI. Wraps MIT FastNoiseLite. | Cython wrapper, tizilogic. | M |
| simplex-noise | JS/TS | MIT, v4.0.3 | jwagner. Pass your own seeded PRNG (alea). Trackers call it "inactive", but it is complete. | V |
| fastnoise-lite | JS/C#/C/… | MIT | Single file in many languages. The C# version is in the same repo. | V (F5) |
| tracery-grammar | JS | ISC per package.json; upstream Apache-2.0 | | M |
| rot.js (rot-js) | JS/TS | BSD-3-Clause, v2.2.1 | Map generators (Digger, Uniform, Cellular), FOV, pathfinding, RNG. | V |
| DeBroglie | C# | MIT | WFC with backtracking and constraints. | H |
| noise-rs | Rust | Apache-2.0/MIT | Composable noise modules. | H |
| bracket-lib | Rust | MIT | Roguelike toolkit; Herbert Wolverson's book covers its map gens. | H |
| Godot `FastNoiseLite` | Godot 4 built-in | MIT (engine) | The `Noise` resource replaced OpenSimplexNoise in Godot 4. | H |
| clingo | C++/Py | MIT | ASP solver. | H |

**Small enough to write in stdlib Python (no deps; procwright scripts should do this):** a splitmix64/PCG32 PRNG and coordinate hash, value noise, 2D Perlin gradient noise, fBm/ridged/warp, OpenSimplex2 2D (CC0 port allowed), Worley, Bridson Poisson-disc, CA caves, drunkard walk, BSP, rooms+MST, simple tiled WFC with backtracking, L-system expander, Tracery-lite, Markov names, flood fill and BFS/A*. Delaunay can be done in stdlib with Bowyer–Watson, which is fine for a few thousand points. Erosion works in stdlib but is slow; numpy is optional.

## 3. Evaluation (what procwright scripts should emit)
| Check | How | Source | Conf |
|---|---|---|---|
| Determinism | Run the same seed twice in separate processes and compare SHA-256 of the canonical output. Quantise floats, sort keys. Then run in CI on two OSes. | Gaffer On Games; practice | H |
| Seed independence / chunk order | Generate chunks in shuffled order and compare to a sequential run. | practice | H |
| Connectivity | Flood fill from spawn. Reachable floor / total floor must = 1 (or be ≥ threshold). | RogueBasin | H |
| Solvability | BFS/A* spawn→exit. For lock-and-key, a state-space BFS over (position, keys held). | Dormans; practice | H |
| Expressive range | 2D histogram over N≥1000 seeds of two metrics (density, linearity, leniency, room count, path length). | Smith & Whitehead 2010 | H |
| Diversity | Mean pairwise distance (Hamming or edit distance on tile grids, or normalised compression distance). Tile-pattern KL divergence between generated and reference NxN pattern distributions (Lucas & Volz 2019). | https://arxiv.org/abs/1905.05077 | M |
| Contact sheets | Render a grid of 16–64 seeds with seed labels into one PNG to judge "oatmeal" by eye. A stdlib PNG writer (zlib+struct) is enough. | Compton; practice | H |
| Benchmark | The PCG Benchmark problems and their quality/diversity/controllability scorers, used as an external yardstick. | F3 | V |

## 4. Sources
- PCG book (Shaker, Togelius, Nelson), free: https://www.pcgbook.com/
- Short & Adams (eds.), *Procedural Generation in Game Design* (CRC 2017), and *Procedural Storytelling in Game Design* (2019).
- Red Blob Games (Amit Patel): https://www.redblobgames.com/ (terrain-from-noise, mapgen2/4, hexagons, pathfinding)
- Boris the Brave: https://www.boristhebrave.com/ ; DeBroglie https://github.com/BorisTheBrave/DeBroglie
- mxgmn: https://github.com/mxgmn/WaveFunctionCollapse , https://github.com/mxgmn/MarkovJunior
- Inigo Quilez articles: https://iquilezles.org/articles/ (fbm, warp, voronoise, smin)
- PROCJAM: https://www.procjam.com/ ; PCG Workshop (at FDG): https://www.pcgworkshop.com/
- Kate Compton: https://galaxykatedesign.com/ ; Tracery https://github.com/galaxykate/tracery
- Merrell model synthesis: https://paulmerrell.org/model-synthesis/
- Algorithmic Botany (L-systems): http://algorithmicbotany.org/papers/
- RogueBasin: https://www.roguebasin.com/
- Gaffer On Games, float determinism: https://gafferongames.com/post/floating_point_determinism/
- Squirrel Eiserloh, Noise-Based RNG (GDC 2017): https://www.gdcvault.com/play/1024365/
- OpenSimplex2: https://github.com/KdotJPG/OpenSimplex2 ; FastNoiseLite https://github.com/Auburn/FastNoiseLite
- PCG Benchmark: https://arxiv.org/abs/2503.21474

## 5. Not done in this pass
- The user's own repos (e.g. UniverseGenerator, RandomNameGenerator, studyquest, SpaceDeckBuilder2) were not mined for learnings here. That is a separate task for the caller.
- Licences still to confirm from the LICENSE file: MarkovJunior, pyfastnoiselite, tracery-grammar latest.
- Maintenance dates for the libraries were not fetched individually.
