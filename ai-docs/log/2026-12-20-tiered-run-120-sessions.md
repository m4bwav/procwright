# 2026-12-20 tiered run ended at 120 of 140 sessions

Grandparent ran 12 parents x 10 children. procwright 0.4.0 -> 0.106.0; sfxwright 0.19 -> 0.29, musicwright 0.1.63 -> 0.1.73, wikiwright 1.2 -> 1.4, evergreen 1.26.0. Stopped at Mark's request (usage).

Lessons:
- Subagent children running `evergreen.py wrapup` without `--session` harvest the parent's transcript.
- Children drift to "one more generator" unless the parent names the item each round; parent steering lines worked.
- Chrome was never connected for 4 batches; MP4 uploads need Mark to open Chrome first.
- Rules broken more than once: merging before CI, hand-made musicwright release, pushing to a shared wiki clone, taskkill by image name. Guards now in the continue prompt.
Gaps closed by ai-docs/plans/2026-12-20-close-run-gaps-prompt.md.
