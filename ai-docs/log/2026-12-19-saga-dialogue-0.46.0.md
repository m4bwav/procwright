# 2026-12-19 saga dialogue 0.46.0

- op: build. `saga --dialogue`: one `dialogue`-format graph per quest giver (greet, hub with `Tell me of the year Y` per hook, event node told in the seed's names, quest node with strategy and first step; accept ends `quest:<n>`, refuse/back set `done_h<n>`). New pcg.saga_dialogues, saga_dialogue_stats, cl_cap.
- Checks: dialogue_stats per graph; each hook offered exactly once by its own giver's ruler; `quest:<n>` ending reachable; event text has the hook year. Included in `saga --stats` and `saga --range` (range 30: 0 rule breaks, 30 distinct).
- Fix: names with a leading glottal mark capitalise the next letter (`'Adu`). Spell-back check compares lowercased, so unaffected. Only those conlang/saga names moved; minor bump.
- Wiki: saga section (0.45.0, skipped by the previous session) plus --dialogue, Versions 0.45.0/0.46.0, footer 0.46.0.
- 105 tests. Eval trigger-32 (quest giver offers quest in a branching conversation, checked).
- Note: `claude plugin eval` in a new worktree needs `--trust-plugin` when run non-interactively, else it exits at once with "not a trusted plugin directory".
