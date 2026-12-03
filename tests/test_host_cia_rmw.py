"""1.13.5 (Shadow of the Beast III, KIT-GAP G11): clr and Scc on a CIA register. The 68000 reads the operand, prefetches,
then writes (Moira: readOp, prefetch, writeOp) - in a CIA two accesses, each with its wait for the E clock: `st (a5)` on
CIA-B's PRB is 34 clocks. The runtime made the read only in custom registers (1.7.4), so the host's instruction was 22
clocks and its byte landed 6 colour clocks early. The game's loader takes the drive's select off with `st (a5)`: a byte
of the disk passed under the head before the original's write and not before the host's - from then on every word of a
track came 56 colour clocks late and DSKBLK a line off in a quarter of the reads (3 of 21 from the game's start; with the
read all 21 at the original's clock). Synthetic programs only."""
import subprocess

import pytest

from arek.headless import trace

from test_host_blit_time import build

HEAD = '4bf900bfd100'           # 1000 lea $bfd100,a5         CIA-B's PRB
TAIL = '4e71' '60fe'            # 1008 nop  <- the record ; bra.s *


def beam(tmp_path, name, insn):
    d = tmp_path / name
    d.mkdir()
    exe, st = build(d, HEAD + insn, 0x1008)
    out = d / 'r.vtr'
    r = subprocess.run([str(exe), str(st), str(out), '1'], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    rec = next(iter(trace.records(str(out))))
    return rec['v'] * 227 + rec['h']


@pytest.mark.parametrize('name, insn', [('st', '50d5'), ('clr', '4215')])
def test_clr_and_scc_on_a_cia_read_before_they_write(tmp_path, name, insn):
    """Against `tst.b (a5)` from the same clock (the read and the prefetch: 8 clocks + the read's wait): the prefetch is
    there in both, the write is one more access - 4 clocks and its wait, which behind a read and a prefetch is always
    12 (the read ended at the E clock's position 2; 8 clocks on it is at 0). 16 clocks = 8 colour clocks more. Without
    the read (until 1.13.4) the one access took the read's place: 4 clocks more, 2 colour clocks."""
    assert beam(tmp_path, name, insn + TAIL) - beam(tmp_path, 'tst', '4a15' + TAIL) == 8
