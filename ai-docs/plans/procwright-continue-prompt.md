# procwright continue prompt

Work in D:/m4bwa/Claude/Projects/Ai/procwright (make a worktree off origin/main per the one-worktree rule).

1. Load state: read AGENTS.md, ai-docs/HANDOFF.md, ai-docs/INDEX.md and skills/procwright/evergreen.json. The skill to use is procwright itself; evergreen-test and evergreen-tune for evals.
2. Work the HANDOFF "Next" list in order. Each pcg.py change gets a unit test and keeps existing seeded outputs byte-identical (or bumps the minor version and says which outputs moved). A new generator or technique is done only when AGENTS.md "Definition of Done" is met: wiki page, Recipes entry, Gallery entry with image(s) from `tools/wiki_gallery.py`, README mention if notable. Every other child takes a wiki backfill chunk (6-8 generators from the HANDOFF backfill checklist) until that checklist is empty.
3. Stop points: publishing to a package registry needs Mark's go-ahead. Questions go on an askwright page, never block.
4. Hand-over: merge your own PRs once tests pass; tag and release when the version is bumped; update the installed copy (first `git pull` the shared clone, which mark-local reads; then `claude plugin marketplace update mark-local` then `claude plugin update procwright@mark-local`). Releasing a sibling plugin (sfxwright, musicwright): read its AGENTS.md versions line first; musicwright publishes from a pushed tag by workflow, so push only the tag there (a hand-made `gh release create` makes the workflow fail; child 92 had to delete and rerun).
5. End: run evergreen-wrapup, update ai-docs/HANDOFF.md, add a log file under ai-docs/log/, then print: `Execute D:/m4bwa/Claude/Projects/Ai/procwright/ai-docs/plans/procwright-continue-prompt.md`
