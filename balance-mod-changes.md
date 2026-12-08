# Balance mod: planned and completed changes

Goal: make the worst Pokémon in a normal Crystal playthrough at least mediocre, or viable in a niche role. Some may end up competitive.
Source list: `underwhelming-pokemon.md` (project files). Status: **done** = merged to master, **in review** = on a PR branch, **planned** = not started.

## Changes made

### Ledyba / Ledian (in review)

Core change: Attack and Special Defense swapped. In Gen 2, Bug, Flying, Normal and Fighting moves all use Attack, so this turns Ledian into a fast physical attacker.

| Stat | Ledyba before | Ledyba after | Ledian before | Ledian after |
|---|---|---|---|---|
| HP | 40 | 40 | 55 | 55 |
| Attack | 20 | **80** | 35 | **110** |
| Defense | 30 | 30 | 50 | 50 |
| Speed | 55 | 55 | 85 | 85 |
| Sp. Atk | 40 | 40 | 55 | 55 |
| Sp. Def | 80 | **20** | 110 | **35** |
| BST | 265 | 265 | 390 | 390 |

Learnset (the swap alone isn't enough: Ledian had no Bug or Flying attack at all, and its punch TMs are special):

| Move | Ledyba | Ledian | Why |
|---|---|---|---|
| Mach Punch (Fighting, 40, priority) | new, Lv 12 | new, Lv 12 | Fits the punching theme; Ledian learns it in later generations |
| Wing Attack (Flying, 60) | new, Lv 26 | new, Lv 18 (learned on evolving) | First STAB attack |
| TM49 Fury Cutter (Bug) | new | new | Bug STAB option |

Files: `data/pokemon/base_stats/ledyba.asm`, `data/pokemon/base_stats/ledian.asm`, `data/pokemon/evos_attacks.asm`.

## Planned (Tier 1: weak on every measure)

| Pokémon | Type | BST | Main problem |
|---|---|---|---|
| Delibird | Ice/Flying | 330 | Learns only Present; low stats; 4× Rock weakness |
| Dunsparce | Normal | 415 | Flat stats, weak level-up moves, no evolution |
| Farfetch'd | Normal/Flying | 352 | Very low BST, no evolution |
| Sunflora | Grass | 425 | 30 Speed, Grass-only movepool, Sunkern is BST 180 |
| Butterfree | Bug/Flying | 385 | Falls off after the early game |
| Beedrill | Bug/Poison | 385 | Weak STAB moves, 40 Def |
| Ariados | Bug/Poison | 390 | 40 Speed, Night Shade as main attack for a long time |
| Yanma | Bug/Flying | 390 | No evolution; best STAB is Wing Attack at 37 |
| Corsola | Water/Rock | 380 | Low stats everywhere, 35 Speed |
| Parasect | Bug/Grass | 405 | 30 Speed, 4× Fire and Flying weakness |
| Lickitung | Normal | 385 | No evolution, 55 Atk, 30 Speed |
| Tangela | Grass | 435 | No evolution, only Defense is good |
| Magcargo | Fire/Rock | 410 | 4× Water/Ground weakness, 30 Speed, 50 HP |
| Aipom | Normal | 360 | No evolution, low stats |
| Furret | Normal | 415 | Low final stats, falls off |
| Wobbuffet | Psychic | 405 | Counter/Mirror Coat only; useless in a playthrough |

Probably left alone (novelty designs): Ditto, Smeargle, Unown, Shuckle.
