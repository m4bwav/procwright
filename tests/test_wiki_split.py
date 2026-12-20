"""tools/wiki_gallery.py --split: category sub-pages, index and sidebar, idempotent."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import wiki_gallery as wg  # noqa: E402


def w(d, name, text):
    with open(os.path.join(d, name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        w(self.d, "Gallery.md", "Intro line.\n\n## [Cave](Generator-cave)\n\n![cave](images/cave.png)\n\n"
                                "## [Sfx](Generator-sfx)\n\n![sfx](images/sfx.svg)\n\n```\n## not a heading\n```\n")
        w(self.d, "Recipes.md", "Recipes intro.\n\n## Caves\n\nSee [Cave](Generator-cave).\n")
        w(self.d, "_Sidebar.md", "- [Recipes](Recipes)\n- [Gallery](Gallery)\n")

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_split(self):
        subs = {b: wg.split_pages(self.d, b) for b in ("Gallery", "Recipes")}
        wg.sidebar_links(self.d, subs)
        return subs

    def read(self, name):
        return open(os.path.join(self.d, name), encoding="utf-8").read()

    def test_split_index_and_sidebar(self):
        subs = self.run_split()
        self.assertEqual(subs["Gallery"], ["Gallery-Dungeons", "Gallery-Audio-Sfx"])
        self.assertIn("## not a heading", self.read("Gallery-Audio-Sfx.md"))
        idx = self.read("Gallery.md")
        self.assertTrue(idx.startswith("Intro line."))
        self.assertIn("(Gallery-Dungeons)", idx)
        self.assertIn("images/cave.png", idx)
        self.assertIn("  - [Sound effects](Gallery-Audio-Sfx)", self.read("_Sidebar.md"))
        self.assertIn("  - [Dungeons and caves](Recipes-Dungeons)", self.read("_Sidebar.md"))

    def test_idempotent(self):
        self.run_split()
        before = {f: self.read(f) for f in os.listdir(self.d)}
        self.run_split()
        self.assertEqual(before, {f: self.read(f) for f in os.listdir(self.d)})

    def test_unmapped_section_refused(self):
        w(self.d, "Gallery.md", "x\n\n## [New](Generator-zzz)\n")
        with self.assertRaises(SystemExit):
            wg.split_pages(self.d, "Gallery")


class RecipeTests(unittest.TestCase):
    """--recipes: description before and command block after every gallery item (wikiwright L-174)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        w(self.d, "Generator-cave.md", "# Cave\n\n`cave`: random rock then smoothing passes. Second sentence.\n")
        url = "https://github.com/user-attachments/assets/b7ac13b9-bbd5-46df-8c11-eeab47224e18"
        w(self.d, "Gallery-Dungeons.md", "Intro.\n\n## [Cave](Generator-cave)\n\n![cave](images/cave.png)\n\n"
                                         "## [Sfx](Generator-sfx)\n\n**coin**\n\n" + url + "\n\n```sh\nstale\n```\n")

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_adds_description_and_commands_idempotently(self):
        cmds = {"cave": ["pcg.py sheet cave --seeds 8"], "sfx-coin-seed1": ["pcg.py sfx --preset coin --seed 1"]}
        changed, unknown = wg.add_recipes(self.d, cmds)
        self.assertEqual((changed, unknown), (1, []))
        text = open(os.path.join(self.d, "Gallery-Dungeons.md"), encoding="utf-8").read()
        self.assertIn("Random rock then smoothing passes.\n\n![cave]", text)
        self.assertIn("![cave](images/cave.png)\n\n```sh\npcg.py sheet cave --seeds 8\n```", text)
        self.assertIn("```sh\npcg.py sfx --preset coin --seed 1\n```", text)
        self.assertNotIn("stale", text)
        self.assertEqual(text.count("**coin**"), 1)  # the label is the player's description
        self.assertEqual(wg.add_recipes(self.d, cmds), (0, []))

    def test_every_audio_job_has_a_mapped_attachment_or_none(self):
        import json
        att = json.load(open(wg.ATTACH, encoding="utf-8"))
        stems = {s for s, _ in wg.AUDIO}
        for k, v in att.items():
            if not k.startswith("_"):
                self.assertIn(v, stems, k)


if __name__ == "__main__":
    unittest.main()
