# Harvest first pass for procwright (2026-12-18)

## Summary
First harvestwright pass over procedural-generation repos: 15 GitHub repos shortlisted, none adopted (mostly 3D rendering for threewright or world maps for mapwright); awesome lists too small; Reddit left to the everscout procgen beat.

Tool: harvestwright hw.py 0.32.1, config at ai-docs/harvest/harvest.config.json (target: skills/, subreddit proceduralgeneration).

## What ran
- `hw.py games --topics procedural-generation --since 2026-11-18 --top 15` -> ai-docs/harvest/2026-12-18-games.md (15 repos).
- `hw.py awesome` on guessed list names failed (radcade/awesome-pcg, Mindwerks/wildlife-pcg-catalog: 404). The only GitHub awesome lists for procgen have under 5 stars; not worth a pass.
- Reddit not run in this pass. Correction 2026-12-19: the 'Arctic Shift is last resort' reason was stale; since 2026-12-11 Arctic Shift is the live Reddit lane. The Reddit pass ran 2026-12-19 (ai-docs/harvest/reddit-2026-12.md); r/proceduralgeneration is now covered weekly by the everscout procgen beat and monthly by this harvest. Winners went to HANDOFF Next 3b: golf, pcb, raygun, agate, strata.

## Verdicts (shortlist)
- Most of the 15 are three.js/GLSL scenes (glsl-studies, foliage-mass-prototype, WeedsJS, water-world): 3D rendering, out of scope for pcg.py's 2D standard-library generators. Skip; threewright is the better home.
- trinity-works/frostwind ("nature-grounded world compiler for pixel art"): world maps belong to mapwright. Skip for procwright.
- rhinoc/xprite-phase ("discrete phase-field weathering"): candidate technique for a future 2D grid weathering pass; not read yet. Defer.
- No adopt this pass. Best next candidate stays the polyomino room-sieving generator from kb/levels.md.
