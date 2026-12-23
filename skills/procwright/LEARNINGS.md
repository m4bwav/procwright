# Learnings: procwright

Related: [RESEARCH.md](RESEARCH.md), [CHANGELOG.md](CHANGELOG.md), [TESTS.md](TESTS.md).

Procedural lessons for [SKILL.md](SKILL.md), carried in from the owner's generator repos on 2026-12-18. Format: MAINTENANCE.md (LEARNINGS-FORMAT). Newest first.

### L-006 · 2026-12-18 · `optional-feature-own-stream`
- Trigger: mapwright added cover density and dungeon branches without changing existing maps.
- Hypothesis: a feature that draws from the base stream shifts every later draw.
- Rule: each optional feature draws from its own stream; with the feature off, output is byte-identical to the old version. Check by hashing before and after.
- Evidence: mapwright `gen dungeon --branches` byte-identical on seeds 1, 5, 9, 13, 21, 30 without the flag. Again 0.52.0: `streets --field` uses Rng(seed, "streets-field"); fieldless golden 28be843e0e07d4e3 unchanged.

### L-005 · 2026-12-18 · `derived-flags-out-of-scoring`
- Trigger: mapwright port flags had to leave seeded maps in place.
- Hypothesis: a new field that feeds a score moves the ranking, and with it every later draw from the same stream.
- Rule: keep new derived fields out of anything that feeds later draws or scores; compare old and new with the new keys stripped.
- Evidence: mapwright seed 7, 1600 cells, all files identical after stripping `port`.

### L-004 · 2026-12-18 · `bars-over-seeds-not-one-seed`
- Trigger: a mapwright climate bar passed seed 7 and failed 3 of 9 other seeds.
- Hypothesis: a bar tuned on one seed fits that seed.
- Rule: every quality bar is judged over a seed sweep (12 or more), with the failing seeds named.
- Evidence: mapwright LEARNINGS, climate model 2, 2026-11-16.

### L-003 · 2026-12-18 · `golden-never-regenerated`
- Trigger: UniverseGenerator and seeded-random-utilities promise the same sequence across versions.
- Hypothesis: a golden file written again from new code agrees with any mistake in that code.
- Rule: golden files are recorded from the released build and never regenerated to make a test pass; an output change adds a generator version.
- Evidence: seeded-random-utilities 2.0.0 replays 322 cases from 1.1.4; rand-seed 3.0.0 silently changed sfc32.

### L-011 · 2026-12-18 · `eval-windows-no-shell`
- Trigger: procwright 0.2.0 eval run.
- Hypothesis: `claude plugin eval` cannot run cases that grant Bash on Windows; `--case` keeps only the last glob given.
- Rule: run trigger, decoy and outcome cases on Windows without `--allow-tools`; run action cases on Linux or macOS. Use one `--case` glob per call.
- Evidence: every run refused with "sandbox required but unavailable"; two `--case` flags ran only outcome-1.

### L-002 · 2026-12-18 · `mono-float-double`
- Trigger: UniverseGenerator capture on Unity 6000.6.0f1.
- Hypothesis: runtimes keep float intermediates in different precision, so the last bit depends on the compiler.
- Rule: compute in double and round once; never compare single-precision float results across editor and player.
- Evidence: 1,188 last-bit mismatches with float maths, 0 of 200 systems after the change.

### L-001 · 2026-12-18 · `python-hash-salted`
- Trigger: mapwright word seeds ruling 2026-11-14.
- Hypothesis: Python salts the hash of a str for each process, as a guard against collision attacks.
- Rule: derive seeds with blake2b of normalised text, never `hash()`.
- Evidence: `hash()` on str differs per process unless PYTHONHASHSEED is set; `pcg.py determinism` runs with two different values.

### L-007 · 2026-12-19 · `decide-on-printed-value`
- Trigger: galaxy 0.29.0, `galaxy --range 20` reported 587 rule breaks.
- Hypothesis: the check reads the printed number, and the decision was made on another one.
- Rule: when a stats pass re-checks a rule from the emitted output, round first and decide (kind, flag) on the rounded value; rounding after the decision makes the re-check disagree at small magnitudes.
- Evidence: orbits rounded to 3 decimals for M dwarfs; switched to 4 significant figures decided on the printed value, rule_breaks 0 over 20 seeds.

### L-009 · 2026-12-19 · `version-bump-targeted`
- Trigger: 0.52.0 bump; a blanket replace of "0.51.1" also rewrote the HANDOFF history line and the kb/generators.md perf table, caught only in `git diff --stat`.
- Hypothesis: an old version number also stands in history, which must not change.
- Rule: bump only plugin.json, .claude-plugin/plugin.json, SKILL.md metadata.version and pcg.py VERSION (test_version_matches_plugin checks these); add the HANDOFF state line by hand.
- Evidence: child 58 session, HANDOFF diff restored with `git checkout`.

### L-008 · 2026-12-19 · `release-only-after-merge-confirmed`
- Trigger: 0.43.0 hand-over; `gh pr merge` run seconds after a force-push answered "Pull Request is not mergeable" (mergeable UNKNOWN), and the chained `gh release create` still tagged the old main SHA.
- Hypothesis: GitHub works out in the background whether a pull request can be merged, and a chained command does not wait for that.
- Rule: merge, then read `git rev-parse origin/main` after a fetch and check its subject is "Merge pull request #N" before `gh release create --target`; never chain the release in the same command as the merge. If the merge says not mergeable right after a push, wait until `gh pr view N --json mergeable` is MERGEABLE.
- Evidence: release v0.43.0 first pointed at 59061b3 (0.42.0 merge); deleted with `gh release delete v0.43.0 --cleanup-tag`, re-created at 27bd4005 after the merge went through.

### L-010 · 2026-12-19 · `new-family-needs-description-words`
- Trigger: sfx (0.73.0) eval trigger-56 scored with 0.67 until the SKILL.md description named "music and sound effects" and 'seeded 8-bit sound effects'; then 1.00 (trigger-55 still 1.00).
- Hypothesis: routing reads only the description, and nothing in it named sound.
- Rule: a generator outside the description's existing families (audio, new media) needs its words in the description before its trigger eval. The description sits at ~1005 of 1024 chars: trim an existing list item to make room, and check the length (`len` of the description string) before running the eval.
- Evidence: evals/results 2026-12-19T23-40 (0.67) vs 23-57 (1.00).
