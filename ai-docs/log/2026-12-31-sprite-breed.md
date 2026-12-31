# 2026-12-31: offspring of two sprites, `scripts/breed.py` (0.108.0)

- Source: a post by @badpantssituation that describes the method in three sentences, no code. Pairing, mixing rule, automaton and checks are our own.
- Dead end: breeding outlined sprites as they are. The automaton copies neighbours, so the dark outline grew into blobs around the body. Now the outline comes off first and is drawn anew.
- Dead end: letting the automaton work freely on mirrored creatures. The children came out lopsided; two mirrored parents now give a mirrored child.
- Real sprite packs hold interlaced and 16-bit PNGs. The reader takes every PNG kind; 36 tiles read the same as with ffmpeg.
- Found by an independent check: crediting a whole pixel to the deeper parent rejected recolours of one sprite 20 times out of 20 (now each pixel has a share), and folding a mirrored child after the automaton overwrote the held part (now folded before and after, and compared at the end).
- Limit: parents with different body plans give lumps that pass every check. The checks prove the child is whole, not that it reads as a thing.
- Open: more than two parents, breeding animation frames alike (same seed over a strip), an aligning step for sprites on different diagonals.
