# 2026-12-19 child 81: wiki backfill, ten text generators

- Wiki pages, Recipes and Gallery entries for crossword, grammar, markov, verse, conlang, history, saga, dialogue, quest, creature (wiki commit pushed, pages return 200).
- tools/wiki_gallery.py: SVG_RENDERS + text_card() for text generators. SVG, not PNG, because conlang/saga output has IPA and accents the 3x5 PNG font cannot draw. `_cliu` forces PYTHONIOENCODING=utf-8; the plain `_cli` decodes with the Windows console code page.
- Remaining backfill: affix loot pieces cards cocktail rhythm chords planet.py voxcave.py.
