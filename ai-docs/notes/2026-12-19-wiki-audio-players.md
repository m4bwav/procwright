# Audio players on the GitHub wiki (tested 2026-12-19)

Question: can a GitHub wiki page show an in-page audio player for procedural-audio examples?

Tested on m4bwav/procwright.wiki with a throwaway page (since deleted):
- `<audio controls src=...>` with an absolute raw URL or a relative path: stripped from the rendered HTML, nothing shows.
- `<video controls src=...>`: stripped too.
- A plain markdown link `[x](audio/x.mp3)`: works. github.com/OWNER/REPO/wiki/audio/x.mp3 answers 302 to raw.githubusercontent.com/wiki/OWNER/REPO/audio/x.mp3, served `Content-Type: audio/mpeg`, so the browser opens its own player and plays it.

Rule adopted: commit MP3s (96 kbps, via ffmpeg) to the wiki repo's `audio/` folder and link them as "▶ Listen" on the generator page, the Recipes entry and the Gallery entry. WAVs are not committed (3-4x larger). `tools/wiki_gallery.py` renders the AUDIO jobs into `<wiki-clone>/audio`.

Not tried: user-attachments videos (they play inline in issues/READMEs but need a browser upload, not scriptable from the CLI) and README `<video>` of a release asset. If an inline player is ever required, that is the route to test next, in the repo README rather than the wiki.
