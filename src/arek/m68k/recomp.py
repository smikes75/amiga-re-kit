"""Static recompilation of 68000 code to C (prototype, "M7" in the game docs).

One 68k routine becomes one C function; registers live in an ``M68`` context,
memory in ``MEM[]`` with a write log (``WRLOG``) so that a run can be compared
address by address against a RAM dump taken from the emulator. The embedded
runtime models only what the games used of the custom chips (DMACON,
BLTSIZE and an area-mode blitter); everything else is logged as
``HW_UNMODELLED`` rather than silently faked.

Verification recipe (see docs/RECOMP.md of the Turrican II project):
capture RAM + registers at the routine's call and at its return with
``arek.headless.bpstate``, run the recompiled function over the first
state and diff registers, CCR and every written address against the second.
"""
import zlib
import re
from pathlib import Path
import sys

from . import decoder
from .decoder import (SZ_B, SZ_W, SZ_L, SZNAME, FLOW_MODES, NOFLOW, Flow, Inline, JumpTable,
                      jtab_targets, Unsupported, decode, successors, call_tree)
from .timing import cycles, ea_class, ea_time

# ---------------------------------------------------------------- generator

TIMING_RT = r'''
#ifndef AREK_TIMING
#define AREK_TIMING
/* 68000 clocks of the translated code (generate(timing=True); arek.m68k.timing, no DMA
   contention). Compile with -DTICK_HOOK to route every instruction to the host instead.
   -DHW_HOOK: hw_read_hook/hw_write_hook for custom registers the runtime does not model and for observing writes;
   -DCIA_HOOK: cia_read_hook/cia_write_hook for every byte access to $bfxxxx; -DUNKNOWN_HOOK: unknown_hook(a) instead of
   exit 4 on a run-time target the translation does not know. The driver loads the custom registers of a capture from
   $AREK_CREG (bpstate creg.bin). */
uint64_t CYCLES = 0;
#ifndef PROF_TICK
#define PROF_TICK(n) ((void)0)
#endif
#ifndef COV_TICK                /* generate(cover=..., cover_in_tick=True): the coverage mark rides in TICK */
#define COV_TICK(pc) ((void)0)
#endif
#ifndef TICK                    /* a host may define its own TICK(pc, n) before this */
#ifdef TICK_HOOK
void tick_hook(M68 *m, uint32_t pc, uint32_t clocks);
/* 1.7.5 (ABTA, the loader at $C000A2 timed by the game's rows): the bus rows of the translation whose instruction ticks -
   0 = the main one; a --lib module or library sets its own in its TICK (overlay code shares its addresses with the main
   image's, and the host looks the row up by the pc) */
static const uint8_t *(*BUS_UNIT)(uint32_t, const uint16_t **, const uint8_t **) = 0;
#define AREK_TICK_UNIT 1
#define TICK(pc, n) (BUS_UNIT = 0, COV_TICK(pc), PROF_TICK(n), tick_hook(m, (pc), (n)))
#else
#define TICK(pc, n) (COV_TICK(pc), PROF_TICK(n), CYCLES += (n))
#endif
#endif
static uint32_t mulu_t(uint32_t s) { return 38 + 2 * (uint32_t)__builtin_popcount(s & 0xffff); }
static uint32_t muls_t(uint32_t s) { uint32_t v = (s & 0xffff) << 1; return 38 + 2 * (uint32_t)__builtin_popcount((v ^ (v >> 1)) & 0xffff); }
/* DIVU/DIVS clocks: Jorge Cwik's analysis of the microcode, in the form of Moira's cyclesDiv (MIT) */
static uint32_t divu_t(uint32_t dividend, uint32_t divisor) {
    divisor &= 0xffff;
    if ((dividend >> 16) >= divisor) return 10;
    uint32_t mc = 38, hdivisor = divisor << 16;
    for (int i = 0; i < 15; i++) {
        if (dividend & 0x80000000u) dividend = (dividend << 1) - hdivisor;
        else { dividend <<= 1; if (dividend >= hdivisor) { dividend -= hdivisor; mc += 1; } else mc += 2; }
    }
    return 2 * mc;
}
static uint32_t divs_t(uint32_t dividend, uint32_t divisor) {
    int64_t dv = (int32_t)dividend, ds = (int16_t)divisor;
    int64_t adv = dv < 0 ? -dv : dv, ads = ds < 0 ? -ds : ds;
    uint32_t mc = dv < 0 ? 7 : 6;
    if ((adv >> 16) >= ads) return (mc + 2) * 2;
    mc += 55;
    if (ds >= 0) mc = dv < 0 ? mc + 1 : mc - 1;
    uint32_t aq = (uint32_t)(adv / ads);
    for (int i = 0; i < 15; i++) { if (!(aq & 0x8000)) mc++; aq = (aq << 1) & 0xffff; }
    return 2 * mc;
}
#endif
'''

PROFILE_RT = r'''
/* Routine profile (generate(profile=True)): per translated entry the calls, the 68000 clocks
   (with timing) and the bytes and 1 KB pages it wrote - chip RAM pages first, slow RAM pages
   from MEMSZ/1024. prof_dump(f, frame) appends one row per entry, prof_reset() starts over:
   a host calls them per frame, the verification driver at exit (AREK_PROFILE=file).
   Attribution follows the translated call tree: a routine's own instructions and writes. */
#define PROF_N %(n)du
#define PROF_PAGEBYTES (((MEMSZ + SLOWSZ) / 1024 + 7) / 8)
static const uint32_t PROF_ADDR[PROF_N] = { %(addrs)s };
static uint64_t PROF_CALLS[PROF_N], PROF_CYC[PROF_N], PROF_WR[PROF_N];
static uint8_t PROF_PAGES[PROF_N][PROF_PAGEBYTES];
static int PROF_CUR = -1, PROF_STACK[512], PROF_SP = 0;
#define PROF_TICK(n) (PROF_CUR >= 0 ? (void)(PROF_CYC[PROF_CUR] += (n)) : (void)0)
#define PROF_WRITE(a) do { if (PROF_CUR >= 0) { PROF_WR[PROF_CUR]++; \
    PROF_PAGES[PROF_CUR][(a) >> 13] |= (uint8_t)(1u << (((a) >> 10) & 7)); } } while (0)
static void prof_enter(int i) { PROF_CALLS[i]++; if (PROF_SP < 512) PROF_STACK[PROF_SP++] = PROF_CUR; PROF_CUR = i; }
static void prof_leave(void) { PROF_CUR = PROF_SP ? PROF_STACK[--PROF_SP] : -1; }
void prof_reset(void) {
    memset(PROF_CALLS, 0, sizeof PROF_CALLS); memset(PROF_CYC, 0, sizeof PROF_CYC);
    memset(PROF_WR, 0, sizeof PROF_WR); memset(PROF_PAGES, 0, sizeof PROF_PAGES);
}
void prof_dump(FILE *f, long frame) {
    static int header = 0;
    if (!header) { header = 1; fprintf(f, "H %%x %%x %%x\n", (unsigned)MEMSZ, (unsigned)SLOWBASE, (unsigned)SLOWSZ); }
    for (unsigned i = 0; i < PROF_N; i++) {
        if (!PROF_CALLS[i] && !PROF_WR[i]) continue;
        fprintf(f, "R %%ld %%x %%llu %%llu %%llu", frame, PROF_ADDR[i], (unsigned long long)PROF_CALLS[i],
                (unsigned long long)PROF_CYC[i], (unsigned long long)PROF_WR[i]);
        int run = -1;
        for (unsigned p = 0; p <= 8 * PROF_PAGEBYTES; p++) {
            int on = p < 8 * PROF_PAGEBYTES && (PROF_PAGES[i][p >> 3] >> (p & 7)) & 1;
            if (on && run < 0) run = (int)p;
            if (!on && run >= 0) { if ((int)p - 1 == run) fprintf(f, " %%x", run); else fprintf(f, " %%x-%%x", run, p - 1); run = -1; }
        }
        fputc('\n', f);
    }
}
'''

COVER_RT = r'''
/* Coverage (generate(cover=True)): one bit per instruction word of the image [COV_LO, COV_LO + 2 * COV_N),
   set when the instruction at that address runs. cov_dump(f) writes the addresses that ran as ranges,
   cov_reset() clears them; the verification driver writes the dump to $AREK_COVER at exit, a host per
   run. `arek cover` turns it into executed / translated instructions per routine. */
#define COV_LO 0x%(lo)xu
#define COV_N %(n)du
static uint8_t COV[(COV_N + 7) / 8];
static inline void cov_mark(uint32_t pc) { uint32_t i = (pc - COV_LO) >> 1; if (i < COV_N) COV[i >> 3] |= (uint8_t)(1u << (i & 7)); }
#define COV_MARK(pc) cov_mark(pc)
%(in_tick)s
void cov_reset(void) { memset(COV, 0, sizeof COV); }
void cov_dump(FILE *f) {
    fprintf(f, "H %%x %%x\n", (unsigned)COV_LO, (unsigned)COV_N);
    long run = -1;
    for (uint32_t i = 0; i <= COV_N; i++) {
        int on = i < COV_N && (COV[i >> 3] >> (i & 7)) & 1;
        if (on && run < 0) run = (long)i;
        if (!on && run >= 0) { fprintf(f, "%%x-%%x\n", (unsigned)(COV_LO + 2 * run), (unsigned)(COV_LO + 2 * (i - 1))); run = -1; }
    }
}
'''

WAIT_RT = r'''
/* A wait loop "L: tst/btst/cmp/cmpa/cmpi <mem> ; bcc L" polls memory or a hardware register:
   statically translated, time must move on inside it (an interrupt, the beam) or it never
   ends. WAIT_LOOP(m, pc, addr) runs on every repeat; pc = L, addr = the polled address.
   Empty unless the host defines it. */
#ifndef WAIT_LOOP
#define WAIT_LOOP(m, pc, addr) ((void)0)
#endif
'''

RUNTIME = r'''
/* Vygenerovano tools/recomp.py - neupravovat rucne. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef MEMSZ
#define MEMSZ 0x80000u                  /* chip RAM from address 0 */
#endif
#ifndef SLOWSZ
#define SLOWSZ 0u                       /* slow RAM at SLOWBASE (e.g. 0x80000u), 0 = none */
#endif
#ifndef SLOWBASE
#define SLOWBASE 0xc00000u
#endif
uint8_t MEM[MEMSZ];
uint8_t WRLOG[MEMSZ];
#if SLOWSZ
uint8_t SLOW[SLOWSZ];
uint8_t SLOWLOG[SLOWSZ];
#endif
#ifdef AREK_FIRSTREAD                    /* 1.0.82: the bytes a run reads before it wrote them (arek host boot: what a start from the disks must provide) */
static uint8_t FR_R[MEMSZ + SLOWSZ];     /* per byte: bit 0 the CPU, bit 1 the blitter, bit 2 DMA (Copper, sprites, Paula) */
static uint8_t FR_KIND = 1;
#define FR_MARK(i, written) do { if (!(written)) FR_R[i] |= FR_KIND; } while (0)
#define FR_SET(k) (FR_KIND = (uint8_t)(k))
#else
#define FR_MARK(i, written) ((void)0)
#define FR_SET(k) ((void)0)
#endif

/* 1.4.0 (Tower Assault, ABTA KIT-GAP G4): osp = the stack pointer of the other mode (USP while S = 1, SSP while S = 0),
   split = both are known (a state's @sp line, a move to USP). With split = 0 (a zeroed M68, a state without @sp) there is
   one stack as before 1.4.0. */
typedef struct { uint32_t d[8], a[8]; int x, n, z, v, c; uint32_t srhi; uint32_t osp; int split; } M68;
void host_spend(M68 *m, double cck, double access_every);   /* arek_host.h 1.0.8: an --extern routine spends the original's elapsed time (its interrupt handlers inside it); defined by the host, unused elsewhere */
double host_elapsed(void);                                 /* arek_host.h 1.0.8: the host's clock in CCK, absolute */
void exit_point(M68 *m, uint32_t at);   /* a Flow.exits routine was called: the host ends the run */

%%PROFILE%%
%%TIMING%%

#ifdef BUS_HOOK                          /* the bus model behind the hooks (bus/arek_bus_glue.h, -DTICK_HOOK -DBUS_HOOK) */
void bus_access_hook(uint32_t a);
void bus_blit_hook(uint16_t con0, uint16_t con1, uint16_t size);
int bus_bbusy_hook(void);
double bus_time_hook(void);
#define BUS_ACCESS(a) bus_access_hook(a)
#define BUS_BLIT(c0, c1, sz) bus_blit_hook((uint16_t)(c0), (uint16_t)(c1), (uint16_t)(sz))
#define BUS_BBUSY() bus_bbusy_hook()
#else
#define BUS_ACCESS(a) ((void)0)
#define BUS_BLIT(c0, c1, sz) ((void)0)
#define BUS_BBUSY() 0
#endif
#ifdef HW_HOOK                           /* the host models custom registers the runtime does not (VPOSR, VHPOSR, INTREQR, JOYxDAT, POTGOR...) */
int hw_read_hook(uint32_t off, uint32_t *v);     /* off = even register offset from $dff000; answer with *v and return 1, or return 0 */
void hw_write_hook(uint32_t off, uint32_t v);    /* every CPU write to a custom register, before the runtime's own handling (observe INTREQ, COPxLC, display, Paula) */
#endif
#ifdef CIA_HOOK                          /* the host models the CIAs ($bfxxxx): every byte access goes to it (-DCIA_HOOK) */
uint8_t cia_read_hook(uint32_t a);       /* a = the full address; the host decodes CIA-A (A12 low, odd bytes) and CIA-B */
void cia_write_hook(uint32_t a, uint8_t v);   /* (A13 low, even bytes), register = (a >> 8) & 15 - e.g. CIA-B TOD as a seed */
#ifdef CIA_HOOK16                        /* 1.7.5 (ABTA, move.l $BFD802,d0: CIA-B's TOD as a seed): a word access is ONE access - */
uint16_t cia_read16_hook(uint32_t a);    /* one wait for the E clock, both CIAs on their halves (vAmiga peekCIA16 / pokeCIA16); */
void cia_write16_hook(uint32_t a, uint16_t v);   /* as two byte accesses the host synchronised twice */
#endif
#define CIA(a) (((a) & 0xe00000u) == 0xa00000u)   /* 1.5.1: $A00000-$BFFFFF - vAmiga's CIA and its mirror $A0-$BE */
#endif
#ifndef OOB_ZERO
#define OOB_ZERO 0                      /* generate(oob='zero'): reads outside the modelled RAM give 0, writes are dropped */
#endif
/* The 68000's address decoding (G48, Alien Breed II): the bus has 24 address lines, so the top byte of an address is
   ignored; chip RAM repeats every MEMSZ bytes up to CHIP_MIRROR ($200000 on an A500: 512K chip RAM appears at $000000,
   $080000, $100000 and $180000). Anything else that is no custom register, CIA or slow RAM is unmapped: a read gives
   OOB_READ (0 until the floating bus is measured), a write is dropped. A browser build never exits on it - an exit
   ends the game's thread while the page goes on (a frozen game). */
#ifndef CHIP_MIRROR
#define CHIP_MIRROR 0x200000u
#endif
#ifndef OOB_READ
#define OOB_READ 0u
#endif
/* 1.5.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G6): generate(oob='bus') - a read of unmapped memory gives the word
   last on the bus, as vAmiga's floating bus does (MEM.UNMAPPING_TYPE FLOATING, its default): the CPU's last bus cycle
   (the prefetched word or the data it read or wrote) or a word DMA moved in a slot between. The host works it out
   (oob_read_hook, arek_host.h, -DOOB_HOOK); a runtime without a host gives the last data word the CPU moved. A byte
   read takes the word's low byte (vAmiga peek8 of unmapped memory: (u8)dataBus); a write is dropped, its word stays
   on the bus. */
#ifndef OOB_FLOAT
#define OOB_FLOAT 0
#endif
#if defined(OOB_HOOK)                    /* 1.5.2: the host keeps the bus's word in every build (a read of a write-only register writes it) */
void bus_value_hook(uint32_t v);
#define BUS_VALUE(v) bus_value_hook(v)
#if OOB_FLOAT
uint32_t oob_read_hook(uint32_t a);
#define OOB_READ16(a) oob_read_hook(a)
void oob_write_hook(uint32_t a);         /* 1.7.2 (ABTA G15): a write no memory takes waits for no slot either */
#define OOB_WRITE(a) oob_write_hook(a)
#else
#define OOB_READ16(a) ((void)(a), (uint32_t)OOB_READ)
#endif
#elif OOB_FLOAT
static uint32_t OOB_LASTW = 0;
#define OOB_READ16(a) ((void)(a), OOB_LASTW)
#define BUS_VALUE(v) (OOB_LASTW = (uint32_t)(v) & 0xffffu)
#else
#define OOB_READ16(a) ((void)(a), (uint32_t)OOB_READ)
#define BUS_VALUE(v) ((void)0)
#endif
#ifndef OOB_WRITE
#define OOB_WRITE(a) ((void)(a))
#endif
#if defined(BLIT_HOOK)                   /* 1.10.0: the host writes an area blit's words when the blitter writes them */
void blit_wr_hook(uint32_t a, uint16_t v);     /* before the store of a D word: the host keeps the word that was there */
void blit_end_hook(void);                      /* the blit is worked out: the host takes its words back and writes them in time */
#define AREK_BLIT_HOOK 1
#define BLIT_WR(a, v) blit_wr_hook((a), (uint16_t)(v))
#define BLIT_END() blit_end_hook()
#else
#define BLIT_WR(a, v) ((void)0)
#define BLIT_END() ((void)0)
#endif
#if defined(COP_RAM_HOOK)                /* 1.7.3 (ABTA G16): the host's bus model hears the CPU change the Copper's list */
void chip_write_hook(uint32_t a);
void chip_wrote_hook(void);
#define CHIP_PRE(a) chip_write_hook(a)
#define CHIP_POST() chip_wrote_hook()
#else
#define CHIP_PRE(a) ((void)0)
#define CHIP_POST() ((void)0)
#endif
static int OOB_WR_N = 0;                 /* 1.7.2: the raw write that just ran found no memory */
#define ADDR24(a) ((a) & 0xffffffu)
static inline uint32_t chip_at(uint32_t a) { return a < CHIP_MIRROR ? a % MEMSZ : 0xffffffffu; }   /* chip RAM offset, or none */
static long OOB_COUNT = 0;
static void oob(uint32_t a) {
#if OOB_ZERO || defined(__EMSCRIPTEN__)
    static uint32_t seen[64];
    static int n = 0;
    OOB_COUNT++;
    for (int i = 0; i < n; i++) if (seen[i] == (a & ~0x3ffu)) return;      /* one line per KB */
    if (n >= 64) return;                                                   /* at most 64 lines */
    seen[n++] = a & ~0x3ffu;
#if OOB_FLOAT
    fprintf(stderr, "access outside the modelled RAM (MEMSZ %x, SLOWBASE %x SLOWSZ %x): %08x - reads the floating bus, writes dropped\n",
            MEMSZ, SLOWBASE, SLOWSZ, a);
#else
    fprintf(stderr, "access outside the modelled RAM (MEMSZ %x, SLOWBASE %x SLOWSZ %x): %08x - reads %x, writes dropped\n",
            MEMSZ, SLOWBASE, SLOWSZ, a, OOB_READ);
#endif
#else
    fprintf(stderr, "access outside the modelled RAM (MEMSZ %x, SLOWBASE %x SLOWSZ %x): %08x\n",
            MEMSZ, SLOWBASE, SLOWSZ, a);
    exit(3);
#endif
}
static uint8_t *slow_at(uint32_t a) {   /* NULL outside slow RAM */
#if SLOWSZ
    if (a - SLOWBASE < SLOWSZ) return &SLOW[a - SLOWBASE];
#endif
    (void)a;
    return 0;
}

/* --- model hardwaru: jen to, co hra pouziva (docs/RECOMP.md 8) ------------ */
#define CUSTOM(a) (((a) & 0xfff000u) == 0xdff000u)
/* 1.5.1 (Alien Breed: Tower Assault): the rest of vAmiga's A500 map - from the end of the modelled slow RAM to $D7FFFF
   (its mirror), $D80000-$DBFFFF and $DE0000-$DFFFFF answer as the custom chips (the register: address & $1FE), reads
   and writes.
   Measured on vAmiga: DMACONR read through $C8, $D0, $D8, $DE, $DF0000, a DMACON write through $C80096 (Tower Assault
   reads $C8xx0C - JOY0DAT - 70 000 times in level 20). */
static inline int custom_mirror(uint32_t a) {
    uint32_t p = a >> 16;
    if (p == 0xde || p == 0xdf) return 1;
    if (p < 0xc0 || p > 0xdb) return 0;
    if (p >= 0xd8) return 1;
    return SLOWSZ && !(a - SLOWBASE < SLOWSZ);   /* without slow RAM in the translation $C00000-$D7FFFF stays outside: a missing --slow still stops */
}
static uint16_t CREG[0x100];            /* $dff000-$dff1fe po slovech */
static uint8_t  HW_UNMODELLED[0x100];   /* registry, ktere jsme jen predstirali */
static char HW_NOTE[16][80];
static int HW_NOTES = 0, BZERO = 1;
static long BLITS = 0;

static void hw_note(const char *s) {
    for (int i = 0; i < HW_NOTES; i++) if (!strcmp(HW_NOTE[i], s)) return;
    if (HW_NOTES < 16) snprintf(HW_NOTE[HW_NOTES++], 80, "%s", s);
}
static uint32_t rd16(uint32_t a);
static void wr16(uint32_t a, uint32_t v);
static void run_blit(void);

static uint32_t hw_read(uint32_t off) {
    switch (off) {
    case 0x002:                          /* DMACONR: blitter u nas dobehne hned */
        return (CREG[0x096 >> 1] & 0x1fff) | (BZERO ? 0x2000 : 0) | (BUS_BBUSY() ? 0x4000 : 0);
    case 0x01c:                          /* INTENAR = shadow of INTENA writes */
        return CREG[0x09a >> 1] & 0x7fff;
    case 0x010:                          /* 1.13.4: ADKCONR = what the ADKCON writes have set (it read the cell $010: nothing) */
        return CREG[0x09e >> 1] & 0x7fff;
    default:
#ifdef HW_HOOK
        { uint32_t hv; if (hw_read_hook(off, &hv)) return hv & 0xffff; }
#endif
        HW_UNMODELLED[off >> 1] = 1;
        return CREG[off >> 1];
    }
}
static void hw_write(uint32_t off, uint32_t v) {
    v &= 0xffff;
#ifdef HW_HOOK
    hw_write_hook(off, v);
#endif
    switch (off) {
    case 0x09e:                          /* 1.13.4: ADKCON likewise (read back through ADKCONR); what its bits do is the host's */
        HW_UNMODELLED[off >> 1] = 1;
        /* fall through */
    case 0x096:                          /* DMACON: bit 15 = nastav/smaz */
    case 0x09a:                          /* INTENA: likewise, read back through INTENAR */
        if (v & 0x8000) CREG[off >> 1] |= v & 0x7fff;
        else CREG[off >> 1] &= ~(v & 0x7fff);
        return;
    case 0x058:                          /* BLTSIZE: zapis spousti blit */
        CREG[off >> 1] = v;
        BUS_BLIT(CREG[0x040 >> 1], CREG[0x042 >> 1], v);
        FR_SET(2); run_blit(); FR_SET(1);
        BLIT_END();
        return;
    default:
        if (off < 0x040 || off > 0x077) HW_UNMODELLED[off >> 1] = 1;
        CREG[off >> 1] = v;
        return;
    }
}
/* every access of the CPU to the chip bus is one BUS_ACCESS (a word or a byte); the _raw halves of a word do not count twice */
static uint32_t rd8_raw(uint32_t a) {
    a = ADDR24(a);
    if (CUSTOM(a)) { uint32_t w = hw_read(a & 0x1fe); return (a & 1) ? (w & 0xff) : (w >> 8); }
#ifdef CIA_HOOK
    if (CIA(a)) return cia_read_hook(a);
#endif
    if (a < MEMSZ) { FR_MARK(a, WRLOG[a]); return MEM[a]; }
    uint32_t c = chip_at(a);
    if (c != 0xffffffffu) { FR_MARK(c, WRLOG[c]); return MEM[c]; }
    uint8_t *p = slow_at(a);
    if (!p && custom_mirror(a)) { uint32_t w = hw_read(a & 0x1fe); return (a & 1) ? (w & 0xff) : (w >> 8); }
    if (!p) { oob(a); return OOB_READ16(a) & 0xff; }
#if SLOWSZ
    FR_MARK(MEMSZ + (uint32_t)(p - SLOW), SLOWLOG[p - SLOW]);
#endif
    return *p;
}
static uint32_t rd8(uint32_t a) { BUS_ACCESS(a); uint32_t v = rd8_raw(a); BUS_VALUE(v); return v; }
static uint32_t rd16_raw(uint32_t a) {   /* the blitter's own reads (run_blit) go through here: they are not CPU accesses */
    a = ADDR24(a);
    if (CUSTOM(a)) return hw_read(a & 0x1fe);
    if (a + 1 < MEMSZ) { FR_MARK(a, WRLOG[a]); FR_MARK(a + 1, WRLOG[a + 1]); return (MEM[a] << 8) | MEM[a + 1]; }
    if (custom_mirror(a)) return hw_read(a & 0x1fe);
#if OOB_FLOAT
    if (chip_at(a) == 0xffffffffu && !slow_at(a)
#ifdef CIA_HOOK
        && !CIA(a)
#endif
       ) { oob(a); return OOB_READ16(a) & 0xffffu; }   /* 1.5.0: one word off the bus, not two bytes */
#endif
#if defined(CIA_HOOK) && defined(CIA_HOOK16)
    if (CIA(a)) return cia_read16_hook(a);
#endif
    return (rd8_raw(a) << 8) | rd8_raw(a + 1);
}
#ifdef AREK_FIRSTREAD
static void arek_fr_dump(void) {          /* "lo hi kinds" per run of bytes with the same readers, hex, hi exclusive */
    const char *path = getenv("AREK_FIRSTREAD"); FILE *f = path ? fopen(path, "w") : NULL;
    if (!f) return;
    fprintf(f, "# arek firstread 1: lo hi kinds - bytes read before the run wrote them (c the CPU, b the blitter, d DMA)\n");
    for (uint32_t i = 0, n = MEMSZ + SLOWSZ; i < n; ) {
        if (!FR_R[i]) { i++; continue; }
        uint32_t j = i + 1, end = i < MEMSZ ? MEMSZ : n;
        while (j < end && FR_R[j] == FR_R[i]) j++;
        uint32_t lo = i < MEMSZ ? i : SLOWBASE + (i - MEMSZ);
        fprintf(f, "%06x %06x %s%s%s\n", (unsigned)lo, (unsigned)(lo + (j - i)), FR_R[i] & 1 ? "c" : "", FR_R[i] & 2 ? "b" : "", FR_R[i] & 4 ? "d" : "");
        i = j;
    }
    fclose(f);
}
__attribute__((constructor)) static void arek_fr_init(void) { if (getenv("AREK_FIRSTREAD")) atexit(arek_fr_dump); }
#endif
static uint32_t rd16(uint32_t a) { BUS_ACCESS(a); uint32_t v = rd16_raw(a); BUS_VALUE(v); return v; }
static uint32_t rd32(uint32_t a) { return (rd16(a) << 16) | rd16(a + 2); }
/* 1.7.7 (Alien Breed: Tower Assault, the boot from frame 4504): a PC-relative operand is a read of the program stream -
 * Moira makes it with the fetch function code and the instruction's bus pattern (arek.m68k.buspat) holds it as a
 * prefetch. The translation read it as a data access, which took the pattern's first DATA cycle: in
 * `move.w $c19454(pc),$96(a6)` (DMACON) that is the write's, and the write itself came last, behind the final prefetch -
 * one bus cycle late (2 colour clocks and more beside DMA: vAmiga slot 224, the host slot 0 of the next line; audio
 * channel 3 started on another line). BUS_PCREL tells the host's bus_access_hook that the access that follows is such
 * a read: with a pattern it takes no cycle of its own (a host of before 1.7.7 does not look: as before). */
#ifdef BUS_HOOK
static int BUS_PCREL = 0;
#define AREK_BUS_PCREL 1
#define BUS_PC() (BUS_PCREL = 1)
#else
#define BUS_PC() ((void)0)
#endif
static inline uint32_t rd8_pc(uint32_t a) { BUS_PC(); return rd8(a); }
static inline uint32_t rd16_pc(uint32_t a) { BUS_PC(); return rd16(a); }
static inline uint32_t rd32_pc(uint32_t a) { BUS_PC(); uint32_t h = rd16(a); BUS_PC(); return (h << 16) | rd16(a + 2); }
static void wr8_raw(uint32_t a, uint32_t v) {
    a = ADDR24(a);
    if (CUSTOM(a)) { v &= 0xff; hw_write(a & 0x1fe, (v << 8) | v); return; }   /* 68000: the byte on both halves of the bus */
#ifdef CIA_HOOK
    if (CIA(a)) { cia_write_hook(a, (uint8_t)v); return; }
#endif
    if (a < MEMSZ) { CHIP_PRE(a); MEM[a] = v; WRLOG[a] = 1; PROF_WRITE(a); return; }
    uint32_t c = chip_at(a);
    if (c != 0xffffffffu) { CHIP_PRE(c); MEM[c] = v; WRLOG[c] = 1; PROF_WRITE(c); return; }
    uint8_t *p = slow_at(a);
    if (!p && custom_mirror(a)) { v &= 0xff; hw_write(a & 0x1fe, (v << 8) | v); return; }
    if (!p) { oob(a); OOB_WR_N++; return; }
    *p = v;
#if SLOWSZ
    SLOWLOG[a - SLOWBASE] = 1;
    PROF_WRITE(MEMSZ + (a - SLOWBASE));
#endif
}
static void wr8(uint32_t a, uint32_t v) { BUS_ACCESS(a); BUS_VALUE(v & 0xff); OOB_WR_N = 0; wr8_raw(a, v); if (OOB_WR_N) OOB_WRITE(a); CHIP_POST(); }
static void wr16_raw(uint32_t a, uint32_t v) {
    a = ADDR24(a);
    if (CUSTOM(a) || custom_mirror(a)) { hw_write(a & 0x1fe, v); return; }
#if defined(CIA_HOOK) && defined(CIA_HOOK16)
    if (CIA(a)) { cia_write16_hook(a, (uint16_t)v); return; }
#endif
    wr8_raw(a, v >> 8); wr8_raw(a + 1, v);
}
static void wr16(uint32_t a, uint32_t v) { BUS_ACCESS(a); BUS_VALUE(v & 0xffff); OOB_WR_N = 0; wr16_raw(a, v); if (OOB_WR_N) OOB_WRITE(a); CHIP_POST(); }   /* 1.7.2: one bus cycle, one hook */
static void wr32(uint32_t a, uint32_t v) { wr16(a, v >> 16); wr16(a + 2, v); }
/* 1.7.4 (ABTA KIT-GAP G17): clr and Scc read their operand before they write it (Moira: readOp, prefetch, writeOp). In a
 * custom register that read has an effect - a write-only one takes the word on the bus (peekCustomFaulty16; Tower
 * Assault's clr.w AUD3VOL: $33FC, the prefetched next opcode, then 0 four colour clocks later): read there, as the
 * 68000 does. Elsewhere the read changes nothing and is not made.
 * 1.13.5 (Shadow of the Beast III, KIT-GAP G11): in a CIA it is an access of its own with its own wait for the E clock -
 * `st (a5)` on CIA-B's PRB (the game's loader takes the drive's select off with it) is 34 clocks, not 22, and the byte
 * lands 6 colour clocks later: the drive was deselected a byte of the disk early, every later read came 56 colour
 * clocks late and DSKBLK a line off in a quarter of them. A read of the ICR clears it, as on the machine. */
#ifdef CIA_HOOK
#define RMW_CIA(a) CIA(a)
#else
#define RMW_CIA(a) 0                   /* no CIA model: $BFxxxx is memory like any other */
#endif
static inline void rmw_read8(uint32_t a) { a = ADDR24(a); if (CUSTOM(a) || custom_mirror(a) || RMW_CIA(a)) (void)rd8(a); }
static inline void rmw_read16(uint32_t a) { a = ADDR24(a); if (CUSTOM(a) || custom_mirror(a) || RMW_CIA(a)) (void)rd16(a); }
static inline void rmw_read32(uint32_t a) { a = ADDR24(a); if (CUSTOM(a) || custom_mirror(a) || RMW_CIA(a)) { (void)rd16(a); (void)rd16(a + 2); } }

/* Blitter v rezimu oblasti: A/B/C -> D podle minterm tabulky (BLTCON0 bity 7-0),
   posun A o ASH a B o BSH, prvni a posledni slovo radku maskovane AFWM/ALWM,
   po kazdem radku se k ukazatelum pricte modulo. Tri rezimy, ktere hra pouziva
   (kopie $09f0, vypln $01f0, cookie cut $0fca), jsou jen ruzne mintermy. */
static uint16_t minterm(int lf, uint32_t a, uint32_t b, uint32_t c) {
    uint32_t d = 0;
    if (lf & 0x01) d |= ~a & ~b & ~c;
    if (lf & 0x02) d |= ~a & ~b &  c;
    if (lf & 0x04) d |= ~a &  b & ~c;
    if (lf & 0x08) d |= ~a &  b &  c;
    if (lf & 0x10) d |=  a & ~b & ~c;
    if (lf & 0x20) d |=  a & ~b &  c;
    if (lf & 0x40) d |=  a &  b & ~c;
    if (lf & 0x80) d |=  a &  b &  c;
    return d & 0xffff;
}
static uint32_t bltptr(int off) {
    return (((uint32_t)CREG[off >> 1] << 16) | CREG[(off + 2) >> 1]) & 0x7fffeu;   /* DMA ignores bit 0 */
}
static void set_bltptr(int off, uint32_t v) {
    CREG[off >> 1] = (v >> 16) & 0xffff; CREG[(off + 2) >> 1] = v & 0xffff;
}
/* Line mode (BLTCON1 bit 0; Hardware Reference Manual ch. 6): A = the dot (BLTADAT >> ASH), B = the
   pattern (BLTBDAT rotated by BSH), C/D = the word holding the dot, BLTAPTL = the error term (its sign
   starts in BLTCON1 bit 6), BLTAMOD = 4(dmin - dmax), BLTBMOD = 4 dmin, BLTCMOD = the row width.
   SUD (bit 4) set: X is the axis stepped every time (AUL, bit 2 = left), Y the one stepped when the
   error is not negative (SUL, bit 3 = up); SUD clear swaps the axes. SING (bit 1) = one dot per row. */
static void run_blit_line(void) {
    uint16_t con0 = CREG[0x040 >> 1], con1 = CREG[0x042 >> 1];
    int lf = con0 & 0xff, sh = con0 >> 12, bsh = con1 >> 12, sing = (con1 >> 1) & 1, sign = (con1 >> 6) & 1, onedot = 0;
    int h = CREG[0x058 >> 1] >> 6; if (!h) h = 1024;
    int16_t err = (int16_t)CREG[0x052 >> 1], amod = CREG[0x064 >> 1], bmod = CREG[0x062 >> 1], cmod = CREG[0x060 >> 1];
    uint16_t adat = CREG[0x074 >> 1] & CREG[0x044 >> 1], bdat = CREG[0x072 >> 1];
    uint16_t lb = (uint16_t)((bdat >> bsh) | (bdat << ((16 - bsh) & 15)));
    uint32_t cpt = bltptr(0x048), dpt = bltptr(0x054);
    BZERO = 1; BLITS++;
    for (int i = 0; i < h; i++) {
        uint16_t c = rd16_raw(cpt), a = (uint16_t)(adat >> sh), b = (lb & 1) ? 0xffff : 0;
        uint16_t d = minterm(lf, a, b, c);
        int pix = !sing || !onedot; onedot = 1;
        #define LX_INC() do { if (++sh == 16) { sh = 0; cpt += 2; } } while (0)
        #define LX_DEC() do { if (sh-- == 0) { sh = 15; cpt -= 2; } } while (0)
        #define LY_INC() do { cpt += cmod; onedot = 0; } while (0)
        #define LY_DEC() do { cpt -= cmod; onedot = 0; } while (0)
        if (!sign) { err += amod; if (con1 & 0x10) { if (con1 & 0x08) LY_DEC(); else LY_INC(); } else { if (con1 & 0x08) LX_DEC(); else LX_INC(); } }
        else err += bmod;
        if (con1 & 0x10) { if (con1 & 0x04) LX_DEC(); else LX_INC(); } else { if (con1 & 0x04) LY_DEC(); else LY_INC(); }
        sign = err < 0;
        lb = (uint16_t)((lb << 1) | (lb >> 15));
        if (pix) { wr16_raw(dpt, d); if (d) BZERO = 0; }
        dpt = cpt;
        #undef LX_INC
        #undef LX_DEC
        #undef LY_INC
        #undef LY_DEC
    }
    CREG[0x052 >> 1] = (uint16_t)err; set_bltptr(0x048, cpt); set_bltptr(0x054, dpt);
    CREG[0x040 >> 1] = (uint16_t)((con0 & 0x0fff) | (sh << 12));
    CREG[0x042 >> 1] = (uint16_t)((con1 & ~0x40) | (sign ? 0x40 : 0));
}
static void run_blit(void) {
    uint16_t con0 = CREG[0x040 >> 1], con1 = CREG[0x042 >> 1];
    int ash = con0 >> 12, bsh = con1 >> 12, lf = con0 & 0xff;
    int usea = (con0 >> 11) & 1, useb = (con0 >> 10) & 1;
    int usec = (con0 >> 9) & 1, used = (con0 >> 8) & 1;
    int desc = (con1 >> 1) & 1;
    if (con1 & 1) { run_blit_line(); return; }
    int fill = (con1 >> 3) & 3;                 /* fill (descending): bit 3 IFE inclusive, bit 4 EFE exclusive; bit 2 FCI = carry at row start */
    uint16_t size = CREG[0x058 >> 1];
    int h = size >> 6, w = size & 0x3f;
    if (!h) h = 1024;
    if (!w) w = 64;
    uint32_t apt = bltptr(0x050), bpt = bltptr(0x04c);
    uint32_t cpt = bltptr(0x048), dpt = bltptr(0x054);
    int16_t amod = (int16_t)(CREG[0x064 >> 1] & 0xfffe), bmod = (int16_t)(CREG[0x062 >> 1] & 0xfffe);   /* 1.0.9: bit 0 of a modulo is ignored by the hardware (Turrican II KIT-GAPS 13: DMOD $21 = $20, the intro logo) */
    int16_t cmod = (int16_t)(CREG[0x060 >> 1] & 0xfffe), dmod = (int16_t)(CREG[0x066 >> 1] & 0xfffe);
    uint16_t afwm = CREG[0x044 >> 1], alwm = CREG[0x046 >> 1];
    int step = desc ? -2 : 2;
    BZERO = 1;
    BLITS++;
    /* 1.0.57 (SWIV): the barrel shifters keep the previous word across rows - the bits shifted out of a row's last word
     * come in at the next row's first (only a blit's start clears them; vAmiga FastBlitter). A = $FFFF everywhere shifted
     * by 8 gave $00FF at the start of every row, the hardware only in the first. B's shifter runs only with channel B. */
    uint32_t aold = 0, bold_keep = 0;
    for (int y = 0; y < h; y++) {
        uint32_t bold = useb ? bold_keep : 0; int fc = (con1 >> 2) & 1;
        for (int x = 0; x < w; x++) {
            uint32_t adat = usea ? rd16_raw(apt) : CREG[0x074 >> 1];
            uint32_t bdat = useb ? rd16_raw(bpt) : CREG[0x072 >> 1];
            uint32_t cdat = usec ? rd16_raw(cpt) : CREG[0x070 >> 1];
            if (x == 0) adat &= afwm;
            if (x == w - 1) adat &= alwm;
            uint32_t as, bs;
            if (!desc) {
                as = ((aold << 16) | adat) >> ash;
                bs = ((bold << 16) | bdat) >> bsh;
            } else {
                as = (((adat << 16) | aold) << ash) >> 16;
                bs = (((bdat << 16) | bold) << bsh) >> 16;
            }
            aold = adat; bold = bdat;
            uint16_t d = minterm(lf, as & 0xffff, bs & 0xffff, cdat);
            if (fill) {                         /* bit 0 to 15: an edge toggles the fill carry (HRM ch. 6) */
                uint16_t o = 0;
                for (int j = 0; j < 16; j++) { int b = (d >> j) & 1; if (b) fc ^= 1; if ((fill & 1) ? (b | fc) : fc) o |= (uint16_t)(1u << j); }
                d = o;
            }
            if (d) BZERO = 0;
            if (used) { BLIT_WR(dpt, d); wr16_raw(dpt, d); }
            if (usea) apt += step;
            if (useb) bpt += step;
            if (usec) cpt += step;
            if (used) dpt += step;
        }
        bold_keep = bold;
        if (usea) apt = desc ? apt - amod : apt + amod;   /* 1.0.9: descending mode subtracts the modulo (HRM blitter: "added or, in descending mode, subtracted") */
        if (useb) bpt = desc ? bpt - bmod : bpt + bmod;
        if (usec) cpt = desc ? cpt - cmod : cpt + cmod;
        if (used) dpt = desc ? dpt - dmod : dpt + dmod;
    }
    set_bltptr(0x050, apt); set_bltptr(0x04c, bpt);
    set_bltptr(0x048, cpt); set_bltptr(0x054, dpt);
}

static const uint32_t MASK[3] = { 0xffu, 0xffffu, 0xffffffffu };
static const int BITS[3] = { 8, 16, 32 };

static void setd(M68 *m, int r, int sz, uint32_t v) {
    m->d[r] = (m->d[r] & ~MASK[sz]) | (v & MASK[sz]);
}
static void seta(M68 *m, int r, int sz, uint32_t v) {
    m->a[r] = (sz == 2) ? v : (uint32_t)(int32_t)(int16_t)v;   /* .w se rozsiruje znamenkem */
}
static int msb(uint32_t v, int sz) { return (v >> (BITS[sz] - 1)) & 1; }

static uint32_t sr_get(M68 *m) {
    return m->srhi | (m->x << 4) | (m->n << 3) | (m->z << 2) | (m->v << 1) | m->c;
}
static void sr_set(M68 *m, uint32_t v, int with_hi) {
    if (with_hi) m->srhi = v & 0xa700;       /* T/S/maska preruseni jen ulozime; 1.0.26: the bits a 68000 has */
    m->x = (v >> 4) & 1; m->n = (v >> 3) & 1;
    m->z = (v >> 2) & 1; m->v = (v >> 1) & 1; m->c = v & 1;
}
/* 1.4.0 (ABTA G4): user and supervisor stacks. sr_set only loads SR (a state, a host's own code); an instruction that
   writes SR (move to SR, andi / ori / eori to SR, rte) goes through sr_write, which changes a7 when S changes, and an
   exception (an interrupt, a TRAP) enters through sr_super. Without split nothing changes a7. */
static inline void sp_swap(M68 *m) { if (m->split) { uint32_t t = m->a[7]; m->a[7] = m->osp; m->osp = t; } }
static inline void sr_write(M68 *m, uint32_t v) {
    uint32_t s0 = m->srhi & 0x2000u;
    sr_set(m, v, 1);
    if ((m->srhi & 0x2000u) != s0) sp_swap(m);
}
static inline void sr_super(M68 *m) { if (!(m->srhi & 0x2000u)) { sp_swap(m); m->srhi |= 0x2000u; } }
#define SSP_NOW(m) (((m)->split && !((m)->srhi & 0x2000u)) ? (m)->osp : (m)->a[7])

static uint32_t f_logic(M68 *m, uint32_t r, int sz) {
    r &= MASK[sz];
    m->n = msb(r, sz); m->z = (r == 0); m->v = 0; m->c = 0;
    return r;
}
static uint32_t f_add(M68 *m, uint32_t s, uint32_t d, int sz) {
    uint32_t r = (s + d) & MASK[sz];
    int sm = msb(s, sz), dm = msb(d, sz), rm = msb(r, sz);
    m->n = rm; m->z = (r == 0);
    m->v = (sm == dm) && (rm != dm);
    m->c = (sm && dm) || (!rm && (sm || dm));
    m->x = m->c;
    return r;
}
static uint32_t f_sub(M68 *m, uint32_t s, uint32_t d, int sz) {   /* d - s */
    uint32_t r = (d - s) & MASK[sz];
    int sm = msb(s, sz), dm = msb(d, sz), rm = msb(r, sz);
    m->n = rm; m->z = (r == 0);
    m->v = (sm != dm) && (rm != dm);
    m->c = (sm && !dm) || (rm && (!dm || sm));
    m->x = m->c;
    return r;
}
static void f_cmp(M68 *m, uint32_t s, uint32_t d, int sz) {       /* jako sub, bez X */
    int x = m->x; f_sub(m, s, d, sz); m->x = x;
}
/* ADDX/SUBX: C, X and V from the whole operation d + s + X (d - s - X); Z is only cleared */
static uint32_t f_addx(M68 *m, uint32_t s, uint32_t d, int sz) {
    uint64_t full = (uint64_t)(s & MASK[sz]) + (d & MASK[sz]) + (uint32_t)m->x;
    uint32_t r = (uint32_t)full & MASK[sz];
    int sm = msb(s, sz), dm = msb(d, sz), rm = msb(r, sz);
    m->c = m->x = full > MASK[sz];
    m->v = (sm == dm) && (rm != dm); m->n = rm;
    if (r) m->z = 0;
    return r;
}
static uint32_t f_subx(M68 *m, uint32_t s, uint32_t d, int sz) {
    uint64_t sub = (uint64_t)(s & MASK[sz]) + (uint32_t)m->x;
    uint32_t r = (uint32_t)((d & MASK[sz]) - sub) & MASK[sz];
    int sm = msb(s, sz), dm = msb(d, sz), rm = msb(r, sz);
    m->c = m->x = (uint64_t)(d & MASK[sz]) < sub;
    m->v = (sm != dm) && (rm != dm); m->n = rm;
    if (r) m->z = 0;
    return r;
}
/* ABCD/SBCD as the 68000 does them, digits above 9 and the undefined N and V included (1.0.26: the arithmetic of Moira,
   Dirk W. Hoffmann, MIT; arek difftest compares it). Z is only cleared. */
static uint32_t f_bcd(M68 *m, uint32_t s, uint32_t d, int sub) {
    uint32_t r, t;
    s &= 0xff; d &= 0xff;
    if (!sub) {
        uint32_t lo = (s & 15) + (d & 15) + m->x;
        r = t = (s & 0xf0) + (d & 0xf0) + lo;
        if (lo > 9) r += 6;
        m->x = (r & 0x3f0) > 0x90;
        if (m->x) r += 0x60;
        m->v = !(t & 0x80) && (r & 0x80);
    } else {
        uint32_t lo = (uint16_t)((d & 15) - (s & 15) - m->x), x0 = m->x;
        r = t = (uint16_t)((d & 0xf0) - (s & 0xf0)) + lo;
        if (lo & 0xf0) { r -= 6; m->x = ((d - s - 6 - x0) & 0x300) > 0xff; }
        else m->x = ((d - s - x0) & 0x300) > 0xff;
        if ((d - s - m->x) & 0x100) r -= 0x60;
        m->v = (t & 0x80) && !(r & 0x80);
    }
    m->c = m->x; m->n = (r >> 7) & 1;
    r &= 0xff;
    if (r) m->z = 0;
    return r;
}
static uint32_t f_negx(M68 *m, uint32_t d, int sz) {
    return f_subx(m, d, 0, sz);              /* 0 - d - X; 1.0.26: X and C of the whole, not of its second half */
}
static void do_divu(M68 *m, int reg, uint32_t src) {
    src &= 0xffff;
    if (src == 0) { fprintf(stderr, "deleni nulou\n"); exit(5); }
    uint32_t q = m->d[reg] / src, r = m->d[reg] % src;
    if (q > 0xffff) { m->v = 1; m->c = 0; m->n = 1; m->z = 0; return; }   /* pretecni: registr zustava; 1.0.26: N, Z as the 68000 leaves them */
    m->d[reg] = (r << 16) | (q & 0xffff);
    m->n = (q >> 15) & 1; m->z = (q == 0); m->v = 0; m->c = 0;
}
/* DIVS: quotient rounded toward zero, remainder has the sign of the dividend */
static void do_divs(M68 *m, int reg, uint32_t src) {
    int32_t sv = (int16_t)(src & 0xffff), dv = (int32_t)m->d[reg];
    if (sv == 0) { fprintf(stderr, "deleni nulou\n"); exit(5); }
    if (dv == INT32_MIN && sv == -1) { m->v = 1; m->c = 0; m->n = 1; m->z = 0; return; }
    int32_t q = dv / sv, r = dv % sv;
    if (q > 32767 || q < -32768) { m->v = 1; m->c = 0; m->n = 1; m->z = 0; return; }   /* pretecni: registr zustava */
    m->d[reg] = ((uint32_t)(r & 0xffff) << 16) | ((uint32_t)q & 0xffff);
    m->n = q < 0; m->z = (q == 0); m->v = 0; m->c = 0;
}
static uint32_t f_neg(M68 *m, uint32_t d, int sz) {
    uint32_t r = f_sub(m, d, 0, sz); return r;
}
static uint32_t f_shift(M68 *m, const char *k, uint32_t v, int cnt, int sz) {
    int b = BITS[sz]; uint32_t r = v & MASK[sz]; int last = 0;
    cnt &= 63;
    if (k[0] == 'l' || k[0] == 'a') {              /* lsl/lsr/asl/asr */
        int left = (k[2] == 'l');
        for (int i = 0; i < cnt; i++) {
            if (left) { last = msb(r, sz); r = (r << 1) & MASK[sz]; }
            else {
                last = r & 1;
                if (k[0] == 'a') r = (uint32_t)(((int32_t)(r << (32 - b)) >> (32 - b)) >> 1) & MASK[sz];
                else r = (r >> 1) & MASK[sz];
            }
        }
    } else if (k[2] == 'x') {                       /* roxl/roxr: through X; the bit shifted out goes to X and C */
        int left = (k[3] == 'l');
        for (int i = 0; i < cnt; i++) {
            if (left) { last = msb(r, sz); r = ((r << 1) | (uint32_t)m->x) & MASK[sz]; }
            else { last = r & 1; r = ((r >> 1) | ((uint32_t)m->x << (b - 1))) & MASK[sz]; }
            m->x = last;
        }
        m->n = msb(r, sz); m->z = (r == 0); m->v = 0;
        m->c = m->x;                                /* count 0: C = X */
        return r;
    } else {                                        /* rol/ror */
        int left = (k[strlen(k) - 1] == 'l');
        for (int i = 0; i < cnt; i++) {
            if (left) { last = msb(r, sz); r = ((r << 1) | last) & MASK[sz]; }
            else { last = r & 1; r = ((r >> 1) | ((uint32_t)last << (b - 1))) & MASK[sz]; }
        }
    }
    m->n = msb(r, sz); m->z = (r == 0); m->v = 0;
    m->c = cnt ? last : 0;
    if (cnt && (k[0] == 'l' || k[0] == 'a')) m->x = last;
    if (k[0] == 'a' && k[2] == 'l') {               /* asl: V = the sign bit changed at any step */
        uint32_t t = v & MASK[sz];
        for (int i = 0; i < cnt && i < b; i++) { if (msb(t, sz) != msb((t << 1) & MASK[sz], sz)) m->v = 1; t = (t << 1) & MASK[sz]; }
    }
    return r;
}
static int cond(M68 *m, int c) {
    switch (c) {
    case 0: return 1;                 case 1: return 0;
    case 2: return !m->c && !m->z;    case 3: return m->c || m->z;
    case 4: return !m->c;             case 5: return m->c;
    case 6: return !m->z;             case 7: return m->z;
    case 8: return !m->v;             case 9: return m->v;
    case 10: return !m->n;            case 11: return m->n;
    case 12: return m->n == m->v;     case 13: return m->n != m->v;
    case 14: return !m->z && (m->n == m->v);
    default: return m->z || (m->n != m->v);
    }
}
/* 1.0.40: where the last rts returned to (RET_PC, the long it popped) and where it left the stack (RET_SP). The C
   caller compares them with its own return address in CALL_END; anything that is not a plain rts (a push, an unknown
   target, an rts or rte that jumps) clears them, so a stale pair is never taken for this call's return. */
#define NO_RET 0xffffffffu
static uint32_t RET_PC = NO_RET, RET_SP = 0;
static void push32(M68 *m, uint32_t v) { m->a[7] -= 4; wr32(m->a[7], v); RET_PC = NO_RET; }
#ifdef AREK_DISCOVER
/* 1.0.81 (arek discover, -DAREK_DISCOVER): the first run-time target the translation does not know ends the run with one
   JSON line in $AREK_UNKNOWN (stderr without it) - the target, and the C file, function (the 68000 routine) and line of the
   place that met it (a call's target, an --indirect / --jtab default, an --smc site, an --inline return, a --stop) - and
   exit 40; with --cover the coverage first goes to $AREK_COVER. Only the first unknown counts: a run that went on past it
   would run garbage. An unknown overlay module: arek_unknown_module (overlay_call), exit 41. */
static void arek_module_cut(uint32_t a); /* 1.19.0: an unknown module whose area is still watched goes first (it does not return then) */
static void arek_unknown_at(uint32_t a, const char *file, const char *fn, int line) {
    arek_module_cut(a);
    const char *p = getenv("AREK_UNKNOWN"); FILE *f = p ? fopen(p, "a") : NULL;
    fprintf(f ? f : stderr, "{\"kind\": \"routine\", \"target\": \"%06x\", \"file\": \"%s\", \"fn\": \"%s\", \"line\": %d}\n",
            (unsigned)a, file, fn, line);
    if (f) fclose(f);
    fprintf(stderr, "unknown routine %06x (%s, %s line %d)\n", (unsigned)a, file, fn, line);
#ifdef COV_LO
    { const char *c = getenv("AREK_COVER"); FILE *cf = c ? fopen(c, "w") : NULL; if (cf) { cov_dump(cf); fclose(cf); } }
#endif
    exit(40);
}
#define unknown_call(a) arek_unknown_at((a), __FILE__, __func__, __LINE__)
#else
#ifdef UNKNOWN_HOOK
void unknown_hook(uint32_t a);          /* the host's: a run-time target the translation does not know (no exit) */
static void unknown_call(uint32_t a) { RET_PC = NO_RET; unknown_hook(a); }
#else
static void unknown_call(uint32_t a) { fprintf(stderr, "unknown routine %06x\n", a); exit(4); }
#endif
#endif
#define RD32_RAW(a) (((uint32_t)rd16_raw(a) << 16) | rd16_raw((a) + 2))
/* After a call. 1.0.40: the callee's rts says where the 68000 went - to this call's return address: go on here,
   wherever the callee left the stack (a callee that removes its own arguments: movea.l (a7)+,a0; addq.l #2,a7;
   move.l a0,-(a7); rts - before, a7 above sp0 was read as "returned to the caller's caller" and this routine ended);
   to another address: this routine returns too and its caller compares in turn (addq.l #4,a7; rts).
   Without an rts to go by (1.0.24): a callee that popped more returns this routine too (sp0 check); a callee that
   returned in C without popping its return address (an external routine, an unknown target whose hook returned)
   leaves no stack behind: it is popped here, so the run goes on as if the target were an empty routine (and the
   caller's rts is not mistaken for a jump) */
#define CALL_END(sp0, ret) do { \
    if (RET_PC != NO_RET && RET_SP == m->a[7]) { if (RET_PC != (ret)) return; RET_PC = NO_RET; } \
    else { RET_PC = NO_RET; if (m->a[7] > (sp0)) return; if (m->a[7] == (sp0) - 4 && RD32_RAW((sp0) - 4) == (ret)) m->a[7] = (sp0); } } while (0)
void call_addr(M68 *m, uint32_t a);
/* 1.13.1 (Shadow of the Beast III, KIT-GAP G7): `jmp (An)` at a --dynamic site was `call_addr(m, An); return;` - a call
   the C compiler may or may not turn into a jump. The game's unpacker reads its bits as a coroutine (lea back(pc),a4 ;
   jmp (a5) ... jmp (a4)): clang -O2 for a native host makes tail calls of it and the chain stays flat; in WebAssembly
   every hop is a frame, and a file's worth of bits overflowed the browser's stack. A routine with such a jump is two
   functions now: its body, which leaves the target in JMP_T and returns (JMP_TO), and its entry, which runs the
   targets one after another (JMP_RUN). An entry reached from such a loop - JMP_LOOP is its own address - runs its body
   only and hands the next target back to the loop: the chain's depth is one loop, however long it is. */
static uint32_t JMP_T = 0, JMP_LOOP = 0;
static int JMP_PEND = 0;
#define JMP_TO(t) do { JMP_T = (t); JMP_PEND = 1; return; } while (0)
#define JMP_RUN(body, entry) do { \
    if (JMP_LOOP == (entry)) { JMP_LOOP = 0; body(m); } \
    else { body(m); \
        while (JMP_PEND) { uint32_t t_ = ADDR24(JMP_T); JMP_PEND = 0; JMP_LOOP = t_; call_addr(m, t_); JMP_LOOP = 0; } } } while (0)
/* 1.0.24: an rts that does not return to the C caller - the routine pushed a target (pea X / move.l X,-(a7)) or
   replaced its return address, and the 68000 jumps to the long at (a7). The target runs through call_addr; when it
   returns without having popped the routine's own return address (a7 still at or below e0), the chain goes on at the
   long it popped (two pushed targets), as the engine's ENGINE_DYNAMIC loop does. A target that changed nothing (an
   unknown routine under UNKNOWN_HOOK) ends it. */
static void jump_chain(M68 *m, uint32_t t, uint32_t e0) {
    for (;;) {
        uint32_t before = m->a[7];
        call_addr(m, t);
        if (m->a[7] > e0 || m->a[7] == before) return;
        t = RD32_RAW(m->a[7] - 4);
    }
}
/* 1.0.26: TRAP - after the handler. A handler that popped more returns this routine too; an unknown handler whose hook
   returned leaves its frame, which is taken as an empty handler's rte. */
#define TRAP_END(sp0, ret) do { uint32_t ss_ = SSP_NOW(m); if (ss_ > (sp0) + 6) return; \
    if (ss_ == (sp0) && (m->srhi & 0x2000u) && RD32_RAW((sp0) + 2) == (ret)) { uint32_t sr_ = rd16_raw(sp0); m->a[7] = (sp0) + 6; sr_write(m, sr_); } } while (0)   /* 1.4.0: on the supervisor stack */
/* 1.13.4 (Shadow of the Beast III, KIT-GAP G10): a privileged instruction in user mode (move to SR, andi / ori / eori to
   SR, rte, move USP) is exception 8 - SR and the instruction's OWN address on the supervisor stack, S set, T cleared,
   on at the vector $20 (Moira: SYNC(4), the frame's three words, the vector's two, the two prefetches: 34 clocks, the
   bus cycles of a TRAP). The game's loader puts the address of its next instruction into $20 and makes `move
   #$2700,sr` in user mode: its way into supervisor mode. The translation set SR and went on - 18 clocks early and
   without the frame. A handler that comes back (rte) with S set lets the instruction run; one that comes back in user
   mode would take the exception again for ever: the run stops. Only where the two modes are modelled (m->split: a
   state with both stack pointers, or a move to USP) - a bare runtime started with SR = 0 is not "in user mode". */
static void priv_stuck(uint32_t pc) { fprintf(stderr, "privilege violation at %06x again behind its handler\n", (unsigned)pc); exit(4); }
#define PRIV_ENTER(pc, tick) for (int pv_ = 0; m->split && !(m->srhi & 0x2000u); pv_++) { \
    if (pv_) priv_stuck(pc); \
    tick; \
    { uint32_t sr_ = sr_get(m), sp0_; sr_super(m); push32(m, (pc)); m->a[7] -= 2; wr16(m->a[7], sr_); sp0_ = m->a[7]; \
      m->srhi = (m->srhi & 0x7f00u) | 0x2000u; call_addr(m, rd32(0x20u)); TRAP_END(sp0_, (pc)); \
      if (SSP_NOW(m) != sp0_ + 6) return; } }   /* the frame is still there: the run never came back with an rte - it went on elsewhere, and this routine is over */
#ifdef AREK_RESUME
/* 1.0.26, recomp --resume: every translated instruction is a target of call_addr (RESUME_PC tells a routine where to go
   on), so everything the run needs after a jump is on the 68000's own stacks. A jump onto another stack (a task switch
   through rte or rts) throws the C frames away and goes on at the target: task_jump -> TASK_RUN. A routine that returns
   there has popped the address it returned to, and the run goes on at that address, whatever stack it is on. */
#include <setjmp.h>
static uint32_t RESUME_PC = 0, TASK_PC = 0;
static jmp_buf TASK_JB;
static int TASK_ON = 0;
static void task_jump(M68 *m, uint32_t pc) {
    (void)m;
    if (!TASK_ON) { fprintf(stderr, "jump to %06x from outside TASK_RUN\n", pc); exit(4); }
    TASK_PC = pc;
    longjmp(TASK_JB, 1);
}
/* first: the call that starts the run; a plain return from it ends the run, as without --resume. on_switch: what the
   host does when C frames are dropped (one may have been an interrupt's). A target that changed nothing is an empty routine.
   1.0.62: "changed nothing" is not "the stack is where it was" - a routine resumed here may push a target and end in an rts
   that pops it (pea X(pc) ... rts: a7 as before, the run goes on at X). The last plain rts says so (RET_PC at this stack
   height). SWIV, landscapes 2-4: such a routine, resumed after an interrupt had dropped the C frames, was taken for an
   empty one, its continuation skipped, and the next long on the stack ($00640001, data) called. */
#define TASK_RUN(m, first, on_switch) do { \
    uint32_t sp_ = (m)->a[7]; \
    TASK_ON = 1; \
    if (!setjmp(TASK_JB)) { first; if ((m)->a[7] - sp_ <= 6) break; } \
    else { on_switch; call_addr((m), TASK_PC); } \
    for (;;) { \
        uint32_t b_ = (m)->a[7]; \
        RET_PC = NO_RET; \
        call_addr((m), RD32_RAW(b_ - 4)); \
        if ((m)->a[7] == b_ && !(RET_PC != NO_RET && RET_SP == b_)) (m)->a[7] += 4; \
    } \
} while (0)
#define RTE_PLAIN(sp, e0, pc, p0) ((sp) == (e0) && (pc) == (p0))
#define rte_jump(m, pc, e0) task_jump((m), (pc))
static void rts_jump(M68 *m, uint32_t e0) {
    uint32_t t = RD32_RAW(m->a[7]); m->a[7] += 4;
    (void)e0;
    RET_PC = NO_RET;
    task_jump(m, t);
}
#else
/* 1.0.26: rte. A frame at or above the routine's entry with its PC unchanged returns in C to whoever entered the
   exception (H_ENTER, a TRAP); anything else is a jump to the stacked PC, chained as in rts_jump. */
#define RTE_PLAIN(sp, e0, pc, p0) ((sp) > (e0) || ((sp) == (e0) && (pc) == (p0)))
#define rte_jump(m, pc, e0) jump_chain((m), (pc), (e0))
static void rts_jump(M68 *m, uint32_t e0) {
    uint32_t t = RD32_RAW(m->a[7]); m->a[7] += 4;
    RET_PC = NO_RET;                    /* a jump, not a return: the target's own rts says where the run ends up */
    jump_chain(m, t, e0);
}
#endif
static uint32_t INLINE_RET = 0;     /* where a routine with data after its call returned to */

/* Overlays: code the program loads at run time into an area. Each translated module registers under the FNV-1a 64 of
   its first `key` bytes at its own base (Flow.module); overlay_call hashes the RAM at every registered base inside the
   area as it is now, so modules may lie anywhere in the area and several may share it. An unknown module stops the
   run (exit 5) unless the host defines OVERLAY_HOOK and overlay_unknown_hook(m, base, entry, fp).
   1.12.0 (Shadow of the Beast III, KIT-GAP G6): two modules that begin alike - the game's worlds 1 and 2 share the code
   at the area's base and differ further on - had one fingerprint, and the second ran the first's translation. A
   fingerprint may go on over more windows of RAM (`--overlay BASE:SIZE:KEY+ADDR:LEN`, the same behind
   `--overlay-module`): OVL[i].xa / xl, hashed behind the first `key` bytes. */
typedef void (*OvlFn)(M68 *m, uint32_t a);
#define OVL_MORE 4
static struct { uint64_t fp; OvlFn fn; const char *name; uint32_t base, key, end; unsigned long stamp; uint32_t xn, xa[OVL_MORE], xl[OVL_MORE]; } OVL[64];
static int OVL_N = 0;
static unsigned long OVL_GEN = 0;   /* 1.0.72: counts overlay_call's dispatches; OVL[i].stamp = the last one into module i */
/* 1.0.72 (Turrican II, the frames a pass takes): the bus rows of a module or library translated with --bus-table - it
   registers its range and a function that gives an instruction's row and its pattern tables. The main translation's
   bus_tab_row asks here for a pc outside its own table: of the registered ranges that hold the pc, a library's or the
   module overlay_call entered last. Before, a module's instructions had no row: one bus access each, no pattern. */
typedef const uint8_t *(*BusRowFn)(uint32_t pc, const uint16_t **var, const uint8_t **pat);
static struct { uint32_t lo, hi; BusRowFn fn; int ovl; } BUSX[72];
static int BUSX_N = 0;
void bus_rows_register(uint32_t lo, uint32_t hi, BusRowFn fn, uint64_t fp) {   /* fp = the module's fingerprint, 0 = a library (always there) */
    if (BUSX_N >= 72) return;
    int ovl = -1;
    if (fp) { for (int i = 0; i < OVL_N; i++) if (OVL[i].fp == fp && OVL[i].base == lo) ovl = i; if (ovl < 0) return; }
    BUSX[BUSX_N].lo = lo; BUSX[BUSX_N].hi = hi; BUSX[BUSX_N].fn = fn; BUSX[BUSX_N].ovl = ovl; BUSX_N++;
}
void overlay_register(uint64_t fp, OvlFn fn, const char *name, uint32_t base, uint32_t key, uint32_t end) {   /* 1.0.15: end = the module's extent */
    if (OVL_N < 64) {
        for (int i = 0; i < OVL_N; i++) if (OVL[i].fp == fp && OVL[i].base == base)   /* the second would never be taken */
            fprintf(stderr, "overlay_register: modules %s and %s have one fingerprint at %06x - the areas' bytes that tell them apart: --overlay BASE:SIZE:KEY+ADDR:LEN\n", OVL[i].name, name, (unsigned)base);
        OVL[OVL_N].fp = fp; OVL[OVL_N].fn = fn; OVL[OVL_N].name = name; OVL[OVL_N].base = base; OVL[OVL_N].key = key; OVL[OVL_N].end = end; OVL[OVL_N].xn = 0; OVL_N++; }
}
void overlay_register_w(uint64_t fp, OvlFn fn, const char *name, uint32_t base, uint32_t key, uint32_t end, uint32_t n, const uint32_t *w) {   /* 1.12.0: w = n pairs (address, length) */
    if (OVL_N >= 64) return;
    overlay_register(fp, fn, name, base, key, end);
    OVL[OVL_N - 1].xn = n > OVL_MORE ? OVL_MORE : n;
    for (uint32_t i = 0; i < OVL[OVL_N - 1].xn; i++) { OVL[OVL_N - 1].xa[i] = w[2 * i]; OVL[OVL_N - 1].xl[i] = w[2 * i + 1]; }
}
#ifdef OVERLAY_HOOK
void overlay_unknown_hook(M68 *m, uint32_t base, uint32_t entry, uint64_t fp);
#endif
static uint32_t rd8(uint32_t a);
static uint64_t overlay_fp_on(uint64_t h, uint32_t base, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) { h ^= rd8_raw(base + i); h *= 0x100000001b3ull; }   /* 1.0.7: the fingerprint is the host's look, not a CPU access (it cost emulated time at every overlay_call - Turrican II KIT-GAPS 9) */
    return h;
}
static uint64_t overlay_fp(uint32_t base, uint32_t n) { return overlay_fp_on(0xcbf29ce484222325ull, base, n); }
static uint64_t overlay_fp_w(uint32_t base, uint32_t key, uint32_t n, const uint32_t *w) {   /* 1.12.0: the first `key` bytes, then the windows */
    uint64_t h = overlay_fp(base, key);
    for (uint32_t i = 0; i < n; i++) h = overlay_fp_on(h, w[2 * i], w[2 * i + 1]);
    return h;
}
static int overlay_is(int i) {                      /* module i is what the RAM holds now */
    uint64_t h = overlay_fp(OVL[i].base, OVL[i].key);
    for (uint32_t k = 0; k < OVL[i].xn; k++) h = overlay_fp_on(h, OVL[i].xa[k], OVL[i].xl[k]);
    return h == OVL[i].fp;
}
#ifdef AREK_DISCOVER
/* 1.0.81 (arek discover): an overlay module nobody registered - its area [base, base + size) as the RAM holds it now into
   ovl_<entry>_<fp>.bin beside $AREK_UNKNOWN (the current directory without it), one JSON line, exit 41.
   1.19.0 (Shadow of the Beast III, KIT-GAP G20): the first call into a module may come while it is still being
   loaded - an interrupt calls the music in an area the main code copies three files into for 23 frames; the dump was
   half a module, and its translation ran into the middle of instructions. With a host that counts frames (TICK_HOOK:
   arek_host.h calls arek_discover_frame at every frame's end) the area is written at the call and the run goes on for
   $AREK_DISCOVER_SETTLE frames (50 without the variable; 0 = at once, as before), every call into the module skipped.
   Then, if the module's key bytes are what they were, the area is written again. The record says how long the run
   went on (settled), how many bytes of the area changed meanwhile (changed) and whether the key did (key_moved: the
   first dump is kept - the key must be bytes that change last). The run's end, or another unknown, ends the wait. */
typedef struct { int on; long left, settle; uint32_t base, size, entry, key, wn; const uint32_t *w; const char *more; uint64_t fp; char dump[1024]; uint8_t *first; char ended[32]; } ArekPend;
static ArekPend OVL_PEND;
static void arek_module_end(void) {
    ArekPend *q = &OVL_PEND; if (!q->on) return;
    q->on = 0;
    long changed = 0; int moved = 0;
    if (q->first) {
        for (uint32_t i = 0; i < q->size; i++) changed += rd8_raw(q->base + i) != q->first[i];
        moved = overlay_fp_w(q->entry, q->key, q->wn, q->w) != q->fp;
        if (changed && !moved) { FILE *d = fopen(q->dump, "wb"); if (d) { for (uint32_t i = 0; i < q->size; i++) fputc((int)rd8_raw(q->base + i), d); fclose(d); } }
    }
    const char *p = getenv("AREK_UNKNOWN"); FILE *f = p ? fopen(p, "a") : NULL;
    if (!q->ended[0]) snprintf(q->ended, sizeof q->ended, "%s", q->left <= 0 ? "frames" : "exit");   /* what ended the wait: its frames, the run's end, or "unknown XXXXXX" */
    fprintf(f ? f : stderr, "{\"kind\": \"module\", \"base\": \"%06x\", \"size\": \"%x\", \"entry\": \"%06x\", \"key\": %u, %s%s%s\"fp\": \"%016llx\", \"dump\": \"%s\", \"settled\": %ld, \"changed\": %ld, \"key_moved\": %d, \"ended\": \"%s\"}\n",
            (unsigned)q->base, (unsigned)q->size, (unsigned)q->entry, (unsigned)q->key, *q->more ? "\"more\": \"" : "", q->more, *q->more ? "\", " : "", (unsigned long long)q->fp, q->dump,
            q->settle - q->left, changed, moved, q->ended);
    if (f) fclose(f);
    if (q->settle) fprintf(stderr, "overlay_call: the module at %06x after %ld frames (%s): %ld bytes of its area changed%s\n", (unsigned)q->base, q->settle - q->left, q->ended, changed,
                           moved ? " and so did its key - the first dump is kept" : "");
#ifdef COV_LO
    { const char *c = getenv("AREK_COVER"); FILE *cf = c ? fopen(c, "w") : NULL; if (cf) { cov_dump(cf); fclose(cf); } }
#endif
    fflush(NULL); _Exit(41);
}
extern unsigned long AREK_CODE_EPOCH;
void arek_discover_frame(void) { AREK_CODE_EPOCH++; if (OVL_PEND.on && --OVL_PEND.left <= 0) arek_module_end(); }   /* the host: a frame is over (1.24.0: the modules' routines compare their code again) */
static void arek_module_cut(uint32_t a) { if (OVL_PEND.on) { snprintf(OVL_PEND.ended, sizeof OVL_PEND.ended, "unknown %06x", (unsigned)a); arek_module_end(); } }
static int arek_unknown_module(uint32_t base, uint32_t size, uint32_t entry, uint32_t key, uint64_t fp, const char *more, uint32_t wn, const uint32_t *w) {   /* more: the area's further windows as the option spells them ("+52400:256"), "" without */
    ArekPend *q = &OVL_PEND;
    if (q->on) return 1;                                  /* the run goes on until the area has settled: this call is skipped too */
    const char *p = getenv("AREK_UNKNOWN"); const char *sl = p ? strrchr(p, '/') : NULL;
    snprintf(q->dump, sizeof q->dump, "%.*sovl_%06x_%016llx.bin", sl ? (int)(sl - p + 1) : 0, sl ? p : "", (unsigned)entry, (unsigned long long)fp);
    FILE *d = fopen(q->dump, "wb");
    if (d) { for (uint32_t i = 0; i < size; i++) fputc((int)rd8_raw(base + i), d); fclose(d); } else q->dump[0] = 0;
    q->base = base; q->size = size; q->entry = entry; q->key = key; q->wn = wn; q->w = w; q->more = more; q->fp = fp; q->settle = 0;
    fprintf(stderr, "overlay_call: unknown module at %06x (entry %06x, %u bytes there%s %016llx) - arek discover\n", (unsigned)base, (unsigned)entry, (unsigned)key, more, (unsigned long long)fp);
#ifdef TICK_HOOK
    { const char *s = getenv("AREK_DISCOVER_SETTLE"); q->settle = s ? atol(s) : 50; if (q->settle < 0) q->settle = 0; }
#endif
    q->left = q->settle; q->on = 1;
    q->ended[0] = 0;
    if (!q->settle) arek_module_end();                    /* nobody counts frames, or asked so: now */
    q->first = (uint8_t *)malloc(size ? size : 1);
    if (q->first) for (uint32_t i = 0; i < size; i++) q->first[i] = rd8_raw(base + i);
    atexit(arek_module_end);                              /* the run ends before the frames are over */
    return 1;
}
/* 1.24.0 (Shadow of the Beast III, KIT-GAP G24): a module is taken by its fingerprint - a few hundred bytes of its area.
   Two modules whose code differs outside those bytes (that game's music of worlds 1 and 2: a few immediates apart) are one
   module to overlay_call, and the second runs the first's translation without a word. With -DAREK_DISCOVER every routine
   of a module therefore compares, when it is entered (once a frame of a host, once 64 calls of overlay_call), the bytes
   of its instructions as the translation was made from them with the RAM - the routine's first line,
   AREK_CODE(module, entry, "ADDR:HEX.HEX;ADDR:HEX"): runs of addresses, a dot between instructions. The first
   difference ends the run with one record - kind "code": the module, the routine, the instruction, the address, the
   image's byte and the RAM's - and exit 42: another module with the same key bytes (a further window there tells
   them apart) or an instruction the program rewrites (--live, --smc). Only routines that run are compared: a root
   that led into data is a routine nobody enters. $AREK_DISCOVER_CODE=0: no check. */
unsigned long AREK_CODE_EPOCH = 1;
static int arek_hexv(char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }
void arek_code_check(const char *mod, uint32_t entry, const char *s) {
    static int on = -1;
    if (on < 0) { const char *e = getenv("AREK_DISCOVER_CODE"); on = !(e && *e == '0'); }
    if (!on) return;
    while (*s) {
        uint32_t a = 0, at;
        for (; *s && *s != ':'; s++) a = a << 4 | (uint32_t)arek_hexv(*s);
        if (*s) s++;
        for (at = a; *s && *s != ';'; ) {
            if (*s == '.') { at = a; s++; continue; }     /* the next instruction begins */
            unsigned want = (unsigned)(arek_hexv(s[0]) << 4 | arek_hexv(s[1])), got = rd8_raw(a);
            if (want != got) {
                arek_module_cut(a);                       /* an unknown module whose area is still watched goes first */
                const char *p = getenv("AREK_UNKNOWN"); FILE *f = p ? fopen(p, "a") : NULL;
                fprintf(f ? f : stderr, "{\"kind\": \"code\", \"module\": \"%s\", \"fn\": \"%06x\", \"insn\": \"%06x\", \"addr\": \"%06x\", \"image\": \"%02x\", \"ram\": \"%02x\"}\n",
                        mod, (unsigned)entry, (unsigned)at, (unsigned)a, want, got);
                if (f) fclose(f);
                fprintf(stderr, "module %s, routine %06x: the instruction at %06x was translated from %02x at %06x, the RAM holds %02x - another module with the same key bytes, or code the program rewrites\n",
                        mod, (unsigned)entry, (unsigned)at, want, (unsigned)a, got);
#ifdef COV_LO
                { const char *c = getenv("AREK_COVER"); FILE *cf = c ? fopen(c, "w") : NULL; if (cf) { cov_dump(cf); fclose(cf); } }
#endif
                fflush(NULL); _Exit(42);
            }
            s += 2; a++;
        }
        if (*s) s++;
    }
}
#endif
'''
RUNTIME = RUNTIME.replace('%%TIMING%%', TIMING_RT + WAIT_RT)
# 1.24.0: a module's routine begins with AREK_CODE(module, entry, "ADDR:HEX;...") - nothing without -DAREK_DISCOVER
AREK_CODE_RT = '''#ifndef AREK_CODE
#ifdef AREK_DISCOVER
void arek_code_check(const char *mod, uint32_t entry, const char *s);
extern unsigned long AREK_CODE_EPOCH;
#define AREK_CODE(mod, entry, s) do { static unsigned long s_ = 0; if (s_ != AREK_CODE_EPOCH) { s_ = AREK_CODE_EPOCH; arek_code_check(mod, entry, s); } } while (0)
#else
#define AREK_CODE(mod, entry, s) ((void)0)
#endif
#endif'''
PROFILE_OFF = '#define PROF_WRITE(a) ((void)0)\n'


# 1.0.81 (--operand): the instructions whose <ea> is their source when it is a register (add/sub/cmp/and/or <ea>,Dn: a
# Dn,<ea> form has a memory <ea>; eor Dn,<ea> may write a Dn and is not here), and the stand-in for an immediate kept in i.imm
EA_SOURCE = {'add', 'adda', 'sub', 'suba', 'cmp', 'cmpa', 'and', 'or', 'tst', 'mulu', 'muls', 'divu', 'divs', 'btst'}
OPERAND_SENT = 0x7fffeeed


class Gen:
    # (registr, posun) -> jmeno stubu: sdileno s decoder.STUBS
    @property
    def STUBS(self):
        return decoder.STUBS

    def __init__(self, data, base, funcs, cfg=None, flow=NOFLOW, timing=False, profile=False, cover=False,
                 cover_in_tick=False, bus_table=False, resume=False):
        self.data, self.base, self.flow, self.timing = data, base, flow, timing
        self.resume = resume                             # --resume: every instruction is a target of call_addr
        self.labels = {}                                 # entry -> [instruction addresses], with resume
        self.bus_table = bus_table                       # 1.0.72: a module / library has its own table and registers it (bus_rows_register)
        self.tab_insns = {}                              # pc -> Insn of every translated instruction
        self.smc_rows = {}                               # (pc, bytes) -> (site, Insn): the other contents of rewritten places (Flow.smc)
        self.profile = profile and not flow.lib          # the profile lives in the main runtime
        self.jumps = False                               # 1.13.1: the routine being generated has a run-time jmp (jump_entry)
        self.cover = cover and not flow.lib              # so does the coverage bitmap
        self.cover_in_tick = cover_in_tick and timing    # the mark rides in TICK: no extra lines in the body
        self.cov_pcs = {}                                # entry -> [instruction addresses translated]
        self.funcs = funcs                  # [(start, end, entry)] - linearni useky
        self.cfg = cfg or {}                # entry -> {adresa: Insn} z grafu toku
        self.entries = {e: (s, en) for s, en, e in funcs}
        for e in self.cfg:
            self.entries.setdefault(e, None)
        self.out = []
        self.stats = {}
        self.cur = None                     # entry of the routine being generated
        self.used_flow = set()              # 1.0.81: (kind, address) of the hooks and operands placed

    def emit(self, s=''):
        self.out.append(s)

    def gen(self):
        if not self.flow.lib:
            prof = ''
            if self.profile:
                entries = sorted(set(self.all_entries()))
                prof = PROFILE_RT % {'n': max(1, len(entries)), 'addrs': ', '.join('0x%xu' % e for e in entries) or '0'}
                self.prof_index = {e: k for k, e in enumerate(entries)}
            cov = COVER_RT % {'lo': self.base, 'n': max(1, len(self.data) // 2),
                              'in_tick': '#define COV_TICK(pc) cov_mark(pc)' if self.cover_in_tick else ''} if self.cover else ''
            self.emit(RUNTIME.replace('%%PROFILE%%', cov + (prof or PROFILE_OFF)))
        else:                               # guarded: a main translation included before wins
            self.emit((TIMING_RT if self.timing else '') + WAIT_RT)
            if self.resume:
                self.emit('#ifndef AREK_RESUME\n#error "a --resume module needs a --resume main translation"\n#endif')
        for name in sorted(set(self.flow.externs.values())):
            self.emit('void %s(M68 *m);' % name)
        for text in self.flow.declare:                    # 1.0.81: what the hooks' and operands' C uses
            # 1.11.0: once a translation unit - a project that includes its modules in one file gets a definition once
            g = 'AREK_DECLARE_%08X' % (zlib.crc32(text.encode('utf-8')) & 0xffffffff)
            self.emit('#ifndef %s\n#define %s\n%s\n#endif' % (g, g, text))
        for name, kind in sorted({h for hs in self.flow.hooks.values() for h in hs}):
            self.emit('%s %s(M68 *m);' % ('int' if kind == 'skip' else 'void', name))
        for entry in self.all_entries():
            self.emit('void %s(M68 *m);' % self.flow.fname(entry))
            if self.profile:
                self.emit('static void %s_body(M68 *m);' % self.flow.fname(entry))
        self.emit('void overlay_call(M68 *m, uint32_t a);')
        self.emit('void call_addr(M68 *m, uint32_t a);')
        if self.flow.module:
            self.emit('void overlay_register(uint64_t fp, void (*fn)(M68 *, uint32_t), const char *name, uint32_t base, uint32_t key, uint32_t end);')
            if self.module_windows():
                self.emit('void overlay_register_w(uint64_t fp, void (*fn)(M68 *, uint32_t), const char *name, uint32_t base, uint32_t key, uint32_t end, uint32_t n, const uint32_t *w);')
            self.emit(AREK_CODE_RT)                       # 1.24.0: under -DAREK_DISCOVER its routines compare their code with the RAM
        if self.flow.lib and self.bus_table:
            self.emit('void bus_rows_register(uint32_t lo, uint32_t hi, const uint8_t *(*fn)(uint32_t, const uint16_t **, const uint8_t **), uint64_t fp);')
            sfx = self.bus_sfx()                          # 1.7.5: this module's instructions take its own rows first
            self.emit('static const uint8_t *bus_row%s(uint32_t pc, const uint16_t **var, const uint8_t **pat);' % sfx)
            self.emit('#ifdef AREK_TICK_UNIT\n#undef TICK\n#define TICK(pc, n) (BUS_UNIT = bus_row%s, COV_TICK(pc), PROF_TICK(n), tick_hook(m, (pc), (n)))\n#endif' % sfx)
        self.emit()
        for s, e, entry in self.funcs:
            self.gen_func(s, e, entry)
        for entry in sorted(self.cfg):
            self.gen_cfg_func(entry)
        if self.bus_table and not self.flow.lib:
            self.gen_bus_table()
        if not self.flow.lib:
            self.gen_dispatch()
        if self.flow.module:
            self.gen_module()
        if self.bus_table and self.flow.lib:
            self.gen_bus_table()                          # behind the module's registration: its rows go under its entry
            self.emit('#ifdef AREK_TICK_UNIT              /* 1.7.5: what follows the module ticks as the main translation */')
            self.emit('#undef TICK\n#define TICK(pc, n) (BUS_UNIT = 0, COV_TICK(pc), PROF_TICK(n), tick_hook(m, (pc), (n)))\n#endif')
        return '\n'.join(self.out)

    def bus_sfx(self):
        """The name suffix of a module's / library's bus table (1.0.72)."""
        if not self.flow.lib:
            return ''
        return '_' + ((self.flow.prefix[0] if self.flow.prefix else None) or 'lib_%x' % self.base)

    def gen_bus_table(self):
        """{words, extra accesses, flags} (timing.bus_table_entry) per instruction word, in segments of
        the image that hold translated code (BUS_SPARSE: gaps over 256 words are left out, so an image
        with code at $400 and at $C00000 does not get 12 MB of zeros); bus_tab_row(pc) finds the row,
        a host's arek_bus_glue.h calls it in tick_hook."""
        from .timing import bus_table_entry, bus_order, bus_poll
        from . import buspat
        pats, pat_off, blob, var_ix, var_tab = {}, {}, bytearray(), {}, []

        def var_of(i):
            """1.0.55: the index + 1 of the instruction's pattern list in BUS_VAR (0: no pattern known)."""
            try:
                vs = buspat.variants(i)
            except Exception:                            # noqa: BLE001 - an instruction the table cannot key
                vs = None
            if not vs:
                return 0
            if privileged(i):                            # 1.13.4: its privilege violation - the 34 clocks and the bus cycles of a TRAP
                trap = buspat.table()['shapes'].get('trap #|1')
                if trap:
                    vs = list(vs) + [dict(trap[0], clocks=34)]
            key = tuple((v['clocks'], buspat.encode(v)) for v in vs)
            if key not in var_ix:
                var_ix[key] = len(var_tab) // 2 + 1
                for n, (c, enc) in enumerate(key):
                    if enc not in pat_off:
                        pat_off[enc] = len(blob)
                        blob.extend(enc)
                    var_tab.extend([(c & 0x7fff) | (0x8000 if n == len(key) - 1 else 0), pat_off[enc]])
            return var_ix[key]
        n = max(1, len(self.data) // 2)
        rows = {}

        def row_of(i, flag=0):
            try:
                v = var_of(i)
                w, x, f = bus_table_entry(i)
                return '%d,%d,%d' % (w, x, f | flag) + ',%d,%d,%d' % (bus_order(i) | bus_poll(i) << 2, v & 255, v >> 8)
            except Unsupported:
                return '%d,0,%d,0,0,0' % ((i.end - i.addr) // 2, flag)
        smc_pcs = {pc for pc, _ in self.smc_rows}          # 1.0.66: bit 7 of the flags = a rewritten place, bus_smc_row decides
        for pc, i in self.tab_insns.items():
            k = (pc - self.base) // 2
            if 0 <= k < n:
                rows[k] = row_of(i, 0x80 if pc in smc_pcs else 0)
        for pc in smc_pcs:                                  # an instruction only the other content has there
            k = (pc - self.base) // 2
            if 0 <= k < n and k not in rows:
                rows[k] = '0,0,128,0,0,0'
        smc_tab = [(pc, alt, site, row_of(x)) for (pc, alt), (site, x) in sorted(self.smc_rows.items())]
        segs = []
        for k in sorted(rows):
            if segs and k - segs[-1][1] <= 256:
                segs[-1][1] = k
            else:
                segs.append([k, k])
        if not segs:
            segs = [[0, 0]]
        lib = self.flow.lib
        sfx = self.bus_sfx()                               # 1.0.72: a module's / library's own table under its name
        self.emit('/* bus table (recomp --bus-table): words, extra accesses, flags per instruction word, in %d segment(s) of the image */' % len(segs))
        if not lib:
            self.emit('#define BUS_SPARSE 1')
            self.emit('#define BUS_ROW4 1')                # 1.0.53: a fourth byte, timing.bus_order (the last prefetch's place)
            self.emit('#define BUS_ROW6 1')                # 1.0.55: bytes 5-6, the instruction's bus pattern list (arek.m68k.buspat)
            self.emit('#define BUS_ROWSRC 1')              # 1.0.72: BUS_ROW_VAR / BUS_ROW_PAT = the tables of the row bus_tab_row gave last
        if len(blob) > 0xffff or len(var_tab) // 2 > 0xfffe:
            raise Unsupported('bus table: %d bytes of patterns' % len(blob))
        self.emit('static const uint8_t BUS_PAT%s[%d] = {%s};' % (sfx, max(1, len(blob)), ','.join(str(b) for b in blob) or '0'))
        self.emit('static const uint16_t BUS_VAR%s[%d] = {%s};' % (sfx, max(2, len(var_tab)), ','.join(str(x) for x in var_tab) or '0,0'))
        if not lib:
            self.emit('#define BUS_LO 0x%xu' % self.base)
            self.emit('static const uint16_t *BUS_ROW_VAR = BUS_VAR; static const uint8_t *BUS_ROW_PAT = BUS_PAT;')
        for j, (a, b) in enumerate(segs):
            self.emit('static const uint8_t BUS_SEG%d%s[%d][6] = {' % (j, sfx, b - a + 1))
            for k in range(a, b + 1, 16):
                self.emit('  ' + ','.join('{%s}' % rows.get(q, '0,0,0,0,0,0') for q in range(k, min(b + 1, k + 16))) + ',')
            self.emit('};')
        n = len(segs)
        dim = str(n) if lib else 'BUS_SEGS_N'
        if not lib:
            self.emit('#define BUS_SEGS_N %d' % n)
        self.emit('static const uint32_t BUS_SEG_LO%s[%s] = {%s};' % (sfx, dim, ', '.join('0x%xu' % (self.base + 2 * a) for a, b in segs)))
        self.emit('static const uint32_t BUS_SEG_HI%s[%s] = {%s};' % (sfx, dim, ', '.join('0x%xu' % (self.base + 2 * b + 2) for a, b in segs)))
        self.emit('static const uint8_t (*const BUS_SEGS%s[%s])[6] = {%s};' % (sfx, dim, ', '.join('BUS_SEG%d%s' % (j, sfx) for j in range(n))))
        if smc_tab:
            self.emit('/* --smc: the rows of the other contents of rewritten places, taken while their words are in RAM */')
            self.emit('static const uint8_t BUS_SMC%s[%d][6] = {%s};' % (sfx, len(smc_tab), ','.join('{%s}' % r for _, _, _, r in smc_tab)))
            self.emit('static const uint8_t *bus_smc_row%s(uint32_t pc, const uint8_t *r) {' % sfx)
            for j, (pc, alt, site, _) in enumerate(smc_tab):
                self.emit('    if (pc == 0x%xu && %s) return BUS_SMC%s[%d];' % (pc, smc_cond(site, alt), sfx, j))
            self.emit('    return r;')
            self.emit('}')
        find = ('    for (int k = 0; k < %d; k++) if (pc >= BUS_SEG_LO%s[k] && pc < BUS_SEG_HI%s[k]) { const uint8_t *r = BUS_SEGS%s[k][(pc - BUS_SEG_LO%s[k]) >> 1]; %%s return %s; }'
                % (n, sfx, sfx, sfx, sfx, ('(r[2] & 0x80) ? bus_smc_row%s(pc, r) : r' % sfx) if smc_tab else 'r'))
        if lib:
            self.emit('static const uint8_t *bus_row%s(uint32_t pc, const uint16_t **var, const uint8_t **pat) {' % sfx)
            self.emit(find % ('*var = BUS_VAR%s; *pat = BUS_PAT%s;' % (sfx, sfx)))
            self.emit('    return 0;')
            self.emit('}')
            if self.flow.module:
                mbase = self.flow.module[0]
                fp = '0x%016xull' % self.module_fp()
            else:
                mbase, fp = self.base, '0'
            end = self.base + len(self.data)
            if self.flow.prefix and self.flow.prefix[2]:
                end = min(end, self.flow.prefix[2])
            self.emit('__attribute__((constructor)) static void bus_row%s_register(void) { bus_rows_register(0x%xu, 0x%xu, bus_row%s, %s); }'
                      % (sfx, mbase, end, sfx, fp))
            self.emit()
            return
        self.emit('/* 1.0.72: a pc outside this table - the rows a module or a library registered (bus_rows_register): of the ranges that')
        self.emit('   hold it, a library\'s or the module overlay_call entered last */')
        self.emit('static const uint8_t *bus_ext_row(uint32_t pc) {')
        self.emit('    static int hit = -1; static unsigned long gen = 0;')
        self.emit('    if (hit < 0 || gen != OVL_GEN || pc - BUSX[hit].lo >= BUSX[hit].hi - BUSX[hit].lo) {')
        self.emit('        unsigned long best = 0; hit = -1; gen = OVL_GEN;')
        self.emit('        for (int k = 0; k < BUSX_N; k++) if (pc - BUSX[k].lo < BUSX[k].hi - BUSX[k].lo) {')
        self.emit('            unsigned long s = BUSX[k].ovl < 0 ? 1 : OVL[BUSX[k].ovl].stamp;')
        self.emit('            if (s && s >= best) { best = s; hit = k; } }')
        self.emit('        if (hit < 0) {                  /* code entered without overlay_call (a host that starts inside a module): by the fingerprint, once a dispatch count */')
        self.emit('            static unsigned long tried = ~0ul;')
        self.emit('            if (tried == OVL_GEN) return 0;')
        self.emit('            tried = OVL_GEN;')
        self.emit('            for (int k = 0; k < BUSX_N && hit < 0; k++) if (BUSX[k].ovl >= 0 && pc - BUSX[k].lo < BUSX[k].hi - BUSX[k].lo')
        self.emit('                && overlay_is(BUSX[k].ovl)) { OVL[BUSX[k].ovl].stamp = 1; hit = k; }')
        self.emit('            if (hit < 0) return 0; } }')
        self.emit('    return BUSX[hit].fn(pc, &BUS_ROW_VAR, &BUS_ROW_PAT);')
        self.emit('}')
        self.emit('static inline const uint8_t *bus_tab_row(uint32_t pc) {')
        self.emit('#ifdef AREK_TICK_UNIT              /* 1.7.5: a module\'s instruction - its own row, also where the main image has code */')
        self.emit('    if (BUS_UNIT) { const uint8_t *r = BUS_UNIT(pc, &BUS_ROW_VAR, &BUS_ROW_PAT); if (r) return r; }')
        self.emit('#endif')
        self.emit(find % 'BUS_ROW_VAR = BUS_VAR; BUS_ROW_PAT = BUS_PAT;')
        self.emit('    return BUSX_N ? bus_ext_row(pc) : 0;')
        self.emit('}')
        self.emit()

    def gen_dispatch(self):
        """overlay_call (the areas of Flow.overlays) and call_addr (every entry of this
        translation, the overlay areas, else unknown_call) for run-time targets."""
        self.emit('void overlay_call(M68 *m, uint32_t a) {')
        self.emit('    a = ADDR24(a);                   /* 1.0.27: the 68000 has 24 address lines (Xenon 2 KIT-GAP 6) */')
        self.emit('    uint32_t base = 0, size = 0, key = 0, wn = 0; const uint32_t *w = 0; const char *more = "";')
        for o in self.flow.overlays:
            b, n, k = o[:3]
            win = tuple(o[3]) if len(o) > 3 else ()
            if win:                                     # 1.12.0: the area's fingerprint goes on over these windows
                self.emit('    static const uint32_t OVLW_%x[] = { %s };' % (b, ', '.join('0x%xu, %du' % x for x in win)))
            self.emit('    if (a - 0x%xu < 0x%xu) { base = 0x%xu; size = 0x%xu; key = %du;%s }'
                      % (b, n, b, n, k, ' wn = %du; w = OVLW_%x; more = "%s";' % (len(win), b, ''.join('+%x:%d' % x for x in win)) if win else ''))
        self.emit('    if (!size) unknown_call(a);')
        self.emit('#ifdef AREK_DISCOVER')
        self.emit('    { static unsigned n_ = 0; if (!(++n_ & 63)) AREK_CODE_EPOCH++; }   /* 1.24.0: a module\'s routines compare their code with the RAM again */')
        self.emit('#endif')
        self.emit('    {   /* 1.0.15 (Turrican II KIT-GAPS 23): a loaded module whose EXTENT covers a, whichever area a falls in; of several, the')
        self.emit('        * nearest base (an intro and a music block loaded at once; a level module whose code runs past its area) */')
        self.emit('        int best = -1;')
        self.emit('        for (int i = 0; i < OVL_N; i++)')
        self.emit('            if (OVL[i].base <= a && a < OVL[i].end && (best < 0 || OVL[i].base > OVL[best].base) && overlay_is(i)) best = i;')
        self.emit('        if (best >= 0) { OVL[best].stamp = ++OVL_GEN; OVL[best].fn(m, a); return; } }')
        self.emit('    for (int i = 0; i < OVL_N; i++)')
        self.emit('        if (OVL[i].base - base < size && overlay_is(i)) { OVL[i].stamp = ++OVL_GEN; OVL[i].fn(m, a); return; }')
        self.emit('    uint64_t fp = overlay_fp_w(a, key, wn, w);')
        self.emit('#ifdef AREK_DISCOVER')
        self.emit('    if (arek_unknown_module(base, size, a, key, fp, more, wn, w)) return;   /* 1.19.0: a host counts frames - the call is skipped, the area dumped when it has settled */')
        self.emit('#endif')
        self.emit('#ifdef OVERLAY_HOOK')
        self.emit('    overlay_unknown_hook(m, base, a, fp); return;')
        self.emit('#else')
        self.emit('    fprintf(stderr, "overlay_call: unknown module at %06x (entry %06x, %u bytes there%s %016llx)\\n", '
                  'base, a, key, more, (unsigned long long)fp);')
        self.emit('    exit(5);')
        self.emit('#endif')
        self.emit('}')
        self.emit('void call_addr(M68 *m, uint32_t a) {')
        self.emit('    a = ADDR24(a);                   /* 1.0.27: a target with a flag in its top byte is the same address */')
        ents = sorted(set(self.all_entries()))
        self.emit_switch('a', [(e, '%s(m); return;' % self.flow.fname(e)) for e in ents] + self.resume_cases(ents), '    ')
        for o in self.flow.overlays:
            self.emit('    if (a - 0x%xu < 0x%xu) { overlay_call(m, a); return; }' % (o[0], o[1]))
        self.emit('    unknown_call(a);')
        self.emit('}')
        self.emit()

    def gen_module(self):
        """An overlay module: a dispatcher over its entries, registered at start-up under the
        FNV-1a 64 of its first ``key`` bytes at ``base`` (as overlay_call will hash the area) and, 1.12.0, of its further
        windows."""
        base, key = self.flow.module[:2]
        win = self.module_windows()
        fp = self.module_fp()
        end = self.base + len(self.data)                 # 1.0.15: the module's extent - its image, cut by the --prefix range
        if self.flow.prefix and self.flow.prefix[2]:
            end = min(end, self.flow.prefix[2])
        name = self.flow.prefix[0] or 'module_%x' % base
        self.emit('static void ovl_%s(M68 *m, uint32_t a) {' % name)
        self.emit('    a = ADDR24(a);')
        own = sorted(set(x for x in self.all_entries() if self.flow.in_module(x)))
        self.emit_switch('a', [(e, '%s(m); return;' % self.flow.fname(e)) for e in own] + self.resume_cases(own), '    ')
        self.emit('    unknown_call(a);')
        self.emit('}')
        if win:
            self.emit('__attribute__((constructor)) static void ovl_%s_register(void) '
                      '{ static const uint32_t w[] = { %s }; overlay_register_w(0x%016xull, ovl_%s, "%s", 0x%xu, %du, 0x%xu, %du, w); }'
                      % (name, ', '.join('0x%xu, %du' % x for x in win), fp, name, name, base, key, end, len(win)))
        else:
            self.emit('__attribute__((constructor)) static void ovl_%s_register(void) '
                      '{ overlay_register(0x%016xull, ovl_%s, "%s", 0x%xu, %du, 0x%xu); }' % (name, fp, name, name, base, key, end))
        self.emit()

    def module_windows(self):
        """The module's further fingerprint windows: its own (``--overlay-module BASE:KEY+ADDR:LEN``), else those of the
        overlay area its base lies in (``--overlay`` of the same translation) - a module of an area with windows that
        registered without them would be taken for every module that begins like it."""
        if len(self.flow.module) > 2 and self.flow.module[2]:
            return tuple(self.flow.module[2])
        o = self.flow.overlay_of(self.flow.module[0])
        return tuple(o[3]) if o and len(o) > 3 else ()

    def module_fp(self):
        """The fingerprint this module registers under: FNV-1a 64 of its image's first ``key`` bytes at its base, then
        of each further window (1.12.0) - what overlay_call hashes out of the RAM."""
        from ..headless.trace import fnv1a64
        base, key = self.flow.module[:2]
        win = self.module_windows()
        if len(win) > 4:
            raise Unsupported('overlay module: %d further windows, at most 4' % len(win))
        blob = b''
        for a, n in ((base, key),) + win:
            off = a - self.base
            if off < 0 or off + n > len(self.data):
                raise Unsupported('overlay module: $%x+%d is outside the image' % (a, n))
            blob += self.data[off:off + n]
        return fnv1a64(blob)

    def all_entries(self):
        return [e for _, _, e in self.funcs] + sorted(self.cfg)

    def resume_cases(self, entries):
        """--resume: the dispatcher's cases for the instructions inside the routines; of several routines holding one
        instruction (a shared tail) the first will do, all the state is in M68 and RAM."""
        seen = set(entries)
        out = []
        for e in entries:
            for a in self.labels.get(e, ()):
                if a not in seen:
                    seen.add(a)
                    out.append((a, 'RESUME_PC = 0x%xu; %s(m); return;' % (a, self.flow.fname(e))))
        return out

    SWITCH_SPAN = 0x4000

    def emit_switch(self, var, cases, ind):
        """``switch (var)`` over (value, statement) pairs. 1.0.48 (SWIV KIT-GAPS 3): a WebAssembly br_table holds at
        most 65 520 targets, and a switch whose values span more comes out of emcc wrong - silently (a value that has a
        case reaches the default), as a module the browser refuses, or as a failed build; measured with emcc 6.0.12 on
        the 11 684 cases of a --resume dispatcher. Values that span more than SWITCH_SPAN are therefore switched by
        their 4 KB block first: no table is longer than 4096."""
        if not cases or max(c[0] for c in cases) - min(c[0] for c in cases) < self.SWITCH_SPAN:
            self.emit('%sswitch (%s) {' % (ind, var))
            for v, st in cases:
                self.emit('%scase 0x%xu: %s' % (ind, v, st))
            self.emit('%s}' % ind)
            return
        blocks = {}
        for v, st in cases:
            blocks.setdefault(v >> 12, []).append((v, st))
        self.emit('%sswitch (%s >> 12) {' % (ind, var))
        for b in sorted(blocks):
            self.emit('%scase 0x%xu: switch (%s) {' % (ind, b, var))
            for v, st in blocks[b]:
                self.emit('%s    case 0x%xu: %s' % (ind, v, st))
            self.emit('%s    } break;' % ind)
        self.emit('%s}' % ind)

    def routine_head(self, entry, insns):
        """The values rts and rte compare the stack with, and with --resume the way in at any instruction."""
        kinds = {i.kind for i in insns}
        for i in insns:                                    # 1.0.66: an rts / rte a rewritten place may hold
            for _, seq in self.flow.smc_alts(self.data, self.base, i.addr):
                kinds |= {x.kind for x in seq}
        if 'rts' in kinds:
            self.emit('    uint32_t e0 = m->a[7], r0 = RD32_RAW(e0);   /* 1.0.24: rts checks the stack against these */')
        if 'rte' in kinds:
            self.emit('    uint32_t %sp0 = RD32_RAW(m->a[7] + 2);   /* 1.0.26: and rte the frame */'
                      % ('' if 'rts' in kinds else 'e0 = m->a[7], '))
        if self.resume:
            self.labels[entry] = [i.addr for i in insns]
            self.emit('    if (RESUME_PC) { uint32_t r_ = RESUME_PC; RESUME_PC = 0;')
            self.emit_switch('r_', [(i.addr, 'goto L%06x;' % i.addr) for i in insns], '        ')
            self.emit('    }')

    def code_check(self, entry, insns):
        """1.24.0: the first line of a module's routine - AREK_CODE(module, entry, "ADDR:HEX.HEX;ADDR:HEX"): the bytes
        of its instructions as the image has them, in runs of addresses, a dot between two instructions. Left out:
        what the translation reads from the RAM anyway (--live, --operand) and the places it knows as rewritten
        (--smc, as long as their longest content)."""
        if not self.flow.module:
            return
        fl, skip = self.flow, set()
        for i in insns:
            if i.addr in fl.live or i.addr in fl.operands:
                skip.update(range(i.addr, i.end))
            if i.addr in fl.smc:
                skip.update(range(i.addr, max([i.end] + [i.addr + len(b) for b in fl.smc[i.addr]])))
        runs, end = [], None
        for i in sorted(insns, key=lambda x: x.addr):
            o = i.addr - self.base
            if o < 0 or i.end - self.base > len(self.data) or not skip.isdisjoint(range(i.addr, i.end)):
                continue
            h = bytes(self.data[o:i.end - self.base]).hex()
            if i.addr == end:
                runs[-1] += '.' + h                        # the next instruction of the run
            else:
                runs.append('%x:%s' % (i.addr, h))
            end = i.end
        text = ';'.join(runs)
        if text:                                           # in pieces: a string literal of any length is not every compiler's
            self.emit('    AREK_CODE("%s", 0x%xu, %s);' % (self.flow.prefix[0] or 'module_%x' % self.flow.module[0], entry,
                                                             ' '.join('"%s"' % text[n:n + 2000] for n in range(0, len(text), 2000))))

    def func_head(self, entry):
        """The function head; with the profile the body is a static function wrapped by the
        entry, which counts the call and keeps the current routine for clocks and writes."""
        name = self.flow.fname(entry)
        if not self.profile:
            return 'void %s' % name
        self.emit('void %s(M68 *m) { prof_enter(%d); %s_body(m); prof_leave(); }'
                  % (name, self.prof_index[entry], name))
        return 'static void %s_body' % name

    def gen_cfg_func(self, entry):
        """Telo z grafu toku: emituji se jen dosazitelne instrukce, propad na
        dalsi adresu se v poradi hlida a jinak se doplni `goto`."""
        ins = self.cfg[entry]
        self.cur = entry
        order = sorted(ins)
        idx = {a: k for k, a in enumerate(order)}
        self.emit('/* vstup $%06x, %d instrukci z grafu toku */' % (entry, len(ins)))
        head = len(self.out)
        self.emit('%s(M68 *m) {' % self.func_head(entry))
        self.jumps = False
        self.routine_head(entry, [ins[a] for a in order])
        self.code_check(entry, [ins[a] for a in order])
        if order and order[0] != entry:
            self.emit('    goto L%06x;' % entry)
        for k, a in enumerate(order):
            i = ins[a]
            self.stats[i.kind] = self.stats.get(i.kind, 0) + 1
            self.tab_insns[a] = i
            self.emit('L%06x: ; /* %s */' % (a, i.text))
            if self.cover:
                self.cov_pcs.setdefault(entry, []).append(a)
                if not self.cover_in_tick or self.tick(i) is None:
                    self.emit('    COV_MARK(0x%xu);' % a)
            for line in self.insn(i, None, None, ins):
                self.emit('    ' + line)
            nxt = [] if self.inline_target(i) is not None else successors(i)
            if i.end in nxt and (k + 1 >= len(order) or order[k + 1] != i.end):
                fl = self.flow
                if i.end in fl.externs or i.end in fl.stops or i.end in fl.rets or i.end in fl.exits or i.end not in ins:
                    self.emit('    ' + self.br(i.end, None, None, ins))   # a fall-through into an --extern / stop / ret / exit (G54) or into another routine (1.0.12, Turrican II KIT-GAPS 18): no label of this function there
                else:
                    self.emit('    goto L%06x;' % i.end)
        self.emit('    return;')
        self.emit('}')
        self.jump_entry(entry, head)
        self.emit()

    def _insns(self, start, end):
        out, addr = [], start
        while addr < end:
            out.append(decode(self.data, self.base, addr))
            addr = out[-1].end
        return out

    def gen_func(self, start, end, entry):
        self.emit('/* $%06x - $%06x, vstup $%06x */' % (start, end, entry))
        head = len(self.out)
        self.emit('%s(M68 *m) {' % self.func_head(entry))
        self.jumps = False
        self.cur = entry
        self.routine_head(entry, self._insns(start, end))
        self.code_check(entry, self._insns(start, end))
        if entry != start:
            self.emit('    goto L%06x;' % entry)
        addr = start
        while addr < end:
            ins = decode(self.data, self.base, addr)
            self.stats[ins.kind] = self.stats.get(ins.kind, 0) + 1
            self.tab_insns[addr] = ins
            self.emit('L%06x: ; /* %s */' % (addr, ins.text))
            if self.cover:
                self.cov_pcs.setdefault(entry, []).append(addr)
                if not self.cover_in_tick or self.tick(ins) is None:
                    self.emit('    COV_MARK(0x%xu);' % addr)
            for line in self.insn(ins, start, end):
                self.emit('    ' + line)
            addr = ins.end
        self.emit('    return;')
        self.emit('}')
        self.jump_entry(entry, head)
        self.emit()

    def jump_entry(self, entry, head):
        """1.13.1: the routine just generated has a `jmp (An)` resolved at run time (JMP_TO): what was generated is its
        body, and its entry runs the chain of targets in a loop (JMP_RUN in the runtime) - no C frame a hop."""
        if not self.jumps:
            return
        name = self.flow.fname(entry)
        if self.profile:                                  # the profile's entry is there: the loop inside its count
            k = next(k for k in range(head, len(self.out)) if self.out[k].startswith('void %s(M68 *m) { prof_enter(' % name))
            self.out[k] = self.out[k].replace('%s_body(m);' % name, 'JMP_RUN(%s_body, 0x%xu);' % (name, entry))
            return
        k = next(k for k in range(head, len(self.out)) if self.out[k] == 'void %s(M68 *m) {' % name)
        self.out[k] = 'static void %s_j(M68 *m) {' % name
        self.emit('void %s(M68 *m) { JMP_RUN(%s_j, 0x%xu); }' % (name, name, entry))

    def insn(self, i, start, end, ins=None):
        """The lines of instruction i: its TICK and its body - at a rewritten place (Flow.smc) one block per content,
        chosen by the words in RAM when the place runs; a content nobody named is unknown_call."""
        if i.addr in self.flow.live:                       # 1.0.67: the immediate operand as RAM holds it when the instruction runs
            ops = [e for e in (getattr(i, n, None) for n in ('src', 'ea', 'dst')) if e is not None]
            eas = [e for e in ops if getattr(e, 'kind', None) == 'imm' and hasattr(e, 'at')]
            for e in eas:
                e.live = True
            if not eas:
                # 1.11.0 (Shadow of the Beast III, KIT-GAP G3: `lea $3e02.w,a0` and `lea $639ae.l,a0` with the address
                # rewritten at run time - the menu walked another list): an instruction without an immediate - its
                # absolute address as RAM holds it
                absl = [e for e in ops if getattr(e, 'mode', None) in (70, 71) and hasattr(e, 'at')]
                if absl and i.kind in ('jmp', 'jsr'):
                    raise Unsupported('--live $%x: %s is a jump or a call - name what it can reach with --indirect' % (i.addr, i.text))
                if not absl:
                    raise Unsupported('--live $%x: %s has no immediate operand and no absolute address in an extension word' % (i.addr, i.text))
                for e in absl:
                    e.live = True
                    e.addr = ('(uint32_t)(int32_t)(int16_t)rd16_raw(0x%xu)' % e.at if e.mode == 70
                              else '((rd16_raw(0x%xu) << 16) | rd16_raw(0x%xu))' % (e.at, e.at + 2))
        sent = None
        if i.addr in self.flow.operands:                   # 1.0.81: the source operand as the project's expression
            expr, mn = self.flow.operands[i.addr], i.text.split()[0].split('.')[0]
            e = getattr(i, 'src', None) or (i.ea if mn in EA_SOURCE and hasattr(i, 'ea') else None)
            if e is not None and getattr(e, 'kind', None) in ('imm', 'd', 'a'):
                e.expr = expr
            elif e is None and isinstance(getattr(i, 'imm', None), int) and not isinstance(i.imm, bool):
                sent, i.imm = i.imm, OPERAND_SENT                # addi / cmpi / moveq / addq ...: the number in the text, replaced below
            else:
                raise Unsupported('--operand $%x: %s has no immediate or register source operand' % (i.addr, i.text))
            self.used_flow.add(('operand', i.addr))
        own = ([self.tick(i)] if self.timing and self.tick(i) else []) + self.body(i, start, end, ins)
        if sent is not None:
            i.imm = sent
            mask = {SZ_B: 0xff, SZ_W: 0xffff, SZ_L: 0xffffffff}.get(getattr(i, 'sz', SZ_L), 0xffffffff)
            v = '((uint32_t)(%s) & 0x%xu)' % (expr, mask)
            new = [re.sub(r'0x%xu|%du?\b' % (OPERAND_SENT, OPERAND_SENT), lambda _m: v, x) for x in own]
            if new == own:
                raise Unsupported('--operand $%x: %s folds its immediate into the code' % (i.addr, i.text))
            own = new
        if i.addr in self.flow.hooks:                      # 1.0.81: the project's C at this instruction, by its address
            own = self.hooked(i, own)
        if privileged(i):                                  # 1.13.4: in user mode the exception first (PRIV_ENTER in the runtime)
            own = ['PRIV_ENTER(0x%xu, %s);' % (i.addr, 'TICK(0x%xu, 34)' % i.addr if self.timing else '(void)0')] + own
        alts = self.flow.smc_alts(self.data, self.base, i.addr)
        if not alts:
            return own
        L, kw = [], ''
        for alt, seq in alts:
            L.append('%sif (%s) {   /* --smc: %s */' % (kw, smc_cond(i.addr, alt), '; '.join(x.text for x in seq)))
            for x in seq:
                if (x.addr, alt) not in self.smc_rows:
                    self.smc_rows[(x.addr, alt)] = (i.addr, x)
                if self.timing and self.tick(x):
                    L.append('    ' + self.tick(x))
                L.extend('    ' + ln for ln in self.body(x, start, end, ins))
            if seq[-1].end in successors(seq[-1]):       # it goes on behind itself: never into the other content's lines
                L.append('    ' + self.br(seq[-1].end, start, end, ins))
            kw = '} else '
        o = i.addr - self.base
        n = max(len(alt) for alt, _ in alts)
        L.append('} else if (%s) {' % smc_cond(i.addr, bytes(self.data[o:o + n])))
        L.extend('    ' + ln for ln in own)
        L.append('} else { unknown_call(0x%xu); return; }   /* --smc: words nobody named */' % i.addr)
        return L

    def hooked(self, i, own):
        """1.0.81 (Flow.hooks): the lines of instruction i with the project's hooks - before / after it, instead of its
        body, or a skip; the TICK (the instruction's time) stays first."""
        tick = own[:1] if self.timing and self.tick(i) else []
        body = own[len(tick):]
        goes_on = i.end in successors(i)
        flows = len(successors(i)) != 1 or not goes_on
        for name, kind in self.flow.hooks[i.addr]:
            if kind in ('after', 'instead') and flows:
                raise Unsupported('--hook $%x=%s:%s: %s changes the flow (only before / skip there)' % (i.addr, name, kind, i.text))
            if kind == 'before':
                body = ['%s(m);   /* --hook */' % name] + body
            elif kind == 'after':
                body = body + ['%s(m);   /* --hook */' % name]
            elif kind == 'instead':
                body = ['%s(m);   /* --hook: instead of %s */' % (name, i.text)]
            elif kind == 'skip':
                body = ['if (!%s(m)) {   /* --hook: skips %s when nonzero */' % (name, i.text)] + ['    ' + x for x in body] + ['}']
            else:
                raise Unsupported('--hook $%x: kind %r (before, after, instead, skip)' % (i.addr, kind))
            self.used_flow.add(('hook', i.addr))
        return tick + body

    def br(self, target, start, end, ins=None):
        fl = self.flow
        if target in fl.stops:
            return 'unknown_call(0x%xu); return;' % target
        if target in fl.rets:
            return 'return;'
        if target in fl.exits:
            return 'exit_point(m, 0x%xu); return;' % target
        if target in fl.externs:
            return '%s(m); return;' % fl.externs[target]       # jmp into an external routine = tail call
        if ins is not None:
            if target in ins:
                return 'goto L%06x;' % target
        elif start <= target < end:
            return 'goto L%06x;' % target
        if fl.run_time(target):
            return 'overlay_call(m, 0x%xu); return;' % target
        if target in self.entries:
            return '%s(m); return;' % fl.fname(target)
        if fl.lib and not fl.in_module(target):
            return '%s(m); return;' % fl.fname(target)          # into the main translation
        raise Unsupported('skok mimo funkci na $%x' % target)

    def body(self, i, start, end, ins=None):
        k = i.kind
        L = []

        def pre(*eas):
            for e in eas:
                L.extend(e.pre)

        if k == 'rts':
            # 1.0.24 (Xenon 2 KIT-GAP 4): the 68000 jumps to the long at (a7). A routine that pushed a target (pea X /
            # move.l X,-(a7); rts) or replaced its return address does not return to its C caller: rts_jump runs the
            # chain through call_addr. a7 above the entry's (addq.l #4,a7; rts) stays the caller's sp0 check.
            L.append('if (m->a[7] < e0 || (m->a[7] == e0 && RD32_RAW(e0) != r0)) { rts_jump(m, e0); return; }')
            L.append('RET_PC = RD32_RAW(m->a[7]); RET_SP = m->a[7] + 4;')   # 1.0.40: where this rts goes, for the caller's CALL_END
            L.append('m->a[7] += 4;')          # navratova adresa ulozena pri bsr/jsr
            L.append('return;')
        elif k == 'nop':
            L.append(';')
        elif k == 'move':
            # 1.0.23 (Xenon 2 KIT-GAP 3): the source is read BEFORE the destination's address is formed - the 68000
            # (and Moira's execMove: readOp, then writeOp) - so move.l (4,a1),(a1)+ reads a1+4, not a1+8, and
            # move.l a1,-(a1) stores the old a1
            pre(i.src)
            t = 'v%06x' % i.addr
            L.append('uint32_t %s = %s;' % (t, i.src.read(i.sz)))
            pre(i.dst)
            if not i.movea:
                L.append('%s = f_logic(m, %s, %d);' % (t, t, i.sz))
            L.append(i.dst.write(i.sz, t))
        elif k == 'moveq':
            L.append('m->d[%d] = 0x%xu;' % (i.reg, i.imm))
            L.append('f_logic(m, 0x%xu, 2);' % i.imm)
        elif k == 'lea':
            L.append('m->a[%d] = %s;' % (i.an, i.ea.addr))
        elif k == 'tst':
            pre(i.ea)
            L.append('f_logic(m, %s, %d);' % (i.ea.read(i.sz), i.sz))
        elif k == 'clr':
            pre(i.ea)
            if i.ea.kind == 'mem':                     # 1.7.4: the 68000's read before the write (a custom register's effect)
                L.append('rmw_read%d(%s);' % ({SZ_B: 8, SZ_W: 16, SZ_L: 32}[i.sz], i.ea.addr))
            L.append(i.ea.write(i.sz, '0'))
            L.append('m->n = 0; m->z = 1; m->v = 0; m->c = 0;')
        elif k in ('neg', 'not', 'negx'):
            pre(i.ea)
            if k == 'neg':
                L.append(i.ea.write(i.sz, 'f_neg(m, %s, %d)' % (i.ea.read(i.sz), i.sz)))
            elif k == 'not':
                L.append(i.ea.write(i.sz, 'f_logic(m, ~%s, %d)' % (i.ea.read(i.sz), i.sz)))
            else:
                L.append(i.ea.write(i.sz, 'f_negx(m, %s, %d)' % (i.ea.read(i.sz), i.sz)))
        elif k == 'scc':
            pre(i.ea)
            if i.ea.kind == 'mem':                     # 1.7.4: read before the write, as clr
                L.append('rmw_read8(%s);' % i.ea.addr)
            L.append(i.ea.write(SZ_B, 'cond(m, %d) ? 0xff : 0x00' % i.cond))
        elif k == 'addq':
            pre(i.ea)
            if i.ea.kind == 'a':                     # adresovy registr: bez priznaku, 32 bitu
                L.append('m->a[%d] %s= %d;' % (i.ea.reg, '-' if i.sub else '+', i.imm))
            else:
                f = 'f_sub' if i.sub else 'f_add'
                L.append(i.ea.write(i.sz, '%s(m, %du, %s, %d)' % (f, i.imm, i.ea.read(i.sz), i.sz)))
        elif k == 'alui':
            pre(i.ea)
            nm = i.name
            if nm == 'cmpi':
                L.append('f_cmp(m, 0x%xu, %s, %d);' % (i.imm, i.ea.read(i.sz), i.sz))
            elif nm in ('addi', 'subi'):
                f = 'f_add' if nm == 'addi' else 'f_sub'
                L.append(i.ea.write(i.sz, '%s(m, 0x%xu, %s, %d)' % (f, i.imm, i.ea.read(i.sz), i.sz)))
            elif getattr(i.ea, 'sr', None):                # 1.0.10: ori/andi/eori #,ccr (.b: the flags) / #,sr (.w: the whole SR)
                opc = {'ori': '|', 'andi': '&', 'eori': '^'}[nm]
                if i.ea.sr == 'ccr':
                    L.append('sr_set(m, (sr_get(m) & 0xff00u) | ((sr_get(m) %s 0x%xu) & 0xffu), 0);' % (opc, i.imm))
                else:
                    L.append('sr_write(m, (sr_get(m) %s 0x%xu) & 0xffffu);' % (opc, i.imm))   # 1.4.0: S may change a7
            else:
                opc = {'ori': '|', 'andi': '&', 'eori': '^'}[nm]
                L.append(i.ea.write(i.sz, 'f_logic(m, %s %s 0x%xu, %d)'
                                    % (i.ea.read(i.sz), opc, i.imm, i.sz)))
        elif k == 'alu':
            pre(i.ea)
            nm, sz = i.name, i.sz
            dn = 'm->d[%d]' % i.reg
            dnr = {SZ_B: '(uint8_t)' + dn, SZ_W: '(uint16_t)' + dn, SZ_L: dn}[sz]
            if nm == 'cmp':
                L.append('f_cmp(m, %s, %s, %d);' % (i.ea.read(sz), dnr, sz))
            elif nm in ('add', 'sub'):
                f = 'f_add' if nm == 'add' else 'f_sub'
                if i.to_ea:
                    L.append(i.ea.write(sz, '%s(m, %s, %s, %d)' % (f, dnr, i.ea.read(sz), sz)))
                else:
                    L.append('setd(m, %d, %d, %s(m, %s, %s, %d));'
                             % (i.reg, sz, f, i.ea.read(sz), dnr, sz))
            else:
                opc = {'or': '|', 'and': '&'}[nm]
                if i.to_ea:
                    L.append(i.ea.write(sz, 'f_logic(m, %s %s %s, %d)' % (i.ea.read(sz), opc, dnr, sz)))
                else:
                    L.append('setd(m, %d, %d, f_logic(m, %s %s %s, %d));'
                             % (i.reg, sz, i.ea.read(sz), opc, dnr, sz))
        elif k in ('adda', 'suba', 'cmpa'):
            pre(i.ea)
            src = i.ea.read(i.sz)
            if i.sz == SZ_W:
                src = '(uint32_t)(int32_t)(int16_t)(%s)' % src
            if k == 'cmpa':
                L.append('f_cmp(m, %s, m->a[%d], 2);' % (src, i.an))
            else:
                L.append('m->a[%d] = m->a[%d] %s %s;'
                         % (i.an, i.an, '+' if k == 'adda' else '-', src))
        elif k == 'eor':
            pre(i.ea)
            L.append(i.ea.write(i.sz, 'f_logic(m, %s ^ m->d[%d], %d)' % (i.ea.read(i.sz), i.reg, i.sz)))
        elif k == 'pea':
            pre(i.ea)
            L.append('push32(m, %s);' % i.ea.addr)
        elif k == 'link':
            if i.an == 7:                              # 1.0.26: pushes a7 as it was before the decrement (Moira)
                L.append('m->a[7] -= 4; wr32(m->a[7], m->a[7] + 4); m->a[7] = (uint32_t)(m->a[7] + (%d));' % i.disp)
            else:
                L.append('push32(m, m->a[%d]); m->a[%d] = m->a[7]; m->a[7] = (uint32_t)(m->a[7] + (%d));'
                         % (i.an, i.an, i.disp))
        elif k == 'unlk':
            if i.an == 7:                              # a7 <- (a7); the +4 is overwritten
                L.append('m->a[7] = rd32(m->a[7]);')
            else:
                L.append('m->a[7] = m->a[%d]; m->a[%d] = rd32(m->a[7]); m->a[7] += 4;' % (i.an, i.an))
        elif k == 'exg':
            L.append('{ uint32_t t = m->%s[%d]; m->%s[%d] = m->%s[%d]; m->%s[%d] = t; }'
                     % (i.kx, i.rx, i.kx, i.rx, i.ky, i.ry, i.ky, i.ry))
        elif k == 'cmpm':
            pre(i.src, i.dst)
            L.append('f_cmp(m, %s, %s, %d);' % (i.src.read(i.sz), i.dst.read(i.sz), i.sz))
        elif k == 'bcd':
            sub = 1 if i.sub else 0
            if i.mem:                                  # 1.0.23: the source address kept before -(Ax) (abcd -(a0),-(a0))
                s_ = 'xs%06x' % i.addr
                L.append('m->a[%d] -= %d; uint32_t %s = m->a[%d]; m->a[%d] -= %d;' % (i.ry, 2 if i.ry == 7 else 1, s_, i.ry, i.rx, 2 if i.rx == 7 else 1))
                L.append('wr8(m->a[%d], f_bcd(m, rd8(%s), rd8(m->a[%d]), %d));' % (i.rx, s_, i.rx, sub))
            else:
                L.append('setd(m, %d, 0, f_bcd(m, m->d[%d], m->d[%d], %d));' % (i.rx, i.ry, i.rx, sub))
        elif k == 'shift':
            if getattr(i, 'mem', False):               # <ea> shifted by one, word
                pre(i.ea)
                L.append(i.ea.write(i.sz, 'f_shift(m, "%s", %s, 1, %d)' % (i.name, i.ea.read(i.sz), i.sz)))
            else:
                L.append('setd(m, %d, %d, f_shift(m, "%s", m->d[%d], %s, %d));'
                         % (i.reg, i.sz, i.name, i.reg, i.cnt, i.sz))
        elif k == 'swap':
            L.append('m->d[%d] = (m->d[%d] >> 16) | (m->d[%d] << 16);' % ((i.reg,) * 3))
            L.append('f_logic(m, m->d[%d], 2);' % i.reg)
        elif k == 'ext':
            if i.sz == SZ_W:
                L.append('setd(m, %d, 1, (uint32_t)(int32_t)(int8_t)m->d[%d]);' % (i.reg, i.reg))
                L.append('f_logic(m, (uint16_t)m->d[%d], 1);' % i.reg)
            else:
                L.append('m->d[%d] = (uint32_t)(int32_t)(int16_t)m->d[%d];' % (i.reg, i.reg))
                L.append('f_logic(m, m->d[%d], 2);' % i.reg)
        elif k == 'bit':
            pre(i.ea)
            sz = SZ_L if i.ea.kind == 'd' else SZ_B
            bits = 32 if sz == SZ_L else 8
            L.append('uint32_t b%06x = (%s) %% %d;' % (i.addr, i.src, bits))
            L.append('uint32_t o%06x = %s;' % (i.addr, i.ea.read(sz)))
            L.append('m->z = ((o%06x >> b%06x) & 1) == 0;' % (i.addr, i.addr))
            if i.bitop != 0:
                op = {1: '^', 2: '& ~', 3: '|'}[i.bitop]
                expr = ('o%06x %s (1u << b%06x)' % (i.addr, op, i.addr)) if i.bitop != 2 else \
                       ('o%06x & ~(1u << b%06x)' % (i.addr, i.addr))
                L.append(i.ea.write(sz, expr))
        elif k == 'movem':
            step = 2 if i.sz == SZ_W else 4
            if i.mode == 4:          # -(An): poradi A7..A0, D7..D0, adresa se snizuje pred zapisem
                names = [('a', r) for r in range(7, -1, -1)] + [('d', r) for r in range(7, -1, -1)]
            else:
                names = [('d', r) for r in range(8)] + [('a', r) for r in range(8)]
            if i.mode in (3, 4):     # (An)+ / -(An): vlastni ukazatel, ne pre z decode_ea
                L.append('uint32_t ma%06x = m->a[%d];' % (i.addr, i.reg))
                for bit, (kind, rg) in enumerate(names):
                    if not (i.mask >> bit) & 1:
                        continue
                    tgt = 'm->%s[%d]' % (kind, rg)
                    if i.mode == 4:
                        L.append('ma%06x -= %d;' % (i.addr, step))
                        L.append(('wr16(ma%06x, %s);' if i.sz == SZ_W else 'wr32(ma%06x, %s);')
                                 % (i.addr, tgt))
                    else:
                        if i.sz == SZ_W:
                            L.append('%s = (uint32_t)(int32_t)(int16_t)rd16(ma%06x);' % (tgt, i.addr))
                        else:
                            L.append('%s = rd32(ma%06x);' % (tgt, i.addr))
                        L.append('ma%06x += %d;' % (i.addr, step))
                # 1.0.40: the address register gets the final address also when (An)+ loaded it from memory - the loaded
                # value is lost (Moira: writeA after the loop; found by the directed cases of arek difftest). 1.0.26: -(An).
                L.append('m->a[%d] = ma%06x;' % (i.reg, i.addr))
            else:
                pre(i.ea)
                L.append('uint32_t ma%06x = %s;' % (i.addr, i.ea.addr))
                off = 0
                for bit, (kind, rg) in enumerate(names):
                    if not (i.mask >> bit) & 1:
                        continue
                    tgt = 'm->%s[%d]' % (kind, rg)
                    if i.to_mem:
                        L.append((('wr16(ma%06x + %d, %s);' if i.sz == SZ_W
                                   else 'wr32(ma%06x + %d, %s);')) % (i.addr, off, tgt))
                    elif i.sz == SZ_W:   # cteni .w se vzdy rozsiruje znamenkem do 32 bitu
                        L.append('%s = (uint32_t)(int32_t)(int16_t)rd16(ma%06x + %d);'
                                 % (tgt, i.addr, off))
                    else:
                        L.append('%s = rd32(ma%06x + %d);' % (tgt, i.addr, off))
                    off += step
        elif k == 'rte':
            L.append('{ uint32_t sp = m->a[7]; uint32_t sr = rd16(sp); uint32_t pc_ = RD32_RAW(sp + 2);')
            L.append('  m->a[7] = sp + 6; sr_write(m, sr); RET_PC = NO_RET;')   # 1.4.0: the frame off the supervisor stack, then SR (S = 0: the user stack)
            L.append('  if (!RTE_PLAIN(sp, e0, pc_, p0)) { rte_jump(m, pc_, e0); return; } }')
            L.append('return;')
        elif k == 'move_usp':                         # 1.4.0 (ABTA G4): USP is the other stack pointer while S = 1
            if i.to_usp:
                L.append('m->osp = m->a[%d]; m->split = 1;' % i.an)
            else:
                L.append('m->a[%d] = (m->split && !(m->srhi & 0x2000u)) ? m->a[7] : m->osp;' % i.an)
        elif k == 'trap':
            L.append('{ uint32_t sr = sr_get(m), sp0; sr_super(m); push32(m, 0x%xu); m->a[7] -= 2; wr16(m->a[7], sr); sp0 = m->a[7];' % i.end)
            L.append('  m->srhi = (m->srhi & 0x7f00u) | 0x2000u; call_addr(m, rd32(0x%xu)); TRAP_END(sp0, 0x%xu); }'
                     % (0x80 + 4 * i.vec, i.end))
        elif k == 'sr':
            pre(i.ea)
            if i.which == 'from_sr':
                L.append(i.ea.write(SZ_W, 'sr_get(m)'))
            elif i.which == 'to_sr':
                L.append('sr_write(m, %s);' % i.ea.read(SZ_W))   # 1.4.0: S = 0 takes the user stack
            else:
                L.append('sr_set(m, %s, 0);' % i.ea.read(SZ_W))
        elif k == 'addx':
            f = 'f_subx' if i.sub else 'f_addx'
            if i.mem:
                def n(reg):                            # -(a7).b keeps the stack even
                    return 2 if i.sz == SZ_W else (4 if i.sz == SZ_L else (2 if reg == 7 else 1))
                s_ = 'xs%06x' % i.addr                 # 1.0.23: the source address kept before -(Ax) (addx.l -(a0),-(a0))
                L.append('m->a[%d] -= %d; uint32_t %s = m->a[%d]; m->a[%d] -= %d;' % (i.ry, n(i.ry), s_, i.ry, i.rx, n(i.rx)))
                rd = {SZ_B: 'rd8', SZ_W: 'rd16', SZ_L: 'rd32'}[i.sz]
                wr = {SZ_B: 'wr8', SZ_W: 'wr16', SZ_L: 'wr32'}[i.sz]
                L.append('%s(m->a[%d], %s(m, %s(%s), %s(m->a[%d]), %d));'
                         % (wr, i.rx, f, rd, s_, rd, i.rx, i.sz))
            else:
                dn = {SZ_B: '(uint8_t)m->d[%d]', SZ_W: '(uint16_t)m->d[%d]',
                      SZ_L: 'm->d[%d]'}[i.sz]
                L.append('setd(m, %d, %d, %s(m, %s, %s, %d));'
                         % (i.rx, i.sz, f, dn % i.ry, dn % i.rx, i.sz))
        elif k == 'bra':
            L.append(self.br(i.target, start, end, ins))
        elif k == 'bcc':
            w = self.wait_loop(i)
            hook = 'WAIT_LOOP(m, 0x%xu, %s); ' % (i.target, w) if w else ''
            L.append('if (cond(m, %d)) { %s%s }' % (i.cond, hook, self.br(i.target, start, end, ins)))
        elif k == 'dbcc':
            L.append('if (!cond(m, %d)) { setd(m, %d, 1, (uint16_t)m->d[%d] - 1);'
                     % (i.cond, i.reg, i.reg))
            L.append('    if ((uint16_t)m->d[%d] != 0xffff) { %s } }'
                     % (i.reg, self.br(i.target, start, end, ins)))
        elif k == 'bsr':
            if i.target in self.flow.inline:
                return L + self.inline_call(i, i.target, start, end, ins)
            L.append(self.callseq(i.target, i.end))
        elif k == 'jsr':
            nm = self.stub_name(i.ea)
            if nm:
                L.append('%s(m);' % nm)
                return L
            if i.ea.kind != 'mem':
                raise Unsupported('jsr %s' % i.ea.kind)
            if i.addr in self.flow.dynamic:
                L.append('{ uint32_t t = %s, sp0 = m->a[7]; push32(m, 0x%xu); call_addr(m, t); '
                         'CALL_END(sp0, 0x%xu); }' % (i.ea.addr, i.end, i.end))
                return L
            if i.addr in self.flow.jtabs:
                return L + self.jump_table(i, lambda t, pre='': self.callseq(t, i.end, pre) + ' break;',
                                           'break;', ret=i.end)
            if i.addr in self.flow.indirect:
                L.append('{ uint32_t t = ADDR24(%s); switch (t) {' % i.ea.addr)
                for t in self.flow.indirect[i.addr]:
                    L.append('  case 0x%xu: %s break;' % (t, self.callseq(t, i.end)))
                L.append('  default: unknown_call(t); } }')
                return L
            if getattr(i.ea, 'mode', None) in FLOW_MODES:
                if i.ea.absval in self.flow.inline:
                    return L + self.inline_call(i, i.ea.absval, start, end, ins)
                L.append(self.callseq(i.ea.absval, i.end))
            else:
                # 1.0.43: as every call - a hook that returns leaves the return address, CALL_END takes it off
                L.append('{ uint32_t sp0 = m->a[7]; push32(m, 0x%xu); unknown_call(ADDR24(%s)); CALL_END(sp0, 0x%xu); }'
                         % (i.end, i.ea.addr, i.end))
        elif k == 'jmp':
            nm = self.stub_name(i.ea)
            if nm:
                L.append('%s(m); return;' % nm)
                return L
            mode = getattr(i.ea, 'mode', None)
            if i.addr in self.flow.dynamic and mode not in FLOW_MODES:
                L.append('JMP_TO(%s);' % i.ea.addr)        # 1.13.1: the routine's entry goes on there (jump_entry), no call from here
                self.jumps = True
                return L
            if i.addr in self.flow.jtabs:
                return L + self.jump_table(i, lambda t, pre='': pre + '%s(m); return;' % self.flow.fname(t),
                                           'm->a[7] += 4; return;', tail='return;')
            if i.addr in self.flow.indirect:
                if mode in FLOW_MODES:                     # the program rewrites the operand: read the instruction's own
                    t = ('((rd16_raw(0x%xu) << 16) | rd16_raw(0x%xu))' % (i.addr + 2, i.addr + 4)) if i.end - i.addr == 6 else \
                        ('(uint32_t)(int16_t)rd16_raw(0x%xu)' % (i.addr + 2))   # extension words raw - prefetch, in BUS_TAB
                else:
                    t = i.ea.addr
                L.append('{ uint32_t t = ADDR24(%s); switch (t) {' % t)
                for t in self.flow.indirect[i.addr]:
                    L.append('  case 0x%xu: %s' % (t, self.br(t, start, end, ins)))
                L.append('  default: unknown_call(t); return; } }')       # 1.0.43: a jmp does not go on behind itself
                return L
            if mode in FLOW_MODES:
                L.append(self.br(i.ea.absval, start, end, ins))
            elif self.cur in self.flow.inline and mode in (2, 5):
                L.append('INLINE_RET = ADDR24(%s); return;' % i.ea.addr)     # back behind the caller's data
            else:
                raise Unsupported('neprimy jmp @%x' % i.addr)
        elif k in ('mulu', 'divu', 'muls', 'divs') and self.timing:
            pre(i.ea)
            ea_t = ea_time(i.ea)
            L.append('{ uint32_t s_ = (uint16_t)(%s);' % i.ea.read(SZ_W))
            if k == 'mulu':
                L.append('  TICK(0x%xu, mulu_t(s_) + %d); m->d[%d] = (uint32_t)((uint16_t)m->d[%d] * s_); }'
                         % (i.addr, ea_t, i.reg, i.reg))
                L.append('f_logic(m, m->d[%d], 2);' % i.reg)
            elif k == 'muls':
                L.append('  TICK(0x%xu, muls_t(s_) + %d); m->d[%d] = (uint32_t)((int32_t)(int16_t)m->d[%d] * (int32_t)(int16_t)s_); }'
                         % (i.addr, ea_t, i.reg, i.reg))
                L.append('f_logic(m, m->d[%d], 2);' % i.reg)
            else:
                L.append('  if (s_) TICK(0x%xu, %s_t(m->d[%d], s_) + %d); do_%s(m, %d, s_); }'
                         % (i.addr, k, i.reg, ea_t, k, i.reg))
        elif k in ('mulu', 'divu', 'muls', 'divs'):
            pre(i.ea)
            if k == 'mulu':
                L.append('m->d[%d] = (uint32_t)((uint16_t)m->d[%d] * (uint16_t)(%s));'
                         % (i.reg, i.reg, i.ea.read(SZ_W)))
                L.append('f_logic(m, m->d[%d], 2);' % i.reg)
            elif k == 'muls':
                L.append('m->d[%d] = (uint32_t)((int32_t)(int16_t)m->d[%d] * (int32_t)(int16_t)(%s));'
                         % (i.reg, i.reg, i.ea.read(SZ_W)))
                L.append('f_logic(m, m->d[%d], 2);' % i.reg)
            else:
                L.append('do_%s(m, %d, %s);' % (k, i.reg, i.ea.read(SZ_W)))
        else:
            raise Unsupported('generator neumi %s @%x' % (k, i.addr))
        return L

    def wait_loop(self, i):
        """``L: tst/btst/cmp/cmpa/cmpi <mem> ; bcc L``: the C address of the polled memory
        (a loop that only waits for it to change), else None."""
        if not (i.target < i.addr):
            return None
        try:
            p = decode(self.data, self.base, i.target)
        except Unsupported:
            return None
        if p.end != i.addr:
            return None
        test = (p.kind in ('tst', 'cmpa') or (p.kind == 'bit' and p.bitop == 0)
                or (p.kind == 'alu' and p.name == 'cmp') or (p.kind == 'alui' and p.name == 'cmpi'))
        e = getattr(p, 'ea', None)
        if not test or e is None or e.kind != 'mem' or e.pre:
            return None                     # a register, or (An)+ / -(An): not a pure poll
        return e.addr

    def stub_name(self, ea):
        """Neprime volani pres pevnou bazi registru (skokova tabulka zavadece):
        prelozi se na volani stubu, ktery se doplni zvenci."""
        if getattr(ea, 'mode', None) in (2, 5) and ea.areg is not None:
            return decoder.STUBS.get((ea.areg, ea.disp or 0))
        return None

    def tick(self, i):
        """TICK statement for instruction i (before its body runs); mul/div tick in the body."""
        k, pc = i.kind, i.addr
        if k in ('mulu', 'muls', 'divu', 'divs'):
            return None
        if k == 'bcc':
            return 'TICK(0x%xu, cond(m, %d) ? 10 : %d);' % (pc, i.cond, cycles(i, taken=False))
        if k == 'dbcc':
            return 'TICK(0x%xu, cond(m, %d) ? 12 : ((m->d[%d] & 0xffff) == 0 ? 14 : 10));' % (pc, i.cond, i.reg)
        if k == 'scc' and ea_class(i.ea) == 'dn':
            return 'TICK(0x%xu, cond(m, %d) ? 6 : 4);' % (pc, i.cond)
        if k == 'shift' and not getattr(i, 'mem', False) and not i.cnt.isdigit():
            return 'TICK(0x%xu, %d + 2 * (%s));' % (pc, cycles(i, count=0), i.cnt)
        if k == 'bit' and i.bitop and ea_class(i.ea) == 'dn':
            if i.src.startswith('m->d['):
                return 'TICK(0x%xu, %d + ((%s & 31) >= 16 ? 2 : 0));' % (pc, cycles(i, count=0), i.src)
            return 'TICK(0x%xu, %d);' % (pc, cycles(i, count=int(i.src.rstrip('u'), 16)))
        return 'TICK(0x%xu, %d);' % (pc, cycles(i))

    def jump_table(self, i, case, empty, tail='', ret=None):
        """jsr/jmp (d8,An,Dn) or (d8,PC,Dn) into a JumpTable: a switch on the slot index. ``ret``: the return address
        of a jsr (1.10.0) - its push comes before the slot's own instruction, as on the 68000."""
        if getattr(i.ea, 'mode', None) not in (6, 73):
            raise Unsupported('jump table at $%x: unexpected operand %s' % (i.addr, i.ea.text))
        jt = self.flow.jtabs[i.addr]
        reg = ('m->a[%d]' if i.ea.xa else 'm->d[%d]') % i.ea.xr
        ix = ('(int32_t)%s' if i.ea.xl else '(int32_t)(int16_t)%s') % reg
        if i.ea.mode == 73:
            base = '(%d)' % (i.ea.pcbase - jt.table)
        elif jt.base_reg:                                  # An = table + an offset the program chose
            base = '((int32_t)((m->a[%d] - 0x%xu) << 8) >> 8)' % (i.ea.areg, jt.table)   # 1.0.27: 24 address lines
        else:
            base = '(%d)' % (jt.origin - jt.table)
        # 1.0.43: an offset outside the table reaches unknown_call and nothing else - with a hook that returns (the
        # browser build) the switch ran on with off / stride, and a jmp went on into the next instruction (``tail``)
        L = ['{ int32_t off = %s + (%d) + %s; if (off < 0 || off %% %d) { unknown_call((uint32_t)off); %s } '
             'else switch (off / %d) {' % (ix, i.ea.disp, base, jt.stride, tail, jt.stride)]
        for k, t in enumerate(jt.targets):
            pre = ''
            if self.timing and getattr(jt, 'slots', False):
                # 1.0.71 (Turrican II KIT-GAP 37, the handler ran 4-38 colour clocks fast): the slot's own instruction -
                # the bra (10 clocks, two prefetches) or the rts the 68000 runs between the jump and its target
                slot = jt.table + k * jt.stride
                si = decode(self.data, self.base, slot)
                self.tab_insns.setdefault(slot, si)
                pre = (self.tick(si) or '') + ' '
            # 1.10.0 (Tower Assault): the jsr has pushed its return address when the slot's instruction begins - an
            # interrupt taken at that boundary stacks its frame below it (the push came behind the slot's TICK: the
            # handler ran 4 bytes higher and left other bytes under the stack pointer). A slot that holds an rts: the
            # address is written and taken off again.
            if t is None:
                L.append('  case %d: %s' % (k, ('{ push32(m, 0x%xu); %sm->a[7] += 4; } %s' % (ret, pre, empty)) if ret is not None and pre
                                            else pre + empty))
            else:
                L.append('  case %d: %s' % (k, case(t, pre)))
        L.append('  default: unknown_call((uint32_t)off); %s } }' % tail)
        return L

    def callseq(self, target, ret, pre=''):
        """bsr/jsr: push the return address and call. A callee that removed more than its
        return address (``addq.l #4,a7 ; rts`` = return to the caller's caller) makes
        this routine return at once, as the 68000 would. ``pre`` (1.10.0): a statement between the push and the
        call - the TICK of a jump table's slot."""
        if target in self.flow.inline:
            raise Unsupported('routine $%x reads data after its call; only a direct call has a known '
                              'place to go on' % target)
        if target in self.flow.exits:
            return pre + 'exit_point(m, 0x%xu);' % target
        if target in self.flow.externs:
            return ('{ uint32_t sp0 = m->a[7]; push32(m, 0x%xu); %s%s(m); CALL_END(sp0, 0x%xu); }'
                    % (ret, pre, self.flow.externs[target], ret))
        return '{ uint32_t sp0 = m->a[7]; push32(m, 0x%xu); %s%s CALL_END(sp0, 0x%xu); }' % (ret, pre, self.call(target), ret)

    def inline_target(self, i):
        """The routine a direct call ``i`` goes to when that routine has data after its call."""
        if i.kind == 'bsr':
            t = i.target
        elif i.kind == 'jsr' and getattr(i.ea, 'mode', None) in FLOW_MODES:
            t = i.ea.absval
        else:
            return None
        return t if t in self.flow.inline else None

    def inline_call(self, i, target, start, end, ins):
        """A direct call to a routine that reads the data stored after the call (Flow.inline)
        and returns behind it with ``jmp (An)``: the callee leaves its return point in
        INLINE_RET, which must be the end of the data (an --extern replacement sets it too)."""
        nxt = self.flow.inline[target].end(self.data, self.base, i.end, self.base + len(self.data))
        if nxt is None:
            raise Unsupported('data after call $%x @%x runs past the end' % (target, i.addr))
        return ['{ uint32_t sp0 = m->a[7]; push32(m, 0x%xu); INLINE_RET = 0; %s if (m->a[7] > sp0) return;'
                % (i.end, ('%s(m);' % self.flow.externs[target]) if target in self.flow.externs
                   else self.call(target)),
                '  if (INLINE_RET != 0x%xu) unknown_call(INLINE_RET); }' % nxt,
                self.br(nxt, start, end, ins)]

    def call(self, target):
        if self.flow.run_time(target):
            return 'overlay_call(m, 0x%xu);' % target
        if target in self.entries:
            return '%s(m);' % self.flow.fname(target)
        if self.flow.lib and not self.flow.in_module(target):
            return '%s(m);' % self.flow.fname(target)        # a routine of the main translation
        return 'unknown_call(0x%xu);' % target

MAIN_C = r'''
/* --- driver for verification against the emulator --------------------------------- */
#include <setjmp.h>
static jmp_buf EXIT_JB;
static uint32_t EXIT_AT = 0;
void exit_point(M68 *m, uint32_t at) { (void)m; EXIT_AT = at; longjmp(EXIT_JB, 1); }
int main(int argc, char **argv) {
    if (argc < 5) { fprintf(stderr, "recomp RAM.bin regs.txt out.bin wrlog.txt [SLOW.bin SLOWOUT.bin]\n"); return 1; }
    FILE *f = fopen(argv[1], "rb");
    if (!f || fread(MEM, 1, MEMSZ, f) != MEMSZ) { fprintf(stderr, "RAM?\n"); return 1; }
    fclose(f);
#if SLOWSZ
    if (argc > 5) {                                  /* slow RAM image (zeros when not given) */
        f = fopen(argv[5], "rb");
        if (!f || fread(SLOW, 1, SLOWSZ, f) != SLOWSZ) { fprintf(stderr, "SLOW RAM?\n"); return 1; }
        fclose(f);
    }
#endif
    if (getenv("AREK_CREG")) {                       /* the custom registers at the capture: bpstate creg.bin, 256 big-endian words */
        uint8_t cb[0x200];
        f = fopen(getenv("AREK_CREG"), "rb");
        if (!f || fread(cb, 1, sizeof cb, f) != sizeof cb) { fprintf(stderr, "AREK_CREG?\n"); return 1; }
        fclose(f);
        for (int i = 0; i < 0x100; i++) CREG[i] = (uint16_t)((cb[2 * i] << 8) | cb[2 * i + 1]);
    }
    M68 m; memset(&m, 0, sizeof m);
    f = fopen(argv[2], "r");
    for (int i = 0; i < 8; i++) if (fscanf(f, "%x", &m.d[i]) != 1) return 1;
    for (int i = 0; i < 8; i++) if (fscanf(f, "%x", &m.a[i]) != 1) return 1;
    if (fscanf(f, "%d %d %d %d %d", &m.x, &m.n, &m.z, &m.v, &m.c) != 5) return 1;
    char name[64];
    uint32_t ret = 0;
    if (fscanf(f, "%63s", name) != 1) return 1;
    if (fscanf(f, "%x", &ret) == 1) push32(&m, ret);   /* jako bsr od volajiciho */
    fclose(f);
#ifdef AREK_RESUME
    if (!setjmp(EXIT_JB)) TASK_RUN(&m, ENTRY(name, &m), (void)0);
#else
    if (!setjmp(EXIT_JB)) ENTRY(name, &m);
#endif
    f = fopen(argv[3], "wb"); fwrite(MEM, 1, MEMSZ, f); fclose(f);
#if SLOWSZ
    if (argc > 6) { f = fopen(argv[6], "wb"); fwrite(SLOW, 1, SLOWSZ, f); fclose(f); }
#endif
    f = fopen(argv[4], "w");
    for (int i = 0; i < 8; i++) fprintf(f, "%08x\n", m.d[i]);
    for (int i = 0; i < 8; i++) fprintf(f, "%08x\n", m.a[i]);
    fprintf(f, "%d %d %d %d %d\n", m.x, m.n, m.z, m.v, m.c);
    fprintf(f, "blits %ld\n", BLITS);
    if (EXIT_AT) fprintf(f, "exit %x\n", EXIT_AT);
    fprintf(f, "cycles %llu\n", (unsigned long long)CYCLES);
#ifdef PROF_N
    if (getenv("AREK_PROFILE")) { FILE *pf = fopen(getenv("AREK_PROFILE"), "w"); if (pf) { prof_dump(pf, -1); fclose(pf); } }
#endif
#ifdef COV_N
    if (getenv("AREK_COVER")) { FILE *cf = fopen(getenv("AREK_COVER"), "w"); if (cf) { cov_dump(cf); fclose(cf); } }
#endif
    if (OOB_COUNT) fprintf(f, "oob %ld\n", OOB_COUNT);
#ifdef BUS_HOOK
    fprintf(f, "bus %.1f\n", bus_time_hook());
#endif
    for (int i = 0; i < HW_NOTES; i++) fprintf(f, "note %s\n", HW_NOTE[i]);
    for (int i = 0; i < 0x100; i++)
        if (HW_UNMODELLED[i]) fprintf(f, "hwreg %03x\n", i * 2);
    for (uint32_t a = 0; a < MEMSZ; a++) if (WRLOG[a]) fprintf(f, "w %x\n", a);
#if SLOWSZ
    for (uint32_t a = 0; a < SLOWSZ; a++) if (SLOWLOG[a]) fprintf(f, "w %x\n", SLOWBASE + a);
#endif
    fclose(f);
    return 0;
}
'''


def smc_cond(addr, words):
    """C: the words at ``addr`` in RAM are ``words`` (bytes) - read raw, as a prefetch (no bus access of its own)."""
    return '(' + ' && '.join('rd16_raw(0x%xu) == 0x%04xu' % (addr + k, int.from_bytes(words[k:k + 2], 'big'))
                             for k in range(0, len(words), 2)) + ')'


def parse_func_spec(spec):
    """'START:END[:ENTRY]' (hex) -> (start, end, entry)."""
    p = spec.split(':')
    s, e = _hex(p[0]), _hex(p[1])
    return s, e, _hex(p[2]) if len(p) > 2 else s


def add_stub(spec):
    """'An:DISP:NAME' - indirect calls through a fixed base register become calls to NAME."""
    reg, disp, name = spec.split(':')
    decoder.STUBS[(int(reg.lstrip('aA')), int(disp))] = name


def _hex(x):
    return int(str(x).strip().lstrip('$'), 16)


def privileged(i):
    """1.13.4: a 68000 instruction that is a privilege violation in user mode (of those the translation knows)."""
    k = i.kind
    if k == 'sr':
        return i.which == 'to_sr'
    if k in ('rte', 'move_usp'):
        return True
    return getattr(getattr(i, 'ea', None), 'sr', None) == 'sr'


def flow_from_specs(data, base, jtab=(), indirect=(), stop=(), exitat=(), extern=(), ret=(),
                    prefix=None, lib=False, inline=(), overlay=(), dynamic=(), module=None, smc=(), live=(),
                    hook=(), operand=(), declare=()):
    """Build a decoder.Flow from the command-line spellings (all addresses hex):

    jtab     'SITE[,SITE..]:TABLE:COUNT:STRIDE:bra|ptr[:AN|an]' - jsr/jmp (d8,An,Dn) into a table;
             AN = the value of An at the jump when the table starts below it, 'an' = An is
             only known at run time (slot = (An - TABLE + Dn) / STRIDE)
    indirect 'SITE=T1,T2,...' - possible targets of jsr/jmp (An), or of a rewritten jmp abs; a target 'LO-HI' = every
             instruction that starts in [LO, HI]. 'SITE:in=...' (1.19.0, a jmp): the targets are places inside the
             site's own routine - one function with a switch of gotos, no routine per target (an interpreter's
             dispatch: every handler goes back to the loop, and a routine per handler was a copy of it all)
    stop, exitat, ret   addresses;   extern 'ADDR=c_name';   prefix 'NAME:LO:HI'
    inline   'ROUTINE[,ROUTINE..]:until=HHHH|words=N|longs=N|string' - the routine reads data
             stored after its call and returns behind it (decoder.Inline)
    overlay  'BASE:SIZE[:KEY][+ADDR:LEN..]' - an area code is loaded into at run time (KEY bytes hashed, 256; 1.12.0:
             and LEN bytes at each ADDR - modules that begin alike)
    dynamic  'SITE' - jsr/jmp (An) resolved at run time by address (call_addr)
    module   'BASE[:KEY][+ADDR:LEN..]' - this translation is an overlay module (with lib and prefix); the windows of
             its area's --overlay
    live     'ADDR' - the instruction at ADDR has an immediate operand the program rewrites: read from RAM at run time
             (1.11.0: an instruction without an immediate - its absolute address, `lea $1234.w,a0`)
    smc      'ADDR=WORDS[,WORDS..]' - the instruction at ADDR is rewritten by the program: the other contents, each as
             hex words from ADDR (the opcode word will do when the extension words stay)
    hook     'ADDR=NAME[:before|after|instead|skip]' - 1.0.81: the project's C at the instruction (default before)
    operand  'ADDR=EXPR' - 1.0.81: the instruction's immediate / register source operand read as the C expression EXPR
    declare  'TEXT' - 1.0.81: C declarations put before the functions (what EXPR uses)
    """
    jtabs = {}
    for spec in jtab:
        p = spec.split(':')
        sites, table, count, stride, kind = p[:5]
        table, stride = _hex(table), int(stride)
        origin = p[5] if len(p) > 5 else None
        jt = JumpTable(jtab_targets(data, base, table, int(count), stride, kind), stride, table,
                       None if origin in (None, 'an') else _hex(origin), base_reg=origin == 'an', slots=kind == 'bra')
        for site in sites.split(','):
            jtabs[_hex(site)] = jt
    ind, local = {}, set()
    for spec in indirect:
        site, targets = spec.split('=')
        site, _, how = site.partition(':')
        if how not in ('', 'in'):
            raise ValueError('--indirect %s: SITE=TARGETS or SITE:in=TARGETS' % spec)
        ts = []
        for t in targets.split(','):
            if '-' in t:                               # 1.19.0: LO-HI = every instruction that starts in [LO, HI], decoded one after the other from LO
                a, b = (_hex(x) for x in t.split('-'))
                while a <= b:
                    try:
                        i = decoder.decode(data, base, a)
                    except Unsupported as e:
                        raise ValueError('--indirect %s: no instruction at %x (%s) - the range %s is not code all through' % (spec.split('=')[0], a, e, t))
                    ts.append(a)
                    a = i.end
            elif t:
                ts.append(_hex(t))
        ind[_hex(site)] = ts
        if how == 'in':
            local.add(_hex(site))
    ext = {}
    for spec in extern:
        a, name = spec.split('=')
        ext[_hex(a)] = name
    pf = None
    if prefix:
        name, plo, phi = prefix.split(':')
        pf = (name, _hex(plo), _hex(phi))
    inl = {}
    for spec in inline:
        sites, _, kind = spec.partition(':')
        it = Inline.parse(kind)
        for site in sites.split(','):
            inl[_hex(site)] = it
    ovl = []
    def windows(spec, what):                  # 1.12.0: 'HEAD+ADDR:LEN+ADDR:LEN' -> (HEAD, ((addr, len), ...))
        head, *more = spec.split('+')
        win = []
        for x in more:
            a, sep, n = x.partition(':')
            if not sep or not a or not n:
                raise Unsupported('%s %s: a further window is +ADDR:LEN (hex address, decimal length)' % (what, spec))
            win.append((_hex(a), int(n)))
        if len(win) > 4:
            raise Unsupported('%s %s: at most 4 further windows' % (what, spec))
        return head, tuple(win)
    for spec in overlay:
        head, win = windows(spec, '--overlay')
        p = head.split(':')
        ovl.append((_hex(p[0]), _hex(p[1]), int(p[2]) if len(p) > 2 else 256) + ((win,) if win else ()))
    mod = None
    if module:
        head, win = windows(module, '--overlay-module')
        p = head.split(':')
        mod = (_hex(p[0]), int(p[1]) if len(p) > 1 else 256) + ((win,) if win else ())
    rew = {}
    for spec in smc:
        a, _, alts = spec.partition('=')
        rew.setdefault(_hex(a), []).extend(bytes.fromhex(x) for x in alts.split(',') if x)
    hk = {}
    for spec in hook:
        a, _, rest = spec.partition('=')
        name, _, kind = rest.partition(':')
        hk.setdefault(_hex(a), []).append((name, kind or 'before'))
    ops = {}
    for spec in operand:
        a, _, expr = spec.partition('=')
        ops[_hex(a)] = expr
    return Flow(stops=map(_hex, stop), rets=map(_hex, ret), exits=map(_hex, exitat), externs=ext,
                jtabs=jtabs, indirect=ind, local=local, prefix=pf, lib=lib, inline=inl, overlays=ovl,
                dynamic=map(_hex, dynamic), module=mod, smc=rew, live=map(_hex, live), hooks=hk, operands=ops, declare=declare)


def flow_file(path):
    """1.0.84: the address-keyed changes of a project in a file - ``(hook, operand, declare)`` lists in the spellings of
    ``--hook`` / ``--operand`` / ``--declare``. One a line: ``operand ADDR=EXPR``, ``hook ADDR=NAME[:KIND]``,
    ``declare TEXT`` (the rest of the line as it stands); blank lines and lines starting with # are skipped. A project keeps
    its changes to the game there instead of patching the generated text (SWIV's patch_band.py), and ``arek edges`` writes
    its shifted operands there."""
    hook, operand, declare = [], [], []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        t = line.strip()
        if not t or t.startswith('#'):
            continue
        kind, _, rest = t.partition(' ')
        if kind == 'operand':
            operand.append(rest.strip())
        elif kind == 'hook':
            hook.append(rest.strip())
        elif kind == 'declare':
            declare.append(line.split('declare', 1)[1][1:] if line.lstrip().startswith('declare ') else '')
        else:
            raise ValueError('%s:%d: a line is operand ADDR=EXPR, hook ADDR=NAME[:KIND] or declare TEXT, not %r' % (path, n, kind))
    return hook, operand, declare


def immediates_of(g):
    """1.0.84: every translated instruction whose source operand is a constant - the ones ``--operand`` can replace:
    ``[{addr, text, mn, size, imm (unsigned in the size), simm (signed)}]`` by address."""
    out = []
    for pc in sorted(g.tab_insns):
        i = g.tab_insns[pc]
        mn = (i.text or i.kind).split()[0].split('.')[0]
        e = getattr(i, 'src', None) or (i.ea if mn in EA_SOURCE and hasattr(i, 'ea') else None)
        if e is not None and getattr(e, 'kind', None) == 'imm' and isinstance(e.imm, int) and not getattr(e, 'live', False):
            v = e.imm
        elif e is None and isinstance(getattr(i, 'imm', None), int) and not isinstance(i.imm, bool):
            v = i.imm
        else:
            continue
        sz = {SZ_B: 1, SZ_W: 2, SZ_L: 4}.get(getattr(i, 'sz', None), 4)
        u = v & ((1 << (8 * sz)) - 1)
        out.append({'addr': '%06x' % pc, 'text': i.text, 'mn': mn, 'size': sz, 'imm': u,
                    'simm': u - (1 << (8 * sz)) if u >> (8 * sz - 1) else u})
    return out


def _ranges(pcs):
    """Sorted addresses as [[first, last], ...] of consecutive instruction words."""
    out = []
    for a in sorted(set(pcs)):
        if out and a <= out[-1][1] + 2:
            out[-1][1] = max(out[-1][1], a)
        else:
            out.append([a, a])
    return out


def refusal_json(e):
    """An Unsupported as JSON-ready data: the message and every frontier, addresses as hex strings."""
    return {'message': str(e), 'frontiers': [{k: ('%x' % v if k in ('routine', 'site', 'target') else v)
                                              for k, v in f.items()} for f in e.frontiers]}


def unplaced(g, flow):
    """1.0.81: a hook or an operand at an address inside a translated function that is not an instruction's start there
    is a mistake to say aloud (a patch of the generated text missed silently when the code generator changed; an address
    cannot miss that way, but it can be wrong). One outside every translated function belongs to another translation (a
    module): a note only."""
    want = {('hook', a) for a in getattr(flow, 'hooks', {})} | {('operand', a) for a in getattr(flow, 'operands', {})}
    missing = sorted(want - g.used_flow, key=lambda x: x[1])
    inside = [(k, a) for k, a in missing if any(s <= a < e for s, e, _ in g.funcs) or
              any(min(c) <= a <= max(c) for c in g.cfg.values() if c)]
    if inside:
        raise Unsupported('--%s $%x: not the start of an instruction of the translation' % inside[0])
    for k, a in missing:
        sys.stderr.write('arek recomp: --%s $%x is not in this translation (another module?)\n' % (k, a))


def generate(data, base, funcs=(), auto=(), lo=0, hi=None, with_main=False, flow=NOFLOW,
             stub_impl=None, timing=False, memsz=None, slow=None, profile=False, cover=None, oob='stop',
             cover_in_tick=False, bus_table=False, auto_soft=False, report=None, resume=False, immediates=None):
    """Return (c_source, stats, entries). ``funcs`` are (start, end, entry) linear ranges,
    ``auto`` are entry addresses whose bodies are discovered by walking the
    flow graph (transitively over bsr/jsr). ``flow`` (a decoder.Flow) carries what the
    bytes do not say: jump tables, indirect targets, external routines, overlay modules.
    ``stub_impl``: None = the stubs (decoder.STUBS) are defined elsewhere, 'notes' = empty
    stubs that record a hardware note, or C source with their bodies.
    ``timing``: every instruction adds its 68000 clocks (arek.m68k.timing, branch outcome and
    MUL/DIV operands included) through TICK(pc, n) into CYCLES or the host's tick_hook.
    ``profile``: per routine the calls, clocks and written bytes/pages (prof_dump, prof_reset;
    the driver writes it to $AREK_PROFILE) - what to rewrite first; not for lib modules.
    ``cover``: a dict to fill - the runtime then keeps one bit per translated instruction
    (cov_dump, cov_reset; the driver writes it to $AREK_COVER) and the dict gets
    ``{'lo', 'routines': {entry: [[first, last], ...]}}`` for ``arek cover``; not for lib modules.
    ``cover_in_tick`` (with ``timing``): the mark is part of TICK instead of a line of its own before
    it, so the body text of each instruction stays as without coverage (a host that patches the
    generated text by exact match keeps working); mul/div with a zero divisor are then not marked.
    A host of its own must call ``cov_dump`` itself (atexit); only the verification driver does.
    ``bus_table``: BUS_TAB with words, extra bus accesses and flags per translated instruction
    (timing.bus_table_entry) for the bus model (bus/arek_bus_glue.h, -DTICK_HOOK -DBUS_HOOK); the
    runtime always has the hooks BUS_ACCESS (every CPU access to the chip bus), BUS_BLIT and
    BUS_BBUSY, empty unless BUS_HOOK is defined. Not for lib modules.
    ``oob``: what an access outside the modelled RAM does - ``'stop'`` (exit 3, the default),
    ``'zero'`` (reads give 0, writes are dropped, one note per KB, the driver reports ``oob N``) or
    ``'bus'`` (1.5.0: as ``'zero'``, but a read gives the word last on the bus - the A500's floating
    bus as vAmiga has it; the host works it out, docs/HOST.md).
    A refusal raises Unsupported with the first frontier as its text and all of them in
    ``.frontiers`` (decoder.frontier), so one run lists every place that needs a Flow entry.
    ``memsz``: chip RAM bytes from 0 (default 512 KB); ``slow``: (base, size) of slow RAM, e.g.
    (0xc00000, 0x80000) - the driver then reads/writes it as optional files 5 and 6. Both can
    also be set when compiling (-DMEMSZ=..., -DSLOWBASE=..., -DSLOWSZ=...).
    ``auto_soft``: an ``auto`` root whose own walk hits undecodable words (a root that leads into
    data, as a static root scan produces) is dropped with a note instead of refusing the whole
    translation; ``report`` (a dict) gets ``{'dropped': [(root, why)]}``. Frontiers inside routines the
    roots reach still refuse.
    ``resume``: for a game whose tasks switch stacks (rte or rts into another task): every translated instruction is a
    target of call_addr, and a jump onto another stack drops the C frames and goes on at the target through TASK_RUN,
    which the host wraps around its first call (the kit's hosts and the driver do). Larger code; not with ``profile``,
    whose counters need the C frames.
    ``immediates`` (1.0.84): a list to fill with every translated instruction whose source is a constant (immediates_of).
    Raises Unsupported / SystemExit-free."""
    hi = min(hi if hi is not None else base + len(data), base + len(data))
    lo = max(lo, base)                           # nothing outside the image can be walked
    cfg = {}
    soft_dropped = []                            # 1.19.0: the roots --auto-soft dropped (their stubs, below)
    if report is not None:
        report['dropped'] = []
    if auto:
        auto = list(auto)
        tree = call_tree(data, base, auto, lo, hi, flow)
        if auto_soft:
            # 1.0.11 (Turrican II KIT-GAPS 16): a root is dropped when ANY routine its call tree reaches has
            # undecodable words (a root found by a static scan that leads into data through a bsr), not only when the
            # root's own walk does; a routine with bad words reached from no root at all cannot exist
            while True:
                badr = {e for e, v in tree.items() if v[2]}
                if not badr:
                    break
                def reach(r0):
                    seen, work = set(), [r0]
                    while work:
                        x = work.pop()
                        if x in seen or x not in tree:
                            continue
                        seen.add(x); work.extend(tree[x][1])
                    return seen
                dropped = []
                for e in list(auto):
                    hit = reach(e) & badr
                    if hit:
                        b = min(hit)
                        dropped.append((e, b))
                if not dropped:
                    break
                for e, b in dropped:
                    if report is not None:
                        why = tree[b][2][0][1]
                        report['dropped'].append((e, why if b == e else 'reaches $%x: %s' % (b, why)))
                    auto.remove(e)
                    soft_dropped.append(e)
                tree = call_tree(data, base, auto, lo, hi, flow) if auto else {}
        first, found, seen = None, [], set()
        for e, (ins, calls, bad, ind) in tree.items():
            for site, why in bad + ind:
                if (site, why) not in seen:
                    seen.add((site, why))
                    found.append(decoder.frontier(e, site, why))
            if bad and first is None:
                first = 'routine $%x, %s @%x' % (e, bad[0][1], bad[0][0])
            elif ind and first is None:
                what = '' if ind[0][1].startswith('data after') else 'indirect jump: '
                first = 'routine $%x, %s%s @%x' % (e, what, ind[0][1], ind[0][0])
            cfg[e] = ins
        if found:
            raise Unsupported(first, found)
        if report is not None and flow is not None and flow.local:      # 1.19.0: roots that are a SITE:in's own targets - each a copy of the site's routine
            report['in_roots'] = sorted({(e, s) for s in flow.local for e in auto if e in set(flow.indirect.get(s, ()))})
    if oob not in ('stop', 'zero', 'bus'):
        raise ValueError("oob is 'stop', 'zero' or 'bus'")
    if resume and profile:
        raise ValueError('--profile counts through the C frames that --resume drops')
    g = Gen(data, base, list(funcs), cfg, flow, timing, profile, cover is not None, cover_in_tick, bus_table, resume)
    src = g.gen()
    if soft_dropped and not flow.lib:
        # 1.19.0 (Shadow of the Beast III, KIT-GAP G22): a dropped root keeps its NAME. A module (--lib) that was given a
        # root in data translates the bytes as code, and their last "instruction" may be a jump to an address of the
        # main part where no code is; the module then calls f_XXXXXX, the project adds it to the main part's roots, the
        # main part drops it as untranslatable - and the link had an undefined symbol for good. Reached at run time it
        # is what it always was, a target the translation does not know.
        stubs = [e for e in sorted(set(soft_dropped)) if ('\nvoid %s(M68 *m) {' % flow.fname(e)) not in src]
        if stubs:
            src += ('\n/* --- roots dropped by --auto-soft (not code): their names for modules that reach them --- */\n'
                    + ''.join('void %s(M68 *m) { (void)m; unknown_call(0x%xu); }\n' % (flow.fname(e), e) for e in stubs))
    unplaced(g, flow)
    if immediates is not None:
        immediates.extend(immediates_of(g))
    if cover is not None:
        cover['lo'] = base
        cover['routines'] = {'%x' % e: _ranges(pcs) for e, pcs in sorted(g.cov_pcs.items())}
    if stub_impl is not None and decoder.STUBS:
        names = sorted(set(decoder.STUBS.values()))
        impl = stub_impl if stub_impl != 'notes' else '\n'.join(
            'static void %s(M68 *m) { (void)m; hw_note("stub %s"); }' % (n, n) for n in names)
        cut = src.find('\nvoid f_')
        cut = len(src) if cut < 0 else cut
        src = (src[:cut] + '\n/* --- stubs --- */\n' + ''.join('static void %s(M68 *m);\n' % n for n in names)
               + impl + '\n' + src[cut:])
    if flow.lib:          # prototypes of main-translation routines this module calls
        defined = set(re.findall(r'\nvoid (f_\w+)\(M68 \*m\) \{', src))
        called = set(re.findall(r'\b(f_\w+)\(m\)', src))
        src = ('/* --- overlay module (Flow.lib): include after the main translation, shares its runtime --- */\n'
               + ''.join('void %s(M68 *m);\n' % f for f in sorted(called - defined)) + src)
    from .. import identity
    ident = identity()
    mem = ''
    if flow.lib and (memsz is not None or slow is not None):
        raise ValueError('memsz/slow belong to the main translation, not to a --lib module')
    if oob in ('zero', 'bus') and not flow.lib:
        mem += '#define OOB_ZERO 1\n'
    if oob == 'bus' and not flow.lib:
        mem += '#define OOB_FLOAT 1\n'
    if resume and not flow.lib:
        mem += '#define AREK_RESUME 1\n'
    if memsz is not None:
        mem += '#define MEMSZ 0x%xu\n' % memsz
    if slow is not None:
        mem += '#define SLOWBASE 0x%xu\n#define SLOWSZ 0x%xu\n' % tuple(slow)
    src = ('/* generated by amiga-re-kit %s, decoder sha256 %s, recomp sha256 %s */\n'
           % (ident['version'], ident['decoder_sha256'], ident['recomp_sha256'])) + mem + src
    if with_main:
        disp = '\n'.join('    if (!strcmp(n, "%s")) { %s(m); return; }' % (flow.fname(e), flow.fname(e))
                         for e in g.all_entries())
        src += ('\nstatic void ENTRY(const char *n, M68 *m) {\n%s\n'
                '    fprintf(stderr, "unknown entry %%s\\n", n); exit(2);\n}\n' % disp)
        src += MAIN_C
    return src, dict(g.stats), g.all_entries()
