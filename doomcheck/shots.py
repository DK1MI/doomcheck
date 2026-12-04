"""In-engine screenshots with dsda-doom under Xvfb.

The player start of the map is moved to each viewpoint, a short idle demo is played
(vanilla demo format, played back at the chosen complevel) and the screen is grabbed.
Needs: dsda-doom, Xvfb, Pillow.
"""
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time

from .wad import Wad, MAP_LUMPS


def write_wad(path, lumps):
    with open(path, 'wb') as f:
        dirpos = 12 + sum(len(d) for _, d in lumps)
        f.write(struct.pack('<4sii', b'PWAD', len(lumps), dirpos))
        offs = []
        for _, d in lumps:
            offs.append(f.tell()); f.write(d)
        for (n, d), o in zip(lumps, offs):
            f.write(struct.pack('<ii8s', o, len(d), n.encode('ascii')[:8].ljust(8, b'\0')))


def map_numbers(name):
    m = re.match(r'MAP(\d\d)$', name)
    if m:
        return 1, int(m.group(1))
    m = re.match(r'E(\d)M(\d)$', name)
    if m:
        return int(m.group(1)), int(m.group(2))
    raise ValueError(f'{name}: only MAPxx / ExMy maps can be warped to')


def demo(name, skill, turn, nomonsters, tics=2000, use_tic=None):
    ep, mp = map_numbers(name)
    d = bytes([109, skill - 1, ep, mp, 0, 0, 0, nomonsters, 0, 1, 0, 0, 0])
    for t in range(tics):
        d += struct.pack('<bbBB', 0, 0, (turn & 0xff) if t == 0 else 0, 2 if t == use_tic else 0)
    return d + b'\x80'


class Shooter:
    def __init__(self, iwad, wads, engine='dsda-doom', complevel='9', size=(640, 400)):
        self.iwad = os.path.abspath(iwad)
        self.wads = [os.path.abspath(w) for w in wads]
        self.engine = engine
        self.complevel = complevel
        self.w, self.h = size
        for tool in (engine, 'Xvfb'):
            if shutil.which(tool) is None:
                raise RuntimeError(f'{tool} not found in PATH')

    def _map_lumps(self, name):
        found = None
        for p in self.wads:
            for n, lumps, fmt in Wad(p).maps():
                if n == name:
                    found = (lumps, fmt)
        if found is None:
            raise ValueError(f'{name} not found')
        return found

    def shot(self, name, x, y, angle, out, skill=4, monsters=False, wait=2.5, use=False):
        lumps, fmt = self._map_lumps(name)
        if fmt != 'doom':
            raise ValueError('only Doom/Boom format maps are supported')
        things = bytearray(lumps['THINGS'])
        base = round(angle / 45) * 45
        turn = round((angle - base) / 360 * 256)
        for k in range(0, len(things) - 9, 10):
            tx, ty, ta, tt, tf = struct.unpack_from('<hhhhh', things, k)
            if tt == 1:
                struct.pack_into('<hhhhh', things, k, int(x), int(y), base % 360, 1, tf)
        new = [(name, b'')] + [(n, bytes(things) if n == 'THINGS' else lumps[n]) for n in MAP_LUMPS if n in lumps]
        tmp = tempfile.mkdtemp(prefix='doomcheck-shot-')
        try:
            vw = os.path.join(tmp, 'view.wad'); write_wad(vw, new)
            lmp = os.path.join(tmp, 'view.lmp')
            open(lmp, 'wb').write(demo(name, skill, turn, 0 if monsters else 1, use_tic=10 if use else None))
            cfg = os.path.join(tmp, 'engine.cfg')
            open(cfg, 'w').write('render_wipescreen 0\nhud_displayed 0\nuse_mouse 0\ngrabmouse 0\n')
            rfd, wfd = os.pipe()
            xv = subprocess.Popen(['Xvfb', '-displayfd', str(wfd), '-screen', '0', f'{self.w}x{self.h}x24',
                                   '-nolisten', 'tcp'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  pass_fds=(wfd,))
            os.close(wfd)
            disp = ':' + os.read(rfd, 32).decode().strip()
            os.close(rfd)
            try:
                from PIL import ImageGrab
                env = dict(os.environ, DISPLAY=disp, SDL_AUDIODRIVER='dummy')
                cmd = [self.engine, '-iwad', self.iwad, '-file', *self.wads, vw, '-config', cfg,
                       '-geom', f'{self.w}x{self.h}w', '-nosound', '-nomusic', '-complevel', self.complevel,
                       '-playdemo', lmp]
                g = subprocess.Popen(cmd, cwd=tmp, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(wait)
                img = ImageGrab.grab(xdisplay=disp)
                g.kill(); g.wait()
                img.crop((0, 0, self.w, self.h - int(self.h * 32 / 200))).save(out)
            finally:
                xv.kill(); xv.wait()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def sheet(images, out, cols=2, labels=None):
    from PIL import Image, ImageDraw
    ims = [Image.open(p) for p in images]
    w, h = ims[0].size
    sh = Image.new('RGB', (cols * w, ((len(ims) + cols - 1) // cols) * h))
    d = ImageDraw.Draw(sh)
    for i, im in enumerate(ims):
        x, y = (i % cols) * w, (i // cols) * h
        sh.paste(im, (x, y))
        if labels:
            d.rectangle([x, y, x + 8 + 7 * len(labels[i]), y + 16], fill=(0, 0, 0))
            d.text((x + 4, y + 3), labels[i], fill=(255, 255, 255))
    sh.save(out)


# ---------- automatic viewpoints ----------
def _blocked(md, a, b):
    """Does the segment a-b cross a one-sided line?"""
    (x1, y1), (x2, y2) = a, b
    for L in md.lines:
        if L.back is not None:
            f, b = md.sectors[L.front], md.sectors[L.back]
            if min(f.ceil, b.ceil) - max(f.floor, b.floor) >= 32:
                continue                     # open at map start
        (x3, y3), (x4, y4) = L.v1, L.v2
        d = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3)
        if d == 0:
            continue
        t = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / d
        u = ((x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)) / d
        if 0 < t < 1 and 0 <= u <= 1:
            return True
    return False


def viewpoint(md, reach, target, cells, dist=(96, 256), inside=None):
    """A reached grid point within `dist` of target with a clear line to it, and the angle to look.
    Only points standing in an open sector at map start; inside: required sector index."""
    tx, ty = target
    best = None
    for gx, gy in reach:
        x, y = gx * 8, gy * 8
        d = math.hypot(x - tx, y - ty)
        if not dist[0] <= d <= dist[1]:
            continue
        s = cells.get((gx, gy))
        if s is None or (inside is not None and s != inside):
            continue
        box = [cells.get((i, j)) for i in range(gx - 2, gx + 2) for j in range(gy - 2, gy + 2)]
        if any(b is None or md.sectors[b].ceil - md.sectors[b].floor < 56 for b in box):
            continue
        score = abs(d - (dist[0] + dist[1]) / 2)
        if best is not None and score >= best[0]:
            continue
        if _blocked(md, (x, y), (tx, ty)):
            continue
        best = (score, x, y)
    if best is None:
        return None
    _, x, y = best
    return x, y, math.degrees(math.atan2(ty - y, tx - x)) % 360


def auto_targets(md, res):
    """[(label, (x, y))] for the start, keys, exits and secrets."""
    from . import things as TH
    from .analyze import centroid
    out = []
    starts = [t for t in md.things if t.type == 1]
    if starts:                                  # the last one is the player; earlier ones are voodoo dolls
        out.append(('start', (starts[-1].x, starts[-1].y), None))
    for t in md.things:
        if t.type in TH.KEYS:
            out.append((f'{TH.KEYS[t.type]} key', (t.x, t.y), None))
    for L in md.lines:
        if L.special in (11, 51, 52, 124, 197, 198):
            out.append(('exit' if L.special in (11, 52, 197) else 'secret exit',
                        ((L.v1[0] + L.v2[0]) / 2, (L.v1[1] + L.v2[1]) / 2), None))
    for s in md.sectors:
        if s.secret:
            out.append((f'secret {s.idx}', centroid(md, s.idx), s.idx))
    return out
