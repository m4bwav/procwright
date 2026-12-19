# New plugin, not a shared core library (2026-12-18)

## Context
The plugin backlog asked for an overlap check before building a procgen plugin.

## Decision
procwright is its own public plugin and the technique hub; mapwright, fractalwright, ludowright and the media plugins keep their generators and link here for technique and evaluation. No shared library import between plugins (each stays a self-contained install).

## Reasons
The backlog asked for an overlap check first. mapwright's generators are map products with tabletop exports; ludowright's procgen kb answers whether and why to generate; neither covers the technique canon (noise, WFC, L-systems, grammars) or a reusable evaluation loop. A shared core would couple release cycles of seven plugins.

Carried in from the owner's repos: determinism rules (UniverseGenerator kb/rules/determinism.md), golden sequence discipline (seeded-random-utilities), seed hashing, stream-per-feature and seed-sweep bars (mapwright LEARNINGS and references/cities-and-dungeons.md), and the design principles in ludowright kb/procgen.md (linked, not copied).

Name: procwright (decided by the agent; the backlog had none; GitHub name free on 2026-12-18).
