"""1.13.4, the first two differences of Shadow of the Beast III's boot against the original (KIT-GAPS G9 and G10).

G10: a privileged instruction in user mode is exception 8. The game's loader puts the address of its next instruction
into the vector $20 and makes `move #$2700,sr` in user mode - its way into supervisor mode: SR and the instruction's own
address go onto the supervisor stack and the run goes on at the vector, 34 clocks (Moira: SYNC(4), the frame's three
words, the vector's two, two prefetches - the bus cycles of a TRAP). The translation set SR and went on: no frame, and
every register write behind it 9 colour clocks early.

G9: ADKCON is a set / clear register and ADKCONR reads its state. The runtime kept the word written and read the cell
$010: the loader's saved ADKCONR was $0000 for the original's $1500.

Synthetic programs only."""
import os
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import recomp
from arek.m68k.decoder import Flow

from test_recomp_semantics import run

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)

PRIV = ('41fa000a'              # 1000 lea $100c(pc),a0
        '21c80020'              # 1004 move.l a0,$20.w            the privilege violation's vector: the next instruction
        '46fc2700'              # 1008 move #$2700,sr             in user mode: the exception
        '33fc123400dff180'      # 100c move.w #$1234,$dff180
        '4e71'                  # 1014 nop                        <- the record
        '60fe')                 # 1016 bra.s *
ADK = ('4df900dff000'           # 1000 lea $dff000,a6
       '342e0010'               # 1006 move.w $10(a6),d2          ADKCONR: the state's
       '3d7c7fff009e'           # 100a move.w #$7fff,$9e(a6)      everything off
       '3d7c9500009e'           # 1010 move.w #$9500,$9e(a6)      set $1500
       '302e0010'               # 1016 move.w $10(a6),d0
       '3d7c0400009e'           # 101a move.w #$0400,$9e(a6)      clear bit 10
       '322e0010'               # 1020 move.w $10(a6),d1
       '4e71'                   # 1024 nop                        <- the record
       '60fe')                  # 1026 bra.s *


def build(tmp_path, code, tick, roots, sr, extra_state='', creg=None):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(code) // 2] = bytes.fromhex(code)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200] + roots, timing=True, bus_table=True)
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x%xu' % tick,
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    regs = bytearray(512)
    for off, v in (creg or {}).items():
        regs[off:off + 2] = v.to_bytes(2, 'big')
    (st / 'creg.bin').write_bytes(regs)
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n%x %d 0 1000\nfe 0 0 0 0 5500\n100\n%s' % (sr, 100 * 227 + 50, extra_state))
    out = tmp_path / 'r.vtr'
    r = subprocess.run([str(exe), str(st), str(out), '1', '--range', '7dff0:10', '--reglog', str(tmp_path / 'r.reg')], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return next(iter(trace.records(str(out)))), src


def test_a_privileged_instruction_in_user_mode_takes_the_exception_with_its_frame_and_its_time(tmp_path):
    user, src = build(tmp_path / 'u', PRIV, 0x1014, [0x100c], 0x0000, '@sp 7e000 7f000\n')
    sup, _ = build(tmp_path / 's', PRIV, 0x1014, [0x100c], 0x2000, '@sp 7e000 7f000\n')
    assert 'PRIV_ENTER(0x1008u, TICK(0x1008u, 34));' in src
    # supervisor: the instruction runs - the mask 7, the supervisor stack untouched
    assert sup['sr'] & 0xff00 == 0x2700 and sup['a'][7] == 0x7e000 and sup['ranges'][0x7dff0][10:] == bytes(6)
    # user: SR 0 and the instruction's own address on the supervisor stack, S set, the mask as it was; on at the vector
    assert user['sr'] & 0xff00 == 0x2000 and user['a'][7] == 0x7dffa
    assert user['ranges'][0x7dff0][10:] == bytes.fromhex('0000' '00001008')
    # 34 clocks for the 16 of the instruction: 9 colour clocks later at the record
    assert (user['v'] * 227 + user['h']) - (sup['v'] * 227 + sup['h']) == 9


def test_without_both_stacks_in_the_state_the_modes_are_not_modelled(tmp_path):
    """A state without @sp (made before 1.4.0, or by hand with SR = 0): as until 1.13.3 - the instruction runs."""
    rec, _ = build(tmp_path / 'n', PRIV, 0x1014, [0x100c], 0x0000)
    assert rec['sr'] & 0xff00 == 0x2700 and rec['a'][7] == 0x7f000


def test_adkconr_reads_what_the_adkcon_writes_have_set(tmp_path):
    rec, _ = build(tmp_path / 'a', ADK, 0x1024, [], 0x2000, creg={0x09e: 0x1100})
    d = rec['d']
    assert d[2] & 0xffff == 0x1100                             # the state's ADKCON
    assert d[0] & 0xffff == 0x1500 and d[1] & 0xffff == 0x1100


def test_the_bare_runtime_keeps_adkcon_and_takes_the_exception_once_usp_is_set(tmp_path):
    # the runtime alone (no host): ADKCON's set / clear and ADKCONR
    d, *_ = run(tmp_path, ADK[:-8], {})
    assert d[0] & 0xffff == 0x1500 and d[1] & 0xffff == 0x1100
    # move.l a1,usp makes the runtime keep two stacks (the other one: a1); then the game's way into supervisor mode
    prog = ('4e61'               # 1000 move.l a1,usp
            '41fa000a'           # 1002 lea $100e(pc),a0
            '21c80020'           # 1006 move.l a0,$20.w
            '46fc2700'           # 100a move #$2700,sr          user mode: on at $100e in supervisor mode, the frame at $5ffa
            '7805'               # 100e moveq #5,d4
            '46fc0000')          # 1010 move #0,sr              supervisor mode: it runs - back to the user stack for the driver's rts
    (tmp_path / 'p').mkdir()
    d, a, _, ram = run(tmp_path / 'p', prog, {'a1': 0x6000}, auto=(0x1000, 0x100e))
    assert d[4] == 5 and ram[0x5ffa:0x6000] == bytes.fromhex('0000' '0000100a')
    assert a[7] == 0x80000 - 0x100 + 4                         # the user stack, the driver's return address taken
