# 2026-12-20 child 117: weak gallery images, crossword 13x13

- op: quality. tools/wiki_gallery.py: new renders for constellation, racetrack, ecosim and autotile (autotile moved from the `autotile --png` job, which draws a seamless tiling that looks like a plain cave, to `render_autotile`, which colours each wall cell by its blob-47 tile and shows the 47-tile atlas). Helpers `_thick`, `_disc`, `_blob_tile`, `_hue`. Wiki images and Gallery descriptions/recipes updated, wikiwright check 0 errors.
- Crossword 13x13: 50/50 seeds (1-50) fill with the default tries=20; 30 first try, max 7 tries, ~1 s average. The 0.61.0 log's "fails about half the time" was the per-pattern rate. New test_13x13_fills. No pcg.py change.
- Visual-check: wiki Gallery-Patterns-and-space, Gallery-Levels, Gallery-Terrain-and-nature.
