# 2026-12-19 child 97: `sfx --chip GEN` (0.85.0)

- scripts/chip.py 0.4.0: Genesis YM2612 (6 FM ch x 4 ops, 8 algorithms, fb, F-number/block) + SN76489 PSG (3 squares, Sega 16-bit noise LFSR). 0 breaks over 25 seeds x 11 categories; NES/GB/SNES unchanged (their tests pass untouched). TestChipGEN 5 tests.
- Wiki: Generator-chip-GEN, Gallery-Audio-Chips and Recipes-Audio-Chips sections, sidebar. 8 MP4s in the wiki audio/ folder, PENDING inline upload (Chrome not connected), like the 8 SNES clips.
- Gotcha: `tools/wiki_gallery.py OUTDIR --only gen` writes audio to OUTDIR's parent/audio, so pass `<wiki>/images`, not the wiki root.
- Eval case trigger-62 added.
