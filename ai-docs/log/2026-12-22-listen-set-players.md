## [2026-12-22] change | The listen-checks set now has audio players

The set `ask/2026-12-20-run-listen-checks` only linked to wiki pages, so its questions had no audio player. Twelve of its 13 questions now carry the clips (90 in total, in the set's `clips/` folder); no answers existed yet, and none were lost.

- Chip and sfxwright clips are the audio track of the wiki MP4s, copied without re-encoding. Ambience loops were rendered again (seed 1, 8 s) and joined twice, so the wrap is at 8.0 s.
- The sfxwright question asked about chip clips in its Sound gallery. There are none (sfxwright has only notes on the chips), so it now asks about its four retro presets.
- The Gallery question still links to the wiki: it asks about page layout.
- askwright's lint now refuses a listen question with nothing to play (`no-player`).
