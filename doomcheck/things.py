"""Thing type tables (Doom / Doom II / Boom)."""

# type: (name, radius, height, flying)
MONSTERS = {
    3004: ('zombieman', 20, 56, False), 9: ('shotgun guy', 20, 56, False), 65: ('chaingunner', 20, 56, False),
    3001: ('imp', 20, 56, False), 3002: ('demon', 30, 56, False), 58: ('spectre', 30, 56, False),
    3006: ('lost soul', 16, 56, True), 3005: ('cacodemon', 31, 56, True), 69: ('hell knight', 24, 64, False),
    3003: ('baron of hell', 24, 64, False), 68: ('arachnotron', 64, 64, False),
    71: ('pain elemental', 31, 56, True), 66: ('revenant', 20, 56, False), 67: ('mancubus', 48, 64, False),
    64: ('arch-vile', 20, 56, False), 16: ('cyberdemon', 40, 110, False), 7: ('spider mastermind', 128, 100, False),
    84: ('wolfenstein ss', 20, 56, False), 72: ('commander keen', 16, 72, False), 88: ('boss brain', 16, 16, False),
}

KEYS = {5: 'blue', 40: 'blue', 6: 'yellow', 39: 'yellow', 13: 'red', 38: 'red'}

PLAYER_STARTS = {1: 1, 2: 2, 3: 3, 4: 4}
DM_START = 11
TELEPORT_DEST = 14
BOSS_SHOOTER = 89
BOSS_TARGET = 87

# solid decorations that block the player: type -> radius
SOLID = {
    25: 16, 26: 16, 27: 16, 28: 16, 29: 16, 30: 16, 31: 16, 32: 16, 33: 16, 35: 16, 36: 16, 37: 16,
    41: 16, 42: 16, 43: 16, 44: 16, 45: 16, 46: 16, 47: 16, 48: 16, 54: 32, 55: 16, 56: 16, 57: 16,
    70: 16, 85: 16, 86: 16, 2028: 16,   # barrels (2035) are left out: they can be shot
}

PICKUPS = {
    2001, 2002, 2003, 2004, 2005, 2006, 82, 2007, 2008, 2010, 2046, 2047, 2048, 2049, 17, 8,
    2011, 2012, 2013, 2014, 2015, 2018, 2019, 2022, 2023, 2024, 2025, 2026, 2045, 83,
    5, 6, 13, 38, 39, 40,
}
SECRET_ITEMS = {2013: 'soul sphere', 83: 'megasphere', 2022: 'invulnerability', 2023: 'berserk'}

# thing flags
EASY, MEDIUM, HARD, AMBUSH, MULTI, NOT_DM, NOT_COOP, FRIEND = 1, 2, 4, 8, 16, 32, 64, 128
SKILL_BITS = {1: EASY, 2: EASY, 3: MEDIUM, 4: HARD, 5: HARD}


def in_single_player(t, skill):
    if t.flags & MULTI:
        return False
    # Boom flags only count when bit 256 (MBF unused) is clear; Doom maps with junk flags set 256
    return bool(t.flags & SKILL_BITS[skill])
