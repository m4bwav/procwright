# GitHub wiki (2026-12-18)

## Summary
The procwright GitHub wiki: where it lives, its pages and how its examples were verified. Later version updates are listed in HANDOFF.md and the wiki's Versions page (0.53.0 on 2026-12-19).

Wiki: https://github.com/m4bwav/procwright/wiki, describes 0.2.0. Working copy: `../procwright.wiki` (sibling clone, pre-push hook runs wikiwright `check --partial`).

Pages: Home, Getting-Started, Commands, Determinism, Evaluation, Versions, _Sidebar, _Footer. First page was saved through the browser (no API makes the wiki repo).

## Verification
- `2026-12-18-wiki-verify.sh` runs every page example against `pcg.py` from tag v0.2.0, in a scratch folder holding pcg.py, the files from `skills/procwright/examples/` and the two keylock grids saved here (`-lock.txt`, `-lock2.txt`). Output: `2026-12-18-wiki-verify.out.txt`.
- The 0.1.0 commands were also run under tag v0.1.0: identical output except `--version`.
- Windows 11, Python 3.14.6 only. Linux, macOS and older Pythons not tested; the pages say so.
- wikiwright check 0 errors; outputs 24 checked, 1 skipped (abridged `rooms` line); live 6 pages, 0 failures. Unit tests: 23 pass.

## Facts the README lacks (now on the wiki)
- `cave`/`bsp`/`walk` with `--out` print nothing.
- `noise` prints the raw range; the PNG is min-max normalised.
- keylock letters: lower-case key, upper-case door; S and E reserved.
- `markov` excludes training words.

## Inaccuracies in shipped docs
1. README lists `seed` and `poisson` as "also", and does not mention `chunks`, `rooms`, `keylock`, `erode` added in 0.2.0.

## Update procedure
Bump the tag in the script, run it, `wikiwright.py diffout` old vs new output, fix changed pages, update Versions, Home ("This wiki covers"), and _Footer version and date (these name the version), then check, outputs, push, live.
