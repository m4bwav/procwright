# HANDOFF: procwright

State 2026-12-18: 0.2.0 released (public m4bwav/procwright, tag v0.2.0), installed as procwright@mark-local. 23 unit tests pass. Evals recorded in skills/procwright/TESTS.md (T-20261218-1). Banner is pcg.py terrain; logo, favicon and icon are pcg.py noise.

## Next, in order
1. Upload the social preview: centre 1280x640 crop of `.github/images/banner.jpg` (regenerate with Pillow if the scratch copy is gone), via the browser file_upload tool on the repo Settings page; check `usesCustomOpenGraphImage` with gh api graphql.
2. Wiki via wikiwright (Home, Getting started, Commands for every pcg.py subcommand, Determinism, Evaluation, Versions).
3. Run action-1 on Linux or macOS (`claude plugin eval . --no-publish --trust-plugin --allow-tools Bash Write --case "action-*"`) and record it.
4. Optional pcg.py ideas: thermal erosion, Voronoi regions with Lloyd relaxation, A* path cost on grids, `range` for `rooms` metrics (cycles, depth).
5. First everscout scan of the `procgen` beat and the first harvest that targets procwright; fold findings into kb.

Nothing waits on Mark.
