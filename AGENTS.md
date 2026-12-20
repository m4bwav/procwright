# AGENTS.md

Rules for any AI agent working in this repository. `CLAUDE.md` imports this file and `.github/copilot-instructions.md` points here.

## What this is

procwright: a cross-agent plugin with one skill, `skills/procwright/`, for procedural content generation. SKILL.md holds the rules and routing; `kb/` holds technique knowledge read on demand (start at `kb/INDEX.md`); `scripts/pcg.py` is the single standard-library CLI; `examples/` holds a tileset, a grammar and a name list. Evergreen companions sit beside SKILL.md (RESEARCH, CHANGELOG, LEARNINGS, TESTS, MAINTENANCE, `evergreen.json`, `evals/evals.json`). Unit tests are in `tests/`; research, the log and the handoff are under `ai-docs/` (start with `ai-docs/HANDOFF.md`).

## Rules

- **The seed promise.** For a given pcg.py version, a command and seed give byte-identical output on every OS. A change that alters any existing command's output is a minor version bump with a CHANGELOG line saying which outputs moved; golden values in `tests/test_pcg.py` change only in that commit.
- pcg.py stays one standard-library Python file (3.9+), UTF-8, LF. Use `Rng` and `seed_int`, never `random`, `hash()` or time. Every change gets a test. Run `python -m unittest discover -s tests` before committing.
- The kb paraphrases sources with citations; quotes under about ten words.
- Keep SKILL.md under 200 lines.
- Evergreen unit: read `skills/procwright/evergreen.json` before editing; log every change in the skill's `CHANGELOG.md`, lessons in `LEARNINGS.md` with Trigger and Hypothesis.
- A release bumps the version in `.claude-plugin/plugin.json`, `plugin.json`, `VERSION` in pcg.py, `metadata.version` in SKILL.md and the CHANGELOG together, then tags `vX.Y.Z` and publishes a GitHub Release. Parallel sessions release too: `git fetch` and re-pick the next free version just before merging (2026-12-19: 0.22.0 was taken by planet.py while herringbone was in review, PR #44 conflicted). A new trigger eval needs both an `evals/evals.json` entry and a root `evals/<id>/` case folder (copy one), or `claude plugin eval --case <id>` finds nothing.
- Neighbours: mapwright, fractalwright, ludowright, pixelwright, polywright, threewright, sfxwright. Link, never copy.
- Public repository: no person named other than the author credit and published authors, no machine, no absolute local path, no credential. Plain short sentences, relative markdown links. Never brand the plugin as one agent product's.
- No AI attribution anywhere.

## Definition of Done for a new generator or technique (owner rule, 2026-12-19)

A generator is not done until the GitHub wiki (clone https://github.com/m4bwav/procwright.wiki.git) has:
1. its own page `Generator-<command>.md` (what it does, the algorithm in two or three sentences, what to use it for, a verified example command, links to Gallery and Recipes);
2. an entry on its Recipes sub-page (`Recipes-<Category>.md`: goal heading, command, link to the page);
3. an entry on its Gallery sub-page (`Gallery-<Category>.md`) with its image. Gallery and Recipes are short index pages (wikiwright L-173 `split-long-pages`: no page needs more than a few screens): put the generator in `CATEGORIES` in `tools/wiki_gallery.py`, add its sections to the sub-pages, then run `python tools/wiki_gallery.py <wiki-clone> --split` to rebuild the indexes and sidebar links (it refuses a section whose generator has no category). Every gallery item (image or player) has a brief description before it and a code block after it with the exact command and seed (wikiwright 1.4.0 L-174 `gallery-item-recipe`, `check` errors otherwise): run `python tools/wiki_gallery.py <wiki-clone> --recipes`, which writes the first sentence of the generator page as the description where an item has none and refreshes every command block from JOBS, AUDIO or the pcg.py calls a drawn picture makes; it exits 1 and names any item it has no command for. Then run `python <wikiwright>/scripts/wikiwright.py check <wiki-clone>` until it shows 0 errors;
4. one or more images, almost always: add a fixed-seed job to `tools/wiki_gallery.py`, run `python tools/wiki_gallery.py <wiki-clone>/images --only <name>` and commit the image to the wiki repo. Skip only if the output is truly too abstract to picture; text generators get a rendered sample or a chart;
5. a README.md mention if it is worthy of note (new family of technique, headline feature).
6. audio examples ship as MP4 with a synced highlighting video (owner rule 2026-12-19). For audio generators (chords, rhythm, melody, sound effects, any music form): render with the generator's `--mp4` flag (scripts/avclip.py: piano roll / chord strip / drum grid with the sounding part lit, or for sfx the full waveform with a moving playhead and the played part tinted; frames cut from the same event list that made the audio) through the AUDIO jobs in `tools/wiki_gallery.py`. Commit the MP4s to the wiki's `audio/` folder, then upload them as GitHub user attachments (browser: file input on any PR/issue comment box, read the `https://github.com/user-attachments/assets/<id>` URLs, do not post the comment) and put each URL alone on its own line on the generator page, the Recipes entry and the Gallery entry (with a bold label line above it, and the attachment id mapped to its AUDIO stem in `tools/wiki_attachments.json` so `--recipes` prints its command); that is what renders an inline player. A repo or raw link to an MP4 does not (raw serves application/octet-stream). Verify on the live page that each embed is a `<video>` and its bytes match the local file. See ai-docs/notes/2026-12-19-wiki-audio-players.md.
Clone the wiki into a uniquely named folder (e.g. `wiki-<branch>`): parallel children share the scratchpad and a plain `wiki` folder may already hold another child's clone. Run each example command before pushing, check the pages return 200, and add the generator's sidebar entry if the sidebar lists generators.

## Commands

- CI: `.github/workflows/tests.yml` runs the size budget, the golden outputs and the full suite on ubuntu 24.04 (ubuntu-latest has no 3.9 build) and windows, Python 3.9 and 3.12, on every push and pull request. Merge only after CI is green; after any late fix or rebase, rerun the full suite.
- Tests: `python -m unittest discover -s tests` (about 125 s since 0.69.0, past the 120 s default shell timeout: give a 300 s timeout or run it in the background and grep `^(Ran|OK|FAILED)`, since a `| tail` cuts the summary off)
- Plugin manifest: `claude plugin validate .`
- Evals: `claude plugin eval . --no-publish --trust-plugin --case "trigger-*"`

## everlast (session knowledge, load on demand)

- `ai-docs/INDEX.md` lists what past sessions learned here; read `ai-docs/HANDOFF.md` when continuing unfinished work.
