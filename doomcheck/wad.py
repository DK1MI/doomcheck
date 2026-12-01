"""WAD reading and Doom/Boom map parsing."""
import re
import struct
from dataclasses import dataclass, field

MAP_LUMPS = ('THINGS', 'LINEDEFS', 'SIDEDEFS', 'VERTEXES', 'SEGS', 'SSECTORS', 'NODES', 'SECTORS',
             'REJECT', 'BLOCKMAP', 'BEHAVIOR', 'SCRIPTS')


def name8(b):
    return b.split(b'\0', 1)[0].decode('ascii', 'replace').upper()


class Wad:
    def __init__(self, path):
        self.path = path
        data = open(path, 'rb').read()
        ident, n, off = struct.unpack_from('<4sii', data, 0)
        if ident not in (b'IWAD', b'PWAD'):
            raise ValueError(f'{path}: not a WAD file')
        self.ident = ident.decode()
        self.lumps = []
        for k in range(n):
            pos, size, nm = struct.unpack_from('<ii8s', data, off + 16 * k)
            self.lumps.append((name8(nm), data[pos:pos + size]))

    def names(self):
        return [n for n, _ in self.lumps]

    def get(self, name):
        for n, d in reversed(self.lumps):
            if n == name:
                return d
        return None

    def maps(self):
        """[(mapname, {lumpname: bytes}, format)] in WAD order. format: 'doom', 'hexen' or 'udmf'."""
        out = []
        L = self.lumps
        for i, (n, _) in enumerate(L):
            if i + 1 < len(L) and L[i + 1][0] == 'TEXTMAP':
                lumps = {}
                for m, d in L[i + 1:]:
                    if m == 'ENDMAP':
                        break
                    lumps[m] = d
                out.append((n, lumps, 'udmf'))
            elif i + 1 < len(L) and L[i + 1][0] == 'THINGS':
                lumps = {}
                for m, d in L[i + 1:i + 1 + len(MAP_LUMPS)]:
                    if m not in MAP_LUMPS:
                        break
                    lumps[m] = d
                out.append((n, lumps, 'hexen' if 'BEHAVIOR' in lumps else 'doom'))
        return out


def texture_heights(wads):
    """Texture name -> height from TEXTURE1/TEXTURE2 of all given WADs (later WADs win)."""
    out = {}
    for w in wads:
        for tl in ('TEXTURE1', 'TEXTURE2'):
            d = w.get(tl)
            if not d:
                continue
            n = struct.unpack_from('<i', d, 0)[0]
            for k in range(n):
                off = struct.unpack_from('<i', d, 4 + 4 * k)[0]
                nm = name8(d[off:off + 8])
                h = struct.unpack_from('<h', d, off + 14)[0]
                out[nm] = h
    return out


@dataclass
class Sector:
    idx: int
    floor: int
    ceil: int
    ftex: str
    ctex: str
    light: int
    special: int
    tag: int
    lines: list = field(default_factory=list)

    @property
    def secret(self):
        return self.special == 9 or (self.special >= 32 and self.special & 128 != 0)


@dataclass
class Side:
    xoff: int
    yoff: int
    upper: str
    lower: str
    mid: str
    sector: int


@dataclass
class Line:
    idx: int
    v1: tuple
    v2: tuple
    flags: int
    special: int
    tag: int
    front: int      # sector index or None
    back: int
    fside: Side
    bside: Side

    @property
    def p1(self):
        return self.v1

    @property
    def p2(self):
        return self.v2


@dataclass
class Thing:
    idx: int
    x: int
    y: int
    angle: int
    type: int
    flags: int


class MapData:
    def __init__(self, name, lumps):
        self.name = name
        v = lumps['VERTEXES']
        self.verts = [struct.unpack_from('<hh', v, k) for k in range(0, len(v) - 3, 4)]
        s = lumps['SECTORS']
        self.sectors = []
        for k in range(0, len(s) - 25, 26):
            f, c, ft, ct, li, sp, tg = struct.unpack_from('<hh8s8shhh', s, k)
            self.sectors.append(Sector(len(self.sectors), f, c, name8(ft), name8(ct), li, sp, tg))
        sd = lumps['SIDEDEFS']
        sides = []
        for k in range(0, len(sd) - 29, 30):
            xo, yo, up, lo, mi, sec = struct.unpack_from('<hh8s8s8sh', sd, k)
            sides.append(Side(xo, yo, name8(up), name8(lo), name8(mi), sec))
        ld = lumps['LINEDEFS']
        self.lines = []
        for k in range(0, len(ld) - 13, 14):
            a, b, fl, sp, tg, fs, bs = struct.unpack_from('<hhhhhHH', ld, k)
            a &= 0xffff; b &= 0xffff
            f = sides[fs] if fs != 0xffff and fs < len(sides) else None
            bk = sides[bs] if bs != 0xffff and bs < len(sides) else None
            fsec = f.sector if f is not None and 0 <= f.sector < len(self.sectors) else None
            bsec = bk.sector if bk is not None and 0 <= bk.sector < len(self.sectors) else None
            L = Line(len(self.lines), self.verts[a], self.verts[b], fl & 0xffff, sp & 0xffff, tg & 0xffff,
                     fsec, bsec, f, bk)
            self.lines.append(L)
            for sc in {fsec, bsec}:
                if sc is not None:
                    self.sectors[sc].lines.append(L)
        t = lumps['THINGS']
        self.things = [Thing(k // 10, *struct.unpack_from('<hhhhh', t, k)) for k in range(0, len(t) - 9, 10)]
        for th in self.things:
            th.flags &= 0xffff

    def bbox(self):
        xs = [v[0] for v in self.verts]; ys = [v[1] for v in self.verts]
        return min(xs), min(ys), max(xs), max(ys)

    def neighbours(self, s):
        out = []
        for L in self.sectors[s].lines:
            if L.front is None or L.back is None:
                continue
            o = L.back if L.front == s else L.front
            if o != s:
                out.append(o)
        return out


def map_sort_key(name):
    m = re.match(r'MAP(\d+)$', name)
    if m:
        return (0, int(m.group(1)))
    m = re.match(r'E(\d)M(\d)$', name)
    if m:
        return (1, int(m.group(1)) * 10 + int(m.group(2)))
    return (2, name)
