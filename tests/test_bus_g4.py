"""1.11.2 (Shadow of the Beast III, KIT-GAP G4): the game drives its sprites with the Copper - SPRxPOS / SPRxCTL / SPRxPT
rewritten in the middle of the frame, a sprite re-armed on the very line of its VSTOP - and runs a queue of blits from
the BLIT interrupt. Against the original's bus log the host fetched 114 sprite words a frame that the original does not
(the map decided a sprite's cycles at the line's start and read "control words" out of sprite data), and the BLIT
handler came an instruction early in two of three entries (the request was raised when BBUSY went off; vAmiga asks for
it when the blit's last step is first tried, one colour clock on). The sprites' cycles are worked out at their slots
now, SPRxPOS / SPRxCTL take effect two colour clocks behind the write (vAmiga Agnus::pokeSPRxPOS, executeFirstSpriteCycle),
and the bus model reports the blit's last step (ArekBus.blit_irq)."""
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
static long irq_slot = -1, last_slot = -1, writes = 0;
static void cb_irq(ArekBus *b, uint32_t slot) { (void)b; irq_slot = (long)slot; }
static void cb_wr(ArekBus *b, uint32_t slot, int last) { (void)b; if (last) last_slot = (long)slot; else writes++; }
static void lines_of(int n) {            /* the lines on which sprite n has a slot, and how many slots */
    for (int v = 0; v < 312; v++) { int c = 0; for (int h = 0; h < 227; h++) if (own[v * 227 + h] == 16 + n) c++; if (c) printf("%d:%d ", v, c); }
    printf("\n");
}
int main(int argc, char **argv) {
    const char *mode = argv[1]; int arg = argc > 2 ? atoi(argv[2]) : 0;
    arek_bus_init(&B, 227, 312, 320, own, regs, rd16, 0);
    B.journal_on = 1;
    regs[0x080 >> 1] = 0; regs[0x082 >> 1] = 0x2000; regs[0x096 >> 1] = 0x02a0;       /* DMAEN, COPEN, SPREN */
    uint32_t at = 0x2000;
    if (!strcmp(mode, "rearm") || !strcmp(mode, "plain") || !strcmp(mode, "delay")) {
        int n = !strcmp(mode, "delay") ? 0 : 5;
        /* the sprite's list at $6000: lines 60-69, then (at its VSTOP, line 70) control words for lines 200-210 */
        regs[(0x120 >> 1) + 2 * n] = 0; regs[(0x122 >> 1) + 2 * n] = 0x6000;
        put(0x6000, (uint16_t)(60 << 8)); put(0x6002, (uint16_t)(70 << 8));
        put(0x6004 + 4 * 10, (uint16_t)(200 << 8)); put(0x6006 + 4 * 10, (uint16_t)(210 << 8));
        if (strcmp(mode, "plain")) {         /* the Copper arms it anew on line 70: lines 80-89, data at $7000 */
            cop(&at, (uint16_t)(70 << 8 | (arg ? arg : 0x11)), 0xfffe);
            cop(&at, (uint16_t)(0x140 + 8 * n), (uint16_t)(80 << 8)); cop(&at, (uint16_t)(0x142 + 8 * n), (uint16_t)(90 << 8));
            cop(&at, (uint16_t)(0x120 + 4 * n), 0); cop(&at, (uint16_t)(0x122 + 4 * n), 0x7000);
            put(0x7000 + 4 * 10, 0); put(0x7002 + 4 * 10, 0);
        }
        cop(&at, 0xffff, 0xfffe);
        arek_bus_frame(&B, 312);
        if (!strcmp(mode, "delay")) {        /* the slot of the MOVE SPR0CTL's second word (the Copper's 4th access of line 70) */
            int c = 0, w = -1; for (int h = 0; h < 227; h++) if (own[70 * 227 + h] == AREK_BUS_COPPER && ++c == 4) w = h;
            int s = 0; for (int h = 0; h < 227; h++) if (own[70 * 227 + h] == 16) s++;
            printf("%d %d %d %d\n", w, s, own[70 * 227 + 0x15] == 16, own[70 * 227 + 0x17] == 16);
        } else lines_of(5);
    } else if (!strcmp(mode, "ctlline")) {   /* 1.19.1 (G23): the Copper arms sprite 0 on line 38 (lines 64-95); its list goes on with VSTART = VSTOP = 256 */
        regs[0x120 >> 1] = 0; regs[0x122 >> 1] = 0x5000;                              /* the frame's first control words: zeros */
        cop(&at, (uint16_t)(38 << 8 | (arg ? arg : 0x11)), 0xfffe);
        cop(&at, 0x140, 0x403a); cop(&at, 0x142, 0x6000);                             /* SPR0POS, SPR0CTL */
        cop(&at, 0x120, 0); cop(&at, 0x122, 0x6000);
        put(0x6000 + 4 * 32, 0x000d); put(0x6002 + 4 * 32, 0x000f);                   /* behind 32 lines of data */
        cop(&at, (uint16_t)(235 << 8 | 0x11), 0xfffe);
        cop(&at, 0x120, 0); cop(&at, 0x122, 0x7000);                                  /* two zero words for line 256 */
        cop(&at, 0xffff, 0xfffe);
        arek_bus_frame(&B, 312);
        { int c = 0, w = -1; for (int h = 0; h < 227; h++) if (own[38 * 227 + h] == AREK_BUS_COPPER && ++c == 4) w = h;
          printf("%d ", w); }
        lines_of(0);
    } else if (!strcmp(mode, "blit")) {      /* a D-only blit of 8 words from slot 100 of line 10; arg slots taken behind its last round */
        cop(&at, 0xffff, 0xfffe);
        regs[0x096 >> 1] = 0x0240;                                                    /* DMAEN, BLTEN */
        arek_bus_frame(&B, 312);
        B.blit_irq = cb_irq; B.blit_wr = cb_wr;
        uint32_t t0 = 10 * 227 + 100;
        arek_bus_blt_start(&B, t0, 0x0100, 8);
        arek_bus_blt_advance(&B, t0 + 2 + 2 + 2 * 8 - 1);                             /* two start slots and the eight rounds */
        long busy_end = t0 + 2 + 2 + 2 * 8 - 1;
        int busy = B.bl.busy;
        for (int k = 1; k <= arg; k++) own[busy_end + k] = 3;                         /* another DMA's words */
        arek_bus_blt_advance(&B, t0 + 400);
        printf("%d %ld %ld %ld %ld %d\n", busy, busy_end - (long)t0, irq_slot - (long)t0, last_slot - (long)t0, writes, B.bl.on);
    }
    return 0;
}
'''


@pytest.fixture(scope='module')
def prog(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('g4')
    (d / 'p.c').write_text(PROG)
    exe = d / 'p'
    subprocess.run([cc, '-O1', '-w', '-I', HERE, '-o', str(exe), str(d / 'p.c'), os.path.join(HERE, 'arek_bus.c'),
                    os.path.join(HERE, 'arek_bus_vamiga.c')], check=True)
    return lambda *a: subprocess.run([str(exe)] + [str(x) for x in a], capture_output=True, text=True, check=True).stdout.split()


def lines(out):
    return {int(x.split(':')[0]): int(x.split(':')[1]) for x in out}


def test_a_sprite_rearmed_by_the_copper_on_its_vstop_line_fetches_no_control_words_there(prog):
    plain = lines(prog('plain'))
    # the sprite's own list: control words on line 25, data on 60-69, the next control words at VSTOP (70), then 200-209, 210
    assert sorted(plain) == [25] + list(range(60, 71)) + list(range(200, 211)) and all(n == 2 for n in plain.values())
    arm = lines(prog('rearm'))
    # the Copper writes SPR5POS / SPR5CTL / SPR5PT on line 70 before the sprite's slots ($29, $2B): VSTOP is 90 when its
    # cycles come - no fetch on line 70 (before 1.11.2: two words, read as control words out of the data)
    assert sorted(arm) == [25] + list(range(60, 70)) + list(range(80, 91)), sorted(arm)
    assert all(n == 2 for n in arm.values())


def test_sprxctl_takes_effect_two_slots_behind_the_coppers_move(prog):
    """Sprite 0's cycles are slots $15 and $17. A MOVE SPR0CTL whose second word is fetched in slot $12 is in effect in
    $14: no fetch on the old VSTOP line. In slot $14 it is in effect in $16: the first cycle still sees the old VSTOP
    and fetches the next POS word, the second does not. Later: both cycles fetch."""
    seen = {}
    for wh in range(0x01, 0x21, 2):
        w, slots, first, second = map(int, prog('delay', wh))
        seen[w] = (slots, first, second)
    assert seen[0x12] == (0, 0, 0) and seen[0x14] == (1, 1, 0) and seen[0x16] == (2, 1, 1), seen
    assert all(v == (2, 1, 1) for w, v in seen.items() if w >= 0x16), seen
    assert all(v == (0, 0, 0) for w, v in seen.items() if 0 <= w <= 0x12), seen


def test_a_control_word_is_dropped_only_on_the_line_of_the_sprxctl_write(prog):
    """1.19.1 (Shadow of the Beast III, KIT-GAP G23). The DMA's control word is dropped when SPRxCTL took effect one
    slot before it (vAmiga: lastCtlWrite + 1 == pos.h) - on that line: vAmiga forgets the write at every line's end.
    The model kept the slot for the whole frame: a Copper MOVE SPR0CTL whose second word is fetched in slot 20 of line
    38 (in effect in 22) dropped the control word sprite 0's DMA fetched in slot 23 of line 96, the sprite kept its old
    VSTOP and the next control words (line 256) were never fetched. The emulator's slots of the game's frame: lines 25,
    64-96 and 256."""
    want = [25] + list(range(64, 97)) + [256]
    seen = {}
    for wh in range(0x01, 0x21, 2):
        out = prog('ctlline', wh)
        seen[int(out[0])] = lines(out[1:])
    assert 0x14 in seen and len(seen) >= 6, sorted(seen)               # the MOVE's second word in slot 20 among them
    for w, got in seen.items():
        assert sorted(got) == want and all(n == 2 for n in got.values()), (hex(w), sorted(got))


def test_the_blits_interrupt_is_asked_for_when_its_last_step_is_first_tried(prog):
    busy, busy_end, irq, last, writes, on = map(int, prog('blit', 0))
    # eight rounds: BBUSY is off behind the last one; one step without the bus, then the last D word - the request there
    assert (busy, writes, on) == (0, 8, 0) and irq == last == busy_end + 2
    # the bus taken for 10 slots behind the last round's idle step: the last word waits, the request does not
    busy, busy_end, irq2, last2, writes, on = map(int, prog('blit', 12))
    assert irq2 == irq and last2 >= irq2 + 10 and (writes, on) == (8, 0), (irq2, last2)
