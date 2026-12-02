"""1.9.1 (Alien Breed: Tower Assault, ABTA KIT-GAP G21): the PC of a register write in the host's log. vAmiga's
VAHL_REGLOG gives Moira's pc0 - the instruction's address up to its last prefetch, the next instruction's from there on.
`clr.w $dff0d8` at $C19906 (the game's sound routine) was logged with $C1990C by the original and with $C19906 by the
host: seven frames of the boot scenario differed in nothing else. Synthetic program only."""
import os
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import buspat, recomp
from arek.m68k.decoder import decode

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)

CODE = ('33fc011100dff180'      # 1000 move.w #$111,$dff180
        '427900dff182'          # 1008 clr.w $dff182        (reads first: the bus word goes into the write-only register)
        '3100'                  # 100e move.w d0,-(a0)      (a0 = $dff186: writes $dff184)
        '527900dff186'          # 1010 addq.w #1,$dff186    (read, last prefetch, write)
        '33c000dff188'          # 1016 move.w d0,$dff188
        '60fe')                 # 101c bra.s *


def test_a_write_behind_the_last_prefetch_is_logged_with_the_next_instructions_pc(tmp_path):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(CODE) // 2] = bytes.fromhex(CODE)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    # what Moira does, from the instructions' bus patterns: a data cycle with no program-stream cycle behind it comes
    # after the prefetch that moved pc0 to the next instruction
    want = []
    for a, regs in ((0x1000, [0x180]), (0x1008, [0x182, 0x182]), (0x100e, [0x184]), (0x1010, [0x186, 0x186]), (0x1016, [0x188])):
        i = decode(bytes(img), 0, a)
        items = buspat.variants(i)[0]['items']
        ds = [k for k, x in enumerate(items) if x == 'd']
        assert len(ds) == len(regs), (hex(a), items)
        want += [(reg, i.end if 'p' not in items[k + 1:] else a) for reg, k in zip(regs, ds)]
    assert want == [(0x180, 0x1000), (0x182, 0x1008), (0x182, 0x100e), (0x184, 0x1010), (0x186, 0x1010), (0x186, 0x1016), (0x188, 0x1016)]
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1200u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('333 0 0 0 0 0 0 0\ndff186 0 0 0 0 0 0 7f000\n2700 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (100 * 227 + 50))
    cmd = [str(exe), str(st), str(tmp_path / 'o.vtr'), '1', '--reglog', str(tmp_path / 'reg.bin'), '--reglog-regs', '180-188']
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    recs = trace.read_reglog(str(tmp_path / 'reg.bin'))
    assert [(x['reg'], x['pc']) for x in recs] == want, recs          # before 1.9.1: the instruction's own address in every record
    assert (recs[0]['value'], recs[2]['value'], recs[3]['value'], recs[6]['value']) == (0x111, 0, 0x333, 0x333)
    assert recs[5]['value'] == (recs[4]['value'] + 1) & 0xffff        # addq wrote the word its read put on the bus, plus 1
    # without the bus patterns the host does not know where the last prefetch is: the instruction's address, as before
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env={**os.environ, 'HOST_BUS_PAT': '0'})
    assert r.returncode == 0, r.stderr
    recs = trace.read_reglog(str(tmp_path / 'reg.bin'))
    assert [x['reg'] for x in recs] == [w[0] for w in want]
    assert [x['pc'] for x in recs] == [0x1000, 0x1008, 0x1008, 0x100e, 0x1010, 0x1010, 0x1016]
