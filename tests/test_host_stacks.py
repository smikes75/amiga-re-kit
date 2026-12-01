"""1.4.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G4): user mode - two stack pointers. Tower Assault runs in user mode
from its loader on (USP $C7FB00, SSP $C7FF00); an interrupt's frame and its handler's movem go to the supervisor
stack. Before 1.4.0 the kit had one a7 and both landed under the user stack. Synthetic games through the native
engine; nothing here needs the emulator."""
import os
import struct
import subprocess

import pytest

from arek import bus, host
from arek.m68k import decoder, recomp

MAIN, L3, TRAP0 = 0x1000, 0x1100, 0x1200
L3_H = '33fc002000dff09c' '52784002' '4e73'      # move.w #$20,$dff09c; addq.w #1,$4002; rte
WAIT_VBL = ('30384002'              # loop: move.w $4002,d0
            'b0784002'              # w:    cmp.w $4002,d0
            '67fa'                  #       beq.s w
            '52784000'              #       addq.w #1,$4000
            '60f0')                 #       bra.s loop


def run(tmp_path, prog, frames, auto, state_lines, vectors=None):
    if not bus.compiler():
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    for at, hx in prog.items():
        img[at:at + len(hx) // 2] = bytes.fromhex(hx)
    for at, v in (vectors or {}).items():
        img[at:at + 4] = struct.pack('>I', v)
    src, _, _ = recomp.generate(bytes(img), 0, auto=list(auto), timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    creg = bytearray(512)
    creg[0x96:0x98] = struct.pack('>H', 0x0200)
    creg[0x9a:0x9c] = struct.pack('>H', 0x4020)                  # INTENA: master + VERTB (a state taken in the game)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text(state_lines)
    host.pack(str(st), str(tmp_path / 'state.bin'))
    host.engine_build(str(tmp_path / 'n'), str(tmp_path / 'game.c'), 'f_%06x' % L3, 'f_%06x' % MAIN, native=True)
    r = subprocess.run([str(tmp_path / 'n' / 'arek_host_engine'), str(tmp_path / 'state.bin'), str(frames), '--dump',
                        str(tmp_path / 'out.bin')], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    mem = (tmp_path / 'out.bin').read_bytes()
    w = lambda at: struct.unpack('>H', mem[at:at + 2])[0]
    w.l = lambda at: struct.unpack('>I', mem[at:at + 4])[0]
    return w


def state(a7, sr, extra=''):
    return '0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 %x\n%x 0 0 1000\nfe 0 0 0 0 5500\n100\n%s' % (a7, sr, extra)


def test_the_decoder_and_the_translation_know_move_usp():
    i = decoder.decode(bytes.fromhex('4e60'), 0, 0)
    assert i.kind == 'move_usp' and i.to_usp and i.an == 0 and i.text == 'move.l a0,usp'
    i = decoder.decode(bytes.fromhex('4e6d'), 0, 0)
    assert i.kind == 'move_usp' and not i.to_usp and i.an == 5 and i.text == 'move.l usp,a5'
    src, _, _ = recomp.generate(bytes.fromhex('4e604e6d4e75'), 0, auto=[0], timing=True)
    assert 'm->osp = m->a[0]; m->split = 1;' in src and 'uint32_t osp; int split;' in src


def test_an_interrupt_in_user_mode_puts_its_frame_on_the_supervisor_stack(tmp_path):
    """ABTA's example: in supervisor mode a7 = $8000 and USP = $6000 (move to USP), then move #0,sr and a loop. Each VBL's
    frame lies at $7FFA-$7FFF; $5FFA-$5FFF stays zero; the handler's rte takes the user stack back (the loop's pushes
    land under $6000). Before 1.4.0 the frame went under $6000."""
    prog = {MAIN: '4ff900008000'          # lea $8000,a7
                  '41f900006000'          # lea $6000,a0
                  '4e60'                  # move.l a0,usp
                  '4e69'                  # move.l usp,a1
                  '23c900004010'          # move.l a1,$4010
                  '33fcc02000dff09a'      # move.w #$c020,$dff09a
                  '46fc0000'              # move.w #0,sr              user mode, IPL mask 0
                  '2f3c12345678'          # move.l #$12345678,-(a7)   on the user stack
                  + WAIT_VBL,
            L3: L3_H}
    w = run(tmp_path, prog, 5, [MAIN, L3], state(0x7f000, 0x2000))
    assert w(0x4002) >= 3                                         # the VBLs came
    assert w.l(0x4010) == 0x6000                                  # move usp read back what move to usp wrote
    assert w(0x7ffa) & 0x2000 == 0 and MAIN < w.l(0x7ffc) < MAIN + 0x50   # the frame: user SR, a PC in the loop
    assert w.l(0x5ffc) == 0x12345678 and w(0x5ffa) == 0 and w.l(0x5ff6) == 0   # the user stack: only the game's push


def test_a_state_in_user_mode_takes_both_stack_pointers_from_its_sp_line(tmp_path):
    """A capture in user mode (arek host state writes "@sp SSP USP"): a7 is the user stack, the VBL's frame goes under
    the SSP."""
    prog = {MAIN: WAIT_VBL, L3: L3_H}
    w = run(tmp_path, prog, 4, [MAIN, L3], state(0x6000, 0x0000, '@sp 8000 6000\n'))
    assert w(0x4002) >= 2 and MAIN <= w.l(0x7ffc) < MAIN + 16
    assert w.l(0x5ffa) == 0 and w(0x5ffe) == 0


def test_a_state_without_the_sp_line_keeps_one_stack_as_before(tmp_path):
    prog = {MAIN: WAIT_VBL, L3: L3_H}
    w = run(tmp_path, prog, 4, [MAIN, L3], state(0x6000, 0x0000))
    assert w(0x4002) >= 2 and MAIN <= w.l(0x5ffc) < MAIN + 16     # the frame under the one a7, as before 1.4.0
    assert w.l(0x7ffa) == 0


def test_a_trap_from_user_mode_runs_on_the_supervisor_stack_and_comes_back(tmp_path):
    """trap #0 in user mode: the handler sees S = 1 and a7 = SSP - 6, its rte returns to the user stack."""
    prog = {MAIN: '2f3c11112222'          # move.l #$11112222,-(a7)   user stack: $5FFC
                  '4e40'                  # trap #0
                  '23cf00004020'          # move.l a7,$4020           back on the user stack
                  + WAIT_VBL,
            TRAP0: '40f900004030'         # move sr,$4030
                   '23cf00004034'         # move.l a7,$4034
                   '4e73',                # rte
            L3: L3_H}
    w = run(tmp_path, prog, 3, [MAIN, L3, TRAP0], state(0x6000, 0x0000, '@sp 8000 6000\n'), vectors={0x80: TRAP0})
    assert w(0x4030) & 0x2000 and w.l(0x4034) == 0x7ffa            # in the handler: supervisor, on the SSP
    assert w.l(0x4020) == 0x5ffc and w.l(0x5ffc) == 0x11112222       # back: the user stack as the game left it


R_CPU = ('r cpu\n\nRegisters:\n\n                      PC : 0x00c00004\n\n                     ISP : 0x00c7ff00\n'
         '                     USP : 0x00c014a6\n                     IRC : 0x009c\n                     IRD : 0x6000\n\n'
         '                 D0 - D3 : 0x0000ff00 0x00000000 0x00000000 0x00000000 \n'
         '                 D4 - D7 : 0x00000000 0x00000000 0x00000000 0x00000000 \n'
         '                 A0 - A3 : 0x00c00000 0x00c00000 0x00000400 0x00070b04 \n'
         '                 A4 - A7 : 0x00070b64 0x00c014b6 0x00000000 0x00c7fb00 \n\n'
         '                   Flags : ttsm-<0>---xnZvc\n')     # vAmiga 5.0b2's format; user mode: A7 is the USP


def test_the_capture_keeps_isp_and_usp_and_the_state_writes_both_stack_pointers(tmp_path):
    import json
    from arek.headless import bpstate
    st = bpstate.parse_regs(R_CPU)
    assert st['isp'] == 0xc7ff00 and st['usp'] == 0xc014a6 and st['a'][7] == 0xc7fb00 and st['sr'] == 0x0004
    assert host.stack_pointers({'isp': 0xc7ff00, 'usp': 0xc014a6, 'a': st['a']}, 0x0004) == (0xc7ff00, 0xc7fb00)
    assert host.stack_pointers({'isp': 0xc7ff00, 'usp': 0xc014a6, 'a': st['a']}, 0x2004) == (0xc7fb00, 0xc014a6)
    assert host.stack_pointers({'a': st['a']}, 0x2000) is None
    cap = tmp_path / 'cap'
    cap.mkdir()
    (cap / 'ram.bin').write_bytes(bytes(4096))
    meta = {'d': st['d'], 'a': st['a'], 'pc': 0xc00004, 'sr': 0x0004, 'beam': {'clock': 1, 'frame': 9, 'position': [10, 5]},
            'ram_file': 'ram.bin', 'chips': {}}
    (cap / 'cpu.json').write_text(json.dumps(dict(meta, isp=st['isp'], usp=st['usp'])))
    host.state(str(cap), str(tmp_path / 'st'))
    assert '@sp c7ff00 c7fb00' in (tmp_path / 'st' / 'state.txt').read_text().splitlines()
    (cap / 'cpu.json').write_text(json.dumps(meta))                       # a capture from before 1.4.0: ISP / USP in its log
    (cap / 'capture.log').write_text('try debugger\n' + R_CPU)
    host.state(str(cap), str(tmp_path / 'st2'))
    assert '@sp c7ff00 c7fb00' in (tmp_path / 'st2' / 'state.txt').read_text().splitlines()
    (cap / 'capture.log').unlink()
    host.state(str(cap), str(tmp_path / 'st3'))
    assert not any(x.startswith('@sp') for x in (tmp_path / 'st3' / 'state.txt').read_text().splitlines())
