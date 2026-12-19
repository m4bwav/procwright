# What makes a generator good

- **Know the artefact first** (Kate Compton, "So you want to build a generator"): the artefacts, their constraints, what good and bad look like, then the method. Hand-make exemplars; do not generate what you cannot make by hand well.
- **Oatmeal** (Compton, 10,000 bowls): outputs can be unique and still feel the same. Perceptual difference is the target; a huge seed space alone does not bring variety (the lesson of No Man's Sky's launch).
- **Control surface**: seed, parameters, tags; each parameter must visibly move the output (controllability test).
- **Authored plus generated**: hand-made set pieces with generated filler; templates and symmetry; the player places, the generator decorates (Townscaper).
- **Readable systems** under random layouts; a few fixed secrets make the world feel real.
- **Constructive vs generate-and-test vs search**: constructive is fast and needs guarantees by design; generate-and-test is valid but needs a retry cap; search-based (Togelius) and MAP-Elites optimise a fitness, so ask how the optimiser would cheat each metric.
- **Whether to generate at all** belongs to ludowright's procgen kb.

## Production lesson (scan 2026-12-18)

Alexander Birke (Sea of Rifts) at an 80.lv write-up: how long a generator takes to build and how easily non-programmers can add content to it matter as much as the algorithm. Prefer data-driven inputs (JSON tiles, grammars, loot tables, as procwright's `wfc`, `grammar`, `loot` take) over hard-coded rules. https://80.lv/articles/game-developer-on-best-practices-for-procgen-in-commercial-games
