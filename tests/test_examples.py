"""The demo maps in examples/ must keep producing exactly the findings they are meant to show."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'examples'))

from doomcheck.wad import MapData
from doomcheck.analyze import analyse
import make_examples as ex


def test_examples_report_their_fault():
    for i, build in enumerate(ex.MAPS):
        name = f'MAP{i + 1:02d}'
        res = analyse(MapData(name, build().lumps()))
        found = sorted({f.code for f in res.findings if f.level != 'info'})
        assert found == sorted(set(ex.EXPECTED[name])), (name, found)
