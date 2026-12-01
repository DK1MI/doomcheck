# Example maps with mistakes

`faulty.wad` holds thirteen tiny Doom II maps. Each one contains one typical mapping mistake (MAP01 is a
clean control map), so you can see what doomcheck reports before running it on your own maps.

```
doomcheck check examples/faulty.wad --iwad DOOM2.WAD
doomcheck check examples/faulty.wad --iwad DOOM2.WAD -m MAP08 --png out/     # overview image
```

The WAD includes nodes, so you can also walk through the maps in a source port and see each problem
for yourself:

```
dsda-doom -iwad DOOM2.WAD -file examples/faulty.wad -warp 6
```

To rebuild it: `python examples/make_examples.py --nodes` (`--nodes` needs `zdbsp`; without it you get
a WAD without nodes, which is all doomcheck needs). The maps are written in Python with the small map
builder in `tests/mapgen.py`, and `tests/test_examples.py` checks that each one still triggers exactly
its finding.

| Map | Mistake | doomcheck reports |
|-----|---------|-------------------|
| MAP01 | none: key, locked door, exit | `ok` |
| MAP02 | the blue key lies behind the blue door it opens | error: no exit can be reached; error: blue key cannot be picked up |
| MAP03 | a side corridor leads around the blue door | warning: blue door can be bypassed |
| MAP04 | the exit room is 32 units up; the player can only step 24 | error: no exit can be reached |
| MAP05 | an imp half in a wall, a demon in an alcove too low for it, two shotgun guys on top of each other, an arachnotron in a corridor narrower than its body | warnings: overlaps a wall, does not fit under the ceiling, monsters overlap |
| MAP06 | a mid texture left on the door faces: when the door opens, a grate stays hanging in the doorway | warning: door/lift line has a mid texture |
| MAP07 | a pit (with a medikit as bait) you can drop into but not climb out of | warning: the player can get stuck |
| MAP08 | the lift up to the exit ledge can only be called from the ledge; drop into the pit beside it for the soul sphere and you are trapped | warning: the player can get stuck |
| MAP09 | a secret room behind a 48-unit step | warnings: secret cannot be reached; soul sphere cannot be picked up |
| MAP10 | red door to the exit, but the only red key is multiplayer-only | error: no exit can be reached; warning: red lock but no red key |
| MAP11 | the gap beside the blue door is only 64 wide: a running jump clears it (and the gap is a pit with no way out) | warnings: blue door can be bypassed; the player can get stuck |
| MAP12 | the player start is in a crawlspace with a 40-unit ceiling | error: no exit can be reached; warning: player start does not fit under the ceiling |
| MAP13 | a floor lamp stands right in front of the door: you can get past it, but it is in the way | warning: thing stands in front of the door |

The command exits with status 1 because several maps have errors, the same as it would in a build
script.
