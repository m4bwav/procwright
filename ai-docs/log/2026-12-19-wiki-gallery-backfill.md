# 2026-12-19 wiki Gallery, Recipes and backfill rule

Owner rule from Mark: every generator gets a wiki page, a Recipes entry, a Gallery entry with images, and a README mention if notable. Codified in AGENTS.md (Definition of Done) and continue prompt step 2; HANDOFF Next item 1 holds the backfill checklist (43 left).

Built `tools/wiki_gallery.py` (fixed-seed pcg.py jobs -> wiki images/, ~10 s for 21 images). Wiki now has Gallery, Recipes and Generator-<cmd> pages for the 16 grid generators plus noise, erode, voronoi, lsys; every example command was run before push and pages return 200. Pages were written by a throwaway script; later chunks can follow the same page shape (see Generator-cave.md).
