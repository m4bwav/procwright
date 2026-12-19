# Placement, plants and buildings

- **Poisson-disc (Bridson 2007)** for anything scattered: grid cell r/sqrt(2), k = 30 tries, linear time. Uniform random clumps. `PCG poisson --radius r` reports min spacing so you can check it. Variable radius from a density map gives forests that thin at edges.
- **Scatter as data**: a count range per area, minimum spacing, edge margin, clear space, validators (buildable within radius, no structure near); echo target versus placed counts so a starved feature shows (harvest from RimWorld via ludowright).
- **Voronoi and Delaunay**: regions and neighbours; one or two Lloyd relaxation passes even out cell size. Bowyer-Watson is small enough to hand-write.
- **L-systems** (`PCG lsys`): bracketed for branching (`F[+F]F[-F]F`, 25.7 degrees), stochastic rules with integer weights and a seed for variety, parametric for lengths and widths. Cap expansion length; it grows exponentially.
- **Space colonisation** (Runions et al. 2007): attraction points fill the crown shape, branches grow toward them; natural crowns that L-systems struggle with.
- **Shape grammars (CGA, Mueller 2006)**: split a lot into floors, floors into bays, bays into windows; rules per style. Good for facades and cities.
- **Rare oddities**: a few fixed, seeded points of interest make a generated world feel authored.
