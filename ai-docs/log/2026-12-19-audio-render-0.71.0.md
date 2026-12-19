# 2026-12-19 audio render 0.71.0 (child 84)

- Owner request: playable audio examples for every procedural-audio generator; procwright, musicwright and sfxwright cross-pollinate. Multi-child plan at the top of HANDOFF Next (item 0).
- Built: `rhythm --wav/--bpm`, `chords --wav/--bpm` (stdlib `wave`, xorshift noise drums, additive tones, -1 dBFS peak, byte-identical per seed); AUDIO jobs in tools/wiki_gallery.py write WAV + MP3 (ffmpeg) to `<wiki>/audio`; AGENTS.md Definition of Done item 6.
- Wiki: Listen sections on Generator-rhythm and Generator-chords, Listen links in Recipes and Gallery; 4 MP3s in wiki `audio/`; every page 200, every MP3 `audio/mpeg`.
- Finding: GitHub wikis strip `<audio>` and `<video>`; a relative link to an MP3 redirects to raw.githubusercontent and plays in the browser player. Note: ai-docs/notes/2026-12-19-wiki-audio-players.md.
- Gotcha: ffmpeg cannot read an SVG as a still for an MP4 (`Error opening output file ... Invalid argument`); MP4 route dropped since links play.
- Eval cases live in `evals/<id>/` (case.yaml, prompt.md, graders/), not only skills/procwright/evals/evals.json; `--case trigger-54` found nothing until the folder existed.
- Eval trigger-54 (`--ablation with-without`): with 1.00 (3/3), without 0.00 (0/3), delta +1.00, 594 s, $1.59.
