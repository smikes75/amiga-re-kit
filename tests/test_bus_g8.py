"""1.13.3 (Shadow of the Beast III, KIT-GAP G8): the title and the menu rebuild their Copper list in place every frame -
349 words the map reads, written in lines 4 - 39 and fetched from line 66 on. Every such write worked the frame's map
out again (0.27 ms each): 14 frames a second, natively and in the browser. With ArekBus.lazy the model keeps the slot
from which the map is another (the changed word's next fetch) and works the map out once, before it looks at that slot:
arek_bus_access, arek_bus_blt_advance, arek_bus_frame, and arek_bus_fresh for a host that reads what the map gives at
a time of its own. The maps are the ones of a map at every write. Synthetic lists only."""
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
static uint8_t RAM[0x10000], RAM0[0x10000];
static uint16_t rd16(void *c, uint32_t a) { (void)c; a &= 0xfffe; return (uint16_t)((RAM[a] << 8) | RAM[a + 1]); }
static void put(uint32_t a, uint16_t v) { RAM[a] = v >> 8; RAM[a + 1] = (uint8_t)v; }
static void cop(uint32_t *at, uint16_t a, uint16_t b) { put(*at, a); put(*at + 2, b); *at += 4; }
static uint8_t own[320 * 227], own_now[320 * 227]; static uint16_t regs[0x100]; static ArekBus B;
static int asked;                                 /* how many writes asked the caller for a map */
static void cpu(uint32_t a, uint16_t v, uint32_t now) {      /* the host's store of a word in slot `now` */
    uint16_t old = rd16(0, a); put(a, v);
    if (old == v) return;
    if (arek_bus_ram_write(&B, a, now, old)) { asked++; arek_bus_remap(&B, now); }
}
static uint32_t list(int loop) {
    uint32_t at = 0x2000;
    if (loop) {                                   /* three instructions run round and round from line 40 on: WAIT, a colour, COPJMP1 */
        cop(&at, (uint16_t)(40 << 8 | 1), 0xfffe); cop(&at, 0x0180, 0x0123); cop(&at, 0x0088, 0);
    } else                                        /* a WAIT and four colours a line, lines 30 - 299 */
        for (int v = 30; v < 300; v++) { cop(&at, (uint16_t)((v & 255) << 8 | 1), 0xfffe); for (int k = 0; k < 4; k++) cop(&at, 0x0180, (uint16_t)(v + k)); }
    cop(&at, 0xffff, 0xfffe);
    return at;
}
static void start(int lazy, int loop) {
    memcpy(RAM, RAM0, sizeof RAM); memset(regs, 0, sizeof regs); asked = 0;
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    B.journal_on = 1; B.lazy = lazy;
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x2000; regs[0x096 >> 1] = 0x0280;      /* DMAEN | COPEN */
    list(loop);
    arek_bus_frame(&B, 312);
}
/* the title's frame: 100 WAITs still to come (lines 200 - 299) get another horizontal position, written in lines 5 - 9 */
static void rewrite(void) { for (int k = 0; k < 100; k++) cpu(0x2000 + (uint32_t)(200 - 30 + k) * 20, (uint16_t)(((200 + k) & 255) << 8 | 0x41), 5 * 227 + (uint32_t)(k * 10)); }
int main(int argc, char **argv) {
    const char *mode = argv[1];
    memcpy(RAM0, RAM, sizeof RAM);
    if (!strcmp(mode, "batch")) {
        start(0, 0); rewrite(); long now_maps = B.remaps; int now_asked = asked; memcpy(own_now, own, sizeof own);
        start(1, 0); rewrite();
        long kept = B.deferred, m0 = B.remaps; uint32_t dirty = B.dirty; int lz_asked = asked;
        int stale = memcmp(own, own_now, 312 * 227) != 0;                 /* the map is the frame's first one still */
        arek_bus_access(&B, 100.0 * 227);                                 /* the CPU in line 100: nothing changed there yet */
        long m1 = B.remaps;
        arek_bus_access(&B, (double)dirty - 1.0);                         /* the access whose slot is the first changed word's fetch */
        long m2 = B.remaps; uint32_t d2 = B.dirty;
        int cpus = 0; for (int k = 0; k < 312 * 227; k++) if (own[k] == AREK_BUS_CPU) { own[k] = 0; cpus++; }   /* (the two accesses' own slots aside) */
        if (getenv("G8_DBG")) for (int k = 0, n = 0; k < 312 * 227 && n < 12; k++) if (own[k] != own_now[k]) { fprintf(stderr, "slot %d,%d: %d / %d\n", k / 227, k % 227, own[k], own_now[k]); n++; }
        printf("%d %ld %d %ld %ld %u %d %ld %ld %d %d %d\n", now_asked, now_maps, lz_asked, kept, m0, dirty / 227, stale, m1, m2, d2 == AREK_BUS_CLEAN,
               memcmp(own, own_now, 312 * 227) == 0, cpus);
    } else if (!strcmp(mode, "loop")) {           /* a word the Copper fetched and fetches again: from the next slot on */
        start(1, 1);
        uint32_t now = 100 * 227 + 50;
        cpu(0x2000, (uint16_t)(41 << 8 | 1), now);
        uint32_t d = B.dirty; long m0 = B.remaps;
        arek_bus_access(&B, (double)now + 2.0);
        printf("%u %ld %ld %ld\n", d - now, m0, B.remaps, B.deferred);
    } else if (!strcmp(mode, "frame")) {          /* nothing looked at the map again: the frame's end works it out */
        start(1, 0); rewrite();
        long m0 = B.remaps; int d0 = B.dirty != AREK_BUS_CLEAN;
        arek_bus_frame(&B, 312);
        printf("%d %ld %ld %d\n", d0, m0, B.remaps, B.dirty == AREK_BUS_CLEAN);
    } else if (!strcmp(mode, "blit")) {           /* the blitter looks at the map: before the changed slot nothing, at it the map */
        start(1, 0); rewrite(); regs[0x096 >> 1] |= 0x0040;
        uint32_t dirty = B.dirty;
        arek_bus_blt_start(&B, 50 * 227, 0x0100, 30000);
        arek_bus_blt_advance(&B, dirty - 1); long m1 = B.remaps;
        arek_bus_blt_advance(&B, dirty); long m2 = B.remaps;
        printf("%ld %ld %d\n", m1, m2, B.dirty == AREK_BUS_CLEAN);
    } else if (!strcmp(mode, "fresh")) {          /* the host's own look at what the map gives */
        start(1, 0); rewrite();
        uint32_t dirty = B.dirty;
        arek_bus_fresh(&B, dirty - 1); long m1 = B.remaps;
        arek_bus_fresh(&B, dirty); long m2 = B.remaps;
        arek_bus_fresh(&B, dirty + 5000); long m3 = B.remaps;
        printf("%ld %ld %ld\n", m1, m2, m3);
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g8')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)
    return lambda *a: [int(x) for x in subprocess.run([str(exe)] + [str(x) for x in a], capture_output=True, text=True, check=True).stdout.split()]


def test_a_hundred_words_written_before_the_copper_reads_them_are_one_map(prog):
    now_asked, now_maps, lz_asked, kept, m0, dirty_line, stale, m1, m2, clean, equal, cpus = prog('batch')
    assert (now_asked, now_maps) == (100, 100)                # a map at every write, as until 1.13.2
    assert (lz_asked, kept, m0) == (0, 100, 0) and stale      # kept back: no map, the old one stands
    assert dirty_line == 199                                  # line 200's WAIT is fetched behind line 199's colours: from there on the map is another
    assert m1 == 0 and m2 == 1 and clean                      # the CPU in line 100: nothing; at the changed word's fetch: the map, once
    assert equal and cpus == 2                                # and it is the map the hundred maps ended with (the two accesses' slots aside)


def test_a_word_fetched_before_and_again_changes_the_map_from_the_next_slot(prog):
    ahead, m0, m1, kept = prog('loop')
    assert ahead == 1 and m0 == 0 and m1 == 1 and kept == 1


def test_the_frames_end_the_blitter_and_the_host_work_the_kept_map_out(prog):
    assert prog('frame') == [1, 0, 1, 1]
    assert prog('blit') == [0, 1, 1]
    assert prog('fresh') == [0, 1, 1]
