"""1.10.1 (Shadow of the Beast III, KIT-GAP G2): the game rebuilds a Copper list of 2 300 instructions every frame while
the Copper runs it. The host told the bus model of every byte written to a word the Copper fetches and the model worked
the frame's map out again each time - 27 times the run time (0.45 s a frame), and its records (4 096 fetches, 512
writes) were full long before the frame's end. A write now counts once a word and only when the word has changed; the
data of a MOVE that the map does not read is not kept at all; the records are kept by address; the control words the
sprite DMA fetches are kept like the Copper's."""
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
static void put(uint32_t a, uint16_t v) { RAM[a] = v >> 8; RAM[a + 1] = (uint8_t)v; }
static void cop(uint32_t *at, uint16_t a, uint16_t b) { put(*at, a); put(*at + 2, b); *at += 4; }
static uint8_t own[320 * 227]; static uint16_t regs[0x100]; static ArekBus B;
static int count(int v, int o) { int n = 0; for (int h = 0; h < 227; h++) if (own[v * 227 + h] == o) n++; return n; }
/* the CPU stores `v` at `a` in slot `now`: what the host does - the word before, the store, the model, a new map if asked */
static int cpu(uint32_t a, uint16_t v, uint32_t now) {
    uint16_t old = rd16(0, a); put(a, v);
    if (old == v) return 0;
    if (!arek_bus_ram_write(&B, a, now, old)) return 0;
    arek_bus_remap(&B, now); return 1;
}
int main(int argc, char **argv) {
    const char *mode = argv[1];
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    B.journal_on = 1;
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x2000; regs[0x096 >> 1] = 0x0280;      /* DMAEN | COPEN */
    uint32_t at = 0x2000;
    /* a list of 1 500 lines' worth: per line a WAIT and four MOVEs to COLOR00 - 3 000 fetches of words the map reads
     * (first words, the WAITs' second words) and 2 400 it does not (the colours) */
    for (int v = 30; v < 330 && v < 300; v++) { cop(&at, (uint16_t)((v & 255) << 8 | 1), 0xfffe); for (int k = 0; k < 4; k++) cop(&at, 0x0180, (uint16_t)(v + k)); }
    uint32_t end = at; cop(&at, 0xffff, 0xfffe);
    arek_bus_frame(&B, 312);
    if (!strcmp(mode, "kept")) {
        printf("%d %ld\n", B.cfn, B.remaps);
    } else if (!strcmp(mode, "colours")) {          /* every colour of the list rewritten in slot 100 of line 10: no new map */
        int n = 0; for (uint32_t a = 0x2000; a < end; a += 4) if (rd16(0, a) == 0x0180) n += cpu(a + 2, 0x0fff, 10 * 227 + 100);
        printf("%d %ld %d\n", n, B.remaps, B.cwn);
    } else if (!strcmp(mode, "same")) {             /* the whole list written again with what it holds: nothing */
        int n = 0; for (uint32_t a = 0x2000; a < end + 4; a += 2) n += cpu(a, rd16(0, a), 10 * 227 + 100);
        printf("%d %ld %d\n", n, B.remaps, B.cwn);
    } else if (!strcmp(mode, "wait")) {             /* line 200's WAIT moved to line 250 before the Copper reads it: a new map */
        uint32_t a = 0x2000 + (200 - 30) * 20; int before = count(210, AREK_BUS_COPPER), n;
        n = cpu(a, (uint16_t)(250 << 8 | 1), 50 * 227 + 10);
        printf("%d %d %d %ld\n", n, before, count(210, AREK_BUS_COPPER), B.remaps);
    } else if (!strcmp(mode, "behind")) {           /* a WAIT rewritten behind its fetch: no new map; a later one reads it as it stood */
        uint32_t a = 0x2000 + (40 - 30) * 20; int n, c40 = count(40, AREK_BUS_COPPER);
        n = cpu(a, (uint16_t)(250 << 8 | 1), 60 * 227 + 10);                          /* line 40's WAIT, the beam in line 60 */
        long r0 = B.remaps;
        int m = cpu(0x2000 + (200 - 30) * 20, (uint16_t)(201 << 8 | 1), 60 * 227 + 20);   /* another word, still to come: a new map */
        printf("%d %ld %d %d %d\n", n, r0, m, c40, count(40, AREK_BUS_COPPER));
    } else if (!strcmp(mode, "many")) {             /* 6 000 writes that change words still to come, each kept */
        int n = 0;
        for (int k = 0; k < 6000; k++) { uint32_t a = 0x2000 + (uint32_t)(100 + k % 150) * 20; n += cpu(a, (uint16_t)(((130 + k % 150) & 255) << 8 | (k & 2 ? 1 : 3)), 5 * 227 + (uint32_t)(k / 100)); }
        printf("%d %d %ld\n", n, B.cwn, B.remaps);
    } else if (!strcmp(mode, "sprite")) {           /* a sprite's control words: line 25 reads them; written before - a new map */
        regs[0x096 >> 1] = 0x02a0; regs[0x120 >> 1] = 0; regs[0x122 >> 1] = 0x6000;   /* SPREN, SPR0PT */
        put(0x6000, 0x5050); put(0x6002, 0x6000);                                    /* VSTART $50, VSTOP $60 */
        arek_bus_frame(&B, 312);
        int a80 = count(0x50, 16), a120 = count(120, 16);
        int n = cpu(0x6000, 0x7850, 10 * 227 + 30), m = cpu(0x6002, 0x8800, 10 * 227 + 40);   /* before line 25: VSTART 120, VSTOP 136 */
        int b80 = count(0x50, 16), b120 = count(120, 16);
        long r = B.remaps;
        int late = cpu(0x6000, 0x3050, 30 * 227 + 30);                                /* behind line 25's fetch: not this frame's */
        printf("%d %d %d %d %d %d %ld %d %d\n", n, m, a80, a120, b80, b120, r, late, count(120, 16));
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g2')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)
    return lambda *a: [int(x) for x in subprocess.run([str(exe)] + [str(x) for x in a], capture_output=True, text=True, check=True).stdout.split()]


LINES = 270                                           # the list's lines (30 .. 299)


def test_only_the_words_the_map_reads_are_kept(prog):
    kept, remaps = prog('kept')
    # per line the WAIT's two words and four MOVEs' first words; the end's two - the colours' data words are not kept
    assert kept == LINES * 6 + 2 and remaps == 0


def test_a_colour_or_an_unchanged_word_asks_for_no_new_map(prog):
    assert prog('colours') == [0, 0, 0]               # 1 080 writes of new colours: no map, no record
    assert prog('same') == [0, 0, 0]                  # the list written again as it is


def test_a_changed_word_still_to_come_asks_for_one(prog):
    asked, before, after, remaps = prog('wait')
    assert (asked, remaps) == (1, 1)
    assert before == 10 and after == 0                # the Copper stands at the moved WAIT from line 200 to 250: line 210 has no fetch


def test_a_word_changed_behind_its_fetch_keeps_the_map_and_is_read_as_it_stood(prog):
    asked, remaps, second, c40, c40_after = prog('behind')
    assert (asked, remaps) == (0, 0)                  # the Copper has passed line 40
    assert second == 1 and c40_after == c40 > 0       # the later map reads line 40's WAIT as it stood when the Copper fetched it


def test_thousands_of_writes_a_frame_are_all_kept(prog):
    asked, kept, remaps = prog('many')
    same = sum(1 for i in range(150) if i & 2)        # the first write of these addresses stores the word that is there
    assert asked == kept == remaps == 6000 - same     # 1.10.0 kept 512 (and counted bytes)


def test_a_sprites_control_words_are_watched_like_the_coppers(prog):
    n, m, a80, a120, b80, b120, remaps, late, c120 = prog('sprite')
    assert (a80, a120) == (2, 0)                      # the frame's map: data from line $50
    assert (n, m, remaps) == (1, 1, 2)                # written before line 25 fetches them: a new map each
    assert (b80, b120) == (0, 2)                      # data from line 120
    assert late == 0 and c120 == 2                    # written behind the fetch: this frame's map stays
