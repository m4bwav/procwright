# 2026-12-31: offspring of two sprites, `scripts/breed.py` (0.108.0)

- Source: a post by @badpantssituation that describes the method in three sentences, no code. Pairing, mixing rule, automaton and checks are our own.
- Dead end: breeding outlined sprites as they are. The automaton copies neighbours, so the dark outline grew into blobs around the body. Now the outline comes off first and is drawn anew.
- Dead end: letting the automaton work freely on mirrored creatures. The children came out lopsided; two mirrored parents now give a mirrored child.
- Real sprite packs hold interlaced and 16-bit PNGs. The reader takes every PNG kind; 36 tiles read the same as with ffmpeg.
- Limit: parents in different poses give lumps that pass every check. The checks prove the child is whole, not that it reads as a thing.
- Open: more than two parents, breeding animation frames alike (same seed over a strip), an aligning step for sprites on different diagonals.
