"""UMAPINFO: the boss actions (other keys are ignored)."""
import re
from . import specials as SP

# UMAPINFO actor names (ZDoom class names) -> doomednum
ACTORS = {'zombieman': 3004, 'shotgunguy': 9, 'chaingunguy': 65, 'doomimp': 3001, 'demon': 3002,
          'spectre': 58, 'lostsoul': 3006, 'cacodemon': 3005, 'hellknight': 69, 'baronofhell': 3003,
          'arachnotron': 68, 'painelemental': 71, 'revenant': 66, 'fatso': 67, 'archvile': 64,
          'spidermastermind': 7, 'cyberdemon': 16, 'wolfensteinss': 84, 'commanderkeen': 72}


def boss_actions(text):
    """{map name: [(types, tag, action)]} for maps that set bossaction; these replace the game's
    built-in boss actions ('bossaction = clear' leaves none)."""
    out = {}
    text = re.sub(r'//[^\n]*', '', text)
    for name, body in re.findall(r'(?i)\bmap\s+(\w+)\s*\{([^}]*)\}', text):
        acts, seen = [], False
        for m in re.finditer(r'(?i)\bbossaction\s*=\s*([^\n]+)', body):
            seen = True
            parts = [p.strip().strip('"') for p in m.group(1).split(',')]
            if len(parts) == 1 and parts[0].lower() == 'clear':
                acts = []
                continue
            if len(parts) != 3:
                continue
            ty = ACTORS.get(parts[0].lower())
            a = SP.action(int(parts[1]))
            if ty is None or a is None:
                continue
            acts.append(((ty,), int(parts[2]), a))
        if seen:
            out[name.upper()] = acts
    return out
