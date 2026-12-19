# 2026-12-19 package size check

Measured pcg.py (527 KB, 11,131 lines), SKILL.md body (11.7 k chars) and the
description (1018/1024). No split: agents grep pcg.py, and a split would conflict
with parallel chain sessions. Added tests/test_size.py as the guard and split
trigger (650 KB). Decision and split plan: ai-docs/decisions/2026-12-19-package-size-budget.md.
