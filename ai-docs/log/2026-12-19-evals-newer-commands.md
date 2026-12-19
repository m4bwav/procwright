# 2026-12-19 · evals for newer pcg.py commands

op: test. Added trigger-4 (loot), trigger-5 (maze + dmap), trigger-6 (erode), decoy-2 (fractal, fractalwright), decoy-3 (procgen-or-not, ludowright) to evals/ and skills/procwright/evals/evals.json. trigger-4 failed 0/3 until the description named loot tables; then 3/3. All others 3/3. Gotcha: `claude plugin eval` keeps only the last `--case` flag; run one case per call. Record: skills/procwright/TESTS.md T-20261219-1.
