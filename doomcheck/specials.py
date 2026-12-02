"""Line special table for vanilla Doom and Boom, including Boom generalized types.

Each special maps to an Action. Only what matters for player movement is modelled:
doors that open, floors/ceilings that move, lifts, stairs, teleports and exits.
Closing doors, lowering ceilings, crushers, lights and scrollers are ignored
(they can only take paths away, and a path that existed once still counts).
"""
from dataclasses import dataclass

TRIGGERS = ('W1', 'WR', 'S1', 'SR', 'G1', 'GR', 'D1', 'DR')


@dataclass(frozen=True)
class Action:
    trigger: str            # W1 WR S1 SR G1 GR D1 DR
    kind: str               # door floor ceil lift perp stairs elev tele ltele exit sexit noop
    arg: object = None      # target / step size
    lock: str = None        # None, 'red', 'blue', 'yellow', 'any', 'all'
    up: bool = True         # stairs / generalized direction

    @property
    def manual(self):
        return self.trigger in ('D1', 'DR')

    @property
    def repeat(self):
        return self.trigger.endswith('R')


_TABLE = """
1 DR door
2 W1 door
3 W1 noop
4 W1 door
16 W1 noop
26 DR door - blue
27 DR door - yellow
28 DR door - red
29 S1 door
31 D1 door
32 D1 door - blue
33 D1 door - red
34 D1 door - yellow
42 SR noop
46 GR door
50 S1 noop
61 SR door
63 SR door
75 WR noop
76 WR noop
86 WR door
90 WR door
99 SR door - blue
103 S1 door
105 WR door
106 WR door
107 WR noop
108 W1 door
109 W1 door
110 W1 noop
111 S1 door
112 S1 door
113 S1 noop
114 SR door
115 SR door
116 SR noop
117 DR door
118 D1 door
133 S1 door - blue
134 SR door - red
135 S1 door - red
136 SR door - yellow
137 S1 door - yellow
175 S1 noop
196 SR noop
5 W1 floor LnC
7 S1 stairs 8
8 W1 stairs 8
9 S1 donut
10 W1 lift
14 S1 floor +32
15 S1 floor +24
18 S1 floor NnF
19 W1 floor HnF
20 S1 floor NnF
21 S1 lift
22 W1 floor NnF
23 S1 floor LnF
24 G1 floor LnC
30 W1 floor tex
36 W1 floor HnF+8
37 W1 floor LnF
38 W1 floor LnF
47 G1 floor NnF
53 W1 perp
55 S1 floor LnC-8
56 W1 floor LnC-8
58 W1 floor +24
59 W1 floor +24
60 SR floor LnF
62 SR lift
64 SR floor LnC
65 SR floor LnC-8
66 SR floor +24
67 SR floor +32
68 SR floor NnF
69 SR floor NnF
70 SR floor HnF+8
71 S1 floor HnF+8
82 WR floor LnF
83 WR floor HnF
84 WR floor LnF
87 WR perp
88 WR lift
91 WR floor LnC
92 WR floor +24
93 WR floor +24
94 WR floor LnC-8
95 WR floor NnF
96 WR floor tex
98 WR floor HnF+8
100 W1 stairs 16
101 S1 floor LnC
102 S1 floor HnF
119 W1 floor NnF
120 WR lift
121 W1 lift
122 S1 lift
123 SR lift
127 S1 stairs 16
128 WR floor NnF
129 WR floor NnF
130 W1 floor NnF
131 S1 floor NnF
132 SR floor NnF
140 S1 floor +512
142 W1 floor +512
143 W1 floor +24
144 W1 floor +32
146 W1 donut
147 WR floor +512
148 WR floor +24
149 WR floor +32
155 WR donut
158 S1 floor tex
159 S1 floor LnF
160 S1 floor +24
161 S1 floor +24
162 S1 perp
176 SR floor tex
177 SR floor LnF
178 SR floor +512
179 SR floor +24
180 SR floor +24
181 SR perp
191 SR donut
211 SR noop
212 WR noop
219 W1 floor NlF
220 WR floor NlF
221 S1 floor NlF
222 SR floor NlF
227 W1 elev NnF
228 WR elev NnF
229 S1 elev NnF
230 SR elev NnF
231 W1 elev NlF
232 WR elev NlF
233 S1 elev NlF
234 SR elev NlF
235 W1 elev line
236 WR elev line
237 S1 elev line
238 SR elev line
256 WR stairs 8
257 WR stairs 16
258 SR stairs 8
259 SR stairs 16
40 W1 ceil HnC
151 WR ceil HnC
166 S1 ceil HnC
186 SR ceil HnC
39 W1 tele
97 WR tele
174 S1 tele
195 SR tele
207 W1 tele
208 WR tele
209 S1 tele
210 SR tele
243 W1 ltele
244 WR ltele
262 W1 ltele
263 WR ltele
11 S1 exit
52 W1 exit
197 G1 exit
51 S1 sexit
124 W1 sexit
198 G1 sexit
"""

SPECIALS = {}
for _row in _TABLE.strip().splitlines():
    _p = _row.split()
    _arg = _p[3] if len(_p) > 3 and _p[3] != '-' else None
    if _arg is not None and _arg.isdigit():
        _arg = int(_arg)
    SPECIALS[int(_p[0])] = Action(_p[1], _p[2], _arg, _p[4] if len(_p) > 4 else None)

_GEN_FLOOR = ['HnF', 'LnF', 'NnF', 'LnC', 'ceil', 'tex', '+24', '+32']
_GEN_CEIL = ['HnC', 'LnC', 'NnC', 'HnF', 'floor', 'tex', '+24', '+32']
_GEN_LOCK = ['any', 'red', 'blue', 'yellow', 'red', 'blue', 'yellow', 'all']


def action(special):
    """Action for a line special, or None if it has no effect on player movement."""
    if special in SPECIALS:
        a = SPECIALS[special]
        return None if a.kind == 'noop' else a
    if special < 0x2F80:
        return None
    trig = TRIGGERS[special & 7]
    if special >= 0x6000:                              # generalized floor
        tgt = _GEN_FLOOR[(special >> 7) & 7]
        up = bool(special & 0x40)
        if tgt == 'NnF' and not up:
            tgt = 'NlF'
        if tgt in ('+24', '+32') and not up:
            tgt = '-' + tgt[1:]
        return Action(trig, 'floor', tgt, None, up)
    if special >= 0x4000:                              # generalized ceiling
        up = bool(special & 0x40)
        if not up:
            return None                                # lowering ceilings never opens a path
        tgt = _GEN_CEIL[(special >> 7) & 7]
        return Action(trig, 'ceil', tgt, None, up)
    if special >= 0x3C00:                              # generalized door
        kind = (special >> 5) & 3
        return Action(trig, 'door') if kind in (0, 1) else None
    if special >= 0x3800:                              # generalized locked door
        return Action(trig, 'door', None, _GEN_LOCK[(special >> 6) & 7])
    if special >= 0x3400:                              # generalized lift
        tgt = (special >> 8) & 3
        if tgt == 3:
            return Action(trig, 'perp')
        return Action(trig, 'lift', ('LnF', 'NlF', 'LnC')[tgt])
    if special >= 0x3000:                              # generalized stairs
        step = (4, 8, 16, 24)[(special >> 6) & 3]
        return Action(trig, 'stairs', step, None, bool(special & 0x100))
    return None                                        # generalized crusher


MONSTER_ONLY = {125, 126, 264, 265, 266, 267, 268, 269}
