# Research: procwright

Related: [CHANGELOG.md](CHANGELOG.md), [LEARNINGS.md](LEARNINGS.md), [TESTS.md](TESTS.md).

Findings that shaped the skill. Full survey with sources and confidence marks: [ai-docs/research/2026-12-18-procgen-survey.md](../../ai-docs/research/2026-12-18-procgen-survey.md) (repo only). Newest first.

## Search plan

Four tracks; every refresh runs at least one query on each, limited to the time since the last check (`<year>` is the current one).

Subject (new generators and what is known about them):

- arXiv, newest first: `http://export.arxiv.org/api/query?search_query=abs:%22procedural+content+generation%22&sortBy=submittedDate&sortOrder=descending&max_results=25`
- The programmes of FDG, IEEE CoG and AIIDE; `https://www.pcgworkshop.com/`
- r/proceduralgeneration, the top posts of the month

Tooling (libraries, skills, servers):

- GitHub releases of `mxgmn/WaveFunctionCollapse`, `Auburn/FastNoiseLite`, `KdotJPG/OpenSimplex2` and `ondras/rot.js`
- `path:SKILL.md procedural generation` on GitHub code search; `https://registry.modelcontextprotocol.io/v0/servers?search=procedural` (empty on 2026-12-22); install counts at `https://skills.sh/api/search?q=procedural`

Practice (people who explain what they built):

- `https://www.redblobgames.com/`, `https://www.boristhebrave.com/`; `procedural generation postmortem shipped game <year>`

Testing (is a generator right, and varied):

- `amidos2006/pcg_benchmark` (issues and new problems); `expressive range analysis generator <year>`
- Determinism: the notes on reproducibility in `https://docs.python.org/3/library/random.html` and `https://learn.microsoft.com/en-us/dotnet/api/system.random`

## Log

- R-20261218-5 · 2026-12-18 · Determinism is the main gap in existing skills: global RNGs, per-process string hashes (Python `hash()`, .NET `GetHashCode`), libm transcendental drift, unordered iteration. Sources: Python random docs, Microsoft System.Random remarks, owner's UniverseGenerator kb/rules/determinism.md. → kb/determinism.md, SKILL rules 1-5.
- R-20261218-4 · 2026-12-18 · PCG Benchmark (Khalifa et al., FDG 2025, arXiv 2503.21474): quality, diversity, controllability over 12 problems. → kb/evaluation.md headings.
- R-20261218-3 · 2026-12-18 · LLMs write and tune generators well and hold exact constraints badly (arXiv 2412.04057, 2512.10501): pair them with validators. → kb/text-and-tables.md, evaluation.
- R-20261218-2 · 2026-12-18 · Licences: WaveFunctionCollapse MIT, OpenSimplex2 CC0-1.0, FastNoiseLite MIT, simplex-noise MIT, rot.js BSD-3, opensimplex and vnoise MIT; Python `noise` stale. Unconfirmed: MarkovJunior, pyfastnoiselite, tracery-grammar (ISC vs Apache-2.0). → kb/libraries.md.
- R-20261218-1 · 2026-12-18 · Competing skill: skills.sh gamedev-skills/awesome-gamedev-agent-skills `procedural-gen` (~28K installs, Apache-2.0; seeded RNG, dungeons, WFC, noise, loot, reachability checks; no evals seen). Also Godot-only and small noise skills; no procgen MCP server found. procwright differs by scripts that prove output (determinism, range, sheet) and the technique gotchas. → README positioning.

### R-20261219-1 · 2026-12-19 · What game developers actually want from procedural level generation tools
- Summary: Survey of 120 professionals on why procedural level tools are unevenly adopted: barriers, preferred controls and future needs across roles. For procwright: designer control and editability matter more than novelty; use as a checklist for generator UX.
- Track: subject
- Sources: https://doi.org/10.1145/3815598.3815682
- Magnitude: minor
- Applied: none (note from the institutions backfill, technique-harvest candidates/inst-2026-backfill-b2-keepers.json)

### R-20261219-2 · 2026-12-19 · InfiniDream: Open-Ended Photorealistic 3D Worlds Through Procedural Generation
- Summary: VLM writes new procedural asset generators instead of filling predefined factories, for open-ended photorealistic 3D worlds. Watch item for procwright: agent-written generators as a technique.
- Track: subject
- Sources: https://arxiv.org/abs/2610.26853
- Magnitude: minor
- Applied: none (note from the institutions backfill, technique-harvest candidates/inst-2026-backfill-b2-keepers.json)

### R-20261220-1 · 2026-12-20 · RuleSweeper: Procedurally Generating Gameplay Mechanics in Minesweeper
- Summary: LLM mutates Minesweeper rule components inside a structured config and keeps variants that fixed and LLM-adapted solvers can play (a MORTAR-style archive). For procwright: when a generator changes rules, not just levels, the solvability check must adapt too; a fixed solver rejects valid new mechanics. Relevant to the no-guess minesweeper recipe.
- Track: subject
- Sources: https://doi.org/10.1109/cog67430.2026.11778650
- Magnitude: minor
- Applied: none (note from the institutions backfill, procwright added as a game-design target 2026-12-20)

### R-20261220-2 · 2026-12-20 · Providing Rapid Design Feedback for 3D Obstacle Course Games Using Constrained Solvability Queries
- Summary: Go-Explore search guided by an RL agent answers "can this obstacle be solved with only two jumps / through this waypoint?" fast enough for a design loop. For procwright: solvability checks are more useful as constrained queries (with limits on actions and routes) than as a single pass/fail.
- Track: subject
- Sources: https://doi.org/10.1145/3829340.3842354
- Magnitude: minor
- Applied: none (note from the institutions backfill, procwright added as a game-design target 2026-12-20)

### R-20261229-1 · 2026-12-29 · Alain Bertaud, *Order without Design* (MIT Press, 2018), ch. 4: density falls from the centre along a curve
- Summary: The book fits an exponential fall of density with distance to 11 of 12 world cities (R2 0.81 to 0.97 on rings of 1 km). Repeated on 40 US metros with 2020 census tracts it is weaker: median R2 0.74, above 0.8 in 13 of 40, Sun Belt cities nearly flat, and in 24 of 40 the densest ring is not the first. For single places the curve says little: distance settles a median 22% of the differences between tracts (spread around the curve times 2), and 18 to 23% of the log floors of single buildings (New York 758,234, Chicago 421,983 within 24 km), where neighbours are alike (r 0.58 to 0.64).
- Consequence: a generated skyline needs three parts, a fall from the centre, district noise and each lot's own, and a check on the share of each. A smooth cone passes for a city only on a chart of rings.
- Limits: US cities only; floors are counted per building, so a wide tower weighs as much as a house; San Francisco, not used for tuning, gave 0.14 (from roof heights); Boston, tried by a second reader, 0.21. Neighbours were alike at only r 0.23 and 0.35 in these two, both from roof heights, against the generator's 0.59, so its clumps are at the upper end; Philadelphia's tax file under-records towers and was dropped.
- Track: subject
- Sources: the book; US Census 2020 tracts; New York PLUTO (https://data.cityofnewyork.us/d/64uk-42ks), Chicago building footprints (https://data.cityofchicago.org/d/syp8-uezg), San Francisco building footprints (https://data.sfgov.org/d/ynuv-fyni), Boston roofprints (https://gis.bostonplans.org/hosting/rest/services/Boston_Building_Roofprints/FeatureServer)
- Magnitude: moderate
- Applied: `streets --floors`, C-20261229-floors

### R-20270101-2 · 2027-01-01 · Stephen Fry, *The Ode Less Travelled* (Hutchinson, 2005), ch. 1 to 3
- Summary: A line of English verse is counted in beats, and poets move them by a few known habits: an unstressed syllable too many at the end, a turned first foot, a turned foot after a pause but not in mid-flow, a weak foot as long as a firm one follows (ch. 1). Rhyme comes in kinds, from perfect to eye rhyme (ch. 2). The closed forms are plans of rhyme and refrain that a program can hold a poem against (ch. 3).
- Tested: as prices in a search over feet, on the poems of a teaching site that people scanned by hand (measured only, nothing copied). 46 poems to set the prices, 41 kept aside. Lines accepted in the poem's own meter, kept-aside half: iambic 523 of 556, anapestic 25 of 28, one trochaic line yes, one dactylic no. Meter found without being told: 38 of 40. Of 237 pairs the editors call rhymes, 9 got no kind at all; of 300 neighbours that do not rhyme, none was called perfect.
- Prose: cut to ten syllables, 49% of the lines pass, so one line proves little. Mean price a foot: poems median 0.18, highest 0.43; 14-line blocks of prose lowest 0.34, median 0.47.
- Second check, other poets (Project Gutenberg, meter given): *The Rape of the Lock* 10 of 463 lines off, sonnets of Shakespeare 9 of 560, *Hiawatha* 1 of 402, *Evangeline* (hexameter) 131 of 1,091, lines 1, 2 and 5 of Lear's limericks 50 of 636. Of 100 stanzas each, called prose-like: Rossetti 20, Kipling 36 (dialect, mixed meters), Whitman 74; prose wrapped to lines 170 of 173.
- Words read as two others: hidden from the dictionary one at a time, 9,642 words went this way, 72% with the right stress; so it is a guess and is named as one.
- Damaged lines: 14 stretches of ten sound pentameter lines, three of each damaged: 29 of 42 found, 5 of 98 sound ones blamed. A local language model told to count: 30 and 19.
- Limits: American pronunciation, one reading of words with two; old spellings are respelled or guessed (named in the output); no free verse, no quantity, no song rhythm. Only English.
- Track: subject
- Sources: the book; For Better For Verse (University of Virginia), its poems with hand scansion; the CMU Pronouncing Dictionary, https://github.com/cmusphinx/cmudict; *Pride and Prejudice* and *Moby-Dick* at Project Gutenberg for the prose
- Magnitude: moderate
- Applied: C-20270101-scansion, C-20270101-verse-kb

### R-20270101-1 · 2027-01-01 · Daniel Cox, *Dynamic Story Scripting with the ink Scripting Language* (Packt, 2021), ch. 2, 4, 5, 12
- Summary: Loops are ordinary in written dialogue; the fault is a loop without a way out (ch. 2). A random pick that later text refers to has to be stored first (ch. 4, 12). The book says nothing on testing a story, and one of its own examples repeats a single choice for ever (ch. 3).
- Tested: 198 public ink stories walked to the last state. 20 hold a loop, 13 of those always leave a way to an ending. 17 have a state without one, among them 10 where the text runs out in mid-story. 100 public Tracery grammars: 39 save picks.
- Limits: stories with more than 3,000 states (about a quarter of those that compile) were left out; visits count as yes or no; one seed for chance.
- Not taken over: a page for ludowright on pools of pieces with conditions. Two language models found the two planted faults no more often with it than without.
- Track: subject
- Sources: the book; ink stories and Tracery grammars on GitHub; https://github.com/y-lohse/inkjs; https://github.com/galaxykate/tracery
- Magnitude: moderate
- Applied: C-20270101-saves, C-20270101-traps, C-20270101-inkwalk
