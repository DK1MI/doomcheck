import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from doomcheck.wad import MapData
from doomcheck.analyze import analyse
from mapgen import MapBuilder

BLUE_CARD, EXIT_S1, BLUE_DOOR = 5, 11, 26


def two_rooms(key_in='A', b_floor=0, door=True):
    """Room A (start) | blue door | room B with the exit switch on its east wall."""
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    if door:
        D = m.rect(256, 96, 272, 160, floor=0, ceil=0)
        B = m.sector([(272, 0), (528, 0), (528, 256), (272, 256), (272, 160), (272, 96)], floor=b_floor)
        m.line((256, 96), (256, 160), special=BLUE_DOOR, front=A)
        m.line((272, 96), (272, 160), special=BLUE_DOOR, front=B)
    else:
        B = m.sector([(256, 0), (528, 0), (528, 256), (256, 256), (256, 160), (256, 96)], floor=b_floor)
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.thing(64, 128, 1)
    kx = 128 if key_in == 'A' else 400
    m.thing(kx, 128, BLUE_CARD)
    return MapData('MAP01', m.lumps())


def codes(res, level=None):
    return [f.code for f in res.findings if level is None or f.level == level]


def test_key_then_door_then_exit():
    res = analyse(two_rooms('A'))
    assert 'exit' in codes(res, 'info')
    assert not codes(res, 'error')
    assert res.stats['keys'] == ['blue']


def test_key_behind_its_own_door():
    res = analyse(two_rooms('B'))
    assert 'exit-unreachable' in codes(res, 'error')
    assert 'key-unreachable' in codes(res, 'error')


def test_ledge_too_high():
    res = analyse(two_rooms('A', b_floor=32, door=False))
    assert 'exit-unreachable' in codes(res, 'error')
    res = analyse(two_rooms('A', b_floor=24, door=False))
    assert 'exit' in codes(res, 'info')


def test_stuck_monster():
    m = MapBuilder()
    m.rect(0, 0, 256, 256)
    m.thing(64, 64, 1)
    m.thing(250, 128, 3001)          # imp, radius 20, overlaps the east wall
    m.thing(128, 200, 3001)
    res = analyse(MapData('MAP01', m.lumps()))
    stuck = [f for f in res.findings if f.code == 'stuck']
    assert len(stuck) == 1 and '(250, 128)' in stuck[0].text


def test_running_jump_over_gap():
    def gap_map(width):
        m = MapBuilder()
        m.sector([(0, 0), (256, 0), (256, 256), (0, 256)])
        m.sector([(256, 0), (256 + width, 0), (256 + width, 256), (256, 256)], floor=-128)
        m.sector([(256 + width, 0), (512 + width, 0), (512 + width, 256), (256 + width, 256)])
        m.line((512 + width, 0), (512 + width, 256), special=EXIT_S1)
        m.thing(64, 128, 1)
        # a way back out of the pit is not needed: the exit is across the gap
        return MapData('MAP01', m.lumps())
    assert 'exit' in codes(analyse(gap_map(64)), 'info')        # runnable
    assert 'exit-unreachable' in codes(analyse(gap_map(320)), 'error')


def test_door_midtexture():
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    m.rect(256, 96, 272, 160, floor=0, ceil=0)
    m.sector([(272, 0), (528, 0), (528, 256), (272, 256), (272, 160), (272, 96)])
    m.line((256, 96), (256, 160), special=1, front=A)
    m.thing(64, 128, 1)
    lumps = m.lumps()
    md = MapData('MAP01', lumps)
    assert 'door-midtexture' not in codes(analyse(md, bypass=False))
    # put a mid texture on the door face
    door_line = next(L for L in md.lines if L.special == 1)
    door_line.fside.mid = 'BRICK1'
    assert 'door-midtexture' in codes(analyse(md, bypass=False))


def test_softlock_pit():
    def pit_map():
        m = MapBuilder()
        m.sector([(0, 0), (256, 0), (256, 256), (512, 256), (512, 512), (0, 512), (0, 256)])
        m.rect(256, 0, 512, 256, floor=-64)                # you can drop in here, but not get out
        m.line((0, 256), (0, 512), special=EXIT_S1)        # exit switch far from the pit
        m.thing(64, 448, 1)
        return MapData('MAP01', m.lumps())
    assert 'softlock' in codes(analyse(pit_map(), bypass=False))
