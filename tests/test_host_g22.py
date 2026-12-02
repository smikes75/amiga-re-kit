"""1.11.1 (Alien Breed: Tower Assault, ABTA KIT-GAP G22): a start from a capture in the middle of a frame. The Copper
stands somewhere in the list it took at the frame's start; the host ran the list at COP1LC again from clock 0 - right as
long as COP1LC had not been written in that frame. Level 48: the VBL handler set the game's list for the next frame, the
capture stopped on line 164 with the Copper at the old list's end, and the host mapped the rest of the frame with the
new list's five planes (the wait loop 12 passes a line, the original 15; the next VBL two colour clocks late). The
capture's `r copper` (COPPC, the words fetched, COPINS1 / COPINS2) goes into the state ("@copper") and the first frame's
map starts the Copper - and the sprites - where the capture found them."""
import json
import os
import subprocess

import pytest

from arek import bus, host
from arek.headless import bpstate

HERE = os.path.dirname(os.path.abspath(bus.__file__))

COPPER_LOG = """try r copper

Registers:

                   COPPC : 0x00005246 ( +4 )
                  COP1LC : 0x0000417a
                  COP1LC : 0x00c00276
                 COPINS1 : 0xffd7
                 COPINS2 : 0xfffe
                   CDANG : no

try r denise
"""


def test_the_capture_keeps_where_the_copper_stands_and_the_state_writes_it(tmp_path):
    cop = bpstate.parse_chips(COPPER_LOG)['copper']
    assert cop['COPPC'] == 0x5246 and cop['COPPC+'] == 4 and (cop['COPINS1'], cop['COPINS2']) == (0xffd7, 0xfffe)
    assert cop['COP1LC'] == 0x417a and cop['COP1LC#2'] == 0xc00276          # as before
    cap = tmp_path / 'cap'
    cap.mkdir()
    (cap / 'ram.bin').write_bytes(bytes(4096))
    meta = {'d': [0] * 8, 'a': [0] * 7 + [0x7f000], 'pc': 0x1000, 'sr': 0x2000, 'ram_file': 'ram.bin',
            'chips': {'copper': cop}, 'beam': {'frame': 9, 'position': [164, 17]}}
    (cap / 'cpu.json').write_text(json.dumps(meta))
    host.state(str(cap), str(tmp_path / 'st'))
    assert '@copper 005246 4 ffd7 fffe' in (tmp_path / 'st' / 'state.txt').read_text().splitlines()
    # a capture made before 1.11.1 has no count of fetched words: the whole instruction (a WAIT that waits)
    del meta['chips']['copper']['COPPC+']
    (cap / 'cpu.json').write_text(json.dumps(meta))
    host.state(str(cap), str(tmp_path / 'st2'))
    assert '@copper 005246 4 ffd7 fffe' in (tmp_path / 'st2' / 'state.txt').read_text().splitlines()
    # no Copper in the capture: no line
    meta['chips'] = {}
    (cap / 'cpu.json').write_text(json.dumps(meta))
    host.state(str(cap), str(tmp_path / 'st3'))
    assert '@copper' not in (tmp_path / 'st3' / 'state.txt').read_text()


PROG = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "arek_bus.h"
static uint8_t RAM[0x10000];
static uint16_t rd16(void *c, uint32_t a) { (void)c; a &= 0xfffe; return (uint16_t)((RAM[a] << 8) | RAM[a + 1]); }
static void put(uint32_t a, uint16_t v) { RAM[a] = v >> 8; RAM[a + 1] = (uint8_t)v; }
static void cop(uint32_t *at, uint16_t a, uint16_t b) { put(*at, a); put(*at + 2, b); *at += 4; }
static uint8_t own[320 * 227]; static uint16_t regs[0x100]; static ArekBus B;
static int count(int v, int lo, int hi) { int n = 0; for (int h = 0; h < 227; h++) if (own[v * 227 + h] >= lo && own[v * 227 + h] <= hi) n++; return n; }
int main(int argc, char **argv) {
    int cap = argc > 1 && !strcmp(argv[1], "cap");
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    B.journal_on = 1;
    /* the old list at $2000: no planes, its end - the Copper waits there for line 255. The new list at $3000 (COP1LC, set
     * by the CPU in this frame): five planes from line 52 */
    uint32_t at = 0x2000; cop(&at, 0x0100, 0x0200); cop(&at, 0xffd7, 0xfffe); cop(&at, 0xffff, 0xfffe);
    at = 0x3000; cop(&at, 0x3401, 0xfffe); cop(&at, 0x0100, 0x5200); cop(&at, 0xffff, 0xfffe);
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x3000;
    regs[0x096 >> 1] = 0x03a0;                                   /* DMAEN, BPLEN, COPEN, SPREN */
    regs[0x100 >> 1] = 0x0200; regs[0x092 >> 1] = 0x38; regs[0x094 >> 1] = 0xd0; regs[0x08e >> 1] = 0x2c81; regs[0x090 >> 1] = 0x2cc1;
    /* sprite 0 as the capture's registers have it: VSTART 150, VSTOP 200, the DMA's pointer in its data; its next
     * control words (at the pointer on line 200) say VSTART 220, VSTOP 230 */
    regs[0x140 >> 1] = (uint16_t)(150 << 8); regs[0x142 >> 1] = (uint16_t)(200 << 8); regs[0x120 >> 1] = 0; regs[0x122 >> 1] = 0x6000;
    /* (the capture stands at slot 17 of line 164, before the sprite's slots 21 and 23: that line's two words are still to come) */
    put(0x6000 + 4 * (200 - 164), (uint16_t)(220 << 8)); put(0x6002 + 4 * (200 - 164), (uint16_t)(230 << 8));
    arek_bus_frame(&B, 312);
    if (cap) {                                                   /* what the host does with "@copper 002004 4 ffd7 fffe" at (164,17) */
        B.cap_on = 2; B.cap_pc = 0x2004; B.cap_n = 4; B.cap_c1 = 0xffd7; B.cap_c2 = 0xfffe; B.cap_slot = 164 * 227 + 17;
        B.remap = 1; arek_bus_frame_map(&B); B.remap = 0;
    }
    /* the capture frame behind the capture: planes and Copper slots on line 180; sprite 0's slots on lines 170, 200, 210, 225 */
    printf("%d %d %d %d %d %d\n", count(180, 8, 15), count(180, 24, 24), count(170, 16, 16), count(200, 16, 16), count(210, 16, 16), count(225, 16, 16));
    arek_bus_frame(&B, 312);                                     /* the next frame: the list at COP1LC from clock 0 */
    printf("%d %d %d\n", count(180, 8, 15), count(40, 8, 15), B.cap_on);
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g22')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)

    def run(*a):
        out = subprocess.run([str(exe)] + list(a), capture_output=True, text=True, check=True).stdout.split('\n')
        return [tuple(int(x) for x in row.split()) for row in out if row]
    return run


def test_the_first_frames_map_starts_the_copper_and_the_sprites_where_the_capture_found_them(prog):
    first, nxt = prog('cap')
    planes, copper, s170, s200, s210, s225 = first
    assert planes == 0 and copper == 0                    # the old list: no planes, the Copper waits for line 255
    assert (s170, s200, s210, s225) == (2, 2, 0, 2)       # sprite 0: data to VSTOP 200, its next control words there, data from 220
    assert nxt == (100, 0, 0)                             # the next frame: the new list - five planes from line 52; the capture's state is spent
    # without the capture's Copper (a state made before 1.11.1): the list at COP1LC from clock 0, as before
    first, nxt = prog('plain')
    assert first[0] == 100 and nxt[:2] == (100, 0)
