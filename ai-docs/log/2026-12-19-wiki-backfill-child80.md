# 2026-12-19 wiki backfill, child 80

- Wiki pages, Recipes and Gallery entries with images for racetrack, ship, sokoban, nonogram, kakuro, slitherlink, starbattle, hashi (wiki commit 63f8cc5, pages live).
- tools/wiki_gallery.py: new RENDERS for those 8, plus helpers `text_grid` (glyph grid with a 3x5 digit font), `glyphs`, `_side`, `_cli` (runs pcg.py and returns stdout).
- Gap found: `kakuro` at defaults (9x9, --white 0.75) keeps small puzzles, 8 to 28 white cells over seeds 1-8 (seed 1 has 13); the gallery uses seed 4. Worth a look: the edit loop or largest-region step seems to shrink the white area a lot.
