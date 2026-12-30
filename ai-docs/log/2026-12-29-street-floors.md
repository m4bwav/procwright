# 2026-12-29: floors for the buildings of `streets` (0.107.0)

- `streets --floors N`, `pcg.lot_floors()`, `pcg.floors_stats()`. Built from ch. 4 of Alain Bertaud, *Order without Design*, after testing the claim on US tracts and on single buildings of New York and Chicago (R-20261229-1).
- Dead end: bisecting the height of the centre up to N left the tallest building short of N when no lot stands near the centre (25 for `--floors 58`). The search now runs far above N, on the log.
- Distance share grows with N (0.09 at 12, 0.28 at 45, 0.44 at 100): the spread is fixed and the fall is not. Real cities to 58 floors showed 0.14 to 0.29.
- Wiki: gallery job `streets-floors` is in `tools/wiki_gallery.py`; the page Generator-streets, its Gallery and Recipes entries follow the merge.
