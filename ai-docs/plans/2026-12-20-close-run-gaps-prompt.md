# Close the three gaps from the 120-session run

Work in the repository root. Make your own worktree off origin/main for each repo you change; never touch the terrain session's planet-* branches or worktrees. Read AGENTS.md and ai-docs/HANDOFF.md first.

The 2026-12-18..20 tiered run (procwright 0.4.0 -> 0.106.0) left three gaps. Close them in order, one PR each, merge your own PRs once checks pass.

1. **No CI on procwright.** Every merge rested on a local test run, and some children reran only part of the suite after a late fix. Add a GitHub Actions workflow (the repo is public, so Actions are free) that runs the full unittest suite, the golden-output test and the size test on push and pull_request, on ubuntu and windows, Python 3.9 and 3.12. Make it a required check on main if the branch-protection API allows it from `gh`; otherwise record that it needs Mark. Add to AGENTS.md: "merge only after CI is green; after any late fix or rebase, rerun the full suite".
2. **Children's wrap-up harvested the wrong transcript.** Subagent children ran `evergreen.py wrapup` with no `--session`, so it read the parent's transcript (reported by children 112 and 115); others wrote the wrap-up by hand. Fix at the source: in chainwright (references/tiers.md child brief) tell each child to pass its own session id (`--session <id>`), and find out how a subagent learns its own id (the transcript file it writes). If evergreen's `wrapup` can detect it is running inside a subagent and pick that transcript itself, do that in a worktree of the evergreen repo instead (with a test). Release and update the installed copies (`claude plugin marketplace update mark-local`, `claude plugin update <name>@mark-local`).
3. **The final wrap-up of the run was skipped, and the decision page was never built.** Build one askwright page with the listen and look checks listed in ai-docs/HANDOFF.md (chip pages Generator-chip-*, Generator-ambience, sfxwright presets, and the new generator and gallery pages), each question with its full URL. If Chrome is connected (`mcp__claude-in-chrome__list_connected_browsers`), first upload the 70 pending MP4s as inline players (tools/wiki_attachments.json, then `wiki_gallery.py --recipes`, wikiwright check before push); if not, leave them in HANDOFF. Also commit and push the two uncommitted vault edits from the run (user/ENVIRONMENTS.md and the earlier vault note, local commit 9b6de8b) once the vault's .git/index.lock is gone; never delete another session's lock.

Stop points: registry publishing needs Mark. Questions go on the askwright page, never block.

End: run the evergreen-wrapup skill (with your own session), update ai-docs/HANDOFF.md, add a log file under ai-docs/log/, then print:
`Execute ai-docs/plans/procwright-continue-prompt.md`
