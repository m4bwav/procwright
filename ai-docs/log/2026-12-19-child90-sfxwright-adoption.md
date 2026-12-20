# 2026-12-19 child 90: sfxwright adoption

op: release. procwright 0.78.0: `sfx` presets select, hurt, teleport from sfxwright 0.19.0 retro kinds; existing presets byte-identical (own Rng stream each). Wiki Generator-sfx gains three MP4 players.
sfxwright 0.19.0 took avclip.py 0.1.1 (`--mp4`), SplitMix64 (`--rng splitmix`), `--twice`, `--range`. Its test pins SplitMix(7,"sfxwright","retro") to this repo's Rng values, so a change to pcg.Rng must be mirrored there.
Gotcha: Git Bash rewrites `origin/main:path` in `git show`; prefix MSYS_NO_PATHCONV=1.
