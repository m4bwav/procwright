# 2026-12-19 child 88: wikiwright audio and page-length rules; procwright wiki split

- wikiwright 1.3.0 (PR m4bwav/wikiwright#48, release v1.3.0, installed and cachecheck equal): audio examples ship as synced-highlight MP4 user attachments; `check` flags audio links, media tags and non-attachment MP4s, and warns on long pages (250 non-blank lines, 15 images/players).
- procwright wiki: Gallery and Recipes split into 7 category sub-pages each via `tools/wiki_gallery.py --split` (tests/test_wiki_split.py); sidebar links the sub-pages; `wikiwright.py live` 90 pages, 0 failures.
- No procwright release: only tools/, tests/ and AGENTS.md changed, nothing shipped in the plugin.
- Open: Commands.md (1043 lines) and Gallery-Audio (18 players) still warn as long.
