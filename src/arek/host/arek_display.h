/* arek_display.h - the OCS picture line by line for a host of a translation (amiga-re-kit): arek.display (Python, 0 px
 * against vAmiga screenshots) in C, drawn as the host's beam passes each line, so CPU writes to the display registers
 * in mid-frame take effect from that line on. Copper from COP1LC at the start of the frame, lowres bitplanes 1-6 with
 * DDF/DIW/modulo/BPLCON1, dual playfield, EHB, HAM6, hires (two pixels per lowres pixel, ARD_PIXH), sprites 0-7 with
 * attached pairs and priorities, vAmiga's colours.
 *   Measured additions (Alien Breed II against VAHL_SHOTS / VAHL_BUSLOG, arek selftest display): with DDFSTRT not a
 *   multiple of 8 the first pixel is delayed by (scroll + 2 * (DDFSTRT & 7)) & 15; the sprites' DMA as vAmiga's Agnus and
 *   Denise do it: on line 25 (with sprite DMA on) VSTOP of every sprite is forced to 25 so its control words are fetched,
 *   VSTART turns the data DMA on and VSTOP off, the words are taken in the sprite's slots of the line ($15 + 4n: POS or
 *   the first data word, $17 + 4n: CTL or the second; lines 25-310) after the Copper's writes before them, a data word
 *   arms Denise and a CTL word (by DMA or a register write) disarms it; a slot is not served without DMACON SPREN and
 *   DMAEN (DMACON known; a Copper write to DMACON sets or clears bits) or, on a line with bitplane DMA, from DDFSTRT - 1
 *   on (DDFSTRT $24: sprite 3 gets one word, sprites 4-7 none; the missing word keeps the old register - a striped
 *   sprite and a vertical line on the screen, as the emulator shows), and a sprite whose VSTOP passes while its slots
 *   are not served keeps showing its last data; sprites only inside the display window; the Copper
 *   gets every even slot of a fetch group no plane takes (1.0.70: slot 4 too, at any number of planes); the Copper runs vAmiga's state machine (FETCH, MOVE / WAIT_OR_SKIP, WAIT1,
 *   WAIT2 in free even cycles two apart, the comparator on the beam two CCK ahead of the current line - G36);
 *   HAM6 bits 4-5 = palette / blue / red / green from the previous pixel, the chain starting at COLOR00 on every line;
 *   hires: 2 words per 8-CCK block, 4 planes, the first pixel at 2 * DDFSTRT + 9, the Copper's slots in 4-CCK blocks.
 * Output: the 12-bit colour of every lowres pixel (ARD_PIX[v][h]) and 716 x 285 RGB24 like a VAHeadless screenshot
 * (x = 2h - 196, y = v - 26). Header-only, MIT. No game data.
 *
 * Needs before it: MEM / MEMSZ (chip RAM) and CREG (the custom registers, for DMACON) of the runtime, or ARD_RD16(a),
 * ARD_DMACON and ARD_DMACON_WRITE(v) defined by the host. Calls: ard_write(off, v) for every write to a display register
 * ($080-$086, $08E-$094, $0E0-$10A, $120-$1BE) from the Copper (inside) and the CPU (the host, after ard_until(line of
 * the write)); ard_frame_start() at the start of a frame; ard_until(v) draws the lines before v; ard_to_rgb() converts
 * the frame; ARD_LAST = the frame's last line (311; the host sets it from its LOF), where sprite DMA stops.
 * Hooks: ard_line_cb(v) before a line is drawn, ard_spr_cb(v, sprites, n) with the sprites of the line, ard_fetch_cb (1.0.77)
 * with a line's bitplane fetch (addresses, words, first pixels: arek_scene.h), ARD_SPR_FULL = 1
 * draws the sprites as if every slot were served (a rebuild's enhanced mode), ard_overlay() lets a renderer-only RAM
 * window replace a range of chip RAM (smooth scrolling without touching the game's RAM). */
#ifndef AREK_DISPLAY_H
#define AREK_DISPLAY_H
#include <math.h>
#include <stdint.h>
#include <string.h>
#define ARD_LINES 313
#define ARD_CCKS 228
#define ARD_WIDTH (2 * ARD_CCKS)
#define ARD_HALF 0x1000
#define ARD_SHOT_W 716
#define ARD_SHOT_H 285
#ifndef ARD_DMACON
#define ARD_DMACON (CREG[0x096 >> 1])
#define ARD_DMACON_WRITE(x) (CREG[0x096 >> 1] = (uint16_t)(((x) & 0x8000) ? (CREG[0x096 >> 1] | ((x) & 0x7fff)) : (CREG[0x096 >> 1] & ~(x))))
#endif
#define ARD_VBLANK_END 25                              /* the first line with sprite DMA (PAL) */
static int ARD_LAST = 311;                             /* the frame's last line: sprite DMA stops there */
typedef struct { uint32_t pt; uint16_t pos, ctl, da, db; int armed, dma, vstop; } ArdSprite;   /* armed: Denise shows it; dma, vstop: Agnus */
#define ARD_VSTART(s) (((s)->pos >> 8) | ((((s)->ctl >> 2) & 1) << 8))
#define ARD_VSTOP(s) (((s)->ctl >> 8) | ((((s)->ctl >> 1) & 1) << 8))
typedef struct { int k, hs; uint16_t da, db; int att; } ArdSpriteLine;   /* a sprite on the current line */
static int ARD_CDANG = -1;                             /* 1.0.47: COPCON bit 1 as the CPU last wrote it, -1 = unknown */
static uint16_t ARD_R[0x100];                          /* the display registers as the renderer sees them */
static uint32_t ARD_BPL[6], ARD_LC[2];
static ArdSprite ARD_SPR[8], ARD_SPRI[8];              /* ARD_SPRI: the sprites at full DMA (ard_spri_cb) */
static struct { uint32_t pc; int st, skip, skipcmd, jmp; long next; uint16_t w1; int wv, wh, vm, hm, act, list; } ARD_COP;   /* st: 1 FETCH 2 MOVE 3 WAIT_OR_SKIP 4 WAIT1 5 WAIT2 6 waiting 9 wake 7 SKIP1 8 SKIP2 0 off */
static uint16_t ARD_PIX[ARD_LINES][ARD_WIDTH];
static uint16_t ARD_PIXH[ARD_LINES][2 * ARD_WIDTH];    /* hires lines: both pixels of every lowres pixel */
static uint8_t ARD_HR[ARD_LINES];                      /* 1 = the line was drawn in hires (ARD_PIX holds the pair averages) */
static int ARD_PICTURE = 1;                            /* 1.0.86 (SWIV KIT-GAPS 19): 0 = no pixels - the Copper, the DMA slots, the sprite lines and the
                                                          hooks (ard_line_cb, ard_spr_cb, ard_fetch_cb) run on, ARD_PIX / ARD_PIXH keep the last picture */
static int ARD_NEXT = 0;                               /* the next line to draw */
static uint32_t ARD_FPT[6]; static int ARD_FPT_V = -1;
static int ARD_VFLOP = -1;                             /* 1.5.2: the vertical DIW flip-flop (vAmiga: off on VSTOP or line 312, on at VSTART;
                                                          a short frame passes it on); -1 = not known (a start from a state): the window */  /* 1.5.0: the bitplane pointers the last drawn line's fetch started from, and its line (the floating bus) */
static uint8_t ARD_RGB[ARD_SHOT_W * ARD_SHOT_H * 3];
static uint8_t ARD_PAL[0x2000][3];
static int ARD_READY = 0;
static int ARD_SPRW = -1;                             /* 1.0.70: the last write to a sprite's POS / CTL / DATA / DATB (offset - $140), -1 = none */
static int ARD_WR_V = -1, ARD_WR_C = 0;                /* 1.13.6: the line and the cycle of the Copper's write being made (-1: a write from outside - the next line to draw) */
#define ARD_SL_MAX 24                                  /* the sprites of one line: 8 and the ones a mid-line write starts again */
static int ARD_SPR_FULL = 0;                           /* 1 = sprites as if the bitplanes took no slot; 0 = the slot rule like the emulator */
static void (*ard_line_cb)(int v) = 0;
static void (*ard_spr_cb)(int v, const ArdSpriteLine *sl, int n) = 0;
static void (*ard_spri_cb)(int v, const ArdSpriteLine *sl, int n) = 0;
/* 1.0.77: a line's bitplane fetch - n planes from the addresses pt[k] (before the line's modulo), nw words each (words[k][i]
 * as fetched), the first pixel of planes 0, 2, 4 at ARD_PIX column base[0] and of planes 1, 3, 5 at base[1]; hr = hires */
static void (*ard_fetch_cb)(int v, int n, const uint32_t *pt, int nw, const int *base, int hr, uint16_t (*words)[64]) = 0;
static void (*ard_wr_cb)(uint32_t off, uint16_t v) = 0;   /* 1.22.0: every display register write as it takes effect - the Copper's (ARD_WR_V >= 0: its line, ARD_WR_C its cycle) and the ones from outside (ARD_WR_V -1: the next line to draw, ARD_NEXT) */
/* 1.22.0 (arek_displog.h, arek scene analyse): when set, the sources of every lowres pixel drawn, [line * ARD_WIDTH + column] - the playfield's index before sprites
 * and priorities (253 no bitplane data, 255 outside the window) and every sprite's two bits, covered or not (channel k at bits 2k). The one who reads them clears them. */
static uint8_t *ARD_SRC_I = 0; static uint16_t *ARD_SRC_S = 0; static int ARD_SRC_i = 0, ARD_SRC_s = 0;
static int ARD_OVL_ON = 0; static const uint8_t *ARD_OVL = 0; static uint32_t ARD_OVL_LO = 0, ARD_OVL_HI = 0;

static void ard_pal_init(void) {                       /* vAmiga's monitor: YUV matrix, gamma 2.8 in / 2.2 out */
    double y[3] = { 0.299, 0.587, 0.114 }, u[3] = { -0.147, -0.289, 0.436 }, v[3] = { 0.615, -0.515, -0.100 }, m[3][3];
    for (int i = 0; i < 3; i++) { m[0][i] = y[i] + 1.140 * v[i]; m[1][i] = y[i] - 0.396 * u[i] - 0.581 * v[i]; m[2][i] = y[i] + 2.029 * u[i]; }
    static long adj[3][3][256]; int gamma[256];
    for (int o = 0; o < 3; o++) for (int i = 0; i < 3; i++) for (int x = 0; x < 256; x++)
        adj[o][i][x] = lround(m[o][i] * pow(x / 255.0, 2.8) * 255.0 * 65536.0);
    for (int i = 0; i < 256; i++) { double g = pow(i / 255.0, 1 / 2.2) * 255.0; if (g > 255) g = 255; gamma[i] = (int)lround(g); }
    for (int c = 0; c < 0x2000; c++) {
        int rgb8[3] = { ((c >> 8) & 15) << 4, ((c >> 4) & 15) << 4, (c & 15) << 4 };
        if (c & ARD_HALF) for (int i = 0; i < 3; i++) rgb8[i] >>= 1;
        for (int o = 0; o < 3; o++) {
            long acc = adj[o][0][rgb8[0]] + adj[o][1][rgb8[1]] + adj[o][2][rgb8[2]];
            ARD_PAL[c][o] = (uint8_t)gamma[acc < 0 ? 0 : acc > (255L << 16) ? 255 : (int)(acc >> 16)];
        }
    }
    ARD_READY = 1;
}
/* 1.0.66: the Amiga's own converter instead of the monitor - a component has 4 bits, the level is n * 17 ($FFF = 255,
 * $888 = 136; the monitor's table gives 236 and 106); half-bright shifts the 4 bits right first. For a page that shows
 * ard_to_rgb()'s picture; comparisons with the emulator's screenshots keep ard_pal_init(). */
static void ard_pal_dac(void) {
    for (int c = 0; c < 0x2000; c++) for (int o = 0; o < 3; o++) {
        int n = (c >> (8 - 4 * o)) & 15; if (c & ARD_HALF) n >>= 1;
        ARD_PAL[c][o] = (uint8_t)(n * 17);
    }
    ARD_READY = 1;
}
static inline uint16_t ard_rd(uint32_t a) {
    a &= 0x1ffffe;
    if (ARD_OVL_ON && a >= ARD_OVL_LO && a + 1 < ARD_OVL_HI) return (uint16_t)((ARD_OVL[a - ARD_OVL_LO] << 8) | ARD_OVL[a - ARD_OVL_LO + 1]);
#ifdef ARD_RD16
    return ARD_RD16(a);
#else
    return a + 1 < MEMSZ ? (uint16_t)((MEM[a] << 8) | MEM[a + 1]) : 0;
#endif
}
/* 1.10.0: words written while the beam is in their line. A line is drawn once it has ended, from memory as it stands
 * then; a word the blitter stored behind the line's fetch of it was not there for the beam. The host tells every D word
 * it stores for the blitter (ard_wrote: the address, the word before, the line and colour clock of the store) and the
 * fetch of a bitplane word takes the word before the first store behind its own colour clock (ard_rd_at). Tower Assault,
 * level 29: an object drawn by blits that run beside the fetch of its three lines - 32 pixels of a frame. */
#define ARD_WL_MAX 2048
static struct { uint32_t a; uint16_t old; int16_t v, h; } ARD_WL[ARD_WL_MAX];
static int ARD_WL_N = 0;
static void ard_wl_purge(void) { int n = 0; for (int i = 0; i < ARD_WL_N; i++) if (ARD_WL[i].v >= ARD_NEXT) ARD_WL[n++] = ARD_WL[i]; ARD_WL_N = n; }
static void ard_wrote(uint32_t a, uint16_t old, int v, int h) {
    if (v < ARD_NEXT) return;                             /* the line is drawn */
    if (ARD_WL_N == ARD_WL_MAX) { ard_wl_purge(); if (ARD_WL_N == ARD_WL_MAX) return; }
    ARD_WL[ARD_WL_N].a = a & 0x1ffffe; ARD_WL[ARD_WL_N].old = old; ARD_WL[ARD_WL_N].v = (int16_t)v; ARD_WL[ARD_WL_N].h = (int16_t)h; ARD_WL_N++;
}
static inline uint16_t ard_rd_at(uint32_t a, int v, int h) {
    if (ARD_WL_N) {
        a &= 0x1ffffe;
        if (!(ARD_OVL_ON && a >= ARD_OVL_LO && a + 1 < ARD_OVL_HI))
            for (int i = 0; i < ARD_WL_N; i++) if (ARD_WL[i].a == a && (ARD_WL[i].v > v || (ARD_WL[i].v == v && ARD_WL[i].h > h))) return ARD_WL[i].old;
    }
    return ard_rd(a);
}
/* a renderer-only window over chip RAM [lo, hi): the renderer reads `bytes` there instead (on = 0 switches it off) */
static void ard_overlay(uint32_t lo, uint32_t hi, const uint8_t *bytes, int on) { ARD_OVL_LO = lo; ARD_OVL_HI = hi; ARD_OVL = bytes; ARD_OVL_ON = on && bytes; }
static void ard_write(uint32_t off, uint16_t v) {
    off &= 0x1fe;
    if (ard_wr_cb) ard_wr_cb(off, v);
    if (off == 0x096) { ARD_DMACON_WRITE(v); return; }   /* the Copper's DMACON write: set / clear */
    ARD_R[off >> 1] = v;
    if (off >= 0x0e0 && off <= 0x0f6) {
        int k = (off - 0x0e0) >> 2;
        ARD_BPL[k] = !(off & 2) ? (ARD_BPL[k] & 0xffff) | ((uint32_t)(v & 0x1f) << 16) : (ARD_BPL[k] & 0x1f0000) | (v & 0xfffe);
    } else if (off >= 0x120 && off <= 0x13e) {
        for (int q = 0; q < 2; q++) {
            ArdSprite *s = q ? &ARD_SPRI[(off - 0x120) >> 2] : &ARD_SPR[(off - 0x120) >> 2];
            s->pt = !(off & 2) ? (s->pt & 0xffff) | ((uint32_t)(v & 0x1f) << 16) : (s->pt & 0x1f0000) | (v & 0xfffe);
        }
    } else if (off >= 0x140 && off <= 0x17e) {
        for (int q = 0; q < 2; q++) {
            ArdSprite *s = q ? &ARD_SPRI[(off - 0x140) >> 3] : &ARD_SPR[(off - 0x140) >> 3]; int kind = off & 6;
            if (kind == 0) s->pos = v; else if (kind == 2) { s->ctl = v; s->armed = 0; s->vstop = ARD_VSTOP(s); }   /* a CTL write sets VSTOP, disarms */
            /* 1.13.6 (Shadow of the Beast III, KIT-GAP G13): Agnus compares at the write (vAmiga setSPRxPOS / setSPRxCTL: the
             * word arrives two colour clocks behind the write; from cycle $E1 on the line counted is the next one):
             * VSTART = that line switches the sprite's DMA on at once, VSTOP = that line off. The game's Copper sets its
             * parallax sprites up with POS / CTL / PT on the very line they start, before their slots: the line's own
             * update had passed, no data was fetched and nothing drawn - the mountains and clouds of all five worlds
             * (the bus model has had the rule since 1.11.2) */
            if (kind < 4) { int wv = ARD_WR_V >= 0 ? ARD_WR_V : ARD_NEXT, wc = ARD_WR_V >= 0 ? ARD_WR_C : 0, vv = wc + 2 < 0xe1 ? wv : wv + 1;
                if (vv > ARD_VBLANK_END) { if (ARD_VSTART(s) == vv) s->dma = 1; if (s->vstop == vv) s->dma = 0; } }
            else if (kind == 4) { s->da = v; s->armed = 1; } else s->db = v;   /* 1.0.69 (Turrican II KIT-GAP 36): a write to SPRxDATA arms Denise with that word, SPRxDATB sets the other - a Copper that zeroes them behind a DMACON SPREN off leaves no stripe */
        }
        ARD_SPRW = (int)(off - 0x140);                 /* 1.0.70: the line being drawn takes it from the write's pixel on (ard_sprite_change) */
    } else if (off >= 0x080 && off <= 0x086) {
        int k = (off - 0x080) >> 2;
        ARD_LC[k] = !(off & 2) ? (ARD_LC[k] & 0xffff) | ((uint32_t)(v & 0x1f) << 16) : (ARD_LC[k] & 0x1f0000) | (v & 0xfffe);
        if (!ARD_COP.act && ARD_COP.list == k && ARD_COP.st) ARD_COP.pc = ARD_LC[k] & 0x1ffffe;   /* 1.7.5: vAmiga pokeCOP1LC - a Copper that has not run in this frame takes the new address at once (as the bus model) */
    }
}
/* 1.0.43: the renderer as at the first start - its registers, pointers, the Copper and the sprites' state */
static void ard_reset(void) {
    memset(ARD_R, 0, sizeof ARD_R); memset(ARD_BPL, 0, sizeof ARD_BPL); memset(ARD_LC, 0, sizeof ARD_LC);
    memset(ARD_SPR, 0, sizeof ARD_SPR); memset(ARD_SPRI, 0, sizeof ARD_SPRI); memset(&ARD_COP, 0, sizeof ARD_COP);
    memset(ARD_HR, 0, sizeof ARD_HR); ARD_NEXT = 0; ARD_LAST = 311; ARD_CDANG = -1; ARD_VFLOP = -1;
}
static int ard_dma(uint16_t bits);
/* 1.16.3 (Shadow of the Beast III, KIT-GAP G18): the words the Copper fetched in this frame, in the order of the fetches,
 * each with the value it read. A page that draws a frame from a copy of memory made at the frame's END runs the list
 * as it stands then - a word the CPU (or the blitter) changed AFTER the Copper had read it is a frame early there: the
 * game rewrites three colours of its list on line 145 that the Copper took on line 38, and the picture from the state
 * showed the new colours one frame before the engine's (389 pixels). ard_cop_restore() puts the frame's own words back
 * into such a copy; ard_cop_seen() lists them. Valid from the frame's end (h_frame_done_cb, ENGINE_FRAME_RECORD) to the
 * next frame's first fetch. A word read more than once in a frame and changed between two reads has the value of its
 * last read. */
#ifndef ARD_COPSEEN
#define ARD_COPSEEN 32768
#endif
static uint32_t ARD_CS_A[ARD_COPSEEN]; static uint16_t ARD_CS_V[ARD_COPSEEN]; static int ARD_CS_N = 0; static long ARD_CS_LOST = 0;
static inline uint16_t ard_cop_rd(uint32_t a) {
    uint16_t w = ard_rd(a);
    if (ARD_CS_N < ARD_COPSEEN) { ARD_CS_A[ARD_CS_N] = a & 0x1ffffe; ARD_CS_V[ARD_CS_N++] = w; } else ARD_CS_LOST++;
    return w;
}
/* the fetched words that memory no longer holds: up to max (address, the value the Copper read), a word once (its last
 * read); returns how many there are (also when max is smaller) */
static int ard_cop_seen(uint32_t *addr, uint16_t *val, int max) {
    int n = 0;
    for (int i = ARD_CS_N - 1; i >= 0; i--) {
        uint32_t a = ARD_CS_A[i]; if (ard_rd(a) == ARD_CS_V[i]) continue;
        int dup = 0; for (int j = i + 1; j < ARD_CS_N && !dup; j++) dup = ARD_CS_A[j] == a;   /* a later read of the word decides */
        if (dup) continue;
        if (n < max) { addr[n] = a; val[n] = ARD_CS_V[i]; }
        n++;
    }
    return n;
}
/* a copy of chip RAM (len bytes from address 0) as this frame's Copper saw its list: the words it read are written over
 * what the copy holds now; returns how many words that changed */
static int ard_cop_restore(uint8_t *copy, uint32_t len) {
    int n = 0;
    for (int i = 0; i < ARD_CS_N; i++) { uint32_t a = ARD_CS_A[i]; if (a + 1 >= len) continue;
        uint16_t cur = (uint16_t)((copy[a] << 8) | copy[a + 1]);
        if (cur != ARD_CS_V[i]) { copy[a] = (uint8_t)(ARD_CS_V[i] >> 8); copy[a + 1] = (uint8_t)ARD_CS_V[i]; n++; } }
    return n;
}
static void ard_frame_start(void) {
    ARD_CS_N = 0; ARD_CS_LOST = 0;                     /* 1.16.3: a new frame's fetches */
    ARD_COP.pc = ARD_LC[0] & 0x1ffffe; ARD_COP.st = 1; ARD_COP.next = 2; ARD_COP.skip = 0; ARD_COP.skipcmd = 0;   /* COP_VBLANK: the fetch at cycle 2 */
    ARD_COP.act = ard_dma(0x0280); ARD_COP.list = 0;   /* 1.7.5: vAmiga's activeInThisFrame - Copper DMA at COP_VBLANK (a COP1LC written behind the frame's end does not move it) */
    ARD_NEXT = 0;                                      /* the sprites keep their state: Agnus forces VSTOP on line 25 */
    ARD_WL_N = 0;
}
/* the Copper as vAmiga's CopperEvents run it (and as the bus model does): every step needs a free bus cycle - even, not
 * taken by the bitplanes, not $E0 - and the next step comes two cycles later: FETCH (word 1), MOVE or WAIT_OR_SKIP (word
 * 2), then for a WAIT two more free cycles (WAIT1, WAIT2) before its comparator first runs, on the beam two colour clocks
 * ahead of the current line (h - $E0 in the line's last three cycles), vertically the line's low byte. Passing at once,
 * the next fetch follows two cycles later; otherwise the Copper wakes in the first cycle the comparator passes (any
 * cycle) and fetches two cycles after the first free even one. So a WAIT whose words end a line is first compared on the
 * next line (WAIT 255,$DE then WAIT $21,0 passes on line 289, G36). A SKIP takes SKIP1 and SKIP2 and its comparator runs
 * at the next fetch: true, it drops a MOVE that follows (a WAIT clears it, as the emulator does). $FFFF $FFFE ends it. */
static int ard_compare(int v, int c) {
    int vb = (v & 0xff) & ARD_COP.vm, wv = ARD_COP.wv & ARD_COP.vm;
    if (vb != wv) return vb > wv;
    int hc = c < 0xe0 ? c + 2 : c - 0xe0;
    return (hc & ARD_COP.hm) >= (ARD_COP.wh & ARD_COP.hm);
}
static void ard_copper(int v, int c, int busy) {
    long t = (long)v * ARD_CCKS + c; int st = ARD_COP.st;
    if (!st || t < ARD_COP.next) return;
    if (!ard_dma(0x0280)) return;                      /* 1.7.5: without Copper DMA it stands where it is (vAmiga: no bus for it; the bus model alike) */
    if (st == 6) {                                     /* waiting: the first cycle the comparator passes wakes it */
        if (!ard_compare(v, c)) { ARD_COP.next = t + 1; return; }
        st = ARD_COP.st = 9;
    }
    /* 1.0.73 (vAmiga COP_JMP1 / COP_JMP2): a MOVE to COPJMP1 / COPJMP2 is followed by two more steps before the new list's
     * first fetch - one two cycles later whatever the bus does (one cycle later from $E0), one in the next free cycle */
    if (st == 10) { ARD_COP.st = 11; ARD_COP.next = t + (c == 0xe0 ? 1 : 2); return; }
    if (st == 11) { if (busy || c == 0xe0) { ARD_COP.next = t + 1; return; }
                    ARD_COP.pc = ARD_LC[ARD_COP.jmp] & 0x1ffffe; ARD_COP.list = ARD_COP.jmp; ARD_COP.st = 1; ARD_COP.next = t + 2; return; }
    int free = !(c & 1) && !busy && (c != 0xe0 || st == 9);
    if (!free) { ARD_COP.next = t + 1; return; }
    switch (st) {
    case 9: ARD_COP.st = 1; break;                     /* awake in a free even cycle: the fetch two cycles later */
    case 1:                                            /* FETCH: the first word */
        ARD_COP.act = 1;
        ARD_COP.w1 = ard_cop_rd(ARD_COP.pc); ARD_COP.pc += 2;
        if (ARD_COP.skipcmd) { ARD_COP.skip = ard_compare(v, c); ARD_COP.skipcmd = 0; }
        ARD_COP.st = (ARD_COP.w1 & 1) ? 3 : 2; break;
    case 2: {                                          /* MOVE: the second word, the write */
        uint16_t w2 = ard_cop_rd(ARD_COP.pc); ARD_COP.pc += 2; ARD_COP.st = 1;
        uint32_t off = ARD_COP.w1 & 0x1fe;
        if (off < 0x040 || (off < 0x080 && ARD_CDANG == 0)) { ARD_COP.st = 0; return; }   /* 1.0.47: an illegal MOVE stops the Copper for the frame (as the bus model) */
        if (ARD_COP.skip) { ARD_COP.skip = 0; break; }
        if (off == 0x088 || off == 0x08a) { ARD_COP.jmp = (int)((off - 0x088) >> 1); ARD_COP.st = 10; }
        else ard_write(off, w2);
        break; }
    case 3: {                                          /* WAIT_OR_SKIP: the second word */
        uint16_t w1 = ARD_COP.w1, w2 = ard_cop_rd(ARD_COP.pc); ARD_COP.pc += 2;
        if (w1 == 0xffff && w2 == 0xfffe) { ARD_COP.st = 0; return; }
        ARD_COP.wv = w1 >> 8; ARD_COP.wh = w1 & 0xfe; ARD_COP.vm = ((w2 >> 8) & 0x7f) | 0x80; ARD_COP.hm = w2 & 0xfe;
        ARD_COP.st = (w2 & 1) ? 7 : 4; break; }
    case 4: ARD_COP.st = 5; break;                     /* WAIT1 */
    case 5:                                            /* WAIT2: the comparator for the first time */
        ARD_COP.skip = 0;
        if (ard_compare(v, c)) ARD_COP.st = 1; else { ARD_COP.st = 6; ARD_COP.next = t + 1; return; }
        break;
    case 7: ARD_COP.st = 8; break;                     /* SKIP1 */
    case 8: ARD_COP.st = 1; ARD_COP.skipcmd = 1; break;   /* SKIP2: the comparator runs at the next fetch */
    }
    ARD_COP.next = t + 2;
}
/* 1.7.5 (ABTA, the game's start: COP1LC, DMACON, then move.w COPJMP1 on line 310): a COPJMP1 / COPJMP2 strobe by the CPU at
 * colour clock t of the frame (the clock behind its slot) - the Copper asks for the bus from there, as after its own MOVE
 * (vAmiga COP_REQ_DMA, the bus model's state 6). The renderer's Copper never took it: the new list ran a frame late, and
 * its BPLCON0 without LACE came after the frame's end - the host toggled the field (313 lines, vAmiga 312) */
static void ard_copjmp(int jmp, long t) { ARD_COP.jmp = jmp; ARD_COP.st = 11; ARD_COP.next = t; ARD_COP.skip = 0; ARD_COP.skipcmd = 0; }
/* 1.11.1 (ABTA KIT-GAP G22): the Copper as a capture found it in the middle of a frame - at its instruction `pc`, n words
 * of it fetched (w1, w2), from colour clock t of the frame on. A WAIT goes on waiting, a MOVE that is whole has been made
 * (the capture's registers hold it). Before, the renderer ran the list at COP1LC again from the capture's line. */
static void ard_copper_state(uint32_t pc, int n, uint16_t w1, uint16_t w2, long t) {
    ARD_COP.act = 1; ARD_COP.skip = 0; ARD_COP.skipcmd = 0; ARD_COP.w1 = w1; ARD_COP.next = t;
    if (n >= 4) {
        ARD_COP.pc = (pc + 4) & 0x1ffffe;
        if (!(w1 & 1)) ARD_COP.st = 1;
        else if (w1 == 0xffff && w2 == 0xfffe) ARD_COP.st = 0;
        else { ARD_COP.wv = w1 >> 8; ARD_COP.wh = w1 & 0xfe; ARD_COP.vm = ((w2 >> 8) & 0x7f) | 0x80; ARD_COP.hm = w2 & 0xfe; ARD_COP.st = (w2 & 1) ? 7 : 6; }
    } else if (n >= 2) { ARD_COP.pc = (pc + 2) & 0x1ffffe; ARD_COP.st = (w1 & 1) ? 3 : 2; }
    else { ARD_COP.pc = pc & 0x1ffffe; ARD_COP.st = 1; }
}
static uint16_t ard_avg12(uint16_t a, uint16_t b) {       /* two hires pixels in one lowres pixel */
    return (uint16_t)(((((a >> 8) & 15) + ((b >> 8) & 15) + 1) >> 1 << 8) | ((((a >> 4) & 15) + ((b >> 4) & 15) + 1) >> 1 << 4) | (((a & 15) + (b & 15) + 1) >> 1));
}
/* the colour of lowres pixel h (sub 0/1: the hires half of it); ham = the line's HAM chain state; vwin = the line lies in
 * the display window (outside it, vertically or horizontally, everything is COLOR00) */
static uint16_t ard_pixel(int h, uint16_t words[6][64], int nw, const int base[2], int n, const ArdSpriteLine *sl, int ns, int sub, uint16_t *ham, int vwin) {
    uint16_t con0 = ARD_R[0x100 >> 1], con2 = ARD_R[0x104 >> 1]; int dual = !!(con0 & 0x400);
    int pf1 = 0, pf2 = 0, idx = 0;
    int diwstrt = ARD_R[0x08e >> 1] ? ARD_R[0x08e >> 1] : 0x2c81, diwstop = ARD_R[0x090 >> 1] ? ARD_R[0x090 >> 1] : 0x2cc1;
    int inwin = vwin && (diwstrt & 0xff) <= h && h < ((diwstop & 0xff) | 0x100);
    if (ARD_SRC_I) { ARD_SRC_i = 255; ARD_SRC_s = 0; }
    if (!inwin) { if (ham && n == 6 && (con0 & 0x0800)) *ham = ARD_R[0x180 >> 1] & 0xfff; return ARD_R[0x180 >> 1] & 0xfff; }
    if (nw) {
        for (int k = 0; k < n; k++) { int i = h - base[k & 1]; if (sub >= 0) i = 2 * i + sub; if (i >= 0 && i < nw * 16) idx |= ((words[k][i >> 4] >> (15 - (i & 15))) & 1) << k; }
        if (dual) { pf1 = (idx & 1) | (idx >> 1 & 2) | (idx >> 2 & 4); pf2 = (idx >> 1 & 1) | (idx >> 2 & 2) | (idx >> 3 & 4); }
    }
    if (ARD_SRC_I) {                                   /* 1.22.0: the pixel's sources for the display log */
        int sv = 0;
        for (int j = 0; j < ns; j++) { const ArdSpriteLine *x = &sl[j]; if (x->hs <= h && h < x->hs + 16) { int b = 15 - (h - x->hs); sv |= (((x->da >> b) & 1) | (((x->db >> b) & 1) << 1)) << (2 * x->k); } }
        ARD_SRC_i = nw ? idx : 253; ARD_SRC_s = sv;
    }
    int spc = -1, spair = 4;
    for (int j = 0; j < ns; j++) {
        const ArdSpriteLine *x = &sl[j];
        if ((x->k & 1) && x->att) continue;
        if (x->hs <= h && h < x->hs + 16) {
            int b = 15 - (h - x->hs), s = ((x->da >> b) & 1) | (((x->db >> b) & 1) << 1), col;
            const ArdSpriteLine *mate = 0;
            if (!(x->k & 1)) for (int q = 0; q < ns; q++) if (sl[q].k == x->k + 1 && sl[q].att) { mate = &sl[q]; break; }
            if (mate) { s |= (((mate->da >> b) & 1) << 2) | (((mate->db >> b) & 1) << 3); col = 16 + s; }
            else col = 16 + 4 * (x->k >> 1) + s;
            if (s) { spc = col; spair = x->k >> 1; break; }   /* lower numbered sprites win */
        }
    }
    if (dual) {
        int pf2pri = !!(con2 & 0x40);
        int nz[2], col[2], pri[2];
        if (pf2pri) { nz[0] = pf2; col[0] = 8 + pf2; pri[0] = (con2 >> 3) & 7; nz[1] = pf1; col[1] = pf1; pri[1] = con2 & 7; }
        else { nz[0] = pf1; col[0] = pf1; pri[0] = con2 & 7; nz[1] = pf2; col[1] = 8 + pf2; pri[1] = (con2 >> 3) & 7; }
        for (int i = 0; i < 2; i++) {
            if (spc >= 0 && spair < pri[i]) return ARD_R[(0x180 >> 1) + spc] & 0xfff;
            if (nz[i]) return ARD_R[(0x180 >> 1) + col[i]] & 0xfff;
        }
        return spc >= 0 ? ARD_R[(0x180 >> 1) + spc] & 0xfff : ARD_R[0x180 >> 1] & 0xfff;
    }
    int pri = (con2 >> 3) & 7;
    /* 1.0.59 (SWIV's score line): PF2P above 4 is not a priority - OCS Denise then ignores planes 1-4 wherever plane 5 is
     * set (colour 16; 16 half-bright with plane 6), except in HAM (vAmiga translateSPF, vAmigaTS invprio0-3) */
    if (pri > 4 && (idx & 16) && !(n == 6 && (con0 & 0x0800))) idx &= 0x30;
    if (n == 6 && (con0 & 0x0800) && ham) {            /* HAM6 */
        int c = idx & 15, ctl = (idx >> 4) & 3; uint16_t prev = *ham;
        uint16_t col = ctl == 0 ? (ARD_R[(0x180 >> 1) + c] & 0xfff) : ctl == 1 ? (uint16_t)((prev & 0xff0) | c)
            : ctl == 2 ? (uint16_t)((prev & 0x0ff) | (c << 8)) : (uint16_t)((prev & 0xf0f) | (c << 4));
        *ham = col;
        if (spc >= 0 && (spair < pri || !idx)) return ARD_R[(0x180 >> 1) + spc] & 0xfff;
        return col;
    }
    if (spc >= 0 && (spair < pri || !idx)) return ARD_R[(0x180 >> 1) + spc] & 0xfff;
    if (n == 6 && !(con0 & 0x0c00) && (idx & 32)) return (ARD_R[(0x180 >> 1) + (idx & 31)] & 0xfff) | ARD_HALF;
    return ARD_R[(0x180 >> 1) + idx] & 0xfff;
}
static const int ARD_PLANE_AT[8] = { 99, 4, 6, 2, 99, 3, 5, 1 };
static const int ARD_PLANE_AT_HR[4] = { 4, 2, 3, 1 };    /* hires: a block of 4 CCK */
/* DMACON 0 means "not known" to the offline renderer (a capture without the register): DMA counts as on. A host knows
 * its DMACON (ARD_DMACON_KNOWN 1, set by arek_host.h): 0 is what move.w #$7fff,$dff096 leaves, and nothing is fetched. */
#ifndef ARD_DMACON_KNOWN
#define ARD_DMACON_KNOWN 0
#endif
static int ard_dma(uint16_t bits) { return (ARD_DMACON || ARD_DMACON_KNOWN) ? (ARD_DMACON & bits) == bits : 1; }
static int ard_sdma(void) { return ard_dma(0x220); }   /* sprite DMA: SPREN and DMAEN */
static int ard_bdma(void) { return ard_dma(0x300); }   /* 1.0.40: bitplane DMA: BPLEN and DMAEN - off: no fetch, the pointers stay, the line shows the background (measured: selftest display, lines $74-$79) */
static inline uint16_t ard_sprite_word(ArdSprite *s) { uint16_t w = ard_rd(s->pt); s->pt = (s->pt + 2) & 0x1ffffe; return w; }
/* Agnus sets the sprite's DMA state for line v (1.13.6: near the end of the line before, see ard_line): line 25 forces VSTOP
 * (with sprite DMA on), the last line stops the DMA, otherwise VSTART starts it and VSTOP stops it */
static void ard_sprite_line(ArdSprite *s, int v) {
    if (v == ARD_VBLANK_END) { if (ard_sdma()) s->vstop = ARD_VBLANK_END; }
    else if (v == ARD_LAST) s->dma = 0;
    else if (v > ARD_VBLANK_END) { if (v == ARD_VSTART(s)) s->dma = 1; if (v == s->vstop) s->dma = 0; }
}
/* one of the sprite's two slots on line v (second = the $17 + 4n one); free = the slot is served */
static void ard_sprite_slot(ArdSprite *s, int v, int second, int free) {
    if (v == s->vstop) {
        s->dma = 0;
        if (free && !second) s->pos = ard_sprite_word(s);
        else if (free) { s->ctl = ard_sprite_word(s); s->armed = 0; s->vstop = ARD_VSTOP(s); }
    } else if (s->dma && free) {
        if (!second) { s->da = ard_sprite_word(s); s->armed = 1; } else s->db = ard_sprite_word(s);
    }
}
static int ard_sprite_lines(ArdSprite *spr, ArdSpriteLine *sl) {   /* the armed sprites as Denise draws them on this line */
    int ns = 0;
    for (int k = 0; k < 8; k++) { ArdSprite *s = &spr[k]; if (!s->armed) continue;
        sl[ns].k = k; sl[ns].hs = (((s->pos & 0xff) << 1) | (s->ctl & 1)) + 1; sl[ns].da = s->da; sl[ns].db = s->db; sl[ns].att = (s->ctl >> 7) & 1; ns++; }
    return ns;
}
/* 1.0.70 (Turrican II KIT-GAP 36, the bar's first line): a Copper write to a sprite's registers behind the line's slots, as
 * Denise takes it (vAmiga's sprChanges): SPRxDATA / SPRxDATB count from lowres pixel 2c + 2 on, SPRxPOS / SPRxCTL from 2c + 3.
 * A sprite whose start lies before that pixel has loaded its shifter and keeps this line's picture; one that starts at or
 * behind it shows the new words - or nothing when the write disarmed it or moved its start back before the pixel; a start
 * moved further right behind a picture already loaded draws the sprite a second time on the line. */
static int ard_sprite_change(ArdSpriteLine *sl, int ns, int k, int p) {
    ArdSprite *s = &ARD_SPR[k]; int at = -1, ins = 0;
    for (; ins < ns && sl[ins].k <= k; ins++) if (sl[ins].k == k) at = ins;
    int hs = (((s->pos & 0xff) << 1) | (s->ctl & 1)) + 1, on = s->armed && hs >= p;
    if (at >= 0 && sl[at].hs >= p) {                   /* not loaded yet */
        if (on) { sl[at].hs = hs; sl[at].da = s->da; sl[at].db = s->db; sl[at].att = (s->ctl >> 7) & 1; return ns; }
        memmove(&sl[at], &sl[at + 1], (size_t)(ns - at - 1) * sizeof *sl); return ns - 1;
    }
    if (!on || ns >= ARD_SL_MAX) return ns;
    memmove(&sl[ins + 1], &sl[ins], (size_t)(ns - ins) * sizeof *sl);
    sl[ins].k = k; sl[ins].hs = hs; sl[ins].da = s->da; sl[ins].db = s->db; sl[ins].att = (s->ctl >> 7) & 1;
    return ns + 1;
}
static void ard_line(int v) {
    if (ard_line_cb) ard_line_cb(v);
    ArdSpriteLine sl[ARD_SL_MAX]; int ns = 0;
    uint16_t ham = ARD_R[0x180 >> 1] & 0xfff;           /* the HAM chain starts the line at COLOR00 */
    ARD_HR[v] = 0;
    uint16_t con0 = ARD_R[0x100 >> 1];
    int diwstrt = ARD_R[0x08e >> 1] ? ARD_R[0x08e >> 1] : 0x2c81, diwstop = ARD_R[0x090 >> 1] ? ARD_R[0x090 >> 1] : 0x2cc1;
    int v0 = diwstrt >> 8, sv = diwstop >> 8, v1w = sv | ((sv & 0x80) ? 0 : 0x100);
    if (ARD_VFLOP < 0) ARD_VFLOP = v0 <= v && v < v1w;
    if (v == v1w || v == 312) ARD_VFLOP = 0; else if (v == v0) ARD_VFLOP = 1;
    int vwin = ARD_VFLOP;
    int bpl_line = ((con0 >> 12) & 7) && vwin && (ARD_DMACON & 0x300) == 0x300;   /* bitplane DMA takes slots this line (DMACON known) */
    static uint16_t words[6][64]; int nw = 0, fetch = 0, fetch_end = 0, nplanes = 0, base[2] = { 0, 0 }, hr = 0;
    for (int c = 0; c < ARD_CCKS; c++) {
        int ddfstrt = ARD_R[0x092 >> 1] ? ARD_R[0x092 >> 1] : 0x38, ddfstop = ARD_R[0x094 >> 1] ? ARD_R[0x094 >> 1] : 0xd0;
        /* 1.13.6 (Shadow of the Beast III, KIT-GAP G13): Agnus sets the sprites' DMA for the line to come before this line
         * ends (vAmiga updateSpriteDMA: the event DAS_SDMA in cycle $E1; a register's word arrives two cycles behind
         * its write, so among the writes it stands at $DF), not at that line's start: a CTL written behind it (the
         * game: SPR3CTL in cycle $E2 of the line before the sprite's VSTOP, with a later VSTOP) does not take the stop
         * back - no data is fetched on the old VSTOP line */
        if (c == 0xdf) for (int k = 0; k < 8; k++) { ard_sprite_line(&ARD_SPR[k], v + 1); ard_sprite_line(&ARD_SPRI[k], v + 1); }
        if (c >= 0x15 && c <= 0x33 && !((c - 0x15) & 1) && v >= ARD_VBLANK_END && v < ARD_LAST) {   /* a sprite's DMA slot */
            int k = (c - 0x15) >> 2, second = ((c - 0x15) >> 1) & 1, sd = ard_sdma();
            ard_sprite_slot(&ARD_SPR[k], v, second, sd && (ARD_SPR_FULL || !(bpl_line && c >= ddfstrt - 1)));
            ard_sprite_slot(&ARD_SPRI[k], v, second, sd);   /* every slot served */
        }
        if (c == 0x34) {
            ns = ard_sprite_lines(ARD_SPR, sl);
            if (ard_spr_cb) ard_spr_cb(v, sl, ns);
            if (ard_spri_cb) { ArdSpriteLine si[8]; int nsi = ard_sprite_lines(ARD_SPRI, si); ard_spri_cb(v, si, nsi); }
        }
        if (c == ddfstrt) {
            uint16_t con0 = ARD_R[0x100 >> 1]; int n = (con0 >> 12) & 7;
            int diwstrt = ARD_R[0x08e >> 1] ? ARD_R[0x08e >> 1] : 0x2c81, diwstop = ARD_R[0x090 >> 1] ? ARD_R[0x090 >> 1] : 0x2cc1;
            int v0 = diwstrt >> 8, sv = diwstop >> 8, v1 = sv | ((sv & 0x80) ? 0 : 0x100);
            hr = !!(con0 & 0x8000);
            if (v == v1) ARD_VFLOP = 0; else if (v == v0) ARD_VFLOP = 1;   /* 1.5.2: a DIW written on this line before the fetch */
            if (n && ARD_VFLOP && ard_bdma()) {
                nw = (ddfstop - ddfstrt) / 8 + 1; if (hr) nw *= 2; if (nw > 64) nw = 64;
                if (n > (hr ? 4 : 6)) n = hr ? 4 : 6;
                { static const int LQ[6] = { 7, 3, 5, 1, 6, 2 }, HQ[4] = { 3, 1, 2, 0 };   /* a plane's slot in its unit (ARD_PLANE_AT) */
                  for (int k = 0; k < n; k++) for (int i = 0; i < nw; i++)
                      words[k][i] = ard_rd_at(ARD_BPL[k] + 2 * i, v, hr ? ddfstrt + 4 * i + HQ[k] : ddfstrt + 8 * i + LQ[k]); }   /* 1.10.0 */
                uint32_t pt[6]; for (int k = 0; k < n; k++) pt[k] = ARD_FPT[k] = ARD_BPL[k];
                ARD_FPT_V = v;
                for (int k = 0; k < n; k++) { int16_t mod = (int16_t)ARD_R[((k % 2 == 0) ? 0x108 : 0x10a) >> 1]; ARD_BPL[k] = (ARD_BPL[k] + 2 * nw + mod) & 0x1ffffe; }
                uint16_t con1 = ARD_R[0x102 >> 1]; int start = 2 * ddfstrt + 17, ofs = 2 * (ddfstrt & 7);
                if (hr) { start = 2 * ddfstrt + 9; ofs = 0; }   /* hires $3C = lowres $38: the same first pixel */
                base[0] = start + (((con1 & 15) + ofs) & 15); base[1] = start + ((((con1 >> 4) & 15) + ofs) & 15);
                if (ard_fetch_cb) ard_fetch_cb(v, n, pt, nw, base, hr, words);   /* 1.0.77: the scene recorder (arek_scene.h) */
                fetch_end = ddfstrt + (hr ? 4 : 8) * nw; nplanes = n; fetch = 1;
                if (hr && ARD_PICTURE) { ARD_HR[v] = 1; for (int x = 0; x < 4 * c; x++) ARD_PIXH[v][x] = ARD_PIX[v][x >> 1]; }
            } else fetch = -1;
        }
        {                                              /* the Copper: free even cycles not taken by bitplane DMA */
            int busy = 0;
            if (!(c & 1) && fetch == 1 && ddfstrt <= c && c < fetch_end) {
                if (hr) busy = ARD_PLANE_AT_HR[(c - ddfstrt) & 3] <= nplanes;
                else busy = ARD_PLANE_AT[(c - ddfstrt) & 7] <= nplanes;   /* 1.0.70: the even slots no plane takes are the Copper's (0 and 4 always; slot 4 counted as taken below 6 planes before - a MOVE inside the fetch came 2-6 CCK late) */
            }
            ARD_SPRW = -1; ARD_WR_V = v; ARD_WR_C = c; ard_copper(v, c, busy); ARD_WR_V = -1;
            if (ARD_SPRW >= 0 && c >= 0x34) ns = ard_sprite_change(sl, ns, ARD_SPRW >> 3, 2 * c + ((ARD_SPRW & 4) ? 2 : 3));
        }
        if (ARD_PICTURE) for (int h = 2 * c; h <= 2 * c + 1; h++) {
            if (hr && fetch == 1) {
                uint16_t a = ard_pixel(h, words, nw, base, nplanes, sl, ns, 0, &ham, vwin), b = ard_pixel(h, words, nw, base, nplanes, sl, ns, 1, &ham, vwin);
                ARD_PIXH[v][2 * h] = a; ARD_PIXH[v][2 * h + 1] = b; ARD_PIX[v][h] = ard_avg12(a, b);
            } else {
                /* 1.0.40: sprites show from the line's first bitplane word on (BPL1DAT): none on a line without a fetch */
                ARD_PIX[v][h] = ard_pixel(h, words, fetch == 1 ? nw : 0, base, nplanes, sl, fetch == 1 ? ns : 0, -1, &ham, vwin);
                if (ARD_SRC_I) { ARD_SRC_I[v * ARD_WIDTH + h] = (uint8_t)ARD_SRC_i; ARD_SRC_S[v * ARD_WIDTH + h] = (uint16_t)ARD_SRC_s; }
                if (ARD_HR[v]) ARD_PIXH[v][2 * h] = ARD_PIXH[v][2 * h + 1] = ARD_PIX[v][h];
            }
        }
    }
}
/* every line before v */
static void ard_until(int v) { if (v > ARD_LINES) v = ARD_LINES; while (ARD_NEXT < v) ard_line(ARD_NEXT++); if (ARD_WL_N) ard_wl_purge(); }
static void ard_to_rgb(void) {
    if (!ARD_READY) ard_pal_init();
    for (int y = 0; y < ARD_SHOT_H; y++) {
        int v = y + 26; uint8_t *o = ARD_RGB + y * ARD_SHOT_W * 3;
        for (int x = 0; x < ARD_SHOT_W; x++, o += 3) {
            int h = (x + 196) >> 1; uint16_t c = v >= ARD_LINES || h >= ARD_WIDTH ? 0 : ARD_HR[v] ? ARD_PIXH[v][x + 196] : ARD_PIX[v][h];
            o[0] = ARD_PAL[c][0]; o[1] = ARD_PAL[c][1]; o[2] = ARD_PAL[c][2];
        }
    }
}
#endif
