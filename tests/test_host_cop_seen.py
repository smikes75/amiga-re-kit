"""1.16.3 (Shadow of the Beast III, KIT-GAP G18): the Copper's words as it read them in a frame. A page that draws from a
copy of memory made at the frame's end sees a word the CPU changed after the Copper's fetch one frame early; the display
model keeps the frame's fetches (ard_cop_seen / ard_cop_restore, the engine's engine_cop_seen). Synthetic: a list of five
instructions, two of its words rewritten in the middle of the frame."""
import json
import os
import subprocess

import pytest

from arek import bus, host

HOST = os.path.dirname(host.__file__)

MAIN = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static uint8_t *MEM; static uint32_t MEMSZ;
static uint16_t CREG[0x100];
#include "arek_display.h"
static void pw(uint32_t a, uint16_t w) { MEM[a] = (uint8_t)(w >> 8); MEM[a + 1] = (uint8_t)w; }
static uint16_t gw(const uint8_t *m, uint32_t a) { return (uint16_t)((m[a] << 8) | m[a + 1]); }
static void seen(const char *name) {
    uint32_t a[8]; uint16_t v[8]; int n = ard_cop_seen(a, v, 8);
    printf("\"%s\": { \"n\": %d, \"words\": [", name, n);
    for (int i = 0; i < n && i < 8; i++) printf("%s[%u, %u]", i ? ", " : "", a[i], v[i]);
    printf("], \"fetched\": %d, \"c17\": %u, \"c18\": %u, \"c1\": %u }", ARD_CS_N, ARD_R[0x1a2 >> 1], ARD_R[0x1a4 >> 1], ARD_R[0x182 >> 1]);
}
int main(void) {
    MEMSZ = 0x80000; MEM = calloc(1, MEMSZ);
    /* $1000: WAIT line 38; MOVE COLOR17 $888; MOVE COLOR18 $335; WAIT line 200; MOVE COLOR01 $F00; end */
    const uint16_t list[] = { 0x2601, 0xfffe, 0x1a2, 0x0888, 0x1a4, 0x0335, 0xc801, 0xfffe, 0x182, 0x0f00, 0xffff, 0xfffe };
    for (unsigned i = 0; i < sizeof list / 2; i++) pw(0x1000 + 2 * i, list[i]);
    CREG[0x096 >> 1] = 0x83e0;
    ard_write(0x080, 0); ard_write(0x082, 0x1000);
    ard_frame_start();
    ard_until(145);                                   /* the beam is on line 145: the Copper read the two colours on line 38 */
    pw(0x1006, 0x0800); pw(0x100a, 0x0c70);            /* the CPU rewrites the data of the two MOVEs it has passed ... */
    pw(0x1012, 0x00f0);                                /* ... and of one it has not reached: read with the new word */
    ard_until(312);
    printf("{ ");
    seen("frame");
    uint8_t *copy = malloc(MEMSZ); memcpy(copy, MEM, MEMSZ);
    int r = ard_cop_restore(copy, MEMSZ);
    printf(", \"restored\": %d, \"copy\": [%u, %u, %u], \"mem\": [%u, %u, %u], \"short\": %d", r, gw(copy, 0x1006), gw(copy, 0x100a), gw(copy, 0x1012),
           gw(MEM, 0x1006), gw(MEM, 0x100a), gw(MEM, 0x1012), ard_cop_restore(copy, 0x1008));
    { uint32_t a[1]; uint16_t v[1]; printf(", \"max1\": %d", ard_cop_seen(a, v, 1)); }
    ard_frame_start();                                 /* the next frame runs the list as it stands: nothing differs */
    ard_until(312);
    printf(", "); seen("next");
    printf(" }\n");
    return 0;
}
"""


def test_the_coppers_words_as_it_read_them(tmp_path):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    (tmp_path / 'm.c').write_text(MAIN)
    exe = tmp_path / 'm'
    subprocess.run([cc, '-O1', '-w', '-I', HOST, str(tmp_path / 'm.c'), '-o', str(exe)], check=True)
    r = json.loads(subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout)
    f = r['frame']
    # the frame showed the old colours 17 and 18 (read on line 38) and the new colour 1 (read on line 200)
    assert (f['c17'], f['c18'], f['c1']) == (0x888, 0x335, 0x0f0) and f['fetched'] == 12
    # ... memory holds the new words; the two the Copper read before the write are listed with what it read
    assert f['n'] == 2 and sorted(map(tuple, f['words'])) == [(0x1006, 0x888), (0x100a, 0x335)]
    assert r['mem'] == [0x800, 0xc70, 0x0f0] and r['restored'] == 2 and r['copy'] == [0x888, 0x335, 0x0f0]
    assert r['short'] == 0 and r['max1'] == 2            # a copy that is restored already; the count also when the list is short
    # the next frame reads the list as it stands: the new colours, nothing to put back
    n = r['next']
    assert (n['n'], n['c17'], n['c18'], n['c1'], n['fetched']) == (0, 0x800, 0xc70, 0x0f0, 12)
    assert 'engine_cop_seen' in host.ENGINE_API and 'engine_cop_words' in host.ENGINE_API
