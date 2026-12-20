# Audio players on the GitHub wiki (tested 2026-12-19)

Question: can a GitHub wiki page show an in-page audio player for procedural-audio examples?

Tested on m4bwav/procwright.wiki with a throwaway page (since deleted):
- `<audio controls src=...>` with an absolute raw URL or a relative path: stripped from the rendered HTML, nothing shows.
- `<video controls src=...>`: stripped too.
- A plain markdown link `[x](audio/x.mp3)`: works. github.com/OWNER/REPO/wiki/audio/x.mp3 answers 302 to raw.githubusercontent.com/wiki/OWNER/REPO/audio/x.mp3, served `Content-Type: audio/mpeg`, so the browser opens its own player and plays it.

Rule adopted: commit MP3s (96 kbps, via ffmpeg) to the wiki repo's `audio/` folder and link them as "▶ Listen" on the generator page, the Recipes entry and the Gallery entry. WAVs are not committed (3-4x larger). `tools/wiki_gallery.py` renders the AUDIO jobs into `<wiki-clone>/audio`.

Not tried: user-attachments videos (they play inline in issues/READMEs but need a browser upload, not scriptable from the CLI) and README `<video>` of a release asset. If an inline player is ever required, that is the route to test next, in the repo README rather than the wiki.

## Update 2026-12-19 (child 87): MP4 with synced video, inline via user attachments

Owner correction: every audio example ships as an H.264+AAC MP4 with a video that highlights each part as it plays. Tested live on m4bwav/procwright.wiki (throwaway page Mp4-test-c87, deleted after):
- Bare `https://github.com/OWNER/REPO/wiki/audio/x.mp4` URL, bare raw.githubusercontent URL, `![x](audio/x.mp4)`, `<video src=raw>`: none renders a player. Raw wiki files are served `Content-Type: application/octet-stream`, so the old MP3 links in fact downloaded rather than played in some browsers.
- A bare `https://github.com/user-attachments/assets/<uuid>` URL alone on its own line: renders `<video controls>` with a signed private-user-images URL, also for anonymous visitors. Verified all eight sfx embeds serve bytes identical to the local MP4s (sha1).
- Upload route that works from an agent: Claude in Chrome, open any PR or issue page of the repo, find the hidden file input of the comment box (`input[type=file]#fc-new_comment_field`, ref via `find`), `file_upload` the MP4s (files must sit in a folder shared with the session; 10 MB per call), read the asset URLs from `#new_comment_field`, clear it, never post. The new-issue page has no file input until clicked (native picker), so use a PR/issue conversation page. The asset 404s for an anonymous HEAD until a page references it, then renders fine.
- The uploaded URL order equals the file order given to file_upload.
Map of the current assets is in the wiki pages themselves; the MP4 files are committed to the wiki's audio/ folder as the source.
