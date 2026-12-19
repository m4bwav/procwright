# Tests: procwright

Test runs for [SKILL.md](SKILL.md). Cases live in `evals/evals.json`. A test passes on evidence (a tool call, a file), never on the transcript's claim. Entry shape: `### T-YYYYMMDD-n · date · harness · env · passed/total`. Newest first.

## Runs

### T-20261218-1 · 2026-12-18 · claude plugin eval (--ablation none) · Windows 11 · 5/5 run, action-1 not runnable here
- trigger-1, trigger-2, trigger-3: 3/3 each (trigger-1 hit the 3-turn cap after firing; the Skill call is the evidence).
- outcome-1: 1/1 (judge: hash() salting and chunk-order points both made).
- decoy-1: 2/3 at first (fired on a D&D world map); description's "Not for" clause sharpened to name world, region and campaign maps with cities and rivers; rerun 3/3.
- action-1: not run. A Bash grant on Windows makes every run refuse to start (no sandbox backend), so action cases need Linux or macOS.
- Cases live as `evals/<id>/` (prompt.md, case.yaml, graders/) generated from `skills/procwright/evals/evals.json`.

Unit tests for pcg.py: `python -m unittest discover -s tests` (23 pass, 2026-12-18, 0.2.0).
