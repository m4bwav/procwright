# Planetary terrain: whole worlds that obey physics

Harvest ids: hesiod (https://github.com/ottolink-dev/Hesiod), top100 (https://www.redblobgames.com/maps/terrain-from-noise/).

Load for: a whole planet or moon, alien worlds (airless, lava, super-Earth, ice moon, dead world, water world, gas giant, eyeball, hycean, carbon), planet maps for a space game, photoreal backgrounds (a base on the ground, a station in low orbit, a ship's window), "scientifically accurate terrain". Tool: `scripts/planet.py` (needs numpy, scipy, Pillow; the one procwright script that is not standard library). Harvested 2026-12-18 from the terrain harvest (100 sources plus Hesiod); sources at the end.

## Work on the sphere, not the plane

- Sample 3-D noise at unit-sphere points and store an equirectangular map: no seam, no pole pinch in the data (Red Blob Games, sphere maps). Blur and erode with a horizontal kernel widened by 1/cos(latitude).
- Measure distances as great-circle angles (`acos(p·c)`) for craters, plates and volcanoes.
- Export: 16-bit height PNG plus min/max in km in JSON, albedo, emission (night lights, magma), normal map. These map straight onto a UV sphere in any engine.

## The physical rules (each one is checked by `planet.py check` or the tests)

| Rule | Value | What it does to the look |
|---|---|---|
| Relief limit scales with 1/g | max mountain ~ 9 km × (9.81/g), cap ~26 km | super-Earths are flat; Mars and small moons carry giant shields and deep basins |
| Crater size-frequency | cumulative N(>D) ∝ D^-2 (maximum-likelihood slope, Clauset et al. 2009: −1.9 to −2.2 on large bodies; the check band widens to ±3 standard errors when a small moon has under ~100 craters, since a least-squares fit to the cumulative curve swung from −1.5 to −3.3 between Enceladus seeds) | many small, few large; same law continues below the grid in close-ups |
| Simple bowl | depth/diameter ≈ 0.2, rim ≈ 0.036 D, ejecta thickness ∝ (r/R)^-3 | small craters are crisp parabolic bowls |
| Simple→complex transition | D_t ≈ 18 km on the Moon, ∝ 1/g (Mars ~8 km, Earth ~3 km) | flat floors, terraced walls, central peak; peak ring above ~7 D_t |
| Crater density = surface age | saturated on old airless crusts; ~1000 total on Venus (resurfaced ~0.5 Gyr); near zero where plates and rivers renew the crust | crater count tells the story of the world |
| Thick air screens impactors | Venus: no craters under ~30 km | do not stamp small craters under a thick atmosphere |
| Plate tectonics gives two crust levels | continental vs oceanic, bimodality coefficient > 0.555 (Earth-like 0.90) | shelves, coasts, mountain belts at convergent edges, trenches, mid-ocean ridges |
| Stagnant lid gives one level | unimodal or dichotomy (Mars), giant shields, rifts, coronae (Venus) | volcano-dominated worlds |
| Fluvial erosion needs a liquid | implicit stream power (Braun-Willett), n = 1, m = 0.5 | dendritic valleys only on wet or once-wet worlds; dry worlds keep only talus (angle of repose 30–38°) and dust smoothing |
| Tidally locked lava world | magma ocean where the substellar angle is small, crust on the night side, crust floes and glowing cracks at the terminator | flat, bright day hemisphere; rugged dark night side |
| Ice shell over an ocean | relief under ~2 km, double-ridge lineae, chaos terrain, few craters | smooth white ball with brown streaks |

## The archetypes (planet.py 0.2.0, `planet.py list`)

| Family | Archetypes | What sets them apart |
|---|---|---|
| Rocky with air | earthlike, superearth, ocean, hycean, snowball, eyeball, desert, carbon, deadworld, mars, venus | plates or lid; ocean fraction; frozen sea; tidally locked climate; dune seas; tar lowlands and smog |
| Airless rock | moon, mercury, lava | saturated craters, maria, thrust scarps, ray craters; dayside magma |
| Icy moons | europa, ganymede, callisto, enceladus, pluto | lineae and chaos; grooved lanes; multi-ring basin; tiger stripes; a nitrogen plain with convection cells |
| Volcanic and hazy moons | io, titan | paterae, plume rings, hot calderas; orange haze over dunes and methane seas |
| Giants | jupiter, saturn, neptune, uranus, hotjupiter | zonal bands from a random latitude profile, vortices by rotating sample points (swirl), polar hexagon, rings with gaps, a glowing nightside |

## Making it look photographic (planet.py 0.2.0)

1. **Linear light, then tone map.** Albedo maps are sRGB: decode to linear before lighting, light in HDR, then ACES-fit (globes) or exposure on the ground plus extended Reinhard to a sky white point (ground views), then encode sRGB. Writing linear values straight to PNG gives muddy midtones and clipped highlights, the main reason v1 looked CG.
2. **Scatter, do not tint.** Single scattering with Rayleigh (λ⁻⁴: blue zenith, red terminator), Mie with a Henyey-Greenstein phase (bright forward glow around the sun, dust), absorption per channel (Titan's haze eats blue, methane eats red on Neptune), and a two-stream diffuse term so thick hazes glow instead of going black. Optics per world are three vertical optical depths, a Mie colour and a scale height.
3. **Two scale heights.** A whole globe needs an exaggerated visual scale height (about 1% of the radius) to show a limb at 1000 px; ground and orbit views need the true one (kT/mg: Earth 8.5 km, Mars 11, Titan ~20) or the air fogs the view.
4. **The right reflectance per surface.** Regolith: Lommel-Seeliger, hard terminator, near-black shadows. Cloud tops and gas giants: Minnaert limb darkening. Oceans: Schlick Fresnel plus a GGX sun glint, and reflected sky at grazing angles. Clouds cast shadows offset toward the sun.
5. **Ground views use nested grids.** Thirteen camera-centred levels from 8 cm to 330 m cells; each level is the cubic upsample of the coarser one plus only the octaves, craters and rocks it can resolve, so detail never pops or disagrees. Small-scale amplitude follows a measured RMS slope (Moon ~7° at 10 m, Mars ~5°, Earth ~12°; Hurst ~0.85), not the global map's extrapolation, which gives melted spikes. Rocks follow a cumulative size-frequency law N(>D) ∝ D^-2.5. Beyond the grids the global map is sampled with a prefiltered cubic spline.
6. **Light the ground like a photograph.** Direct sun through the airmass (Kasten-Young), sky ambient, ground bounce, cast shadows by a horizon sweep toward the sun, cheap AO, aerial perspective with the true scale height, curvature drop d²/2R (small moons have near horizons), the star disc at its real angular size and colour (black body), the parent planet or moon in the sky rendered as a full globe at its angular size.
7. **Pick the site, then the view.** Rank flat sites by the skyline a standing observer would see (2–9° of mountains, no wall within 400 m), then scan the azimuths the same way.

## Views for a game

- `ground ARCH --views N`: base sites on land, shore or open ocean (floating base); eye height 3 m (`--eye 30` for a tower). `--pano --w 2880 --h 540` gives a 150° cylindrical strip for side-view backdrops (voxel-space columns map to azimuths for free).
- `orbit ARCH`: a low-orbit station's window, 12% of the radius up, looking past a coastline or the roughest region to the curved limb.
- `space ARCH --phase P --moon M --star M|K|G|F|A`: the ship's view; phase 0 is full, 150 a thin crescent with the star in frame.
- `profile ARCH --seed N [--lat --lon] --out f.json`: the numbers for a 2D side-view colony backdrop (Unity ColonyTerrainProfile field names): sky top and bottom from the archetype optics, star density falling with optical depth, surface and rock colours from the albedo at the site, hill amplitude and frequency from a ~400 km east-west slice (relief already scales with 1/g), crater density from the archetype, and the 256-sample slice itself (0..1) for a foreground ridge. Since planet.py 0.6.0 also `skyMap` (a 48x24 azimuth x elevation sky, sun-side glow and Mie halo from single scattering), the sun disk (position, angular size, HDR colour, hidden under thick haze) and `hazeNear`/`hazeFar` aerial perspective, 1-exp(-tau d/H) for 20 and 60 km. Since 0.8.0 also `skyStates`: the same sky map and sun colour at sun elevations 4, -3 and -12 degrees for a day/night blend (none on tidally locked worlds). At `--width 1024` a pixel on an Earth-size world is ~39 km, so the slice floors at 32 px; raise `--width` for a truer local slice.
Each image command writes a PNG and a JSON sidecar (sun direction, site, seed) so the game can light its own sprites to match.

## Close-ups that stay consistent with the globe (0.1, kept for reference)

A global map at 1536 px has 10–30 km pixels: a close-up made from it alone is flat. `planet.py` amplifies a crop:
1. measure the local structure function on the source window (σ(l) ∝ l^H, H = Hurst exponent, clipped to 0.4–0.9) and extend it below the grid scale;
2. add ridged detail whose amplitude follows the local relief (mountains rough, plains smooth);
3. stamp sub-grid craters from the same size-frequency law and the same transition diameter;
4. re-run stream power and talus on the crop for wet worlds.
Render with a heightfield column renderer (the Comanche "voxel space" method): no mesh, sky by atmosphere, fog length by pressure, stars only when airless.

## Cube faces and LOD for zooming in (planet.py cubemap, 0.76.0)

An equirect map wastes pixels at the poles and pinches there; a cube spends them evenly and splits into a quadtree per face, which is what a zoom-to-surface LOD sphere (GPU Gems 2 clipmaps, Hoimar's Planet-Generator) needs. `planet.py cubemap ARCH --lod 2` writes the faces, a strip, and tiles. Keep one direction convention for the globe shader, the cube and any game code (here lon = atan2(x, -z), latitude from y), and prove it with a round trip back to equirect rather than by eye. Tangent-space normals do not carry over to cube space without a rotation per texel.

## Learned terrain: diffusion as an alternative to fractal detail (2026-12-19, kb only)

Two 2025 papers show where learned models beat fBm, and why procwright still ships fractal detail:

- **InfiniteDiffusion / Terrain Diffusion** (Goslin, arXiv 2512.08309, Dec 2025): a training-free sampler that extends MultiDiffusion to unbounded domains, so a diffusion model keeps what made Perlin noise useful: infinite extent, seed consistency and constant-time random access to any tile. A stack of diffusion models runs coarse-to-fine (planetary context, then local detail), and elevation is stored as a Laplacian-style pyramid to cover Earth's dynamic range. Reported real-time on a consumer GPU (Minecraft streaming demo).
- **Earthbender** (Barazandeh and Zachmann, MIG 2025): a guided diffusion model turns a rough 2D sketch (ridges, valleys, rivers) into a detailed heightmap, for editing without satellite data or hand sculpting.

What to borrow without a model: (1) the coarse-to-fine split itself: planet.py already makes the globe first and close-ups that agree with it; keep detail a pure function of (seed, tile) so any tile is computable alone. (2) A Laplacian (band) encoding of height when mixing scales, so fine detail never shifts the coarse mean. (3) Sketch-guided amplification: treat a user or game sketch as the low band and let the generator add only the high bands.

When to reach for a real model: when realism of eroded relief matters more than speed, cost and determinism across GPUs. They need trained weights, a GPU and PyTorch; their output is not bit-identical across hardware, which breaks procwright's determinism tests, and they do not know non-Earth physics (Mars, ice moons) unless trained on those DEMs. procwright stays stdlib: verdict kb only.

## Pitfalls found while building it

- A vegetation canopy added inside the nested levels is inherited by every finer level and stacks into 100 m mesas: keep bare ground for nesting and add the canopy on top per level.
- Linear interpolation of a 40 km map turns ridges into teeth at ground level: sample the far field with a cubic B-spline.
- A flattened "base pad" under the camera reads as an artificial step; let the game place the base.
- Ground-keyed exposure blows the sky to white; cap it with the sky's 90th percentile or tone map luminance to a white point.
- Facing the sun from orbit gives a wall of forward-scattered haze: light orbital shots from the side.

- Heights in km and distances in pixels: the projection must divide by distance in km, or relief shrinks by the pixel size (cost a round of flat renders).
- Normalise ridged fBm before scaling it: its spread is ~0.1, not 1.
- Put the camera near the ground (≈0.5% of the crop width above the terrain), not above the 85th percentile: from 10 km up every world looks flat.
- One seed for every archetype gives the same continents twice: mix the archetype name into the seed.
- Wet worlds need a continental shelf: without one the sea is 1-3 km deep a pixel off the beach and shallow-water colour never shows. Shelf ~130 m deep at the break, 0-1000 km wide (median ~70 km on Earth), then a continental slope of a few degrees; coastal land within ~150 km is mostly low plain, with cliffs on a minority of coast (planet.py `coast_profile`).
- Cold wet worlds need glacial erosion (Cordonnier et al. 2023): ice above the equilibrium-line altitude flows down the steepest-descent tree, cuts peaks toward the ELA (the glacial buzzsaw: land piles up near the snow line, Brozovic et al. 1997, Egholm et al. 2009), deepens trunk valleys by the square root of ice flux into U-troughs and fjords, and leaves cirque benches just above the ELA. Smooth the cut over a pixel or two: per-pixel d8 erosion reads as streaky noise (planet.py `glacial`, earthlike seed 1: land >1 km over the ELA 14% to 2%, coastal water within 60 km at >50 degrees 0.11 to 0.32 km deep at the 90th percentile, but other seeds and widths go shallower as lowered coastal land drowns: trust the buzzsaw, not fjords, at planet scale).
- Pick the close-up spot by smoothed elevation on solid land, not by raw relief: raw relief picks coasts and trenches.

## Sources (harvest-terrain, 2026-12-18)

Red Blob Games (noise maps; sphere maps; river basins), Sebastian Lague (hydraulic erosion; landmass), dandrino/terrain-erosion-3-ways, weigert/SimpleHydrology and SoilMachine, Braun & Willett 2013 (implicit stream power), Cordonnier et al. (glacial erosion; ecosystem and erosion), Šťava et al. 2008 and Mei et al. 2007 (GPU hydraulic erosion), Inigo Quilez (domain warping; raymarched terrain), Losasso & Hoppe 2004 and GPU Gems 2 ch. 2 (geometry clipmaps, for engine LOD), s-macke/VoxelSpace (column renderer), ottolink-dev/Hesiod (GPL-3.0: node catalogue read for method names only, e.g. CraterField, Plates, Strata, BasaltField, Caldera, coastal and aeolian erosion). Rendering (0.2.0): Nishita et al. 1993 and Bruneton & Neyret 2008 (atmospheric single scattering), Hillaire 2020 (multiple-scattering approximation), Henyey & Greenstein 1941 (phase function), Kasten & Young 1989 (airmass), Minnaert 1941 (limb darkening), Hapke (Lommel-Seeliger regolith reflectance), Schlick 1994 (Fresnel), Walter et al. 2007 (GGX), Reinhard et al. 2002 (photographic tone reproduction), Narkowicz 2015 (ACES fit), Golombek & Rapp 1997 (Mars rock size-frequency), Rosenburg et al. 2011 (lunar surface roughness). Planetary-science values: Melosh, *Impact Cratering* (1989); Pike (1977, 1980) crater depth/diameter; Hartmann crater SFDs; Strom et al. on Venus crater screening.
