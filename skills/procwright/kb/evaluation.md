# Evaluating a generator

Judge the distribution, never five outputs. The PCG Benchmark (Khalifa et al., FDG 2025) scores quality, diversity and controllability; use the same three headings in reports.

1. **Determinism.** Golden hashes for seeds 1..N; two processes (`PCG determinism ...`); chunk order (`PCG chunks --kind simplex`); second OS in CI.
2. **Quality = invariants.** Every necessary guarantee as a check over every seed: connected (`PCG connect`), solvable (BFS, or BFS over key state with `PCG keylock`), counts in range, no spawn in danger. Report the failure rate and the reject rate of generate-and-test loops, and the attempts per accepted seed.
3. **Expressive range** (Smith and Whitehead 2010): pick two or three metrics a player would notice (floor share, path length, branches, density) that are not just the input parameters; run 200-1,000 seeds (`PCG range <gen> --seeds 500 --csv out.csv`); report p05, p50, p95 and a 2D histogram (`--heatmap heat.png --x floor_share --y span_path`). Sample until the distribution stops moving.
4. **Diversity.** Distinct outputs (pcg.py reports it), mean pairwise distance (`PCG range <gen> --diversity`: share of differing cells), tile-pattern distribution against hand-made exemplars (KL divergence). Low spread = oatmeal.
5. **Controllability.** Change one parameter; the metric histogram must move the way the parameter promises.
6. **Look.** A contact sheet of 16-64 seeds in one image (`PCG sheet <gen> --out sheet.png`); show it to the user. Look for sameness, artefacts and outliers, then add a metric for anything you saw.
7. **Players.** A sample played by a person; agents check playable, people check fun.

Write the same tests in the user's language for their generator: golden seeds, invariant sweep, metric histogram.
