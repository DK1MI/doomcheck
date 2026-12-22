"""doomcheck command line."""
import argparse
import json
import os
import sys
import time

from . import __version__
from .wad import Wad, MapData, texture_heights, map_sort_key


def cmd_check(args):
    wads = [Wad(p) for p in args.wad]
    iwads = [Wad(args.iwad)] if args.iwad else []
    tex = texture_heights(iwads + wads)
    maps = {}
    for w in wads:
        for name, lumps, fmt in w.maps():
            maps[name] = (lumps, fmt)          # later WADs replace earlier ones
    want = [m.upper() for m in args.maps] if args.maps else sorted(maps, key=map_sort_key)
    if not maps:
        print('no maps found', file=sys.stderr)
        return 2
    from .analyze import analyse
    from .umapinfo import boss_actions
    bosses = {}
    for w in wads:
        u = w.get('UMAPINFO')
        if u:
            bosses.update(boss_actions(u.decode('latin-1')))
    complevel = None
    for w in wads:
        c = w.get('COMPLVL')
        if c:
            complevel = c.decode('latin-1').strip().lower()
    reports, n_err = [], 0
    for name in want:
        if name not in maps:
            print(f'{name}: not in the given WADs', file=sys.stderr)
            n_err += 1
            continue
        lumps, fmt = maps[name]
        if fmt != 'doom':
            print(f'{name}: {fmt} format maps are not supported yet (Doom/Boom format only)')
            continue
        t0 = time.time()
        md = MapData(name, lumps)
        res = analyse(md, tex, skill=args.skill, radius=args.radius, run_speed=args.speed,
                      boss_actions=bosses.get(name),
                      complevel=complevel,
                      bypass=not args.no_bypass)
        dt = time.time() - t0
        errs = [f for f in res.findings if f.level == 'error']
        warns = [f for f in res.findings if f.level == 'warning']
        n_err += len(errs)
        if args.png:
            from .render import render
            os.makedirs(args.png, exist_ok=True)
            render(md, res, os.path.join(args.png, f'{name}.png'))
        if args.json:
            reports.append(dict(map=name, findings=[f.__dict__ for f in res.findings], stats=res.stats))
            continue
        status = 'ok' if not errs and not warns else f'{len(errs)} errors, {len(warns)} warnings'
        print(f'{name}: {status}  ({dt:.1f}s)')
        for f in res.findings:
            if f.level == 'info' and not args.verbose:
                continue
            print(f'  {f.level:8} {f.text}')
        st = res.stats
        if st:
            print(f'  {st["sectors"]} sectors, {st["reached_sectors"]} reached; {st["monsters"]} monsters; '
                  f'secrets {st["secrets_reached"]}/{st["secrets"]}; keys {", ".join(st["keys"]) or "-"}')
    if args.json:
        json.dump(reports, sys.stdout, indent=1, default=str)
        print()
    return 1 if n_err else 0


def cmd_shots(args):
    from .shots import Shooter, sheet, viewpoint, auto_targets
    import tempfile
    w, h = (int(v) for v in args.size.lower().split('x'))
    sh = Shooter(args.iwad, args.wad, engine=args.engine, complevel=args.complevel, size=(w, h))
    name = args.map.upper()
    views = []
    for v in args.view or ():
        x, y, a = (float(p) for p in v.split(','))
        views.append((f'{x:.0f},{y:.0f}', x, y, a))
    if args.auto:
        from .analyze import analyse
        wads = [Wad(p) for p in args.wad]
        maps = {n: l for wd in wads for n, l, f in wd.maps() if f == 'doom'}
        md = MapData(name, maps[name])
        res = analyse(md, texture_heights([Wad(args.iwad)] + wads), skill=args.skill, bypass=False)
        for label, target, secret in auto_targets(md, res):
            if label == 'start':
                st = [t for t in md.things if t.type == 1][-1]          # the last player 1 start is the player
                views.append((label, st.x, st.y, st.angle))
                continue
            vp = None
            if secret is not None:          # from inside, looking at the reward
                vp = viewpoint(md, res.reach, target, res.sim.cells, dist=(8, 128), inside=secret)
            vp = vp or viewpoint(md, res.reach, target, res.sim.cells)
            if vp is None:
                print(f'  {label}: no reachable viewpoint with a clear view')
                continue
            views.append((label, *vp))
    if not views:
        print('give --view x,y,angle (repeatable) or --auto', file=sys.stderr)
        return 2
    tmp = tempfile.mkdtemp(prefix='doomcheck-')
    paths = []
    for i, (label, x, y, a) in enumerate(views):
        p = os.path.join(tmp, f'{i}.png')
        sh.shot(name, x, y, a, p, skill=args.skill, monsters=args.monsters, wait=args.wait, use=args.use)
        paths.append(p)
        print(f'  {label}: ({x:.0f}, {y:.0f}) facing {a:.0f}')
    sheet(paths, args.out, cols=args.cols, labels=[v[0] for v in views])
    print(f'wrote {args.out}')
    return 0


def cmd_trim(args):
    from .trim import build, used
    from .shots import write_wad
    src = Wad(args.wad)
    tex, flats = used(src)
    lumps, stats, missing = build(Wad(args.iwad), Wad(args.pack), tex, flats)
    if missing:
        print(f'not found in IWAD or pack: {" ".join(missing)}', file=sys.stderr)
    out = []
    for name, ml, fmt in src.maps():
        out.append((name, b''))
        out += list(ml.items())
    write_wad(args.out, out + lumps)
    print(f'wrote {args.out}: {stats["textures"]} textures, {stats["patches"]} patches, {stats["flats"]} flats')
    return 1 if missing else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='doomcheck', description='Playability checks for Doom maps.')
    ap.add_argument('--version', action='version', version=f'doomcheck {__version__}')
    sub = ap.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('check', help='simulate the player and report problems')
    c.add_argument('wad', nargs='+', help='WAD file(s); later ones override earlier ones')
    c.add_argument('-m', '--map', dest='maps', action='append', help='check only this map (repeatable)')
    c.add_argument('--iwad', help='IWAD for texture sizes (e.g. DOOM2.WAD)')
    c.add_argument('--skill', type=int, default=4, choices=range(1, 6), help='skill level 1-5 (default 4)')
    c.add_argument('--radius', type=int, default=16, help='player half-width (default 16; 24 = strict)')
    c.add_argument('--speed', type=float, default=16.7,
                   help='running speed for jumps off ledges (default 16.7; ~23 = straferunning)')
    c.add_argument('--no-bypass', action='store_true', help='skip the key bypass simulation (faster)')
    c.add_argument('--png', metavar='DIR', help='write an overview image per map')
    c.add_argument('--json', action='store_true', help='JSON output')
    c.add_argument('-v', '--verbose', action='store_true', help='also show info lines')
    c.set_defaults(func=cmd_check)

    s = sub.add_parser('shots', help='in-engine screenshots (needs dsda-doom and Xvfb)')
    s.add_argument('wad', nargs='+', help='PWAD(s) to load')
    s.add_argument('--iwad', required=True)
    s.add_argument('-m', '--map', required=True)
    s.add_argument('--view', action='append', metavar='X,Y,ANGLE', help='viewpoint (repeatable)')
    s.add_argument('--auto', action='store_true', help='views of the start, keys, exits and secrets')
    s.add_argument('-o', '--out', default='shots.png')
    s.add_argument('--size', default='640x400')
    s.add_argument('--cols', type=int, default=2)
    s.add_argument('--skill', type=int, default=4, choices=range(1, 6))
    s.add_argument('--monsters', action='store_true', help='keep monsters (default: -nomonsters)')
    s.add_argument('--use', action='store_true', help='press use right after the start (test doors/switches)')
    s.add_argument('--wait', type=float, default=2.5, help='seconds before the grab')
    s.add_argument('--engine', default='dsda-doom')
    s.add_argument('--complevel', default='9')
    s.set_defaults(func=cmd_shots)

    t = sub.add_parser('trim', help='bundle only the used textures of a texture pack')
    t.add_argument('wad', help='PWAD with your maps')
    t.add_argument('--iwad', required=True)
    t.add_argument('--pack', required=True, help='texture pack WAD (e.g. OTEX)')
    t.add_argument('-o', '--out', required=True)
    t.set_defaults(func=cmd_trim)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
