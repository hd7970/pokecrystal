# Balance mod: move number buffs (step 1)

Numbers-only changes in `data/moves/moves.asm`, plus one engine tweak (Fury Cutter's damage cap). No new moves, no learnset or TM changes. Background: `move-review-by-type.md` in the project files.

## Changes

| Move | Type | Before (pow/acc/PP) | After | Main beneficiaries |
|---|---|---|---|---|
| Fury Cutter (TM49) | Bug | 10/95/20 | **20**/95/20, cap lowered (see below) | Every Bug that learns the TM, Scyther, Pinsir |
| Leech Life | Bug | 20/100/15 | **60**/100/15 | Zubat line, Paras, Venonat, Spinarak lines |
| Pin Missile | Bug | 14/85/20 | **25/95**/20 | Beedrill, Qwilfish, Jolteon |
| Twineedle | Bug | 25/100/20 | **40**/100/20 | Beedrill |
| Giga Drain (TM19) | Grass | 60/100/5 | **75**/100/**10** | All Grass types |
| Mega Drain | Grass | 40/100/10 | **50**/100/**15** | Tangela, Hoppip line, Sunkern |
| Lick | Ghost | 20/100/30 | **30**/100/30 | Gastly line, Lickitung, Jynx |
| Smog | Poison | 20/70/20 | **30**/70/20 | Koffing line, Magmar line, Slugma line |
| Rock Smash (TM08) | Fighting | 20/100/15 | **40**/100/15 | 115 species (TM) |
| Whirlpool (HM06) | Water | 15/70/15 | **35/85**/15 | Everything that carries the HM |
| Fire Spin | Fire | 15/70/15 | **35/85**/15 | Ponyta, Rapidash, Flareon, Magmar |
| Clamp | Water | 35/75/10 | 35/**85**/10 | Shellder, Cloyster |
| Bind | Normal | 15/75/20 | 15/**85**/20 | Onix, Tangela |
| Wrap | Normal | 15/85/20 | 15/**90**/20 | Ekans line, Tentacool line, Bellsprout line |
| Zap Cannon (TM07) | Electric | 100/50/5 | **120**/50/5 | Magneton line, TM users |
| Ancientpower | Rock | 60/100/5 | 60/100/**10** | Corsola, Kabuto/Omanyte lines |

**Fury Cutter cap.** Base power doubled from 10 to 20, so the doubling cap in `engine/battle/move_effects/fury_cutter.asm` was lowered from 16x to 8x. The ceiling stays 160. Power by consecutive use: before 10, 20, 40, 80, 160; after 20, 40, 80, 160, 160. The chain peaks one use earlier and every step is twice as strong.

## Problem areas

Damage estimates use level-appropriate stats with average DVs, so treat them as rough.

### High: Bugsy's Scyther (Fury Cutter)
Bugsy's Scyther is level 16 with Fury Cutter, Quick Attack and Leer. It is Bug/Flying, so it gets STAB. Against a level 15 Totodile (about 42 HP) the chain's damage per use goes from about 6, 10, 18, 33, 64 to about 10, 18, 33, 64, 64, so a 64-damage hit (more than the starter's HP) lands on the fourth use instead of the fifth. Chikorita and Cyndaquil resist Bug (the chain's fourth use does about 32 and 41 against about 40 HP), so they are only mildly affected. The player also gets TM49 from this gym and the TM now matters, which is intended. **Suggested follow-up:** give Bugsy's Scyther a different 3rd move, or lower Fury Cutter to 15 base power (15, 30, 60, 120), if playtesting shows Totodile starts getting swept.

### Medium: trainers with extra-strong STAB attackers
- **Bug Catchers with Beedrill (Wade, Rob, Ed, level 25 to 32):** Twineedle is now 80 total power with STAB and a 20% poison chance on each hit. These are optional route trainers and Beedrill's Atk is only 80, so expect about 60% more damage per hit (25 to 40 power).
- **Fishermen with Qwilfish (Stephen, Tully, Scott, Ralph, level 30 to 37):** Pin Missile averages about 75 total power at 95% accuracy (before: about 42 at 85%). No STAB, so it is more of a nuisance than a threat.
- **Lt. Surge and Chad's Magneton (level 38 to 40):** Zap Cannon rises to 120 power with guaranteed paralysis on hit, still at 50% accuracy. Late enough that it should be fine.
- **Koga (Ariados, level 40), Janine (Ariados, level 33), Erika (Tangela, Jumpluff), Brock (Kabutops, level 42), Gavin (Victreebel), Red (Venusaur, level 77), Rival (Meganium, level 50):** Giga Drain goes from 60 to 75 and from 5 PP to 10, so they stop running out of PP and heal more. Late-game only.

### Low
- **Leech Life on early wild and trainer Zubat.** The wild Zubats in Dark Cave (levels 2 to 4), Route 30 to 32 and Union Cave (5 to 8) now have a 60-power Bug move. Zubat has only 45 base Atk and gets no STAB, so the estimate is 4 damage against a level 7 Chikorita (24 HP). The rival's level 14 Zubat at Azalea Town hits for about 7 against about 44 HP. Noticeable but fine. **If it feels too strong, drop Leech Life to 40 power;** the change is one number in `moves.asm`.
- **Lick (Gastly, Haunter, Lickitung, Jynx, Teddiursa, Snubbull lines):** 20 to 30 power. Gastly in Sprout Tower (levels 3 to 6, night only) goes from about 3 to about 4 damage against a level 7 starter. Morty's Gastly and the rival's Haunter are barely affected. Everyone with Lick has low Atk.
- **Smog (Koffing, Weezing, Magmar, Houndour):** 20 to 30. Used by about 45 Team Rocket, Biker, Burglar, Firebreather and Super Nerd trainers, all with default moves. Smog's 70% accuracy and 40% poison chance are unchanged, so it still only chips.
- **Trap moves (Bind, Wrap, Fire Spin, Clamp, Whirlpool).** The accuracy bump makes them trap more reliably, and damage is still low. Enemies with them: Brock's and Bruno's Onix (Bind), Ekans/Arbok and Tentacool lines (Wrap), Beth's Rapidash x3 (Fire Spin at 35 power, special STAB), Blaine's Rapidash, Cara's Horseas and Huey's Politoed (Whirlpool), Red's Blastoise (Whirlpool). Fire Spin from 15 to 35 is the largest relative jump and affects Beth's Rapidash most.
- **Ancientpower PP only,** and **Rock Smash:** no trainers use Rock Smash in a normal playthrough.

### Not covered
- **Battle Tower** sets use Wrap (3), Fire Spin (1), Lick (1), Zap Cannon (2), Giga Drain (9), Ancientpower (3) and Rock Smash (2). Not checked for balance since Battle Tower isn't part of the main playthrough.
- **Level-up learners that now have better moves** (for example Parasect, Venomoth, Ariados with Leech Life) improve for the player too. That is the point of the change, but it also strengthens the enemy trainers who have those species.
- **Pokémon that learn these moves through the existing learnset** gain value (list in `move-review-by-type.md`); TM buyers of TM08 Rock Smash (115 species) get a strong early move.

## Testing suggestions
1. Bugsy at Azalea with each starter: does Scyther's Fury Cutter chain feel too strong?
2. Rival at Azalea (before Bugsy): Zubat's Leech Life.
3. Sprout Tower at night: wild Gastly's Lick.
4. Optional: Surge or Janine for the high-power late moves.
