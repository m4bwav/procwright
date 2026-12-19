# Noise and terrain

- **Kinds.** Value noise (cheap, blocky), Perlin gradient noise (0 at lattice points, axis-aligned artefacts with few gradients; pcg.py uses 16), simplex/OpenSimplex2 (fewer artefacts; OpenSimplex2 is CC0, FastNoiseLite MIT; the simplex patent is no longer a concern), Worley/cellular (distance to nearest feature point: cells, cracks, stones).
- **Range.** 2D Perlin is about ±0.7, not ±1. Measure min and max over a sample (`PCG noise` prints them) before thresholding. fBm divides by the sum of amplitudes.
- **fBm.** octaves 4-8, lacunarity 2, gain 0.5. Seed each octave separately or offset it, or octaves line up at the origin.
- **Variants.** Ridged `1-|n|` (squared for sharper ridges): mountains. Billow `|n|`: clouds, hills. Domain warp (Inigo Quilez): `f(p + k*fbm(p + offset))`, a different constant offset per warp layer; strength 2-4 in noise units gives swirls (`PCG noise --warp 3`).
- **Terrain recipe (Red Blob Games).** elevation = fBm; redistribute with `pow(e, k)` for flat valleys and sharp peaks; island shaping by distance from centre; biome = table of elevation x moisture, moisture from a second noise.
- **Erosion.** Hydraulic (droplet) erosion after fBm is the biggest realism gain; `PCG erode --before a.png --out b.png` shows the effect; thermal erosion relaxes slopes above a talus angle. Fill sinks with Priority-Flood before routing rivers, and seed it from the border outlets when a window has no sea (mapwright L-009).
- **Scale.** Sample at world coordinates times a frequency, never at pixel index, so resolution changes do not change the map.
- **Seams.** Tileable noise samples a torus (4D for 2D tiles) or blends edges; chunked terrain is seamless for free when noise is a pure function of world coordinates.
