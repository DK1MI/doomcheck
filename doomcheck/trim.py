"""Bundle only the textures and flats your maps use from a texture pack.

Reads the maps of a PWAD, collects every texture and flat they use that the IWAD
does not have, and copies just those (plus their patches, whole animation ranges
and both halves of switches) from the texture pack into a new WAD:
PNAMES (IWAD names first, so the IWAD's TEXTURE1 keeps working), TEXTURE2,
ANIMATED/SWITCHES (Boom), PP_START..PP_END patches and FF_START..FF_END flats.
"""
import struct

from .wad import Wad, MapData, name8


def _pnames(b):
    n = struct.unpack_from('<i', b, 0)[0]
    return [name8(b[4 + 8 * i:12 + 8 * i]) for i in range(n)]


def _textures(blob):
    out = []
    if not blob:
        return out
    n = struct.unpack_from('<i', blob, 0)[0]
    for i in range(n):
        o = struct.unpack_from('<i', blob, 4 + 4 * i)[0]
        pc = struct.unpack_from('<h', blob, o + 20)[0]
        patches = [struct.unpack_from('<hhh', blob, o + 22 + 10 * p) for p in range(pc)]
        out.append((name8(blob[o:o + 8]), blob[o:o + 20], patches))
    return out


def _flats(wad):
    out, inside = [], False
    for n, d in wad.lumps:
        if n in ('F_START', 'FF_START'):
            inside = True
        elif n in ('F_END', 'FF_END'):
            inside = False
        elif inside and len(d) == 4096:
            out.append(n)
    return out


def used(wad):
    tex, flats = set(), set()
    for name, lumps, fmt in wad.maps():
        if fmt != 'doom':
            continue
        md = MapData(name, lumps)
        for s in md.sectors:
            flats.update((s.ftex, s.ctex))
        for L in md.lines:
            for sd in (L.fside, L.bside):
                if sd is not None:
                    tex.update((sd.upper, sd.lower, sd.mid))
    tex.discard('-'); tex.discard('')
    return tex, flats


def build(iwad, pack, used_tex, used_flats):
    """-> (lumps, stats, missing)"""
    i_pn = _pnames(iwad.get('PNAMES'))
    o_pn = _pnames(pack.get('PNAMES'))
    i_tex = {t[0] for t in _textures(iwad.get('TEXTURE1')) + _textures(iwad.get('TEXTURE2'))}
    i_flats = set(_flats(iwad))
    o_tex = _textures(pack.get('TEXTURE1')) + _textures(pack.get('TEXTURE2'))
    o_names = [t[0] for t in o_tex]
    o_flats = _flats(pack)
    o_lumps = {}
    for n, b in pack.lumps:
        o_lumps.setdefault(n, b)
    need_tex = {t.upper() for t in used_tex} - i_tex
    need_flat = {f.upper() for f in used_flats} - i_flats - {'F_SKY1'}

    anim = pack.get('ANIMATED') or b''
    anims = []
    for k in range(0, len(anim) - 22, 23):
        typ = anim[k]
        if typ == 255:
            break
        last, first = name8(anim[k + 1:k + 10]), name8(anim[k + 10:k + 19])
        anims.append((typ, last, first, anim[k:k + 23]))
    for typ, last, first, _ in anims:
        order = o_names if typ & 1 else o_flats
        if first in order and last in order:
            rng = order[order.index(first):order.index(last) + 1]
            pool = need_tex if typ & 1 else need_flat
            if pool & set(rng):
                pool.update(rng)
    sw = pack.get('SWITCHES') or b''
    switches = []
    for k in range(0, len(sw) - 19, 20):
        if struct.unpack_from('<h', sw, k + 18)[0] == 0:
            break
        a, b = name8(sw[k:k + 9]), name8(sw[k + 9:k + 18])
        switches.append((a, b, sw[k:k + 20]))
        if {a, b} & need_tex:
            need_tex.update({a, b} - i_tex)

    missing = sorted([t for t in need_tex if t not in o_names] + [f for f in need_flat if f not in o_flats])
    need_tex -= set(missing); need_flat -= set(missing)

    pnames = list(i_pn)
    pidx = {n: i for i, n in enumerate(pnames)}
    patch_lumps, entries = [], []
    for name, hdr, patches in o_tex:
        if name not in need_tex:
            continue
        newp = []
        for ox, oy, pi in patches:
            pn = o_pn[pi]
            if pn not in pidx:
                pidx[pn] = len(pnames); pnames.append(pn)
                if pn in o_lumps:
                    patch_lumps.append((pn, o_lumps[pn]))
            newp.append((ox, oy, pidx[pn]))
        entries.append(hdr + struct.pack('<h', len(newp)) +
                       b''.join(struct.pack('<hhhhh', ox, oy, pi, 1, 0) for ox, oy, pi in newp))
        need_tex.discard(name)               # first definition wins
    off = 4 + 4 * len(entries)
    offs, body = [], b''
    for e in entries:
        offs.append(off + len(body)); body += e
    tex2 = struct.pack('<i', len(entries)) + b''.join(struct.pack('<i', o) for o in offs) + body
    pn_lump = struct.pack('<i', len(pnames)) + b''.join(n.encode('ascii')[:8].ljust(8, b'\0') for n in pnames)
    have_tex = i_tex | {e[:8].rstrip(b'\0').decode().upper() for e in entries}
    have_flat = i_flats | need_flat
    anim_out = b''.join(raw for typ, last, first, raw in anims
                        if {last, first} <= (have_tex if typ & 1 else have_flat)) + b'\xff' + b'\0' * 22
    sw_out = b''.join(raw for a, b, raw in switches if a in have_tex and b in have_tex) + b'\0' * 20
    flats_out = [(f, o_lumps[f]) for f in o_flats if f in need_flat]
    lumps = [('PNAMES', pn_lump), ('TEXTURE2', tex2), ('ANIMATED', anim_out), ('SWITCHES', sw_out),
             ('PP_START', b'')] + patch_lumps + [('PP_END', b''), ('FF_START', b'')] + flats_out + [('FF_END', b'')]
    return lumps, dict(textures=len(entries), patches=len(patch_lumps), flats=len(flats_out)), missing
