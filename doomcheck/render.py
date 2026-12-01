"""Overview image: reached area, unreachable sectors, findings."""
from .sim import G
from . import things as TH

COL = dict(bg=(16, 16, 22), void=(16, 16, 22), unreached=(110, 28, 28), reached=(36, 84, 52),
           seen=(30, 44, 36), wall=(230, 230, 230), two=(110, 110, 120), special=(240, 200, 60),
           error=(255, 60, 60), warning=(255, 170, 0), info=(120, 170, 255),
           red=(230, 40, 40), blue=(60, 100, 255), yellow=(250, 220, 40), start=(60, 255, 90))


def render(md, res, out, max_size=2000):
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = md.bbox()
    pad = 32
    scale = min(1.0, max_size / max(x1 - x0 + 2 * pad, y1 - y0 + 2 * pad))
    W = int((x1 - x0 + 2 * pad) * scale) + 1
    H = int((y1 - y0 + 2 * pad) * scale) + 1

    def tp(x, y):
        return ((x - x0 + pad) * scale, (y1 - y + pad) * scale)

    img = Image.new('RGB', (W, H), COL['bg'])
    d = ImageDraw.Draw(img)
    sim = res.sim
    reach = res.reach or set()
    if sim is not None:
        cs = G * scale
        reached_cells = set()
        for gx, gy in reach:
            for c in ((gx, gy), (gx - 1, gy), (gx, gy - 1), (gx - 1, gy - 1)):
                reached_cells.add(c)
        for (i, j), s in sim.cells.items():
            if (i, j) in reached_cells:
                col = COL['reached']
            elif s in res.unreached:
                col = COL['unreached']
            else:
                col = COL['seen']
            x, y = tp(i * G, (j + 1) * G)
            d.rectangle([x, y, x + cs, y + cs], fill=col)
    for L in md.lines:
        a, b = tp(*L.v1), tp(*L.v2)
        if L.special:
            col = COL['special']
        elif L.back is None:
            col = COL['wall']
        else:
            col = COL['two']
        d.line([a, b], fill=col, width=1)
    for t in md.things:
        x, y = tp(t.x, t.y)
        if t.type in TH.KEYS:
            c = COL[TH.KEYS[t.type]]
            d.rectangle([x - 5, y - 5, x + 5, y + 5], fill=c, outline=(0, 0, 0))
        elif t.type == 1:
            d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=COL['start'], outline=(0, 0, 0))
    for f in res.findings:
        if f.where is None or f.level == 'info':
            continue
        x, y = tp(*f.where)
        c = COL[f.level]
        d.line([x - 7, y - 7, x + 7, y + 7], fill=c, width=3)
        d.line([x - 7, y + 7, x + 7, y - 7], fill=c, width=3)
    img.save(out)
