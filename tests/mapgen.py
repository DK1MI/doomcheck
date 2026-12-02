"""Tiny map builder for tests: sectors are polygons (counter-clockwise); edges shared by two
sectors (same endpoints, opposite direction) become two-sided lines."""
import struct


class MapBuilder:
    def __init__(self):
        self.sectors = []     # (poly, floor, ceil, special, tag)
        self.things = []
        self.props = {}       # frozenset({a, b}) -> dict(special, tag, flags, front, mid)

    def sector(self, poly, floor=0, ceil=128, special=0, tag=0):
        self.sectors.append((poly, floor, ceil, special, tag))
        return len(self.sectors) - 1

    def rect(self, x1, y1, x2, y2, **kw):
        return self.sector([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], **kw)

    def line(self, a, b, **kw):
        self.props[frozenset((a, b))] = kw

    def thing(self, x, y, type, angle=0, flags=7):
        self.things.append((x, y, angle, type, flags))

    def lumps(self, name='MAP01'):
        verts, vidx = [], {}

        def v(p):
            if p not in vidx:
                vidx[p] = len(verts); verts.append(p)
            return vidx[p]

        half = {}
        for si, (poly, *_rest) in enumerate(self.sectors):
            for loop in (poly if isinstance(poly[0], list) else [poly]):   # extra loops = holes (clockwise)
                for k in range(len(loop)):
                    half[(loop[k], loop[(k + 1) % len(loop)])] = si
        lines, sides, done = [], [], set()
        for (a, b), s in half.items():
            if (a, b) in done:
                continue
            done.add((a, b)); done.add((b, a))
            other = half.get((b, a))
            pr = self.props.get(frozenset((a, b)), {})
            if other is not None and pr.get('front') == other:
                a, b, s, other = b, a, other, s
            # interior of s is on the left of a->b; Doom's front is on the right of v1->v2
            mid = pr.get('mid')          # optional mid texture (both sides)
            fs = len(sides); sides.append((s, mid or ('-' if other is not None else 'STARTAN3')))
            bs = 0xffff
            if other is not None:
                bs = len(sides); sides.append((other, mid or '-'))
            flags = pr.get('flags', 0) | (4 if other is not None else 1)
            lines.append((v(b), v(a), flags, pr.get('special', 0), pr.get('tag', 0), fs, bs))
        L = b''.join(struct.pack('<hhhhhHH', *l) for l in lines)
        S = b''.join(struct.pack('<hh8s8s8sh', 0, 0, b'STARTAN3', b'STARTAN3', m.encode().ljust(8, b'\0'), sec)
                     for sec, m in sides)
        V = b''.join(struct.pack('<hh', *p) for p in verts)
        SE = b''.join(struct.pack('<hh8s8shhh', f, c, b'FLOOR4_8', b'CEIL3_5', 160, sp, tg)
                      for _, f, c, sp, tg in self.sectors)
        T = b''.join(struct.pack('<hhhhh', *t) for t in self.things)
        return {'THINGS': T, 'LINEDEFS': L, 'SIDEDEFS': S, 'VERTEXES': V, 'SECTORS': SE}
