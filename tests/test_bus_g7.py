"""1.5.2 (Alien Breed: Tower Assault, ABTA KIT-GAP G7): the boot of Tower Assault went apart from vAmiga at
`move.w #$8380,DMACON` (10 colour clocks in the host, 11 in vAmiga) and after `tst.w COPJMP1`. Measured on vAmiga's bus
log of that line: the CPU's register write takes effect where vAmiga's recordRegisterChange puts it (DMACON + 2 colour
clocks behind the write's slot, DIW / DDF / BPLCON0 + 4), the Copper waiting in FETCH then takes the first free clock,
an odd one too; a COPJMP by the CPU makes the Copper ask for the bus from the next clock (a free even clock, the fetch two
later); a read of a write-only register writes the word on the bus into it (`tst.w COPJMP1` restarts the Copper); the
vertical DIW flip-flop is cleared on VSTOP or line 312 only, so a short frame passes it to the next one."""
import os
import shutil
import struct
import subprocess

import pytest

from arek import bus, host
from arek.m68k import recomp

HERE = os.path.dirname(os.path.abspath(bus.__file__))

PROG = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "arek_bus.h"
static uint8_t RAM[0x10000];
static uint16_t rd16(void *c, uint32_t a) { (void)c; a &= 0xfffe; return (uint16_t)((RAM[a] << 8) | RAM[a + 1]); }
static void cop(uint32_t *at, uint16_t a, uint16_t b) { RAM[*at] = a >> 8; RAM[*at + 1] = a; RAM[*at + 2] = b >> 8; RAM[*at + 3] = b; *at += 4; }
static uint8_t own[320 * 227]; static uint16_t regs[0x100]; static ArekBus B;
static long first(int o, long from) { for (long k = from; k < 312L * 227; k++) if (own[k] == o) return k; return -1; }
int main(int argc, char **argv) {
    const char *mode = argv[1]; int old = argc > 2 && !strcmp(argv[2], "old");
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    uint32_t at = 0x1000; for (int k = 0; k < 40; k++) cop(&at, 0x0180, (uint16_t)k); cop(&at, 0xffff, 0xfffe);
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x1000; B.journal_on = 1;
    if (!strcmp(mode, "dmacon")) {                 /* the Copper waits (COPEN off); the CPU writes $8380 in slot w */
        regs[0x096 >> 1] = 0x0200; arek_bus_frame(&B, 312);
        uint32_t w = 132 * 227 + 59; own[w] = AREK_BUS_CPU;
        regs[0x096 >> 1] = 0x0380;
        if (old) arek_bus_cpu_reg(&B, 0x096, 0x8380, w + 1); else arek_bus_cpu_reg_at(&B, 0x096, 0x8380, w, w + 2);
        printf("%ld\n", first(AREK_BUS_COPPER, w) - (long)w);
    } else if (!strcmp(mode, "copjmp")) {          /* the Copper runs a list of MOVEs; the CPU strobes COPJMP1 in slot w */
        regs[0x096 >> 1] = 0x0280; arek_bus_frame(&B, 312);
        uint32_t w = 10 * 227 + 100; own[w] = AREK_BUS_CPU;
        if (old) arek_bus_cpu_reg(&B, 0x088, 0, w + 1); else arek_bus_cpu_reg_at(&B, 0x088, 0, w, w + 1);
        printf("%ld\n", first(AREK_BUS_COPPER, w + 1) - (long)w);
    } else if (!strcmp(mode, "midline")) {          /* 1.5.3: no planes at DDFSTRT; the Copper sets BPLCON0 later in the line */
        at = 0x2000; cop(&at, 0x3201, 0xfffe);       /* WAIT line 50 */
        for (int k = 0; k < 32; k++) cop(&at, 0x0180, (uint16_t)k);
        cop(&at, 0x0100, 0xc204); cop(&at, 0xffff, 0xfffe);
        regs[0x082 >> 1] = 0x2000; regs[0x096 >> 1] = 0x0380; regs[0x100 >> 1] = 0x0204; regs[0x092 >> 1] = 0x38; regs[0x094 >> 1] = 0xd0;
        regs[0x08e >> 1] = 0x2c81; regs[0x090 >> 1] = 0xf4c1;
        arek_bus_frame(&B, 312);
        uint8_t *L = own + 50 * 227; int n = 0, w = -1, fb = -1, nb = 0;
        for (int h = 0; h < 227; h++) { if (L[h] == AREK_BUS_COPPER && ++n == 66) w = h; if (L[h] >= 8 && L[h] < 16) { nb++; if (fb < 0) fb = h; } }
        printf("%d %d %d\n", w, fb, nb);
    } else if (!strcmp(mode, "vflop")) {           /* DIWSTOP $40C1 = line 320: never reached in a PAL frame */
        regs[0x096 >> 1] = 0x0300; regs[0x100 >> 1] = 0x1200; regs[0x092 >> 1] = 0x38; regs[0x094 >> 1] = 0xd0;
        regs[0x08e >> 1] = 0x4081; regs[0x090 >> 1] = 0x40c1;
        int lines = atoi(argv[2]);
        arek_bus_frame(&B, lines); long a = first(AREK_BUS_BITPLANE, 0);
        arek_bus_frame(&B, lines); long b = first(AREK_BUS_BITPLANE, 0);
        printf("%ld %ld\n", a / 227, b / 227);
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g7')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)
    return lambda *a: subprocess.run([str(exe)] + [str(x) for x in a], capture_output=True, text=True, check=True).stdout.split()


def test_a_dmacon_write_lets_the_waiting_copper_fetch_two_clocks_behind_it(prog):
    """Tower Assault, frame 1175 line 132: the write in slot 59, the Copper's first fetch in 61 (odd) - the CPU's next
    access waits. Before 1.5.2 the write took effect in 60, that fetch fell into the kept past, the Copper went on in 62."""
    assert prog('dmacon') == ['2']
    assert prog('dmacon', 'old') == ['3']


def test_a_copjmp_by_the_cpu_asks_for_the_bus_from_the_next_clock(prog):
    """vAmiga COP_REQ_DMA from the clock behind the CPU's slot: a free even clock, then the fetch two clocks later -
    the old list's next fetch is dropped (no Copper slot in w + 1 .. w + 3). Before 1.5.2 the new list was fetched at
    once, in w + 1."""
    assert prog('copjmp') == ['4']


def test_bplcon0_set_within_the_fetch_window_starts_the_planes_there(prog):
    """1.5.3: Tower Assault's logo - BPLCON0 $0204 at DDFSTRT, the Copper's MOVE BPLCON0 $C204 after 32 others: vAmiga
    fetches hires 4 planes from the write + 4 colour clocks to the window's end (slot 132 -> 136 .. 215). The bus map
    decided the line's fetch at DDFSTRT only (no planes then: none at all)."""
    w, first, n = map(int, prog('midline'))
    assert first == w + 4 and n == 216 - first and w > 0x38


def test_the_vertical_diw_flipflop_passes_a_short_frame(prog):
    """The first frame starts with the flip-flop off (not known: as before), bitplanes from line $40. A short frame
    (312 lines) leaves it on: the next one fetches from line 0 (vAmiga: Tower Assault's logo, lines 0-299). A long
    frame (313 lines) clears it on line 312."""
    assert prog('vflop', 312) == ['64', '0']
    assert prog('vflop', 313) == ['64', '64']


def test_a_read_of_a_write_only_register_gives_the_word_on_the_bus(tmp_path):
    """move.w $dff108,d0 (BPL1MOD, write-only) in the host: vAmiga's peekCustomFaulty16 - the word on the bus (here the
    prefetched next opcode, moveq #$37,d1 = $7237) comes back and is written into the register."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    MAIN, L3 = 0x1000, 0x1100
    img = bytearray(0x2000)
    img[MAIN:MAIN + 32] = bytes.fromhex('4df900dff000'          # lea $dff000,a6
                                         '303900dff108'          # move.w $dff108,d0   BPL1MOD: write-only
                                         '7237'                  # moveq #$37,d1       the word prefetched before the read
                                         '33c000004000'          # move.w d0,$4000
                                         '1e2e0006' 'be2e0006' '67fa' '60f4')   # a wait for the next line, again
    img[L3:L3 + 2] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[MAIN, L3], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    host.pack(str(st), str(tmp_path / 'state.bin'))
    host.engine_build(str(tmp_path / 'n'), str(tmp_path / 'game.c'), 'f_%06x' % L3, 'f_%06x' % MAIN, native=True,
                      defines=['HOST_IPL_MODEL=1'])
    r = subprocess.run([str(tmp_path / 'n' / 'arek_host_engine'), str(tmp_path / 'state.bin'), '2', '--dump',
                        str(tmp_path / 'out.bin')], capture_output=True, text=True, timeout=120)
    mem = (tmp_path / 'out.bin').read_bytes()
    assert struct.unpack('>H', mem[0x4000:0x4002])[0] == 0x7237, r.stderr


def test_the_state_carries_the_field_and_the_master_clock(tmp_path):
    """1.5.3 (ABTA KIT-GAP G8): Tower Assault plays on 312-line frames after its logo's interlace (vAmiga keeps LOF
    without LACE); the state takes the field from the capture's `? agnus beam` and the master clock (the E clock's phase
    and Paula's period run on it)."""
    import json
    cap = tmp_path / 'cap'
    cap.mkdir()
    (cap / 'ram.bin').write_bytes(bytes(4096))
    meta = {'d': [0] * 8, 'a': [0] * 7 + [0x7f000], 'pc': 0x1000, 'sr': 0x2000, 'ram_file': 'ram.bin', 'chips': {},
            'beam': {'clock': 5046216416, 'frame': 8900, 'position': [66, 121]}}
    (cap / 'cpu.json').write_text(json.dumps(meta))
    (cap / 'capture.log').write_text('? agnus beam\n\n                   Frame : 8900 (PAL)\n                Position : (66,121)\n'
                                     '                     LOF : 0\n              LOF toggle : 0\n')
    host.state(str(cap), str(tmp_path / 'st'))
    lines = (tmp_path / 'st' / 'state.txt').read_text().splitlines()
    assert '@lof 0' in lines and '@clock 5046216416' in lines
    (cap / 'capture.log').write_text('try debugger\n')
    host.state(str(cap), str(tmp_path / 'st2'))
    assert not any(x.startswith('@lof') for x in (tmp_path / 'st2' / 'state.txt').read_text().splitlines())
