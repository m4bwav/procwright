# Determinism

The seed promise: same seed and generator version give the same output on every run, OS and runtime. Learned the hard way in the owner's UniverseGenerator, seeded-random-utilities and mapwright; confirmed by the 2026-12-18 survey.

## Rules

1. **Own PRNG, specified exactly.** SplitMix64 (pcg.py), PCG32 or xoshiro. Library RNGs change between versions: Python promises only `random()` stays reproducible; .NET does not promise `System.Random` sequences across versions, and seeded `System.Random` folds the sign (`s` and `-s` give one sequence). A dependency's upgrade can change numbers too (rand-seed 1.0.1 changed xoshiro128**, 3.0.0 changed sfc32).
2. **Stable seed hashing.** blake2b, FNV-1a or xxHash of the seed text. Never Python `hash()` (salted per process) or .NET `string.GetHashCode` (randomised on .NET Core). Normalise word seeds (lower case, single spaces) and store the original text.
3. **Hierarchical streams.** child = hash(parent, label, index); one stream per purpose (layout, loot, names). Adding a feature or a draw then shifts nothing else. Optional features draw from their own stream so toggling them leaves the base map byte-identical.
4. **Coordinates, not sequence, for infinite worlds.** value = hash(seed, chunk_x, chunk_y). Test: generate chunks in shuffled order and compare with a sequential run.
5. **Decide on integers.** `below(n)`, `chance(num, den)`, integer weights. Quantise a continuous value before it decides (`int(d*4096) < below(4096)`).
6. **Platform-safe maths.** + - * / and sqrt are correctly rounded everywhere; sin, exp, pow, log, atan2 come from each platform's libm and can differ in the last bit; FMA and fast-math too; GPUs differ. Unity's editor Mono evaluated float expressions in double where IL2CPP rounds per op (measured 1,188 mismatched values in one capture). Compute in double, round to fixed decimals before storing, comparing or hashing.
7. **Order.** Sort set and dict contents before drawing over them. Never draw inside an unordered parallel loop.
8. **Content randomness rolled at generation**, not on open: a chest rolled when opened breaks shared and daily seeds.
9. **Version the generator.** A change to any seed's output adds a version and keeps the old one selectable; golden files per version, never regenerated to make a test pass. Golden tests list explicit fields, so a new field adds a file instead of changing one.
10. **Never touch the host's global RNG** (`UnityEngine.Random.InitState`) from a library; never `Guid.NewGuid` in generated objects.

## Tests

- Golden seeds: hash of output for seeds 1..N, checked on every OS in CI.
- Two processes, different `PYTHONHASHSEED`: `PCG determinism <cmd> ...` does this.
- Chunk-order test (rule 4); part-equals-whole test: generating `galaxy/7/system/31` alone equals the same system inside its galaxy.
- Canary: a planted change must turn the golden test red.
- Field report 2026-12-16: "Same seed, 5 launches, 5 different dungeons in Godot 4.7.2" (https://www.reddit.com/r/proceduralgeneration/comments/1ym2dhf/ , thread body not readable by fetchwright). The everyday version of rule 1: a global or unseeded RNG somewhere in the pipeline. `PCG determinism` catches it.
