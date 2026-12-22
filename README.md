# doomcheck

Playability checks for Doom maps. doomcheck simulates a player walking through a map and
reports what a mapper usually only finds by playtesting:

- the exit, a key or a secret cannot be reached
- a locked door can be **bypassed** (the areas on both sides are reachable without the key)
- monsters or the player start **stuck** in walls, on ledges or under low ceilings
- pickups that can never be collected
- mid textures left on door or lift lines (they hang in the opening and ride up with the door)
- solid decorations (lamps, trees, columns) standing right in front of a door
- monsters that start where the player can't go (closets and teleport traps; reported as info)
- **soft-locks**: places the player can get into but never back out of to the exit, e.g. a pit next to a lift
  that can only be called from above (lifts and repeatable doors only count where their switch or line can be used)
- **crushers** that never start or trap monsters: generalized walk-over crushers (W1/WR), which Boom
  forgot to implement (they only work at MBF21, read from the `COMPLVL` lump), and crushing ceilings
  that stay down (vanilla 44/72, generalized "lower + crush"): monsters that survive are shut in alive
- **MAP30 telefrags**: on map slot 30 the engine lets monsters telefrag (a leftover for the Icon of
  Sin), so teleporting monsters kill whatever stands on their destination, the player too

It works on finished WADs in Doom and Boom format (vanilla line specials plus Boom extended and
generalized types). Nodes are not needed, so you can check a map straight out of a generator or editor.

Two helpers come with it:

- `doomcheck shots`: in-engine screenshots (dsda-doom under Xvfb), from given viewpoints or
  automatically of the start, every key, the exit and inside every secret
- `doomcheck trim`: copies only the textures and flats your maps use out of a texture pack
  (e.g. OTEX) into a standalone WAD, including whole animation ranges and both switch halves

## Install

```
pip install .            # pure Python, no dependencies for `check`
pip install .[images]    # Pillow, for --png overviews and screenshots
```

`shots` also needs `dsda-doom` and `Xvfb` in the PATH.

## Usage

```
doomcheck check mymaps.wad --iwad DOOM2.WAD
doomcheck check mymaps.wad -m MAP03 --png out/      # overview image per map
doomcheck check mymaps.wad --skill 3 --json

doomcheck shots mymaps.wad --iwad DOOM2.WAD -m MAP03 --auto -o map03.png
doomcheck shots mymaps.wad --iwad DOOM2.WAD -m MAP03 --view 512,-128,90 --use -o door.png

doomcheck trim mymaps.wad --iwad DOOM2.WAD --pack OTEX_1.1.WAD -o release.wad
```

Example output:

```
MAP02: 0 errors, 2 warnings  (0.4s)
  warning  thing 34 (type 2012) at (1000, 520) cannot be picked up
  warning  imp (thing 32) at (880, 660) overlaps a wall (line 249)
  78 sectors, 64 reached; 28 monsters; secrets 2/2; keys yellow
```

The `--png` overview shows reached ground in green, sectors the player never enters in red,
keys as coloured squares, the start as a green dot and each finding as a cross.

`--iwad` is only used for texture sizes (floors that "raise to shortest lower texture").
The exit code is 1 if any map has an error.

## Examples

`examples/faulty.wad` contains twelve small maps, each with one typical mistake (a key behind its own
door, a bypassable lock, a lift trap, stuck monsters, a door with a hanging mid texture, ...). Run
`doomcheck check examples/faulty.wad --iwad DOOM2.WAD` to see the reports; `examples/README.md`
lists what each map shows.

## How it works

The map is rasterised into 8×8 cells, each belonging to one sector or the void. The player is a
32×32 box on that grid. A position is valid when no cell under the box is void, no impassable line or
solid decoration crosses it, and the lowest ceiling minus the highest floor under the box is at least 56.
Moves can step up 24. Running off a ledge is simulated with gravity, so gaps you can run across count.
A box that would only fit by standing exactly on a strip as wide as the player, with higher floors right
beside it on both sides, counts as standing on the lower of those two floors: no real player gets
the box aligned to the exact unit. So a 32-wide first stair step between higher floors cannot be climbed
onto from a pit, and a 32-wide trench is walked over instead of fallen into.

The simulation repeats until nothing changes:

1. flood-fill everything the player can walk to with the current sector heights
2. pick up keys in reach, then fire every special the player can activate:
   walk-over lines the player can stand on, switches and manual doors within use range on their
   front side, gun lines with a front-side view, teleporters crossed from the front
3. apply the movement: doors open to the lowest neighbouring ceiling, floors move to their
   targets, lifts and perpetual platforms cover their whole range, stairs and donuts are built with
   Doom's own rules (a donut finds its ring and outer floor through line order and back sides, as
   the engine does), generalized Boom types are decoded
4. voodoo dolls: every player 1 start but the last one is a doll (the last spawned is the player).
   A doll is flooded through its own area like a second player that cannot pick anything up; any
   walk line it can reach counts as crossed, which covers conveyor-driven scripted sequences

Anything that can only take paths away (closing doors, lowering ceilings, crushers) is ignored,
because a path that existed once still counts. Map-specific boss actions are included (MAP07,
E1M8, E4M6, E4M8 tag 666/667, Keen deaths, boss exits).

The lock-bypass check runs the whole simulation once per key colour with that key never picked up.

## Limits

The model is deliberately simple; read results as "please look here", not as proof.

- Not modelled: straferunning (`--speed 23` approximates it), monsters blocking or killing the
  player, voodoo dolls, damaging floors, scrolling floors, Hexen/UDMF maps, ACS, MAPINFO boss
  actions (UMAPINFO `bossaction` is read), and line-of-sight for gun-activated lines.
- `--radius 24` makes the player wider, which finds passages that are only just wide enough.
- Tested against the 32 maps of DOOM2.WAD (skills 1-5): all of them complete without errors, including
  MAP06's running jump off the lift onto the crates and MAP32's Keen switch. The remaining warnings on
  the original maps (monsters overlapping walls, some unreachable pickups and secrets, a few
  bypassable locks, 48 possible soft-locks) have not all been verified by hand; treat them as places to
  look at. The soft-locks sampled so far were real: damaging pits without a way out (MAP09, MAP12).

## Tests

```
python -m pytest tests
```

The tests build small maps in code (`tests/mapgen.py`), so no IWAD is needed. `tests/test_examples.py`
also checks that every example map still triggers exactly its finding.

## License

MIT
