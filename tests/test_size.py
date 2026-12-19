"""Package size budget (Mark's rule: packages stay small enough to read).

Guards the always-loaded text and flags pcg.py growth. Budgets and the split
plan: ai-docs/decisions/2026-12-19-package-size-budget.md.
"""
import os, re, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "skills", "procwright")
DESC_MAX = 1024          # hard limit of the skill loaders
SKILL_BODY_MAX = 16000   # chars of SKILL.md body loaded when the skill fires
PCG_MAX_BYTES = 650000   # split trigger; see the decision record


def _read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


class SizeBudget(unittest.TestCase):
    def test_description_under_limit(self):
        fm = _read("SKILL.md").split("---")[1]
        d = re.search(r"^description:\s*(.*)$", fm, re.M).group(1).strip().strip('"')
        self.assertLessEqual(len(d), DESC_MAX)

    def test_skill_body_budget(self):
        body = _read("SKILL.md").split("---", 2)[2]
        self.assertLessEqual(len(body), SKILL_BODY_MAX)

    def test_pcg_split_trigger(self):
        size = os.path.getsize(os.path.join(ROOT, "scripts", "pcg.py"))
        self.assertLessEqual(size, PCG_MAX_BYTES,
                             "pcg.py passed the split trigger: do the planned module split")


if __name__ == "__main__":
    unittest.main()
