# 2026-12-19 wiki backfill chunk 2 (child 75)

- Wiki pages, Recipes and Gallery entries plus images for poisson, wfc, rooms, path, dmap, populate, roads, autotile; all eight pages return 200.
- roads and autotile render through their own `--sheet`/`--png` flags (JOBS). The other six only print JSON or glyph grids, so `tools/wiki_gallery.py` gained RENDERS: small drawing functions that import pcg and call its own functions (poisson, wfc, room_graph, astar, dijkstra_map, populate) with fixed seeds, then write through `pcg.write_png`. Use the same pattern for later non-image commands (sokoban, puzzles, text generators).
- The pipes example tileset only permits straight runs and crossings, so the wfc image is a plaid of full-length pipes; a richer example tileset would make a better picture (noted, not done).
- `python -c` / heredoc writes from Python on Windows default to CRLF; normalise to LF before committing.
