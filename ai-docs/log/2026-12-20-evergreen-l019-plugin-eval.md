# 2026-12-20 · Evergreen L-019 fixed (child 106)

- `claude plugin eval` keeps only its last `--case` flag, matches `*` only and leaves `claude-eval-*` temp folders.
- Evergreen 1.26.0 adds `evergreen.py plugin-eval <root> --case G...`: one call per glob, refuses brackets and braces, sonnet judge, deletes only its own temp folders. evergreen-test Step 3 now runs the harness through it; L-019 retired.
- PR https://github.com/m4bwav/evergreen/pull/83 (first CI run lost its self-hosted runner; the rerun passed), release https://github.com/m4bwav/evergreen/releases/tag/v1.26.0, installed evergreen@mark-local 1.26.0.
- Also renumbered duplicate RESEARCH IDs R-20261218-1/-2 (union merge) to -4/-5 in evergreen, which fixed a red test on master.
- For procwright: use the wrapper for multi-case eval runs.
