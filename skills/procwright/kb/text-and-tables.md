# Text, names and tables

- **Tracery grammars** (Kate Compton; `PCG grammar file.json`): `{"origin": ["#hero# found #item.a#"]}`, modifiers `.capitalize .a .s`. `--lint` lists undefined and unreachable symbols. Every symbol needs a fallback so every expansion yields a line. Recursion is capped.
- **Weighted, conditional rules** (shipped colony-sim pattern, ludowright procgen 24): one rule per line, a weight, conditions on facts the caller passes (no blood for a machine), priority tiers so specific rules win.
- **Markov names** (`PCG markov words.txt --order 2`): order 2-3 for names; lower is gibberish, higher copies the corpus. Always filter out training words, and check against a denylist of names from other worlds (edit distance one for words of five letters or more).
- **Name generators as tables**: syllable or part lists per culture (the owner's RandomNameGeneratorLibrary and UniverseGenerator's StarName are worked examples); keep one stream for names so other changes do not rename everything.
- **Loot and quest tables**: integer weights, tiers and rarity relative within an area; pity timers or weighted repeat reduction for key events; roll at generation.
- **Items with affixes** (Diablo, Path of Exile style): rarity tier sets the affix count and a value budget; affixes come from pools by weight without replacement, one per exclusion group (no two fire-damage prefixes), capped per prefix/suffix slot, gated by minimum tier; check every batch for group clashes and overspends. `pcg.py affix spec.json --stats`.
- **Event logs to text**: generate history first, then justify it (Caves of Qud); text that recalls what happened beats free invention.
- **LLMs**: good at writing generators and grammars, bad at holding exact constraints; at runtime have the model choose among enumerated options and let code place them, then validate.
