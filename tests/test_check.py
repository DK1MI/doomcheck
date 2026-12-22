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


def test_elevator_rides_past_its_own_ceiling():
    """Boom elevator (SR 230, next floor up): the car's floor and ceiling move together, so it can
    reach a landing far above its starting ceiling."""
    m = MapBuilder()
    m.sector([(0, 0), (256, 0), (256, 64), (256, 192), (256, 256), (0, 256)])                 # lobby, floor 0
    car = m.rect(256, 64, 384, 192, floor=0, ceil=128, tag=1)
    m.sector([(384, 64), (512, 64), (512, 192), (384, 192)], floor=512, ceil=640)              # top landing
    m.line((256, 64), (384, 64), special=230, tag=1, front=car)                               # button in the car
    m.line((512, 64), (512, 192), special=EXIT_S1)
    m.thing(64, 128, 1)
    assert 'exit' in codes(analyse(MapData('MAP01', m.lumps()), bypass=False), 'info')


def test_elevator_is_not_a_softlock():
    """With call buttons (SR 238) at both landings the player can always get the car back."""
    m = MapBuilder()
    lobby = m.sector([(0, 0), (256, 0), (256, 64), (256, 192), (256, 256), (0, 256)])
    car = m.rect(256, 64, 384, 192, floor=0, ceil=128, tag=1)
    top = m.sector([(384, 64), (512, 64), (512, 192), (384, 192)], floor=512, ceil=640)
    m.line((256, 64), (384, 64), special=230, tag=1, front=car)          # up, in the car
    m.line((384, 192), (256, 192), special=234, tag=1, front=car)        # down, in the car
    m.line((0, 0), (0, 256), special=238, tag=1, front=lobby)             # call button in the lobby
    m.line((512, 64), (512, 192), special=EXIT_S1)
    m.thing(64, 128, 1)
    res = analyse(MapData('MAP01', m.lumps()), bypass=False)
    assert 'exit' in codes(res, 'info')
    assert 'softlock' not in codes(res)


def _door_with_lamp(lx, ly):
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    m.rect(256, 96, 272, 160, floor=0, ceil=0)
    B = m.sector([(272, 0), (528, 0), (528, 256), (272, 256), (272, 160), (272, 96)])
    m.line((256, 96), (256, 160), special=1, front=A)
    m.line((272, 96), (272, 160), special=1, front=B)
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.thing(64, 200, 1)
    m.thing(lx, ly, 2028)          # floor lamp, radius 16
    return MapData('MAP01', m.lumps())


def test_lamp_in_front_of_door():
    res = analyse(_door_with_lamp(224, 104))
    assert 'door-blocked' in codes(res, 'warning')
    assert 'exit' in codes(res, 'info')         # still passable: a warning, not an error


def test_lamp_beside_door_is_fine():
    assert 'door-blocked' not in codes(analyse(_door_with_lamp(224, 40)))
    assert 'door-blocked' not in codes(analyse(_door_with_lamp(100, 128)))


def test_bypass_seen_past_unreachable_neighbour():
    """The blue door's side faces touch a tall pillar top nobody can reach; the side corridor
    around the door still makes it bypassable."""
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (128, 256), (0, 256)])
    m.rect(256, 96, 272, 160, floor=0, ceil=0)
    B = m.sector([(272, 0), (528, 0), (528, 256), (400, 256), (272, 256), (272, 160), (272, 96)])
    m.line((256, 96), (256, 160), special=BLUE_DOOR, front=A)
    m.line((272, 96), (272, 160), special=BLUE_DOOR, front=B)
    m.rect(256, 160, 272, 256, floor=200)                        # pillar beside the door
    m.sector([(128, 256), (256, 256), (272, 256), (400, 256), (400, 352), (128, 352)])
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.thing(64, 128, 1)
    m.thing(128, 200, BLUE_CARD)
    res = analyse(MapData('MAP01', m.lumps()))
    assert 'lock-bypass' in codes(res, 'warning')


def donut_map(ring_front=True):
    """Boom donut (S1 9): the pillar sinks and the lava ring round it rises to the room floor.
    Stepping onto the sunk pillar is the exit (W1 52)."""
    m = MapBuilder()
    room = m.sector([[(0, 0), (512, 0), (512, 512), (0, 512)], [(128, 128), (128, 384), (384, 384), (384, 128)]])
    ring = m.sector([[(128, 128), (384, 128), (384, 384), (128, 384)], [(192, 192), (192, 320), (320, 320), (320, 192)]],
                    floor=-24)
    pillar = m.rect(192, 192, 320, 320, floor=128, tag=1)
    for a, b in (((192, 192), (320, 192)), ((320, 192), (320, 320)), ((320, 320), (192, 320)), ((192, 320), (192, 192))):
        m.line(a, b, special=52, front=ring)
    if ring_front:
        for a, b in (((128, 128), (384, 128)), ((384, 128), (384, 384)), ((384, 384), (128, 384)), ((128, 384), (128, 128))):
            m.line(a, b, front=ring)
    m.line((0, 0), (0, 512), special=9, tag=1)
    m.thing(64, 64, 1)
    return MapData('MAP01', m.lumps())


def test_donut_sinks_the_pillar():
    res = analyse(donut_map(), bypass=False)
    assert 'exit' in codes(res, 'info')
    assert 'exit-unreachable' not in codes(res, 'error')


def doll_map(with_doll=True):
    """A voodoo doll (the first player 1 start) sits in a sealed track; the walk line there opens the
    door to the exit room. Without the doll, the door never opens."""
    m = MapBuilder()
    A = m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    m.rect(256, 96, 272, 160, floor=0, ceil=0, tag=1)                       # a door sector, opened by tag
    m.sector([(272, 0), (528, 0), (528, 256), (272, 256), (272, 160), (272, 96)])
    m.line((528, 0), (528, 256), special=EXIT_S1)
    m.rect(1000, 0, 1064, 64)                                               # the doll's track, two parts
    m.rect(1064, 0, 1256, 64)
    m.line((1064, 0), (1064, 64), special=2, tag=1)                         # W1 open door
    if with_doll:
        m.thing(1032, 32, 1)                                                # the doll: spawned first
    m.thing(64, 128, 1)                                                     # the player: spawned last
    return MapData('MAP01', m.lumps())


def test_voodoo_doll_opens_the_door():
    assert 'exit' in codes(analyse(doll_map(), bypass=False), 'info')
    assert 'exit-unreachable' in codes(analyse(doll_map(with_doll=False), bypass=False), 'error')


def pit_with_bridge(first_step=32, name='MAP01'):
    """Bank A (start, floor 0) | bridge of four steps -48/-32/-16/0 across a -64 pit | bank B with
    the exit. The first step lies between A (0) and the -32 step: if it is exactly 32 wide a real
    player can never stand on it alone, so the pit has no way out."""
    m = MapBuilder()
    xs = [256, 256 + first_step]
    for _ in range(3):
        xs.append(xs[-1] + 32)
    e = xs[-1]
    m.sector([(0, 0), (256, 0), (256, 96), (256, 160), (256, 256), (0, 256)])
    m.sector([(256, 0), (e, 0), (e, 96)] + [(x, 96) for x in reversed(xs[:-1])], floor=-64)
    m.sector([(x, 160) for x in xs[:-1]] + [(e, 160), (e, 256), (256, 256)], floor=-64)
    for k, f in enumerate((-48, -32, -16, 0)):
        m.rect(xs[k], 96, xs[k + 1], 160, floor=f)
    m.sector([(e, 0), (e + 256, 0), (e + 256, 256), (e, 256), (e, 160), (e, 96)])
    m.line((e + 256, 0), (e + 256, 256), special=EXIT_S1)
    m.thing(64, 128, 1)
    return MapData(name, m.lumps())


def test_knife_edge_step_is_a_softlock():
    res = analyse(pit_with_bridge(32), bypass=False)
    assert 'exit' in codes(res, 'info')
    assert 'softlock' in codes(res, 'warning')
    res = analyse(pit_with_bridge(48), bypass=False)
    assert 'softlock' not in codes(res, 'warning')


def _crusher_room(special, name='MAP01'):
    m = MapBuilder()
    A = m.rect(0, 0, 256, 256)
    m.rect(256, 0, 512, 256, tag=3)
    m.line((256, 0), (256, 256), special=special, tag=3, front=A)
    m.line((512, 0), (512, 256), special=EXIT_S1)
    m.thing(64, 128, 1)
    m.thing(400, 128, 3001)
    return MapData(name, m.lumps())


def test_generalized_walk_crusher_is_dead_below_mbf21():
    assert 'crusher-dead' in codes(analyse(_crusher_room(0x2F80), complevel='boom'))
    assert 'crusher-dead' in codes(analyse(_crusher_room(0x2F80)))
    assert 'crusher-dead' not in codes(analyse(_crusher_room(0x2F80), complevel='mbf21'))
    assert 'crusher-dead' not in codes(analyse(_crusher_room(0x2F82), complevel='boom'))   # S1 works
    assert 'crusher-dead' not in codes(analyse(_crusher_room(25)))


def test_oneway_crushing_ceiling():
    assert 'crusher-oneway' in codes(analyse(_crusher_room(44)))
    assert 'crusher-oneway' in codes(analyse(_crusher_room(0x5200)))    # generalized: down, crush
    assert 'crusher-oneway' not in codes(analyse(_crusher_room(25)))
    assert 'crusher-oneway' not in codes(analyse(_crusher_room(0x4200)))  # no crush bit


def test_map30_monster_telefrag():
    assert 'map30-telefrag' in codes(analyse(_crusher_room(97, 'MAP30'), complevel='boom'))
    assert 'map30-telefrag' not in codes(analyse(_crusher_room(97, 'MAP30'), complevel='mbf21'))
    assert 'map30-telefrag' not in codes(analyse(_crusher_room(97, 'MAP29'), complevel='boom'))
