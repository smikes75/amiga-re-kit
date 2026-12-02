"""1.9.1 (Alien Breed: Tower Assault, ABTA KIT-GAP G20): DDFSTOP written while the line's fetch window is open. The
first frame the game's Copper list runs in: line 0 has a window open since $88 with the old stop $D8, the list's
MOVE DDFSTOP $D0 comes in slot 152 - vAmiga fetches 10 units (the last one from $D0), the bus map fetched the 11 that
the registers at the window's start gave, and the CPU's next access (the VBL handler's COP1LC write) waited 8 colour
clocks longer. vAmiga Sequencer::setDDFSTOP, 4 colour clocks behind the write: a stop that has not come yet is dropped,
the new one counts when it is still to come."""
import os
import subprocess

import pytest

from arek import bus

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
/* a line's bitplane slots: how many, the first, the last; and the slot of the Copper's n-th access in it */
static void line(int v, int n) {
    uint8_t *L = own + v * 227; int nb = 0, fb = -1, lb = -1, c = 0, w = -1;
    for (int h = 0; h < 227; h++) { if (L[h] >= 8 && L[h] < 16) { nb++; if (fb < 0) fb = h; lb = h; } if (L[h] == AREK_BUS_COPPER && ++c == n) w = h; }
    printf("%d %d %d %d\n", nb, fb, lb, w);
}
int main(int argc, char **argv) {
    const char *mode = argv[1]; int moves = argc > 2 ? atoi(argv[2]) : 0, stop = argc > 3 ? (int)strtol(argv[3], 0, 16) : 0xd0;
    int old = argc > 4 ? (int)strtol(argv[4], 0, 16) : 0xd8;
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    B.journal_on = 1;
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x2000; regs[0x096 >> 1] = 0x0380; regs[0x100 >> 1] = 0x5200;   /* 5 planes */
    regs[0x092 >> 1] = 0x88; regs[0x094 >> 1] = (uint16_t)old; regs[0x08e >> 1] = 0x2c81; regs[0x090 >> 1] = 0xf4c1;
    uint32_t at = 0x2000;
    if (!strcmp(mode, "cop")) {                      /* WAIT line 50, `moves` MOVEs to COLOR00, MOVE DDFSTOP */
        cop(&at, 0x3201, 0xfffe);
        for (int k = 0; k < moves; k++) cop(&at, 0x0180, (uint16_t)k);
        cop(&at, 0x0094, (uint16_t)stop); cop(&at, 0xffff, 0xfffe);
        arek_bus_frame(&B, 312);
        line(49, 0); line(50, 2 * moves + 4); line(51, 0);      /* the WAIT's two words, the MOVEs, the second word of the last */
    } else {                                         /* the CPU writes DDFSTOP in slot `moves` of line 60 (in effect 4 later) */
        cop(&at, 0xffff, 0xfffe);
        arek_bus_frame(&B, 312);
        uint32_t w = 60 * 227 + (uint32_t)moves; own[w] = AREK_BUS_CPU;
        arek_bus_cpu_reg_at(&B, 0x094, (uint16_t)stop, w, w + 4);
        line(59, 0); line(60, 0); line(61, 0);
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g20')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)

    def run(*a):
        out = subprocess.run([str(exe)] + [str(x) for x in a], capture_output=True, text=True, check=True).stdout.split('\n')
        return [tuple(int(x) for x in row.split()) for row in out if row]
    return run


UNIT = 5                                              # bitplane slots in a unit of 8 with 5 lowres planes


def test_the_coppers_ddfstop_closes_the_open_window(prog):
    """The window opens at $88 (136) with the stop $D8: 11 units, the last plane's slot 223. The Copper's MOVE DDFSTOP
    $D0 inside the window: 10 units from that line on (the last slot 215) - before 1.9.1 the line of the write kept 11."""
    before, at, after = prog('cop', 34)
    w = at[3]
    assert 136 < w and w + 4 < 0xd0, at                # the MOVE's second word lies in the window, its effect before the new stop
    assert before[:3] == (11 * UNIT, 137, 223)
    assert at[:3] == (10 * UNIT, 137, 215), at         # 1.9.0: (55, 137, 223)
    assert after[:3] == (10 * UNIT, 137, 215)
    # a MOVE before the window opens: the stop the window starts with (as before)
    before, at, after = prog('cop', 20)
    assert at[3] + 4 < 136 and at[:3] == (10 * UNIT, 137, 215) and before[:3] == (11 * UNIT, 137, 223)


def test_the_cpus_ddfstop_closes_the_open_window(prog):
    before, at, after = prog('cpu', 152)
    assert before[:3] == (11 * UNIT, 137, 223) and at[:3] == (10 * UNIT, 137, 215) and after[:3] == (10 * UNIT, 137, 215)
    # a longer window: the new stop $D8 behind the old $B0, written before the old one came
    before, at, after = prog('cpu', 152, 'd8', 'b0')
    assert before[:3] == (6 * UNIT, 137, 183) and at[:3] == (11 * UNIT, 137, 223) and after[:3] == (11 * UNIT, 137, 223)


def test_a_stop_that_has_come_stays_and_a_stop_already_passed_is_none(prog):
    """vAmiga Sequencer::setDDFSTOP (read from its source, not measured on a game): the write takes effect at its slot
    + 4. The old stop at or before that slot has been taken - the window keeps its end. The old stop still to come is
    dropped; a new stop at or before that slot is not taken either, the window runs to the hardware stop $D8."""
    # old stop $A0 (160): 4 units, to slot 167. The write in slot 160 (in effect at 164, behind the stop): the line as it was
    before, at, after = prog('cpu', 160, 'd0', 'a0')
    assert before[:3] == (4 * UNIT, 137, 167) and at[:3] == (4 * UNIT, 137, 167) and after[:3] == (10 * UNIT, 137, 215)
    # old stop $D0, the new stop $90 (144) written in slot 152: no stop left in this line - 11 units; from the next line 2
    before, at, after = prog('cpu', 152, '90', 'd0')
    assert before[:3] == (10 * UNIT, 137, 215) and at[:3] == (11 * UNIT, 137, 223) and after[:3] == (2 * UNIT, 137, 151)
    # a write behind the window's end changes nothing in its line
    before, at, after = prog('cpu', 220, 'b0', 'd0')
    assert at[:3] == (10 * UNIT, 137, 215) and after[:3] == (6 * UNIT, 137, 183)
