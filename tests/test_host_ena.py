"""1.10.0 (Alien Breed: Tower Assault, level 29 from the boot, frame 9365): an interrupt level rises when its request AND
its enable are there. The game's routine ends with `move.w #$C000,INTENA ; rts`; the write lands in colour clock 9 of a
frame whose VERTB has been waiting since clock 0. vAmiga: the level is on the pins behind the write, the move's last
prefetch has sampled them before - the handler is entered behind the rts. The host heard of the request at the
instruction's end, behind the write, and gave the level the request's time: on the pins long ago, the handler entered
before the rts (8 colour clocks early, another return address on the stack). Synthetic program only."""
import os
import struct
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import recomp

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)

CODE = ('61000006'              # 1000 bsr $1008
        '4e71'                  # 1004 nop
        '60fe'                  # 1006 bra.s *
        '33fcc00000dff09a'      # 1008 move.w #$c000,$dff09a     INTENA: SET, INTEN
        '4e75')                 # 1010 rts


@pytest.mark.parametrize('before', [6, 10, 14])
def test_a_level_enabled_behind_its_request_rises_at_the_enable(tmp_path, before):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(CODE) // 2] = bytes.fromhex(CODE)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1006u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', '-DHOST_L3_PC=0x1200u',
                    os.path.join(HOST, 'arek_host_trace.c'), os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'),
                    '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    creg[0x9a:0x9c] = struct.pack('>H', 0x0020)                     # INTENA: VERTB, the master enable off
    (st / 'creg.bin').write_bytes(creg)
    # the program starts `before` colour clocks before the frame's end (313 lines): the move's write lands in the next frame
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2000 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (313 * 227 - before))
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '2', '--range', '7ef00:100', '--reglog', str(tmp_path / 'reg.bin'),
                        '--reglog-regs', '09a'], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    wr = trace.read_reglog(str(tmp_path / 'reg.bin'))
    assert [(x['frame'], x['v'], x['value']) for x in wr] == [(101, 0, 0xc000)] and 0 < wr[0]['h'] < 20, wr   # behind the VERTB of clock 0
    rec = [x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == 0x1200][0]
    sp = rec['a'][7]
    frame = rec['ranges'][0x7ef00][sp - 0x7ef00:sp - 0x7ef00 + 6]
    # behind the rts: the frame on the empty stack, the return address $1004 in it (before 1.10.0: $1010, the rts's
    # own address, the frame below the bsr's return address)
    assert sp == 0x7f000 - 6 and struct.unpack('>HI', frame) == (0x2008, 0x1004), (hex(sp), frame.hex(), wr[0]['h'], rec['h'])   # SR: N from the move
    assert (rec['frame'], rec['v']) == (101, 0) and rec['h'] >= wr[0]['h'] + 2 + 8, (rec['h'], wr[0]['h'])   # the move's prefetch and the rts behind the write
