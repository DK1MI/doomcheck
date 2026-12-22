"""Map analysis: reachability fixpoint over triggers, keys, teleports and exits."""
import math
from dataclasses import dataclass, field

from . import specials as SP
from . import things as TH
from .sim import Sim, G, dist_pt_seg

USE_RANGE = 64 + G * 0.71   # Doom's use range (64 from the player centre) plus grid tolerance
GUN_RANGE = 1024
WALK_RANGE = 8


@dataclass
class Finding:
    level: str          # error, warning, info
    code: str
    text: str
    where: tuple = None # (x, y) for the image


@dataclass
class Result:
    name: str
    findings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    reach: object = None       # set of grid points reached
    unreached: set = field(default_factory=set)
    sim: object = None

    def add(self, level, code, text, where=None):
        self.findings.append(Finding(level, code, text, where))


def centroid(md, s):
    pts = [p for L in md.sectors[s].lines for p in (L.v1, L.v2)]
    if not pts:
        return (0, 0)
    return (round(sum(p[0] for p in pts) / len(pts)), round(sum(p[1] for p in pts) / len(pts)))


def sector_at(sim, x, y):
    return sim.cells.get((math.floor(x / G), math.floor(y / G)))


class Heights:
    """Movement targets, computed from the map's starting heights."""

    def __init__(self, md, tex_heights):
        self.md = md
        self.tex = tex_heights
        self.nb = [md.neighbours(s.idx) for s in md.sectors]
        self.cur = None

    def nf(self, s):
        """Neighbour floors. With `cur` (sector -> set of (floor, ceil)) every height a neighbour can
        currently have counts, like Doom computing a target when the switch is pressed."""
        if self.cur is not None:
            return [f for o in self.nb[s] for f, _ in self.cur[o]]
        return [self.md.sectors[o].floor for o in self.nb[s]]

    def nc(self, s):
        return [self.md.sectors[o].ceil for o in self.nb[s]]

    def shortest(self, s, part):
        best = None
        for L in self.md.sectors[s].lines:
            if L.back is None:
                continue
            for side in (L.fside, L.bside):
                t = getattr(side, part)
                h = self.tex.get(t) if t and t != '-' else None
                if h and (best is None or h < best):
                    best = h
        return best or 64

    def floor_target(self, s, tgt, cap=True):
        """Height a floor moves to. cap: stop at the sector's own ceiling (not for elevators,
        whose ceiling moves along)."""
        sec = self.md.sectors[s]
        own, nf, nc = sec.floor, self.nf(s), self.nc(s)
        if tgt == 'LnF':
            h = min([own] + nf)
        elif tgt == 'HnF':
            h = max(nf) if nf else own
        elif tgt == 'HnF+8':
            h = max(nf) if nf else own
            h = h + 8 if h != own else h
        elif tgt == 'NnF':
            h = min([f for f in nf if f > own], default=own)
        elif tgt == 'NlF':
            h = max([f for f in nf if f < own], default=own)
        elif tgt == 'LnC':
            h = min(nc, default=sec.ceil)
        elif tgt == 'LnC-8':
            h = min(nc, default=sec.ceil) - 8
        elif tgt == 'ceil':
            h = sec.ceil
        elif tgt == 'tex':
            h = own + self.shortest(s, 'lower')
        elif isinstance(tgt, str) and tgt[0] in '+-':
            h = own + int(tgt)
        else:
            h = own
        if h > own and cap:
            h = min(h, sec.ceil)
        return h

    def ceil_target(self, s, tgt):
        sec = self.md.sectors[s]
        own, nf, nc = sec.ceil, self.nf(s), self.nc(s)
        if tgt == 'HnC':
            return max(nc + [own])
        if tgt == 'LnC':
            return min(nc, default=own)
        if tgt == 'NnC':
            return min([c for c in nc if c > own], default=own)
        if tgt == 'HnF':
            return max(nf, default=own)
        if tgt == 'floor':
            return sec.floor
        if tgt == 'tex':
            return own + self.shortest(s, 'upper')
        if isinstance(tgt, str) and tgt[0] in '+-':
            return own + int(tgt)
        return own

    def door_open(self, s):
        nc = self.nc(s)
        sec = self.md.sectors[s]
        top = (min(nc) - 4) if nc else sec.ceil
        return max(top, sec.ceil)


BOSS_ACTIONS = {
    # map: [(monster types that must die, tag, action)]
    'MAP07': [((67,), 666, SP.Action('W1', 'floor', 'LnF')), ((68,), 667, SP.Action('W1', 'floor', 'tex'))],
    'E1M8': [((3003,), 666, SP.Action('W1', 'floor', 'LnF'))],
    'E4M6': [((16,), 666, SP.Action('W1', 'door'))],
    'E4M8': [((7,), 666, SP.Action('W1', 'floor', 'LnF'))],
}
BOSS_EXITS = {'E2M8': 16, 'E3M8': 7, 'MAP30': 88}


class Analysis:
    def __init__(self, md, tex_heights=None, skill=4, radius=16, run_speed=16.7):
        self.md = md
        self.skill = skill
        self.h = Heights(md, tex_heights or {})
        self.things = [t for t in md.things if TH.in_single_player(t, skill) or t.type in TH.PLAYER_STARTS
                       or t.type == TH.TELEPORT_DEST]
        solid = [(t.x, t.y, TH.SOLID[t.type]) for t in self.things if t.type in TH.SOLID]
        self.sim = Sim(md, radius=radius, run_speed=run_speed, solid_things=solid)
        # voodoo dolls: every player 1 start but the last one (the last spawned is the real player).
        # A doll cannot steer, but conveyors and scrollers carry it: assume it can cross any walk
        # line in the area it could be moved through (its own flood, separate from the player's).
        starts = [t for t in md.things if t.type == 1]
        self.dolls = starts[:-1]
        self.dsim = Sim(md, radius=radius, run_speed=0.0, solid_things=solid) if self.dolls else None
        self.actions = []
        for L in md.lines:
            if L.special and L.special not in SP.MONSTER_ONLY:
                a = SP.action(L.special)
                if a is not None:
                    self.actions.append((L, a))

    # ---------- sector state ----------
    def _targets(self, L, a):
        if a.manual:
            return [L.back] if L.back is not None else []
        if L.tag == 0:
            return []
        return [s.idx for s in self.md.sectors if s.tag == L.tag]

    def _apply(self, L, a, moves):
        """Add the height states this action can produce. Returns changed sectors."""
        md, h = self.md, self.h
        h.cur = moves
        changed = set()

        def add(s, f, c):
            self.last[s] = (f, c)
            if (f, c) not in moves[s]:
                moves[s].add((f, c))
                changed.add(s)

        for s in self._targets(L, a):
            sec = md.sectors[s]
            if a.kind == 'door':
                add(s, sec.floor, h.door_open(s))
            elif a.kind == 'floor':
                add(s, h.floor_target(s, a.arg), sec.ceil)
            elif a.kind == 'ceil':
                add(s, sec.floor, max(sec.ceil, h.ceil_target(s, a.arg)))
            elif a.kind == 'lift':
                lo = h.floor_target(s, a.arg or 'LnF')
                add(s, lo, sec.ceil)
            elif a.kind == 'perp':
                add(s, h.floor_target(s, 'LnF'), sec.ceil)
                add(s, max(sec.floor, h.floor_target(s, 'HnF')), sec.ceil)
            elif a.kind == 'elev':
                if a.arg == 'line':
                    f = md.sectors[L.front].floor if L.front is not None else sec.floor
                else:
                    f = h.floor_target(s, a.arg, cap=False)
                add(s, f, sec.ceil + (f - sec.floor))
            elif a.kind == 'stairs':
                for t, f in self._stairs(s, a.arg if a.up else -a.arg):
                    add(t, f, md.sectors[t].ceil)
            elif a.kind == 'donut':
                d = self._donut(s)
                if d:
                    s2, f = d
                    add(s, f, sec.ceil)
                    add(s2, f, md.sectors[s2].ceil)
        return changed

    def _donut(self, s1):
        """Vanilla donut: the pillar s1 lowers and the ring s2 around it rises, both to the floor of
        the sector s3 found on the far side of s2's first fitting line (as the engine looks it up:
        line order and back sides matter)."""
        md = self.md
        lines = md.sectors[s1].lines
        if not lines:
            return None
        L0 = lines[0]
        s2 = L0.back if L0.front == s1 else L0.front
        if s2 is None:
            return None
        for L in md.sectors[s2].lines:
            if L.back is None or L.back == s1:
                continue
            return s2, md.sectors[L.back].floor
        return None

    def _stairs(self, start, step):
        md = self.md
        out = []
        used = {start}
        sec = start
        height = md.sectors[start].floor + step
        out.append((start, height))
        tex = md.sectors[start].ftex
        while True:
            nxt = None
            for L in md.sectors[sec].lines:
                if L.back is None or L.front != sec:
                    continue
                t = L.back
                if md.sectors[t].ftex != tex:
                    continue
                height += step
                if t in used:
                    continue
                nxt = t
                break
            if nxt is None:
                return out
            used.add(nxt)
            out.append((nxt, height))
            sec = nxt

    def _state(self, moves):
        st = {}
        for s, ms in moves.items():
            fs = [m[0] for m in ms]
            st[s] = (min(fs), max(fs), max(m[1] for m in ms))
        return st

    # ---------- trigger geometry ----------
    def _can_trigger(self, L, a):
        sim = self.sim
        t = a.trigger
        if t[0] == 'W':
            if a.kind in ('tele', 'ltele'):
                return bool(sim.near_line(L, WALK_RANGE + 4, 'front')) and \
                    bool(set(sim.near_line(L, WALK_RANGE + 4)) - set(sim.near_line(L, WALK_RANGE + 4, 'front')))
            return bool(sim.near_line(L, WALK_RANGE)) or \
                bool(self.dsim and a.kind not in ('exit', 'sexit') and self.dsim.near_line(L, WALK_RANGE))
        if t[0] in 'SD':
            return any(self._clear(p, L) for p in sim.near_line(L, USE_RANGE, 'front'))
        if t[0] == 'G':
            return any(self._clear(p, L) for p in sim.near_line(L, GUN_RANGE, 'front'))
        return False

    def _clear(self, p, L):
        """Is the straight line from grid point p to the nearest point of L free of walls and
        closed openings (with the current sector heights)?"""
        px, py = p[0] * G, p[1] * G
        (x1, y1), (x2, y2) = L.v1, L.v2
        dx, dy = x2 - x1, y2 - y1
        ln = dx * dx + dy * dy or 1
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ln))
        qx, qy = x1 + t * dx, y1 + t * dy
        st = self.sim.state
        for M in self.md.lines:
            if M is L:
                continue
            (a1, b1), (a2, b2) = M.v1, M.v2
            if max(a1, a2) < min(px, qx) or min(a1, a2) > max(px, qx) or \
               max(b1, b2) < min(py, qy) or min(b1, b2) > max(py, qy):
                continue
            d = (qx - px) * (b2 - b1) - (qy - py) * (a2 - a1)
            if d == 0:
                continue
            u = ((a1 - px) * (b2 - b1) - (b1 - py) * (a2 - a1)) / d
            v = ((a1 - px) * (qy - py) - (b1 - py) * (qx - px)) / d
            if not (0 < u < 1 and 0 < v < 1):
                continue
            if M.back is None or M.front is None:
                return False
            f, b = st[M.front], st[M.back]
            if min(f[2], b[2]) - max(f[1], b[1]) <= 0:
                return False
        return True

    def _has_key(self, lock, keys):
        if lock is None:
            return True
        if lock == 'any':
            return bool(keys)
        if lock == 'all':
            return {'red', 'blue', 'yellow'} <= keys
        return lock in keys

    def _pickup(self, t, s):
        """Can the player touch thing t (standing in sector s)? Doom: item z - player z in [-8, 56]."""
        sim = self.sim
        lo, hi, _ = sim.state[s]
        for p in sim.near(t.x, t.y, 48):
            z = sim.seen.get(p)
            if z is None or abs(p[0] * G - t.x) >= 36 or abs(p[1] * G - t.y) >= 36:
                continue
            if lo != hi and s in (sim.box(p) or ()):
                return True                 # on the same moving floor as the item
            zl = sim.pos(p, -1e9)
            for pz in {z, zl if zl is not None else z}:
                if -8 <= lo - pz <= 56 or -8 <= hi - pz <= 56:
                    return True
        return False

    def _tele_dests(self, L, a):
        md = self.md
        out = []
        if a.kind == 'tele':
            for t in self.things:
                if t.type == TH.TELEPORT_DEST:
                    s = sector_at(self.sim, t.x, t.y)
                    if s is not None and md.sectors[s].tag == L.tag:
                        out.append((t.x, t.y))
        else:
            for D in md.lines:
                if D is L or D.tag != L.tag:
                    continue
                (x1, y1), (x2, y2) = D.v1, D.v2
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                ln = math.hypot(x2 - x1, y2 - y1) or 1
                nx, ny = (y2 - y1) / ln, -(x2 - x1) / ln
                for sgn in (1, -1):
                    out.append((mx + sgn * 24 * nx, my + sgn * 24 * ny))
        return out

    # ---------- main fixpoint ----------
    def run(self, forbid=None):
        """Simulate. forbid: key colour that is never picked up."""
        md, sim = self.md, self.sim
        sim.reset()
        moves = {s.idx: {(s.floor, s.ceil)} for s in md.sectors}
        self.last = {}
        sim.set_state(self._state(moves))
        starts = [t for t in md.things if t.type == 1]
        out = dict(keys=set(), fired=set(), exits=[], sexits=[], ok=bool(starts), log=[])
        if not starts:
            return out
        sim.add_origin(starts[-1].x, starts[-1].y)
        dsim = self.dsim
        if dsim:
            dsim.reset()
            dsim.set_state(self._state(moves))
            for d in self.dolls:
                dsim.add_origin(d.x, d.y)
        # boss deaths: assume the bosses can be killed
        pending = []
        present = {t.type for t in self.things}
        keen = [((72,), 666, SP.Action('W1', 'door'))]          # A_KeenDie works on every map
        for types, tag, a in (self.boss_override if getattr(self, 'boss_override', None) is not None
                                 else BOSS_ACTIONS.get(md.name, [])) + keen:
            if any(ty in present for ty in types):
                pending.append(tag_action(tag, a))
        boss_exit = BOSS_EXITS.get(md.name)
        if boss_exit in present:
            out['exits'].append(('boss', None))
        keythings = [t for t in self.things if t.type in TH.KEYS]
        rounds = 0
        phase, seen_pts = {}, set()             # sector -> round in which the player first reaches it
        while True:
            rounds += 1
            sim.flood()
            for p in sim.ever - seen_pts:
                for s in sim.centre_sectors(p):
                    phase.setdefault(s, rounds)
            seen_pts |= sim.ever
            if dsim:
                dsim.flood()
            changed = set()
            for kt in keythings:
                colour = TH.KEYS[kt.type]
                if colour in out['keys'] or colour == forbid:
                    continue
                s = sector_at(sim, kt.x, kt.y)
                if s is None:
                    continue
                if self._pickup(kt, s):
                    out['keys'].add(colour)
                    out['log'].append(f'picked up {colour} key')
                    changed.add(-1)
            for fake, a in pending:
                if fake.idx not in out['fired']:
                    out['fired'].add(fake.idx)
                    changed |= self._apply(fake, a, moves)
            for L, a in self.actions:
                again = a.repeat and a.kind in ('lift', 'perp', 'floor', 'elev')   # targets depend on neighbours
                if (L.idx in out['fired'] and not again) or not self._has_key(a.lock, out['keys']):
                    continue
                if not self._can_trigger(L, a):
                    continue
                out['fired'].add(L.idx)
                if a.kind in ('exit', 'sexit'):
                    out['exits' if a.kind == 'exit' else 'sexits'].append(('line', L))
                    continue
                if a.kind in ('tele', 'ltele'):
                    for x, y in self._tele_dests(L, a):
                        if sim.add_origin(x, y):
                            changed.add(-1)
                    continue
                c = self._apply(L, a, moves)
                if c:
                    out['log'].append(f'line {L.idx} (special {L.special}) moves sectors {sorted(c)}')
                changed |= c
            if not changed:
                break
            secs = {s for s in changed if s >= 0}
            sim.set_state(self._state(moves))
            sim.changed(secs)
            if dsim:
                dsim.set_state(self._state(moves))
                dsim.changed(secs)
        reached = set()
        for p in sim.ever:
            reached |= sim.centre_sectors(p)
        out['reached'] = reached
        out['points'] = set(sim.ever)
        out['rounds'] = rounds
        out['phase'] = phase
        out['last'] = dict(self.last)
        out['moves'] = moves
        return out

    # ---------- soft-locks ----------
    def softlocks(self, full, min_points=6):
        """Clusters of reached points from which the exit can no longer be reached.
        Heights are the final ones, except lifts (at rest) and manual repeatable doors (closed):
        those only help where one of their triggers can be used."""
        from collections import deque
        from .sim import DIRS, STEP
        md, sim = self.md, self.sim
        exits = [(L, a) for L, a in self.actions if a.kind == 'exit' and L.idx in full['fired']]
        if not exits:
            return []
        st = {}
        for sec in md.sectors:
            f, c = full['last'].get(sec.idx, (sec.floor, sec.ceil))
            st[sec.idx] = (f, f, c)
        gated = {}
        for L, a in self.actions:
            free = a.kind == 'perp' or (a.kind == 'elev' and a.repeat)
            if free and L.idx in full['fired']:
                # perpetual platforms move forever once started; an elevator with repeatable
                # buttons can be sent to any of its stops (call buttons on each landing)
                for t in self._targets(L, a):
                    fs = [m[0] for m in full['moves'][t]]
                    st[t] = (min(fs), max(fs), max(m[1] for m in full['moves'][t]))
            elif a.kind == 'lift' or (a.kind == 'door' and a.trigger == 'DR'):
                for t in self._targets(L, a):
                    gated.setdefault(t, []).append((L, a))
        for t in gated:
            sec = md.sectors[t]
            kinds = {a.kind for _, a in gated[t]}
            st[t] = (sec.floor, sec.floor, sec.floor) if kinds == {'door'} else (sec.floor, sec.floor, sec.ceil)
        old_state = sim.state
        sim.set_state(st)
        sim.zcache.clear()
        try:
            pts = full['points']
            H = {p: sim.pos(p, 1e9) for p in pts}            # highest the player can stand at p
            ok = {p for p, z in H.items() if z is not None}
            HL = {p: sim.pos(p, -1e9) for p in ok}            # lowest (moving floors: their bottom)
            HL = {p: (z if z is not None else H[p]) for p, z in HL.items()}
            callers, near = {}, {}
            for t, trig in gated.items():
                c = set()
                for L, a in trig:
                    k = a.trigger[0]
                    if k in 'SD':
                        c.update(p for p in sim.near_line(L, USE_RANGE, 'front') if p in ok and self._clear(p, L))
                    elif k == 'W':
                        c.update(p for p in sim.near_line(L, WALK_RANGE) if p in ok)
                    else:
                        c.update(p for p in sim.near_line(L, GUN_RANGE, 'front') if p in ok)
                callers[t] = c
                for L in md.sectors[t].lines:
                    for p in sim.near_line(L, 3 * G):
                        if p in ok:
                            near.setdefault(p, set()).add(t)
            tele = []
            for L, a in self.actions:
                if a.kind in ('tele', 'ltele') and L.idx in full['fired']:
                    src = {p for p in sim.near_line(L, WALK_RANGE + 4, 'front') if p in ok}
                    dst = set()
                    for x, y in self._tele_dests(L, a):
                        cand = [p for p in sim.near(x, y, 24) if p in ok]
                        dst.update(cand)
                    tele.append((src, dst))
            E, q = set(), deque()
            for L, a in exits:
                k = a.trigger[0]
                cand = sim.near_line(L, USE_RANGE, 'front') if k in 'SG' else sim.near_line(L, WALK_RANGE)
                for p in cand:
                    if p in ok and (k != 'S' or self._clear(p, L)) and p not in E:
                        E.add(p); q.append(p)
            used_gate, used_tele = set(), set()
            while q:
                p = q.popleft()
                zp = H[p]
                for dx, dy in DIRS:
                    n = (p[0] + dx, p[1] + dy)
                    if n in E or n not in ok:
                        continue
                    if HL[p] - H[n] <= STEP:         # the player can move from n to p
                        E.add(n); q.append(n)
                for t in near.get(p, ()):
                    if t not in used_gate:
                        used_gate.add(t)
                        for c in callers[t]:
                            if c not in E:
                                E.add(c); q.append(c)
                for i, (src, dst) in enumerate(tele):
                    if i not in used_tele and p in dst:
                        used_tele.add(i)
                        for c in src:
                            if c not in E:
                                E.add(c); q.append(c)
            stuck = ok - E
            comps, seen = [], set()
            for p in stuck:
                if p in seen:
                    continue
                comp, qq = [], deque([p]); seen.add(p)
                while qq:
                    c = qq.popleft(); comp.append(c)
                    for dx, dy in DIRS:
                        n = (c[0] + dx, c[1] + dy)
                        if n in stuck and n not in seen:
                            seen.add(n); qq.append(n)
                comps.append(comp)
            # confirm with a forward flood (running jumps included) from inside each candidate:
            # it escapes if it reaches the exit side, a usable lift/door caller or a teleporter
            near_of = {t: set() for t in gated}
            for p, ts in near.items():
                for t in ts:
                    near_of[t].add(p)
            escape = set(E)
            for t in gated:
                if any(p in E and t in near.get(p, ()) for p in near):
                    escape |= callers[t]
            for src, dst in tele:
                if dst & E:
                    escape |= src
            changed = True
            trapped = comps
            while changed:
                changed = False
                for t in gated:                      # rooms behind doors whose outside is free
                    if near_of[t] & escape and not callers[t] <= escape:
                        escape |= callers[t]
                still = []
                for comp in trapped:
                    sim.reset()
                    sim.add_origin(comp[0][0] * G, comp[0][1] * G)
                    sim.flood()
                    if sim.ever & escape:
                        escape |= set(comp)
                        changed = True
                    else:
                        still.append(comp)
                trapped = still
            clusters = []
            for comp in trapped:
                if len(comp) >= min_points:
                    cx = sum(c[0] for c in comp) / len(comp); cy = sum(c[1] for c in comp) / len(comp)
                    best = min(comp, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)
                    clusters.append((best[0] * G, best[1] * G, len(comp)))
            return clusters
        finally:
            sim.set_state(old_state)
            sim.zcache.clear()


class _FakeLine:
    def __init__(self, idx, tag):
        self.idx, self.tag, self.back, self.front, self.special = idx, tag, None, None, 0


def tag_action(tag, a):
    return _FakeLine(-1000 - tag, tag), a


# ---------- static checks ----------
def _box_hits_segment(x, y, r, a, b):
    """Does segment a-b pass through the open square of half-width r around (x, y)?"""
    (x1, y1), (x2, y2) = a, b
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    for p, q in ((-dx, x1 - (x - r)), (dx, (x + r) - x1), (-dy, y1 - (y - r)), (dy, (y + r) - y1)):
        if p == 0:
            if q <= 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 >= t1:
                return False
    return True


def stuck_things(md, sim, things):
    out = []
    for t in things:
        if t.type in TH.MONSTERS:
            name, r, height, flyer = TH.MONSTERS[t.type]
        elif t.type in TH.PLAYER_STARTS:
            name, r, height, flyer = f'player {t.type} start', 16, 56, False
        else:
            continue
        s = sector_at(sim, t.x, t.y)
        if s is None:
            out.append((t, name, 'is outside the map'))
            continue
        sec = md.sectors[s]
        if sec.ceil - sec.floor < height and not (sec.ceil == sec.floor):
            out.append((t, name, f'does not fit under the ceiling of sector {s}'))
            continue
        for L in md.lines:
            if not _box_hits_segment(t.x, t.y, r, L.v1, L.v2):
                continue
            if L.front is None or L.back is None:
                hit = 'a wall'
            else:
                o = L.back if L.front == s else L.front
                if o == s and L.front == L.back:
                    continue
                os_ = md.sectors[o]
                hit = None
                if L.flags & 1 or (t.type in TH.MONSTERS and L.flags & 2):
                    hit = 'an impassable line'
                elif min(sec.ceil, os_.ceil) - max(sec.floor, os_.floor) < height:
                    hit = 'a low opening'
                elif not flyer and os_.floor - sec.floor > 24:
                    hit = 'a ledge'
            if hit:
                out.append((t, name, f'overlaps {hit} (line {L.idx})'))
                break
    return out


DOOR_APPROACH = 64      # how far in front of a door face a solid thing counts as "in the way"
DOOR_MAX_WIDTH = 256    # longer faces are moving walls, not doors


def blocked_doors(md, sim, doors, things):
    """(thing, line) for solid decorations whose box reaches into the strip in front of a door face:
    the thing's box reaches into the strip DOOR_APPROACH deep on the side away from the door, and
    it takes the middle out of the doorway: the wider free gap beside it is under 2/3 of the door
    width (torches flanking a doorway near its edges are fine). The
    thing must stand in the sector in front of the face or a neighbour of it (so a door frame is
    looked through, but a thing behind a wall is not counted)."""
    out = []
    solid = [t for t in things if t.type in TH.SOLID]
    if not solid or not doors:
        return out
    seen = set()
    for L in md.lines:
        if L.front is None or L.back is None:
            continue
        if (L.front in doors) == (L.back in doors):
            continue
        d, o = (L.front, L.back) if L.front in doors else (L.back, L.front)
        (x1, y1), (x2, y2) = L.v1, L.v2
        ln = math.hypot(x2 - x1, y2 - y1)
        if ln == 0 or ln > DOOR_MAX_WIDTH:
            continue
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        # the front side is on the right of v1->v2; point the normal away from the door
        nx, ny = (uy, -ux) if L.front == o else (-uy, ux)
        near = {o} | set(md.neighbours(o))
        for t in solid:
            if t.idx in seen:
                continue
            r = TH.SOLID[t.type]
            along = (t.x - x1) * ux + (t.y - y1) * uy
            out_ = (t.x - x1) * nx + (t.y - y1) * ny
            if not (0 < along < ln and -r < out_ < DOOR_APPROACH + r):
                continue
            if max(along - r, ln - along - r) >= ln * 2 / 3:
                continue
            if sector_at(sim, t.x, t.y) not in near - doors:
                continue
            seen.add(t.idx)
            out.append((t, L))
    return out


def analyse(md, tex_heights=None, skill=4, radius=16, run_speed=16.7, bypass=True, boss_actions=None,
            complevel=None):
    """boss_actions: [(monster types, tag, action)] replacing the built-in ones (UMAPINFO bossaction).
    complevel: the WAD's COMPLVL lump ('vanilla', 'boom', 'mbf', 'mbf21') or None if it has none."""
    res = Result(md.name)
    A = Analysis(md, tex_heights, skill, radius, run_speed)
    A.boss_override = boss_actions
    res.sim = A.sim
    starts = [t for t in md.things if t.type == 1]
    if not starts:
        res.add('error', 'no-start', 'no player 1 start')
        return res
    if A.dolls:
        res.add('info', 'voodoo', f'{len(A.dolls)} voodoo doll(s): every player 1 start but the last; '
                'walk lines a doll can be carried over count as crossed')
    full = A.run()
    res.reach = full['points']
    reached = full['reached']
    # exits
    exits = [L for L, a in A.actions if a.kind == 'exit']
    sexits = [L for L, a in A.actions if a.kind == 'sexit']
    if full['exits']:
        how = 'boss death' if full['exits'][0][0] == 'boss' else f'line {full["exits"][0][1].idx}'
        res.add('info', 'exit', f'exit reachable ({how})')
    elif exits or md.name in BOSS_EXITS:
        res.add('error', 'exit-unreachable', 'no exit can be reached',
                exits[0].v1 if exits else None)
    else:
        res.add('warning', 'no-exit', 'map has no exit')
    if sexits:
        if full['sexits']:
            res.add('info', 'secret-exit', 'secret exit reachable')
        else:
            res.add('warning', 'secret-exit-unreachable', 'secret exit cannot be reached', sexits[0].v1)
    # keys
    present = {TH.KEYS[t.type] for t in A.things if t.type in TH.KEYS}
    for c in sorted(present - full['keys']):
        kt = next(t for t in A.things if t.type in TH.KEYS and TH.KEYS[t.type] == c)
        if full['exits']:
            res.add('warning', 'key-unreachable', f'{c} key cannot be picked up (the exit does not need it)',
                    (kt.x, kt.y))
        else:
            res.add('error', 'key-unreachable', f'{c} key cannot be picked up', (kt.x, kt.y))
    needed = {a.lock for _, a in A.actions if a.lock in ('red', 'blue', 'yellow')}
    for c in sorted(needed - present):
        res.add('warning', 'key-missing', f'{c} lock but no {c} key on this skill')
    # secrets
    secrets = [s.idx for s in md.sectors if s.secret]
    miss = [s for s in secrets if s not in reached]
    for s in miss:
        res.add('warning', 'secret-unreachable', f'secret sector {s} cannot be reached', centroid(md, s))
    # unreachable things
    unreached = set(range(len(md.sectors))) - reached
    res.unreached = unreached
    mons, items = [], []
    for t in A.things:
        s = sector_at(A.sim, t.x, t.y)
        if s is None or s in reached:
            continue
        if t.type in TH.MONSTERS:
            mons.append(t)
        elif t.type in TH.PICKUPS and t.type not in TH.KEYS and not A._pickup(t, s):
            items.append(t)
    for t in items:
        res.add('warning', 'item-unreachable', f'thing {t.idx} (type {t.type}) at ({t.x}, {t.y}) cannot be picked up',
                (t.x, t.y))
    if mons:
        res.add('info', 'monsters-unreached',
                f'{len(mons)} monsters start where the player cannot go (fine for closets and teleport traps)')
    # soft-locks: places the player can reach but never get back to the exit from
    if full['exits'] and full['exits'][0][0] == 'line':
        for x, y, n in A.softlocks(full):
            sec = sector_at(A.sim, x, y)
            sp = md.sectors[sec].special if sec is not None else 0
            hurts = sp in (4, 5, 7, 11, 16) or (sp >= 32 and sp & 0x60)
            note = ' (damaging floor: maybe a deliberate death pit)' if hurts else ''
            res.add('warning', 'softlock', f'the player can get stuck around ({x}, {y}) in sector {sec}: '
                    f'no way back to the exit from there{note}', (x, y))
    engine_checks(res, md, A, full, complevel)
    # mid textures on door/lift lines hang in the opening and move with the sector
    movers = set()
    for L, a in A.actions:
        if a.kind in ('door', 'lift', 'perp'):
            movers.update(A._targets(L, a))
    for L in md.lines:
        if L.front is None or L.back is None or not ({L.front, L.back} & movers):
            continue
        tex = [sd.mid for sd in (L.fside, L.bside) if sd is not None and sd.mid not in ('-', '')]
        if tex:
            res.add('warning', 'door-midtexture',
                    f'line {L.idx} of a door/lift has mid texture {tex[0]}: it hangs in the opening',
                    ((L.v1[0] + L.v2[0]) / 2, (L.v1[1] + L.v2[1]) / 2))
    # solid decorations (lamps, trees, columns) standing in front of a door
    doors = set()
    for L, a in A.actions:
        if a.kind == 'door':
            doors.update(A._targets(L, a))
    for t, L in blocked_doors(md, A.sim, doors, A.things):
        res.add('warning', 'door-blocked',
                f'thing {t.idx} (type {t.type}) at ({t.x}, {t.y}) stands in front of the door at line {L.idx}',
                (t.x, t.y))
    # monsters overlapping each other at spawn
    mons = [t for t in A.things if t.type in TH.MONSTERS]
    for i, a in enumerate(mons):
        for b in mons[i + 1:]:
            d = TH.MONSTERS[a.type][1] + TH.MONSTERS[b.type][1]
            if abs(a.x - b.x) < d and abs(a.y - b.y) < d:
                res.add('warning', 'overlap', f'{TH.MONSTERS[a.type][0]} (thing {a.idx}) and {TH.MONSTERS[b.type][0]} '
                        f'(thing {b.idx}) overlap at ({a.x}, {a.y})', (a.x, a.y))
    # stuck things
    for t, name, why in stuck_things(md, A.sim, [t for t in md.things if t.type in TH.MONSTERS or t.type == 1]):
        res.add('warning', 'stuck', f'{name} (thing {t.idx}) at ({t.x}, {t.y}) {why}', (t.x, t.y))
    # lock bypass: simulate without each key
    if bypass:
        for colour in sorted(present):
            without = A.run(forbid=colour)
            got = without['reached']
            done = set()
            for L, a in A.actions:
                if a.lock not in (colour, 'all'):
                    continue
                for d in A._targets(L, a):
                    # neighbours nobody can ever stand in (wall tops, decor) don't count
                    nb_all = set(md.neighbours(d))
                    nb = nb_all & reached
                    one_side = len(nb) == 1 and len(nb_all) > 1     # the door leads nowhere reachable
                    if d not in done and nb and not one_side and nb <= got and d not in got:
                        done.add(d)
                        res.add('warning', 'lock-bypass',
                                f'{colour} door (sector {d}) can be bypassed: the areas on both sides '
                                f'are reachable without the {colour} key', centroid(md, d))
                        break
            if without['exits'] and present:
                res.add('info', 'exit-without-key', f'exit is reachable without the {colour} key')
    # stats
    skill_things = A.things
    res.stats = dict(
        sectors=len(md.sectors), linedefs=len(md.lines), things=len(md.things),
        monsters=sum(1 for t in skill_things if t.type in TH.MONSTERS),
        secrets=len(secrets), secrets_reached=len(secrets) - len(miss),
        reached_sectors=len(reached), keys=sorted(full['keys']), rounds=full['rounds'],
    )
    return res


# ---------- engine quirks: crushers, MAP30 telefrags ----------
MONSTER_TELEPORTS = {39, 97, 125, 126, 207, 208, 243, 244, 262, 263, 264, 265, 266, 267, 268, 269}
ONEWAY_CRUSH = {44: 'W1', 72: 'WR'}                  # ceiling lowers to 8 above floor, crushes, stays


def _crusher_kind(special):
    """'gen-walk' for a generalized walk-over crusher, 'oneway' for a crushing ceiling that stays
    down, None otherwise."""
    if 0x2F80 <= special < 0x3000:
        return 'gen-walk' if (special & 7) in (0, 1) else None
    if special in ONEWAY_CRUSH:
        return 'oneway'
    if 0x4000 <= special < 0x6000 and special & 0x1000 and not special & 0x40:
        return 'oneway'                              # generalized ceiling: down, crush
    return None


def engine_checks(res, md, A, full, complevel):
    mbf21 = complevel == 'mbf21'
    reached = full['reached']
    mon_secs = set()
    for t in A.things:
        if t.type in TH.MONSTERS:
            s = sector_at(A.sim, t.x, t.y)
            if s is not None:
                mon_secs.add(s)
    seen_tags = set()
    for L in md.lines:
        k = _crusher_kind(L.special)
        if k is None:
            continue
        mid = ((L.v1[0] + L.v2[0]) / 2, (L.v1[1] + L.v2[1]) / 2)
        if k == 'gen-walk' and not mbf21:
            why = 'its COMPLVL is ' + complevel if complevel else 'it has no COMPLVL lump'
            res.add('warning', 'crusher-dead',
                    f'line {L.idx}: generalized walk-over crusher (special {L.special:#x}) never starts below '
                    f'MBF21 ({why}): Boom left W1/WR generalized crushers out. Use a classic crusher '
                    f'(6, 25, 73, 77, 141) or a switch/gun trigger', mid)
        elif k == 'oneway' and L.tag and L.tag not in seen_tags:
            seen_tags.add(L.tag)
            secs = [s.idx for s in md.sectors if s.tag == L.tag]
            if any(s in reached or s in mon_secs for s in secs):
                res.add('warning', 'crusher-oneway',
                        f'line {L.idx} (special {L.special:#x}, tag {L.tag}): the ceiling crushes on the way down '
                        f'and then stays down; monsters that survive the crush stay alive inside it, '
                        f'unkillable (count against kills). A crusher that rises again (25, 73, 141) avoids it',
                        mid)
    # monsters telefrag on map slot 30 (vanilla/Boom; MBF and later only with comp_telefrag)
    if md.name == 'MAP30' and complevel not in ('mbf', 'mbf21'):
        tele = [L for L in md.lines if L.special in MONSTER_TELEPORTS]
        if tele and any(t.type in TH.MONSTERS for t in A.things):
            L = tele[0]
            res.add('warning', 'map30-telefrag',
                    f'{len(tele)} teleport line(s) monsters can use (first: line {L.idx}): on MAP30 the engine lets '
                    'monsters telefrag (a leftover for the Icon of Sin cubes), so a monster arriving on an occupied '
                    'spot kills whatever stands there, the player included', L.v1)
