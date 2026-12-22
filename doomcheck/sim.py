"""Grid-based player movement simulation.

The map is rasterised into 8x8 cells (each cell belongs to one sector or the void).
The player is a square box of half-width `radius` standing on grid points. A
position is valid if no cell under the box is void, the box does not cross an
impassable line or a solid thing, and the lowest ceiling minus the highest floor
under the box is at least 56 (so the box can straddle narrow gaps, as in Doom).
Knife edges: a box that only fits a strip exactly as wide as the player (higher floors right
beside it on both sides of one axis) would have to be placed to the exact unit; a real player
always overlaps one neighbour, so such a position stands on the lower of the two neighbours'
floors (a 32-wide stair step between higher floors cannot be climbed onto from below, and a
32-wide trench cannot be fallen into).
Moves may step up at most 24 units. Running off a ledge is modelled with gravity,
so gaps that can be crossed by running are found.

Sector heights come from a state table that grows as specials are triggered:
each sector has a floor range (lo, hi) and a ceiling. A range means the floor
can be anywhere in between (lifts, or floors that moved).
"""
import bisect
import math
from collections import deque

G = 8
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
STEP = 24
HEIGHT = 56


def raster(md):
    """{(i, j): sector index} for every 8x8 cell whose centre lies inside a sector."""
    rows = {}
    for L in md.lines:
        (x1, y1), (x2, y2) = L.v1, L.v2
        if y1 == y2:
            continue
        lo, hi = min(y1, y2), max(y1, y2)
        for j in range(math.ceil((lo - G / 2) / G), math.floor((hi - G / 2) / G) + 1):
            rows.setdefault(j, []).append(L)
    x0, _, x1_, _ = md.bbox()
    i0, i1 = math.floor(x0 / G), math.ceil(x1_ / G)
    cells = {}
    for j, lines in rows.items():
        yc = j * G + G / 2
        xs = []
        for L in lines:
            (ax, ay), (bx, by) = L.v1, L.v2
            if (ay > yc) != (by > yc):
                xs.append((ax + (yc - ay) * (bx - ax) / (by - ay), L.idx))
        if not xs:
            continue
        xs.sort()
        keys = [x for x, _ in xs]
        for i in range(max(i0, math.floor(keys[0] / G) - 1), min(i1, math.ceil(keys[-1] / G)) + 1):
            xc = i * G + G / 2
            k = bisect.bisect_right(keys, xc)
            if k >= len(xs):
                break
            L = md.lines[xs[k][1]]
            (ax, ay), (bx, by) = L.v1, L.v2
            cross = (bx - ax) * (yc - ay) - (by - ay) * (xc - ax)
            s = L.front if cross < 0 else L.back
            if s is not None:
                cells[(i, j)] = s
    return cells


def dist_pt_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


class Sim:
    def __init__(self, md, radius=16, run_speed=16.7, solid_things=None):
        self.md = md
        self.R = radius
        self.run = run_speed
        self.cells = raster(md)
        self.lo_off = -(radius // G)        # box covers cells gx+lo_off .. gx+hi_off
        self.hi_off = radius // G - 1
        self.blocked = self._blocked(solid_things or [])
        self.boxcache = {}
        self.fringecache = {}
        self.index = {}                     # sector -> grid points whose box touches it
        self.state = {}                     # sector -> (lo, hi, ceil)
        self.zcache = {}
        self.seen = {}                      # point -> z
        self.queue = deque()
        self.buckets = {}                   # (bx, by) -> set of points (64-unit buckets)
        self.ever = set()                   # every point ever reached
        self.minfloor = min((sec.floor for sec in md.sectors), default=0) - 1

    # ---------- static geometry ----------
    def _blocked(self, solid_things):
        bl = set()
        R = self.R
        for L in self.md.lines:
            if L.back is not None and not (L.flags & 1):
                continue
            if L.back is None and L.front is None:
                continue
            (x1, y1), (x2, y2) = L.v1, L.v2
            n = max(1, int(math.dist(L.v1, L.v2) / 4))
            for k in range(0, n + 1):
                x = x1 + (x2 - x1) * k / n
                y = y1 + (y2 - y1) * k / n
                for gx in range(math.floor((x - R) / G) + 1, math.ceil((x + R) / G)):
                    for gy in range(math.floor((y - R) / G) + 1, math.ceil((y + R) / G)):
                        bl.add((gx, gy))
        for x, y, r in solid_things:
            d = R + r
            for gx in range(math.floor((x - d) / G) + 1, math.ceil((x + d) / G)):
                for gy in range(math.floor((y - d) / G) + 1, math.ceil((y + d) / G)):
                    bl.add((gx, gy))
        return bl

    def box(self, p):
        b = self.boxcache.get(p, 0)
        if b != 0:
            return b
        gx, gy = p
        secs = set()
        cells = self.cells
        for i in range(gx + self.lo_off, gx + self.hi_off + 1):
            for j in range(gy + self.lo_off, gy + self.hi_off + 1):
                s = cells.get((i, j))
                if s is None:
                    self.boxcache[p] = None
                    return None
                secs.add(s)
        b = tuple(secs)
        self.boxcache[p] = b
        for s in b:
            self.index.setdefault(s, []).append(p)
        return b

    def fringe(self, p):
        """Sectors in the cell column/row just outside the box, per axis ((left, right), (down, up)),
        keeping only axes where both sides reach beyond the sectors under the box."""
        f = self.fringecache.get(p)
        if f is not None:
            return f
        gx, gy = p
        lo, hi = self.lo_off, self.hi_off
        cells = self.cells

        def strip(coords):
            return tuple({cells[c] for c in coords if c in cells})
        rng = range(lo, hi + 1)
        axes = ((strip([(gx + lo - 1, gy + k) for k in rng]), strip([(gx + hi + 1, gy + k) for k in rng])),
                (strip([(gx + k, gy + lo - 1) for k in rng]), strip([(gx + k, gy + hi + 1) for k in rng])))
        # an axis can only raise the floor if both sides hold sectors the box does not already touch
        own = set(self.box(p) or ())
        f = tuple(ax for ax in axes if set(ax[0]) - own and set(ax[1]) - own)
        self.fringecache[p] = f
        return f

    def centre_sectors(self, p):
        gx, gy = p
        count = {}
        for c in ((gx, gy), (gx - 1, gy), (gx, gy - 1), (gx - 1, gy - 1)):
            s = self.cells.get(c)
            if s is not None:
                count[s] = count.get(s, 0) + 1
        if not count:
            return set()
        best = max(count.values())
        return {s for s, n in count.items() if n == best}

    def reset(self):
        self.zcache.clear()
        self.seen = {}
        self.queue = deque()
        self.buckets = {}
        self.ever = set()

    # ---------- dynamic ----------
    def pos(self, p, z):
        """Floor height the player stands on at p coming from height z, or None if p is not valid."""
        hit = self.zcache.get(p)
        if hit is not None:
            return hit[0]
        b = self.box(p)
        if b is None or p in self.blocked:
            self.zcache[p] = (None,)
            return None
        fl, ce, ranged = -1e9, 1e9, False
        st = self.state
        for s in b:
            lo, hi, c = st[s]
            if lo != hi:
                ranged = True
                f = min(max(z, lo), hi)
            else:
                f = lo
            if f > fl:
                fl = f
            if c < ce:
                ce = c
        # knife edge: higher floors right outside the box on both sides of one axis
        bump = fl
        for side_a, side_b in self.fringe(p):
            if not side_a or not side_b:
                continue
            m = []
            for side in (side_a, side_b):
                h = -1e9
                for s in side:
                    lo, hi, _ = st[s]
                    if lo != hi:
                        ranged = True
                    f = min(max(z, lo), hi) if lo != hi else lo
                    if f > h:
                        h = f
                m.append(h)
            k = min(m)
            if k > bump:
                bump = k
        if bump > fl:
            fl = bump
        r = None if ce - fl < HEIGHT else fl
        if not ranged:
            self.zcache[p] = (r,)
        return r

    def set_state(self, state):
        self.state = state

    def changed(self, sectors):
        """Sector heights changed: re-evaluate affected reached points."""
        for s in sectors:
            for p in self.index.get(s, ()):
                self.zcache.pop(p, None)
        for s in sectors:
            for p in self.index.get(s, ()):
                if p in self.seen:
                    z = self.pos(p, self.seen[p])
                    if z is None:
                        del self.seen[p]
                        continue
                    self.seen[p] = z
                    self.queue.append(p)
                else:
                    # a neighbour may now be able to step here
                    for dx, dy in DIRS:
                        n = (p[0] + dx, p[1] + dy)
                        if n in self.seen:
                            self.queue.append(n)

    def add_origin(self, x, y):
        p = (round(x / G), round(y / G))
        best = None
        for dx in (0, 1, -1, 2, -2):
            for dy in (0, 1, -1, 2, -2):
                q = (p[0] + dx, p[1] + dy)
                z = self.pos(q, -1e9)
                if z is not None:
                    best = q
                    break
            if best:
                break
        if best is None:
            return False
        z = self.pos(best, -1e9)
        if best not in self.seen or self.seen[best] < z:
            self._add(best, z)
        return True

    def _add(self, p, z):
        self.seen[p] = z
        self.queue.append(p)
        if p not in self.ever:
            self.ever.add(p)
            self.buckets.setdefault((p[0] >> 3, p[1] >> 3), set()).add(p)

    def flood(self):
        seen, q, pos = self.seen, self.queue, self.pos
        while q:
            p = q.popleft()
            z = seen.get(p)
            if z is None:
                continue
            zr = pos(p, 1e9)                  # ride a lift / moving floor up
            if zr is not None and zr > z:
                seen[p] = z = zr
            zs = (z,)
            zl = pos(p, -1e9)                 # ride it down
            if zl is not None and zl < z:
                zs = (z, zl)
            edge = False
            for zz in zs:
                for dx, dy in DIRS:
                    n = (p[0] + dx, p[1] + dy)
                    fz = pos(n, zz)
                    if fz is None:
                        continue
                    if fz < zz:
                        edge = True
                    if fz - zz <= STEP and (n not in seen or seen[n] < fz):
                        self._add(n, fz)
            if edge:
                self._jumps(p, z)

    def _jumps(self, p, z):
        seen, pos = self.seen, self.pos
        for dx, dy in DIRS:
            step = G * (1.4142 if dx and dy else 1.0)
            for k in range(1, 128):
                n = (p[0] + dx * k, p[1] + dy * k)
                t = k * step / self.run
                feet = z - t * (t + 1) / 2          # height of the feet when the centre gets here
                if feet < self.minfloor:
                    break
                fz = pos(n, feet)
                if fz is None:
                    break
                if fz >= feet:                       # ground reached: land, or step up while airborne
                    if fz - feet <= STEP and (n not in seen or seen[n] < fz):
                        self._add(n, fz)
                    break

    # ---------- queries ----------
    def near(self, x, y, d):
        """Reached points (ever) within distance d of (x, y)."""
        out = []
        r = int(d // (G * 8)) + 1
        bx, by = int(x // (G * 8)), int(y // (G * 8))
        for i in range(bx - r, bx + r + 1):
            for j in range(by - r, by + r + 1):
                for p in self.buckets.get((i, j), ()):
                    if math.hypot(p[0] * G - x, p[1] * G - y) <= d:
                        out.append(p)
        return out

    def near_line(self, L, d, side=None):
        """Reached points within d of line L; side='front' restricts to its front (right) side."""
        (x1, y1), (x2, y2) = L.v1, L.v2
        out = []
        b = G * 8
        for i in range(int(min(x1, x2) - d) // b - 1, int(max(x1, x2) + d) // b + 1):
            for j in range(int(min(y1, y2) - d) // b - 1, int(max(y1, y2) + d) // b + 1):
                for p in self.buckets.get((i, j), ()):
                    px, py = p[0] * G, p[1] * G
                    if side == 'front' and (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1) >= 0:
                        continue
                    if dist_pt_seg(px, py, x1, y1, x2, y2) <= d:
                        out.append(p)
        return out
