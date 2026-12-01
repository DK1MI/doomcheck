#!/usr/bin/env python3
"""Build examples/faulty.wad: small Doom II maps, each with one typical mistake, to try out
and demonstrate doomcheck. MAP01 is a clean control map.

    python examples/make_examples.py            # -> examples/faulty.wad
    doomcheck check examples/faulty.wad --iwad DOOM2.WAD

The maps have no nodes (doomcheck does not need them). To walk around in them in a source port,
add --nodes: the WAD is then run through zdbsp if it is installed.
See examples/README.md for what each map shows and what doomcheck reports."""
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tests'))
from mapgen import MapBuilder        # noqa: E402

START, BLUE_CARD, RED_CARD = 1, 5, 13
IMP, DEMON, SHOTGUY, ARACH = 3001, 3002, 9, 68
MEDIKIT, SOULSPHERE, SHOTGUN, LAMP = 2012, 2013, 2001, 2028
EXIT_S1, DOOR_DR, BLUE_DOOR, RED_DOOR, LIFT_SR = 11, 1, 26, 28, 62
SECRET = 9


def door_map(key=None, lock=BLUE_DOOR, door_mid=None, b_floor=0, door=True):
    """Room A (start) | door | room B with the exit switch on its east wall."""
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    if door:
        m.rect(256, 96, 272, 160, floor=0, ceil=0)
        B = m.sector([(272, 0), (528, 0), (528, 256), (272, 256), (272, 160), (272, 96)], floor=b_floor)
        m.line((256, 96), (256, 160), special=lock, front=A, mid=door_mid)
        m.line((272, 96), (272, 160), special=lock, front=B, mid=door_mid)
    else:
        m.sector([(256, 0), (528, 0), (528, 256), (256, 256), (256, 160), (256, 96)], floor=b_floor)
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.thing(64, 128, START)
    if key is not None:
        m.thing(key[0], key[1], key[2])
    return m


def map01_clean():
    """Control: key, locked door, exit. doomcheck reports nothing but 'exit reachable'."""
    m = door_map(key=(128, 200, BLUE_CARD))
    m.thing(400, 128, IMP, 180)
    m.thing(128, 64, SHOTGUN)
    return m


def map02_key_behind_door():
    """The blue key lies behind the blue door it opens."""
    return door_map(key=(400, 128, BLUE_CARD))


def map03_lock_bypass():
    """A side corridor leads around the blue door, so the key is never needed."""
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (128, 256), (0, 256)])
    m.rect(256, 96, 272, 160, floor=0, ceil=0)
    B = m.sector([(272, 0), (528, 0), (528, 256), (400, 256), (272, 256), (272, 160), (272, 96)])
    m.line((256, 96), (256, 160), special=BLUE_DOOR, front=A)
    m.line((272, 96), (272, 160), special=BLUE_DOOR, front=B)
    m.sector([(128, 256), (256, 256), (272, 256), (400, 256), (400, 352), (128, 352)])   # the way around
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.thing(64, 128, START)
    m.thing(128, 200, BLUE_CARD)
    return m


def map04_ledge_too_high():
    """The exit room is 32 units higher than the start room: the player can only step up 24."""
    return door_map(b_floor=32, door=False)


def map05_stuck_monsters():
    """An imp half inside the wall, a demon in an alcove too low for it, two shotgun guys on
    top of each other and an arachnotron in a corridor narrower than its body."""
    m = MapBuilder()
    m.sector([(0, 0), (512, 0), (512, 192), (512, 320), (512, 512), (304, 512), (208, 512), (0, 512)])
    m.rect(512, 192, 576, 320, floor=0, ceil=48)                  # low alcove
    m.sector([(208, 512), (304, 512), (304, 768), (208, 768)])     # 96-wide corridor
    m.line((0, 0), (0, 512), special=EXIT_S1)
    m.thing(64, 256, START)
    m.thing(500, 64, IMP, 180)                                     # 12 units from the wall, radius 20
    m.thing(544, 256, DEMON, 180)
    m.thing(300, 300, SHOTGUY, 180)
    m.thing(310, 310, SHOTGUY, 180)
    m.thing(256, 700, ARACH, 270)
    m.thing(200, 100, IMP, 90)                                     # this one is fine
    return m


def map06_door_midtexture():
    """A mid texture was left on the door's faces: it hangs in the opening and rides up with
    the door (a 'second door' the player can walk and shoot through)."""
    return door_map(lock=DOOR_DR, door_mid='MIDGRATE')


def map07_softlock_pit():
    """A pit next to the start you can drop into but never climb out of."""
    m = MapBuilder()
    m.sector([(0, 0), (256, 0), (256, 256), (512, 256), (512, 512), (0, 512), (0, 256)])
    m.rect(256, 0, 512, 256, floor=-64)
    m.line((0, 256), (0, 512), special=EXIT_S1)
    m.thing(64, 448, START)
    m.thing(384, 128, MEDIKIT)                                     # the bait
    return m


def map08_lift_trap():
    """The lift up to the exit ledge can only be called from the ledge itself. Drop into the
    pit beside it (there is a soul sphere down there) and there is no way back."""
    m = MapBuilder()
    U = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)], floor=128, ceil=256)
    L = m.rect(256, 96, 320, 160, floor=128, ceil=256, tag=1)
    m.sector([(256, 0), (512, 0), (512, 256), (256, 256), (256, 160), (320, 160), (320, 96), (256, 96)],
             floor=0, ceil=256)
    m.line((256, 96), (256, 160), special=LIFT_SR, tag=1, front=U)   # usable from the ledge only
    m.line((0, 0), (0, 256), special=EXIT_S1)
    m.thing(64, 128, START)
    m.thing(448, 200, SOULSPHERE)
    return m


def map09_unreachable_secret():
    """A secret room behind a 48-unit step: neither the secret nor its soul sphere can be had."""
    m = MapBuilder()
    m.sector([(0, 0), (512, 0), (512, 96), (512, 160), (512, 256), (0, 256)])
    m.sector([(512, 96), (576, 96), (576, 160), (512, 160)], floor=48, ceil=128, special=SECRET)
    m.line((0, 0), (0, 256), special=EXIT_S1)
    m.thing(64, 128, START)
    m.thing(544, 128, SOULSPHERE)
    return m


def map10_missing_key():
    """The exit is behind a red door, but no red key was placed (or only on some skills)."""
    m = door_map(lock=RED_DOOR)
    m.thing(400, 128, RED_CARD, 0, flags=16)        # multiplayer-only key: missing in single player
    return m


def map11_jump_bypass():
    """The blue door is meant to be the only way to the exit, but the gap next to it is only 64
    wide: a running jump clears it. The pit itself is also a soft-lock."""
    m = MapBuilder()
    m.sector([(0, 0), (256, 0), (256, 256), (0, 256)])                              # A, start
    m.sector([(256, 0), (320, 0), (320, 256), (256, 256)], floor=-128)              # the gap
    m.sector([(320, 0), (576, 0), (576, 256), (320, 256)])                          # B, exit
    CL = m.sector([(0, 256), (256, 256), (256, 320), (0, 320)])
    m.rect(256, 256, 320, 320, floor=0, ceil=0)                                     # the blue door
    CR = m.sector([(320, 256), (576, 256), (576, 320), (320, 320)])
    m.line((256, 256), (256, 320), special=BLUE_DOOR, front=CL)
    m.line((320, 256), (320, 320), special=BLUE_DOOR, front=CR)
    m.line((576, 0), (576, 256), special=EXIT_S1)
    m.thing(64, 128, START)
    m.thing(128, 64, BLUE_CARD)
    return m


def map12_stuck_start():
    """The player start sits in a crawlspace with a 40-unit ceiling: the player cannot move."""
    m = MapBuilder()
    m.sector([(0, 0), (128, 0), (128, 64), (0, 64)], ceil=40)
    m.sector([(128, 0), (512, 0), (512, 256), (128, 256), (128, 64)])
    m.line((512, 0), (512, 256), special=EXIT_S1)
    m.thing(64, 32, START)
    return m


def map13_lamp_at_door():
    """A floor lamp stands right in front of the door: you can squeeze past, but it is in the way."""
    m = door_map(lock=DOOR_DR)
    m.thing(224, 104, LAMP)
    return m


# what doomcheck must report for each map (finding codes; MAP01 only the info 'exit')
EXPECTED = {
    'MAP01': [],
    'MAP02': ['exit-unreachable', 'key-unreachable'],
    'MAP03': ['lock-bypass'],
    'MAP04': ['exit-unreachable'],
    'MAP05': ['overlap', 'stuck'],
    'MAP06': ['door-midtexture'],
    'MAP07': ['softlock'],
    'MAP08': ['softlock'],
    'MAP09': ['secret-unreachable', 'item-unreachable'],
    'MAP10': ['exit-unreachable', 'key-missing'],
    'MAP11': ['softlock', 'lock-bypass'],
    'MAP12': ['exit-unreachable', 'stuck'],
    'MAP13': ['door-blocked'],
}

MAPS = [map01_clean, map02_key_behind_door, map03_lock_bypass, map04_ledge_too_high,
        map05_stuck_monsters, map06_door_midtexture, map07_softlock_pit, map08_lift_trap,
        map09_unreachable_secret, map10_missing_key, map11_jump_bypass, map12_stuck_start,
        map13_lamp_at_door]


def write_wad(path, maps):
    lumps = []
    for i, build in enumerate(maps):
        d = build().lumps()
        lumps.append((f'MAP{i + 1:02d}', b''))
        for name in ('THINGS', 'LINEDEFS', 'SIDEDEFS', 'VERTEXES', 'SEGS', 'SSECTORS', 'NODES',
                     'SECTORS', 'REJECT', 'BLOCKMAP'):
            lumps.append((name, d.get(name, b'')))
    data, dir_ = b'', b''
    off = 12
    for name, b in lumps:
        dir_ += struct.pack('<ii8s', off, len(b), name.encode().ljust(8, b'\0'))
        data += b
        off += len(b)
    with open(path, 'wb') as f:
        f.write(b'PWAD' + struct.pack('<ii', len(lumps), 12 + len(data)) + data + dir_)


def main():
    out = os.path.join(HERE, 'faulty.wad')
    write_wad(out, MAPS)
    print('wrote', out)
    if '--nodes' in sys.argv:
        zdbsp = shutil.which('zdbsp')
        if not zdbsp:
            sys.exit('zdbsp not found: the WAD is fine for doomcheck, but a source port needs nodes')
        tmp = out + '.tmp'
        subprocess.run([zdbsp, '-o', tmp, out], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.replace(tmp, out)
        print('built nodes with zdbsp')
    for i, build in enumerate(MAPS):
        print(f'  MAP{i + 1:02d}  {build.__doc__.split(chr(10))[0].strip()}')


if __name__ == '__main__':
    main()
