/* arek_bus_glue.h - the bus model (arek_bus.h) behind the hooks of a kit translation (amiga-re-kit).
 *
 * Include it ONCE, after the generated translation (it needs M68 and, with `recomp --bus-table`, the bus table) and build the
 * translation with -DTICK_HOOK -DBUS_HOOK: the runtime then calls tick_hook() per instruction, bus_access_hook() per CPU
 * access to the chip bus (RAM, custom registers), bus_blit_hook() at BLTSIZE and bus_bbusy_hook() when the game reads
 * DMACONR. This file turns them into model calls and keeps the CPU's time (CCK slots from the start of the frame).
 *
 * The host:
 *   static uint8_t OWN[313 * 227]; static uint16_t REGS[0x100];           // REGS: the game's custom registers as the host keeps them
 *   arek_glue_init(227, 313, 313, OWN, REGS, my_rd16, ctx);              // once; cop_default etc. through arek_glue_bus()
 *   per frame: arek_glue_frame(lines);  ... run the translated frame routine ...  if (arek_glue_time() >= frame_slots) overrun
 *   audio slots: arek_bus_mark(arek_glue_bus(), slot, AREK_BUS_AUDIO + n) from the host's Paula model
 * CIA accesses are not on the chip bus: a host that routes them through rd/wr should map them with arek_glue_slow().
 * The blitter's own memory traffic (run_blit) is not a CPU access: the runtime reads and writes it raw (0.5.17).
 * Interrupt entry (44 clocks, 7 accesses) and the audio DMA slots are the host's: arek_glue_interrupt(), arek_bus_mark().
 * Without BUS_TAB (no --bus-table) every instruction counts its opcode word as its only prefetch and no internal cycles
 * before the accesses - coarse, but the time still moves.
 *
 * BUS_TAB[i] = {words, extra, flags}; flags (arek.m68k.timing): 1 a taken short branch reads one more word (clocks 10),
 * 2 an expired dbcc reads one more (clocks 14), 4 a jump spends its internal cycles before its accesses, 8 -(An)/d8(An,Xn)
 * wait 2 cycles before the operand, 16 jsr/bsr push two words after the jump, bits 5-6 (1.0.47) = how many of the
 * instruction's reads come at its end, after its internal clocks (move to SR / CCR, andi/ori/eori to SR / CCR, lea d8(An,Xn)). */
#ifndef AREK_BUS_GLUE_H
#define AREK_BUS_GLUE_H
#include <stdlib.h>
#include <string.h>
#include "arek_bus.h"

static struct { ArekBus bus; double t; int ready; uint32_t insn_words; } AREK_GLUE;   /* insn_words (1.9.1): the running instruction's length from its table row, 0 = no row */

static inline ArekBus *arek_glue_bus(void) { return &AREK_GLUE.bus; }
static inline double arek_glue_time(void) { return AREK_GLUE.t; }
static inline void arek_glue_set_time(double t) { AREK_GLUE.t = t; }

static inline void arek_glue_init(int hpos, int lines, int maxlines, uint8_t *own, uint16_t *regs, arek_bus_rd16_fn rd16, void *ctx) {
    arek_bus_init(&AREK_GLUE.bus, hpos, lines, maxlines, own, regs, rd16, ctx);
    AREK_GLUE.t = 0; AREK_GLUE.ready = 1;
}

/* Start of a frame: the CPU's time wraps by the previous frame's length (an overrun carries into the new frame). */
static inline void arek_glue_frame(int lines) {
    double len = (double)AREK_GLUE.bus.lines * AREK_GLUE.bus.hpos;
    AREK_GLUE.t = AREK_GLUE.t > len ? AREK_GLUE.t - len : 0;
    arek_bus_frame(&AREK_GLUE.bus, lines);
}
/* 1.0.56: after arek_glue_frame AND after the host has put its own DMA into the new map (arek_paula_frame, the disk's
 * slots): the accesses of the instruction that crossed the frame's end and found no slot (a blit that holds the bus)
 * wait on in the new frame. Before the host's marks the blit would take the audio and disk slots of the first lines. */
static inline void arek_glue_frame_carry(void) { AREK_GLUE.t = arek_bus_frame_carry(&AREK_GLUE.bus, AREK_GLUE.t); }

/* An access off the chip bus (CIA: 7 CCK on the E clock) counted against the current instruction. */
static inline void arek_glue_slow(double cck) { if (AREK_GLUE.ready) AREK_GLUE.t = arek_bus_slow(&AREK_GLUE.bus, AREK_GLUE.t, cck); }

/* Clocks without bus accesses (the CPU idles, the bus is free). */
static inline void arek_glue_add_clocks(uint32_t clocks) { AREK_GLUE.t += clocks * 0.5; }

/* Interrupt entry: 44 clocks with 7 bus accesses (68000 UM 44(5/3): 3 stack writes, 2 vector reads, 2 prefetches) that
 * compete for slots like an instruction's; the handler's instructions then count like any others (Superfrog). */
static inline void arek_glue_interrupt(void) {
    if (AREK_GLUE.ready) { AREK_GLUE.t = arek_bus_insn(&AREK_GLUE.bus, AREK_GLUE.t, 44, 7, 0); AREK_GLUE.t = arek_bus_insn_end(&AREK_GLUE.bus, AREK_GLUE.t); }
}

/* The instruction at pc with its clock count: what tick_hook() does. A host that keeps its own tick_hook defines
 * AREK_GLUE_NO_TICK before including this file and calls arek_glue_insn() from it. */
/* 1.0.72: the pattern tables of the row bus_tab_row() gave last - the main translation's or a module's (a translation
 * made by recomp 1.0.72 defines BUS_ROWSRC; an older one has the main tables only) */
#ifdef BUS_ROWSRC
#define AREK_BUS_VAR BUS_ROW_VAR
#define AREK_BUS_PAT BUS_ROW_PAT
#else
#define AREK_BUS_VAR BUS_VAR
#define AREK_BUS_PAT BUS_PAT
#endif
static inline void arek_glue_insn(uint32_t pc, uint32_t clocks) {
    if (!AREK_GLUE.ready) return;
    uint32_t words = 1, extra = 0, flags = 0, pre = 0, ord = 0;
    AREK_GLUE.insn_words = 0;
#if defined(BUS_SPARSE)
    { const uint8_t *row = bus_tab_row(pc); if (row && row[0]) { words = row[0]; extra = row[1]; flags = row[2]; AREK_GLUE.insn_words = words;
#ifdef BUS_ROW4
        if (AREK_GLUE.bus.order2) { ord = row[3] & 3; AREK_GLUE.bus.poll_back = (row[3] >> 2) & 3; }
#endif
#ifdef BUS_ROW6                                  /* 1.0.55: the instruction's bus pattern (arek.m68k.buspat), one per clock count */
        if (AREK_GLUE.bus.order2 && !AREK_GLUE.bus.pat_off) { uint32_t var = row[4] | (uint32_t)row[5] << 8;
            if (var) { const uint16_t *v = AREK_BUS_VAR + 2 * (var - 1), *any = 0, *hit = 0;
                for (;; v += 2) { uint32_t c = v[0] & 0x7fffu; if (c == clocks) { hit = v; break; } if (!c) any = v; if (v[0] & 0x8000u) break; }
                if (!hit) hit = any;
                if (hit) { AREK_GLUE.bus.poll_back = 0; AREK_GLUE.t = arek_bus_pat_begin(&AREK_GLUE.bus, AREK_GLUE.t, AREK_BUS_PAT + hit[1], clocks); return; } } }
#endif
    } }
#elif defined(BUS_N)
    uint32_t i = (pc - BUS_LO) >> 1;           /* the dense table of kit 0.5.15 - 0.6.4 */
    if (i < BUS_N && BUS_TAB[i][0]) { words = BUS_TAB[i][0]; extra = BUS_TAB[i][1]; flags = BUS_TAB[i][2]; }
#else
    (void)pc;
#endif
    if ((flags & 1) && clocks == 10) extra++;
    if ((flags & 2) && clocks == 14) extra++;
    uint32_t acc = words + extra + ((flags & 16) ? 2 : 0);
    if (flags & 4) pre = clocks > 4 * acc ? clocks - 4 * acc : 0;
    else if (flags & 8) pre = 2;
    uint32_t tail = (flags >> 5) & 3, head = words + extra;      /* 1.0.47: bits 5-6 = the accesses made at the instruction's end */
    if (tail > head) tail = head;
    if (ord && !tail && head) { AREK_GLUE.t = arek_bus_insn(&AREK_GLUE.bus, AREK_GLUE.t, clocks, head - 1, pre); AREK_GLUE.bus.in_defer = ord; return; }   /* 1.0.53: the last prefetch where the 68000 makes it */
    AREK_GLUE.t = arek_bus_insn(&AREK_GLUE.bus, AREK_GLUE.t, clocks, head - tail, pre);
    AREK_GLUE.bus.in_tail = tail;
}

#ifndef AREK_GLUE_NO_TICK
void tick_hook(M68 *m, uint32_t pc, uint32_t clocks) { (void)m; arek_glue_insn(pc, clocks); }
#endif

/* 1.0.64: called after a CPU access has taken its slot and before the runtime reads or stores - the host brings what
 * reads memory by DMA up to that slot (Paula's audio words), so a store in a later slot of the same instruction does
 * not reach a word that was fetched before it */
static void (*AREK_GLUE_ACCESS_CB)(void) = 0;
void bus_access_hook(uint32_t a) {
    (void)a;
#ifdef AREK_BUS_PCREL                    /* 1.7.7: a PC-relative operand - with a pattern it is one of the pattern's prefetches, no data cycle */
    if (BUS_PCREL) { BUS_PCREL = 0; if (AREK_GLUE.ready && AREK_GLUE.bus.pat_on) return; }
#endif
    if (AREK_GLUE.ready) { AREK_GLUE.t = arek_bus_data(&AREK_GLUE.bus, AREK_GLUE.t); if (AREK_GLUE_ACCESS_CB) AREK_GLUE_ACCESS_CB(); }
}

void bus_blit_hook(uint16_t con0, uint16_t con1, uint16_t size) {
    if (AREK_GLUE.ready) AREK_GLUE.t = arek_bus_blit(&AREK_GLUE.bus, AREK_GLUE.t, con0, con1, size);
}

/* 1.0.73 (Turrican II, a pass that took two frames instead of one): DMACONR read by a bus cycle that found no slot before
 * the frame's end (a `btst #14,$dff002` behind a blit that crosses it, the Copper list's start taking the other slots).
 * The cycle is served in the next frame (arek_bus_frame_carry), but the value was taken where the cycle stood at the cap,
 * a line past the frame's end: BBUSY still set, although the blit ends before the cycle gets its slot - the game's wait
 * loop went round once more. Here the roll and the carry are played on a copy of the model (the next frame's map without
 * the host's own DMA - audio, disk) and BBUSY is taken at the slot the cycle gets there. */
static int arek_glue_bbusy_carried(void) {
#ifndef AREK_KEEP
#define AREK_KEEP
#endif
    ArekBus *b = &AREK_GLUE.bus; AREK_KEEP static uint8_t *own2 = 0; AREK_KEEP static size_t own2n = 0; static uint16_t R2[0x100];   /* 1.17.0: the scratch copy is malloc'ed - not state */
    size_t n = (size_t)b->maxlines * (size_t)b->hpos;
    if (own2n < n) { uint8_t *q = (uint8_t *)realloc(own2, n); if (!q) return arek_bus_bbusy(b, AREK_GLUE.t); own2 = q; own2n = n; }
    AREK_KEEP static ArekBus *tp = 0;                    /* 1.20.1: the model's copy too - 445 KB as a local (arek_host.h, h_premap_next) */
    if (!tp && !(tp = (ArekBus *)malloc(sizeof *tp))) return arek_bus_bbusy(b, AREK_GLUE.t);
    ArekBus *t = tp; *t = *b; memcpy(own2, b->own, n); memcpy(R2, b->regs, sizeof R2); t->own = own2; t->regs = R2; t->ahead = 0;
    /* 1.20.2 (Turrican II): the copy's blitter tells nobody. It kept the host's callbacks (blit_wr, 1.10.0; blit_irq,
     * 1.11.2), so playing the frame's roll on the copy took the blit's D words out of the host's queue for real - they
     * were in memory at the DMACONR read, before their slots (the game's first 1 100 frames: 45 such reads, 48 717
     * words, up to 19 252 at one read and up to line 252 of the next frame) - and a blit that ended in the copy set
     * the BLIT request's time from the copy's slot */
    t->blit_wr = 0; t->blit_irq = 0;
    double len = (double)b->lines * b->hpos, tt = AREK_GLUE.t > len ? AREK_GLUE.t - len : 0;
    arek_bus_frame(t, b->lines);
    tt = arek_bus_frame_carry(t, tt);
    return arek_bus_bbusy(t, tt);
}
int bus_bbusy_hook(void) {
    if (!AREK_GLUE.ready) return 0;
    if (AREK_GLUE.bus.unserved > 0) return arek_glue_bbusy_carried();
    return arek_bus_bbusy(&AREK_GLUE.bus, AREK_GLUE.t);
}

double bus_time_hook(void) { return AREK_GLUE.t; }
#endif
