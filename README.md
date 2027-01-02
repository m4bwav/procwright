# procwright

![Eroded, domain-warped simplex terrain: blue sea, green land and grey peaks with hillshading, rendered by pcg.py itself](https://raw.githubusercontent.com/m4bwav/procwright/main/.github/images/banner.jpg)

![procwright logo: domain-warped ridged noise made by pcg.py](logo.png)

Procedural generation for games and art, with the checks that prove it works. An agent skill for Claude Code, Copilot, Codex, Cursor and Gemini CLI.

Most procgen advice stops at "here is a noise function". procwright also makes the generator **replay from its seed on every platform** and **proves its output over hundreds of seeds**: connected, solvable, varied, not oatmeal.

## What it does

- Picks the method for the artefact: noise and terrain, caves and dungeons, wave function collapse, Poisson-disc scatter, L-systems, shape grammars, Tracery text, Markov names, loot tables.
- Applies the rules agents usually get wrong: no global RNG, no per-process string hashes, coordinate hashing for chunked worlds, integer decisions, one stream per subsystem, versioned generators with golden seeds.
- Evaluates generators by distribution: determinism, invariant sweeps, expressive range, diversity, contact sheets.

## pcg.py

Pictures of the generators: the [wiki Gallery](https://github.com/m4bwav/procwright/wiki/Gallery); goal-first commands: [Recipes](https://github.com/m4bwav/procwright/wiki/Recipes).

One standard-library Python file (3.9+), no dependencies. Every command is seeded and deterministic.

```sh
python skills/procwright/scripts/pcg.py cave --seed 7 --width 60 --height 30
python skills/procwright/scripts/pcg.py connect level.txt
python skills/procwright/scripts/pcg.py range cave --seeds 500 --csv range.csv
python skills/procwright/scripts/pcg.py sheet bsp --seeds 16 --out sheet.png
python skills/procwright/scripts/pcg.py determinism bsp --seed 4
python skills/procwright/scripts/pcg.py noise --seed a --warp 3 --out terrain.png
python skills/procwright/scripts/pcg.py wfc skills/procwright/examples/pipes.json --seed 2
python skills/procwright/scripts/pcg.py lsys --axiom F --rules '{"F":"F[+F]F[-F]F"}' -n 4 --svg tree.svg
python skills/procwright/scripts/pcg.py grammar skills/procwright/examples/tale.json -n 3
python skills/procwright/scripts/pcg.py markov skills/procwright/examples/names.txt -n 10
python skills/procwright/scripts/pcg.py loot table.json --mode bag -n 20   # weighted drops; --mode prd bounds droughts
python skills/procwright/scripts/pcg.py rhythm --seed 3 --scale dorian --bars 4   # Euclidean drums + Markov melody note list
python skills/procwright/scripts/pcg.py chords --seed 3 --key D --minor --cadence deceptive   # functional harmony, SATB voice-led
python skills/procwright/scripts/pcg.py rhythm --seed 1 --wav groove.wav   # render drums + melody to WAV (chords too); listen on the wiki
python skills/procwright/scripts/pcg.py melody --seed 1 --song song.wav   # melody over chords + bass + drums in one WAV
python skills/procwright/scripts/pcg.py sfx --preset laser --seed 1 --wav laser.wav   # sfxr-style coin/jump/laser/explosion sound effects
python skills/procwright/scripts/pcg.py chords --seed 1 --mp4 chords.mp4   # MP4 whose video lights each chord as it plays (rhythm, melody, sfx too; avclip.py)
python skills/procwright/scripts/pcg.py sfx --chip NES --preset jingle --seed 1 --mp4 jingle.mp4   # chip-era: sounds that obey the NES 2A03's channels and limits
python skills/procwright/scripts/pcg.py sfx --chip GB --preset jingle --seed 1 --mp4 gb.mp4    # Game Boy: 2 pulse, 4-bit wave RAM, noise LFSR
python skills/procwright/scripts/pcg.py sfx --chip SNES --preset jingle --seed 1 --mp4 snes.mp4  # SNES: 8 BRR sample voices, ADSR, echo + FIR
python skills/procwright/scripts/pcg.py sfx --chip GEN --preset jingle --seed 1 --mp4 gen.mp4  # Genesis: YM2612 4-op FM + SN76489 PSG
python skills/procwright/scripts/pcg.py sfx --chip SID --preset jingle --seed 1 --mp4 sid.mp4  # C64 SID: 3 voices, ADSR, ring mod, sync, filter
python skills/procwright/scripts/pcg.py sfx --chip APPLE2 --preset jingle --seed 1 --mp4 apple2.mp4  # Apple II: 1-bit speaker, CPU-timed edges, duet
python skills/procwright/scripts/pcg.py sfx --chip PCSPK --preset jingle --seed 1 --mp4 pcspk.mp4  # PC speaker: 8253 timer square, PWM sample playback
python skills/procwright/scripts/pcg.py sfx --chip OPL2 --preset jingle --seed 1 --mp4 opl2.mp4  # AdLib OPL2: 9 x 2-op FM, rhythm mode
python skills/procwright/scripts/pcg.py sfx --chip SB --preset jingle --seed 1 --mp4 sb.mp4  # Sound Blaster: OPL2 FM + 8-bit PCM drums
python skills/procwright/scripts/pcg.py sfx --chip PAULA --preset jingle --seed 1 --mp4 paula.mp4  # Amiga Paula: 4 sample channels, tracker layout
python skills/procwright/scripts/pcg.py quest --seed 4 --depth 4   # Doran-Parberry quest tree, every leaf an atomic action
python skills/procwright/scripts/pcg.py creature --seed 3 --budget 14   # body-plan part assembly; every socket filled or capped, limbs mirrored
python skills/procwright/scripts/pcg.py prefab --seed 3 --stats   # room prefabs stitched door to door, overlap rejected, checked connected
python skills/procwright/scripts/pcg.py life --rule brian --seed 3 --png brain.png   # Life-like / Generations CA from a rule string, period detection
python skills/procwright/scripts/pcg.py life --rule majority --fill 50 --wrap --rle caves.rle   # Larger than Life (range-r), hex B2/S34H, RLE in/out
python skills/procwright/scripts/pcg.py autotile --gen cave --seed 3 --png tiles.png   # blob-47 tile index per wall cell, coverage of the 47 set
python skills/procwright/scripts/pcg.py dress --gen bsp --seed 3 --png dressed.png    # furniture by room role: torches, tables, chests, throne; never blocks a path
python skills/procwright/scripts/pcg.py streets --seed 1 --segments 800 --out city.png   # planar city road graph; blocks from faces
python skills/procwright/scripts/pcg.py streets --seed 1 --lots --out town.png     # a floorplan building on every street lot, doors on the street
python skills/procwright/scripts/pcg.py streets --seed 7 --floors 45 --out skyline.png # floors for every building: tall ones clumped near the centre, as in real cities
python skills/procwright/scripts/pcg.py galaxy --seed 1 --stars 4000 --arms 3 --out galaxy.png   # spiral arms; --system ID for one star's planets
python skills/procwright/scripts/pcg.py golf --seed 1 --holes 18   # golf course: par 72, every green reachable in regulation by a shot graph
python skills/procwright/scripts/pcg.py polymaze --shape polar --width 12 --svg round.svg --path   # hex, circular or square mazes, proven perfect and solvable
python skills/procwright/scripts/pcg.py minesweeper --seed 3 --width 30 --height 16 --mines 99   # no-guess boards: a logic-only solver clears them from the first click
python skills/procwright/scripts/pcg.py affix skills/procwright/examples/affixes.json -n 10   # rarity tiers, affix groups, value budget
python skills/procwright/scripts/pcg.py noise --kind simplex --seed a --out simplex.png
python skills/procwright/scripts/pcg.py chunks --kind worley --size 16 --count 4
python skills/procwright/scripts/pcg.py rooms --seed 3 --loops 0.15
python skills/procwright/scripts/pcg.py keylock level.txt
python skills/procwright/scripts/pcg.py erode --seed 1 --drops 20000 --thermal 20 --out eroded.png
python skills/procwright/scripts/pcg.py voronoi --sites 24 --relax 2 --out regions.png
python skills/procwright/scripts/pcg.py path level.txt --costs '{"~":5,"^":null}'
python skills/procwright/scripts/pcg.py dmap level.txt --sources 3,4 --out dist.txt
python skills/procwright/scripts/pcg.py range cave --seeds 200 --diversity --heatmap heat.png
```

Also `seed` (stable sub-seeds), `poisson` (Bridson scatter with a spacing check) and `scatter` (boulders, trees, rocks and shrubs in layers, thinned by noise, slope and height).

## norinori.py: Norinori logic puzzles

`skills/procwright/scripts/norinori.py` (standard library) makes Norinori puzzles with exactly one answer: dominoes packed densely, regions grown and paired around them, then repaired until a solver finds a single shading. `solve` counts the answers of your own puzzle.

```
python norinori.py gen --seed 1 --solution --png nori.png
python norinori.py range --seeds 100
```

## lits.py: LITS logic puzzles

`skills/procwright/scripts/lits.py` (standard library, built on norinori.py) makes LITS puzzles with exactly one answer: one L, I, T or S tetromino per region, all connected, no 2x2 block, no same-shape tetrominoes touching. Tetrominoes are planted, regions grown around them, then the region walls are annealed cell by cell until the solver finds a single shading.

```
python lits.py gen --seed 1 --solution --png lits.png
python lits.py range --seeds 40
```

## heyawake.py: Heyawake logic puzzles

`skills/procwright/scripts/heyawake.py` (standard library, built on norinori.py) makes Heyawake puzzles with exactly one answer: rectangular rooms, numbered rooms hold that many shaded cells, shaded cells never touch side to side, white cells stay connected, and no white run crosses two room walls. Rooms are split where a second answer differs, then spare clues are dropped.

```
python heyawake.py gen --seed 1 --solution --png heyawake.png
python heyawake.py range --seeds 50
```

## agate.py: agate and geode slices

`skills/procwright/scripts/agate.py` (standard library) draws polished agate cross-sections: a noisy blob, bands as offset rings of an exact distance transform from the wall, bent by smooth noise, and for geodes a lining of quartz crystals pointing into a hollow centre. Every slice re-checks that its rings nest and its crystals fill the core.

```
python agate.py sheet --seed 1 --count 8 --png agates.png
python agate.py gen --seed 4 --style geode --png geode.png
python agate.py range --seeds 50
```

## icon.py: item icons

`skills/procwright/scripts/icon.py` (standard library) draws seeded 16x16 inventory icons: potions, swords, shields and gems. The seed picks each silhouette's parameters (bottle shape and fill level, blade and guard, shield outline and emblem, gem cut), the half drawing is mirrored and outlined, colours come per material and a rarity roll adds saturation, gold and socket gems. Every icon is checked (symmetric, one piece, closed outline, required parts).

```
python icon.py sheet --seed 1 --count 16 --kind mix --png icons.png
python icon.py range --kind sword --seeds 200
```

## sprite.py: pixel-art sprites

`skills/procwright/scripts/sprite.py` (standard library) makes seeded pixel characters, monsters and ships by the mirrored-mask method: a half template says which cells are always body, maybe body, or body-else-outline; the seed fills the maybes, the half is mirrored, stray islands are dropped and a dark outline is drawn round the body. Every sprite is checked (symmetric, one piece, closed outline, fill band).

```
python sprite.py sheet --seed 1 --count 16 --kind mix --png sprites.png
python sprite.py range --kind monster --seeds 200
```

## bricks.py: builds that hold together

`skills/procwright/scripts/bricks.py` (standard library) turns a sprite, an OBJ model or a seeded tower or tree into a build of plain toy bricks and plates in which every part hangs on the rest. It draws the model and its building steps and writes an LDraw file for brick editors.

```
python bricks.py gen tower:1 --png tower.png --steps steps.png --ldr tower.ldr
python bricks.py gen model.obj --studs 24 --png model.png
```

## clockwork.py: clocks that keep time

`skills/procwright/scripts/clockwork.py` (standard library) rolls a new gear train for every seed, and each one is right: exact tooth counts for 12:1 and 60:1, meshing teeth, no wheel in the way of another, and a pendulum as long as its beat asks for. The SVG turns by itself in a browser.

```
python clockwork.py gen --seed 3 --svg clock.svg --speed 60
python clockwork.py sheet --seed 1 --count 12 --png clocks.png
```

## critter.py: creatures with an idle loop

`skills/procwright/scripts/critter.py` (standard library) grows seeded pixel creatures from a mirrored cellular automaton and plays its generations as an idle loop: the edge ripples, the inside stays still. Every frame is checked (mirrored, one piece, closed outline, no flicker).

```
python critter.py sheet --seed 1 --count 24 --png critters.png
python critter.py gen --seed 1-3 --out strip.png --anim loop.png
```

## breed.py: offspring of two sprites

`skills/procwright/scripts/breed.py` (standard library) crosses two finished sprites into as many seeded children as you like: outlines are paired and morphed, colours come only from the parents, and a small automaton roughens the edge without breaking the body. Works best on two sprites with the same body plan, such as two weapons on the same diagonal; make a sheet and pick.

```
python breed.py sheet club.png crossbow.png --hold bl --count 10 --png kids.png
python breed.py gen icon:sword:3 icon:gem:2 --seed 4 --out child.png
```

## scansion.py: does this poem scan?

`skills/procwright/scripts/scansion.py` (standard library) checks English verse from anywhere, yours, a generator's or a language model's: it finds the meter or tests the one you meant, names each line that is off and why, and holds a poem against 23 forms (sonnet, villanelle, sestina, limerick, triolet and more) with their rhymes and refrains. Exit code 1 when something is off, so a generator can loop on it.

```
python scansion.py dict --fetch
python scansion.py check poem.txt --meter iambic --feet 5
python scansion.py check poem.txt --form villanelle
python scansion.py rhyme love prove
```

## ambience.py: seamless weather loops

`skills/procwright/scripts/ambience.py` (standard library; ffmpeg for `--mp4`) makes seeded ambience loops that repeat without a click: rain, wind, thunder, crickets, storm and night. Slow modulations have whole cycles per loop, noise beds are cross-faded into their own head, and events wrap; every run checks its seam. `--mp4` shows the waveform with a playhead and lights the part that sounds (gust, thunder, chirp).

```
python ambience.py gen --preset storm --seed 1 --seconds 8 --mp4 storm.mp4
python ambience.py range --preset night --seeds 30
```

## raygun.py: ray guns from parts

`skills/procwright/scripts/raygun.py` (standard library) builds sci-fi guns from typed parts: a body with barrel, grip, core, sight and mod sockets, barrels with an emitter and mirrored fins, assembled by the same socket code as `creature`. Each part's stats are rolled, the roll quality sets the rarity and the best stat names the gun. Every run re-checks its gun.

```
python raygun.py sheet --seed 1 --count 8 --png guns.png
python raygun.py range --seeds 300
```

## pcb.py: circuit boards

`skills/procwright/scripts/pcb.py` (standard library) generates circuit boards: chips, parts and an edge header, nets between them, and traces routed by two-layer grid A* with 45-degree turns and vias, never crossing. Every run re-checks its own board (no shorts, no crossings, every pin connected).

```
python pcb.py gen --seed 3 --png board.png
python pcb.py range --seeds 25
```

## voxcave.py: 3D caves

`skills/procwright/scripts/voxcave.py` (standard library) builds voxel caves: `ca` smooths random rock with a 3D cellular automaton on the 26-neighbourhood, `worms` carves Perlin-worm tunnels that branch. Every run prints air share, 6-connected region count, largest-region share and vertical reach; `--connect keep` fills stray pockets, `--connect tunnel` digs them into the main cave; `--sheet out.png` draws every Z slice (floors you can stand on drawn brighter); `range --seeds N` gives expressive range.

```
python voxcave.py ca --seed 1 --width 48 --height 48 --depth 16 --connect tunnel --sheet caves.png
python voxcave.py range --method worms --seeds 20
```

## planet.py: whole worlds

`skills/procwright/scripts/planet.py` builds whole planets that follow planetary physics: mountain height limited by 1/g, craters on the N(>D) ∝ D^-2 law with simple bowls turning complex above a gravity-scaled diameter, plate tectonics (two crust levels) or a stagnant lid (one), and river erosion only where a liquid exists. It needs numpy, scipy and Pillow.

```
python planet.py list
python planet.py make mars --width 2048 --out out/      # height16, albedo, emission, normal, globe and surface renders, stats JSON
python planet.py sheet --out out/                       # all 26 kinds of planet side by side
python planet.py check                                  # hypsometry, relief vs gravity, crater SFD slope
python planet.py space earthlike --phase 60 --moon moon --out out/   # the ship's view; also orbit, and ground for a landing site
python planet.py cubemap earthlike --lod 2 --out out/   # six cube faces and a strip for an engine, tiles for a globe you zoom into
```

![eight planet archetypes](docs/images/planet-sheet.png)

![surface close-ups](docs/images/planet-surfaces.png)

The rules and sources are in [kb/planetary-terrain.md](skills/procwright/kb/planetary-terrain.md).

## Install

Claude Code:

```sh
claude plugin marketplace add m4bwav/procwright
claude plugin install procwright@procwright
```

Google Antigravity: `agy plugin install https://github.com/m4bwav/procwright`.

Other agents: copy `skills/procwright/` into the agent's skills folder, or point the agent at `skills/procwright/SKILL.md`.

## Neighbours

mapwright (world maps, cities, tabletop maps), fractalwright (fractal art) and ludowright (whether and why to generate) are separate plugins; procwright links to them rather than copying them.

## Self-maintaining

procwright is an evergreen skill: it carries its research, lessons, changelog and tests, and refreshes its sources on a schedule.

## Licence

MIT.
