/* arek_host.h - the host of a translation (path B of amiga-re-kit): time from the bus model per DMA slot, the beam,
 * interrupts, the CIAs with the E clock, Paula's audio DMA (arek_bus_paula.h) and output (arek_audio.h), the picture
 * line by line (arek_display.h). Extracted from the Alien Breed II project (docs/HOST.md); every constant was measured
 * against the original (vAmiga 899da5d) per instruction.
 *
 * One translation unit, in this order:
 *   #include "arek_host_pre.h"      -- the hook macros
 *   #include GAME_SRC               -- arek recomp ... --timing --bus-table (no --main)
 *   #include "arek_bus_glue.h"      -- arek bus copy
 *   #define HOST_L3 f_xxxxxx        -- the translated level-3 handler (the vector at $6C, measured); HOST_L1, HOST_L2,
 *                                      HOST_L4, HOST_L5, HOST_L6 likewise when the game uses them
 *   #include "arek_host.h"
 * Then: host_init(t0) with the beam time of the start (line * 227 + slot), host_display_init() after CREG is loaded,
 * and the host calls the translated entry; tick_hook() does the rest on every instruction. Callbacks: h_frame_cb (the
 * start of a frame: inputs), h_frame_done_cb (the picture is in ARD_PIX), h_wr_cb (every CPU register write), h_pc_cb
 * (every instruction's pc, before an interrupt is accepted - as a breakpoint of the emulator), h_sample_cb (bytes).
 * Inputs: H_JOY0 / H_JOY1 (JOYxDAT), H_CIAA_PRA bits 6/7 (fire), H_POTGOR (POTGO's output bits read back - G40). The CIAs:
 * CIA-A PRA / DDRA / SDR / ICR and both CIAs' timers A and B (latch, one-shot or continuous, START, FORCE LOAD, the ICR
 * status and mask, an E tick = 5 CCK; CIA-A raises PORTS, CIA-B EXTER - a loader waiting on CIA-B timer A, G38); other
 * CIA registers answer $FF and count in H_IO_UNKNOWN unless the host defines HOST_CIA_READ(a, &v) / HOST_CIA_WRITE(a, v)
 * (return 1 when handled). HOST_ACK_HANDLER(name, bits) makes a handler that only acknowledges INTREQ bits (a level the
 * game serves through Kickstart, e.g. -DHOST_L4=host_ack_audio). No game data: nothing of a game but HOST_L3. */
#ifndef AREK_HOST_H
#define AREK_HOST_H
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "arek_bus_paula.h"
#include "arek_audio.h"

#ifndef HOST_L3
#error "define HOST_L3 (the translated level-3 interrupt handler, e.g. f_c13e1c) before arek_host.h"
#endif
#define HOST_HPOS 227
#ifndef HOST_MAXLINES
#define HOST_MAXLINES 400
#endif
static int    H_LINES = 313;             /* PAL long frame (LOF 1, VPOSR bit 15); 312 for a short one; with BPLCON0 LACE the fields alternate */
static int    H_LOF = 1;
static int    H_LOF0 = -1;               /* 1.5.3: the field of the state (state.txt "@lof N", set by the driver before host_init), -1 = not known */
static int    H_LOF_LONG = 0;            /* 1.5.3: HOST_LOF_LONG=1 - every field long without LACE, as up to 1.5.2 (G35) */
static int    H_LINES_FORCED = 0;        /* HOST_LINES given: the frame length stays */
static uint16_t H_INTREQ = 0;            /* Paula INTREQ (read back as INTREQR) */
static long   H_FRAME = 0;               /* frames since the host started */
static long   H_FRAME0 = 0;              /* the original's frame number at the start (records, shots) */
static int    H_COP_DONE = 0;            /* the copper's interrupt of this frame already raised */
static int    H_COP_IDX = 0;             /* 1.0.6: how many of the bus model's cop_irq[] of this frame were raised (any INTREQ bits the Copper sets, Turrican II KIT-GAPS 7) */
static int    H_BLIT_PEND = 0;           /* 1.0.5: a blit the CPU started is running; INTREQ BLIT when it ends (Turrican II KIT-GAPS 3) */
/* 1.10.0: an area blit's D words reach memory when the blitter writes them. The runtime works a blit out at the BLTSIZE
 * write, word by word in memory (a blit that reads what it wrote sees it); it tells the host every D word before the
 * store (blit_wr_hook: the address, the word that was there, the new one) and the blit's end (blit_end_hook: the words
 * that were there go back). The bus model steps the blitter's microprogram slot by slot and calls h_blit_wr where a D
 * word goes out - the queue's next word is stored there. So memory is the original's at any moment: a record taken
 * while a blit runs (a VBL handler entered in the middle of a glyph: 3 of its 11 rows written), a picture whose lines
 * the beam fetched before the blit reached them, a CPU read of the target. A new BLTSIZE writes what is left at once
 * (a reset drops it: the next run starts from its own state). Line mode has no slots in the model: at once, as before. HOST_BLIT_NOW=1: every blit at once (1.9.x). */
#define H_BLQ_MAX 65536                  /* a blit's words at most: 1024 rows of 64 */
#define H_BLQ_NONE 0xffffffffu           /* a D word outside the memory the host keeps: stored by the runtime, a step without a word here */
static uint32_t H_BLQ_A[H_BLQ_MAX]; static uint16_t H_BLQ_V[H_BLQ_MAX], H_BLQ_O[H_BLQ_MAX];
static int    H_BLQ_N = 0, H_BLQ_I = 0, H_BLQ_LOG = 0, H_BLIT_NOW = -1;
/* 1.11.2 (Shadow of the Beast III, KIT-GAP G4): the BLIT request's own time. The host raised it at the instruction
 * boundary that found BBUSY off - but BBUSY goes off at the blit's last round and vAmiga asks for the interrupt when the
 * blit's LAST step is first tried, one colour clock on (h_blit_irq, from the bus model). The game runs a queue of blits
 * from that interrupt: the handler came an instruction early in two of three entries (0 to 11 colour clocks). */
static double H_BLIT_IRQ_T = -1e30;
static long   H_BLQ_BLITS = 0, H_BLQ_WORDS = 0, H_BLQ_FLUSHED = 0;   /* blits written in time, their words, the words a flush wrote at once */
static int    H_IRQ_DEPTH = 0;
/* 1.0.50 (SWIV KIT-GAPS 7), OPT-IN with -DHOST_IPL_MODEL=1 (or HOST_IRQ_POLL=1 in the environment): which instruction an
 * interrupt is taken after. The 68000 samples its IPL pins in the last bus cycle of an instruction (Moira: POLL_IPL
 * before the access, 2 clocks into the cycle) and Paula's level reaches the pins some colour clocks after INTREQ /
 * INTENA change (vAmiga: iplPipe). Without the model the host takes an interrupt at the first instruction boundary at
 * which the request is there (VERTB: H_VBL_LAT colour clocks into the frame, 10, fitted). With it: at the boundary of
 * the first instruction whose sample point (its end - H_IRQ_POLL - the wait of its last access) is at or after the
 * request's time + H_IPL_PIPE. Request times: VERTB at H_VBL_LAT (0 with the model), a CPU write to INTENA / INTREQ
 * at the write, anything else at the boundary that found it. Measured on SWIV's boot (frame 790, vAmiga): after
 * `move.w #$8020,INTENA` the original runs one more instruction before the pending VERTB is taken - the model does
 * too; the first VBL entry of the next frame falls on the original's slot. NOT measured: other request sources,
 * instructions that sample earlier than their last bus cycle (shifts, mulu, dbf...). Hence opt-in. */
/* 1.0.55: the request times are vAmiga's own, nothing fitted: Paula's level reaches the pins 3 colour clocks after
 * INTREQ / INTENA change (iplPipe); VERTB is requested at colour clock 0 of the frame, a CIA's interrupt in the E cycle
 * in which its counter reaches 0, a CPU write to INTENA / INTREQ lands one colour clock after its slot. (1.0.50-1.0.54
 * had 2 + 2 for VERTB and 6 + 2 for a CIA: one clock late and right - SWIV's boot met the difference at frame 2146.) */
#ifdef HOST_IPL_MODEL
static double H_IRQ_POLL = 1, H_IPL_PIPE = 3;
#else
static double H_IRQ_POLL = -1, H_IPL_PIPE = 3;
#endif
static double H_COP_LAT = 1;             /* colour clocks from the Copper's INTREQ write to Paula's request (HOST_COP_LAT to try others) */
static double H_POLL_T = 0, H_EVT_T = -1e30, H_PEND_T[7]; static uint8_t H_PEND_ON[7], H_PEND_INIT = 0;
/* 1.10.0 (Tower Assault, level 29 from the boot, frame 9365): when the CPU set each INTENA bit. A level rises when its
 * request AND its enable are there - at the later of the two. The host hears of a request at the instruction boundary
 * behind it, of the CPU's INTENA write at the write: `move.w #$C000,INTENA` lands in colour clock 10 of a frame, the
 * VERTB of clock 0 is found at that instruction's end, and the level took the request's time - on the pins before the
 * instruction's sample point, the handler entered before the rts behind the write (the original: behind it, 8 colour
 * clocks later). */
static double H_ENA_T[16] = { -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30, -1e30 };
static void h_irq_mark(void);
#ifdef HOST_IPL_MODEL
static int H_CIA_SYNC = 1;
#else
static int H_CIA_SYNC = 0;
#endif
/* 1.0.51 (Turrican II KIT-GAPS 34): a faster CPU for a game mode that asks more of it than the original (more live
 * objects in a wider field). H_CPU_NUM sixteenths of the time between two instruction boundaries count (16 = the
 * 68000, to the byte; 8 = twice the instructions a frame). The frame, the Copper, the blitter, the CIAs and Paula keep
 * their times; an interrupt comes at the same beam position and its handler runs faster too. The time an extern
 * spends (host_spend) is not scaled. Set it at a frame's start: the engine's engine_cpu_speed(n), HOST_CPU_SPEED in
 * the environment for host_trace and the native engine. */
static int    H_CPU_NUM = 16; static double H_CPU_PREV = -1, H_CPU_CREDIT = 0;
/* 1.18.0: fast loading (the user's decision of 2026-12-03: loading is the one place where the original's time is not
 * kept). H_FASTLOAD: the drive of arek_host_floppy.h is at full speed at once, the head needs no time to settle and a
 * DMA read gets its words at once (hfl_fast); host_spend spends nothing. Off (the default) nothing changes - parity
 * runs keep the drive's time. H_SPEND_ON: inside a host_spend; H_DISK_LAST: the frame of the last word from the disk. */
static int    H_FASTLOAD = 0, H_SPEND_ON = 0; static long H_DISK_LAST = -1000000;
#define H_CIA_START (H_CIA_SYNC ? H_CIA_START_N : 0)   /* extra E cycles from the write that starts a timer to its first count: 0 measured (SWIV, one-shot restarted by its handler: intervals 17 751-17 767 against the original's 17 752-17 771); HOST_CIA_START to try others */
static int    H_CIA_START_N = 0;
static double H_CIA_IRQ_LAT = 5.0;       /* colour clocks from the model's underflow to the CIA's interrupt request: one E cycle - vAmiga requests it in the cycle its counter reaches 0, the model counts one further; HOST_CIA_IRQ to try others */
static long   H_TICKS = 0;              /* instructions run (1.0.51: which accesses belong to one instruction) */
static int    H_JDEPTH = 0; static uint8_t H_JLEV[8];   /* 1.0.48: handlers entered by a jump (HOST_VECTOR_JUMP), by level */
static uint8_t H_CIAA_PRA = 0xfe;        /* $BFE001: bits 6/7 = fire port 0/1 (0 = pressed), bit 1 = LED output */
static uint8_t H_CIAA_SDR = 0, H_CIAA_ICR = 0, H_CIAA_DDRA = 0x03, H_CIAB_ICR = 0;
typedef struct { uint16_t latch, cnt; uint8_t cr, fresh; int64_t e0; } HCiaTimer;   /* fresh (1.0.70): started or loaded and not run out since - h_cia_seen */   /* e0 in E ticks: 64 bits (G47: a long is 32 bits in wasm32) */   /* e0: the E tick of the last update */
typedef struct { HCiaTimer t[2]; uint8_t mask; } HCia;
static HCia H_CIA[2] = { { { { 0xffff, 0xffff, 0, 0 }, { 0xffff, 0xffff, 0, 0 } }, 0 }, { { { 0xffff, 0xffff, 0, 0 }, { 0xffff, 0xffff, 0, 0 } }, 0 } };   /* 0 = CIA-A, 1 = CIA-B */
static int    H_LED_OFF = -1;            /* CIA-A PRA bit 1 as the game wrote it: 1 = LED off = filter off; -1 = not yet */
static uint16_t H_JOY0 = 0, H_JOY1 = 0, H_POTGOR = 0x5500;
static long   H_IO_UNKNOWN = 0;
static uint32_t H_IO_LAST = 0;
static uint8_t OWN[HOST_MAXLINES * HOST_HPOS];
static long   H_IRQS = 0;
static double H_VBL_LAT = 10;            /* VERTB visible to the CPU this many CCK after the frame start (measured) */
static int    H_VERTB_PEND = 0;
static uint32_t H_IRQ_PRE = 0, H_IRQ_CYC = 44, H_IRQ_ACC = 7;   /* interrupt entry: internal half-clocks before, clocks, accesses */
static int    H_CIA_A = 4, H_CIA_B = 4, H_IRQ_E = -1;           /* E clock: a CIA access costs H_CIA_A + ((H_CIA_B - phase) mod 10) CPU clocks */
static FILE  *H_CIA_LOG = 0, *H_OWN_DUMP = 0;
static uint32_t H_PC = 0;
/* 1.9.1 (Alien Breed: Tower Assault, ABTA KIT-GAP G21): the PC vAmiga's logs give for a bus cycle of the running
 * instruction (VAHL_REGLOG: cpu.getPC0()). Moira's pc0 is the instruction's address until its LAST prefetch and the next
 * instruction's from there on (Moira::prefetch: reg.pc0 = reg.pc), so a write made behind that prefetch - clr, the
 * read-modify-write instructions, a move to -(An) - is logged with the address behind the instruction: `clr.w $dff0d8`
 * at $C19906 writes its 0 with PC $C1990C (and the bus word of its read, a cycle before the prefetch, with $C19906).
 * Behind the last prefetch = no program-stream cycle left in the instruction's pattern; without a pattern the
 * instruction's own address as before. */
static inline uint32_t h_pc0(void) {
    const ArekBus *b = &AREK_GLUE.bus;
    if (!AREK_GLUE.ready || !b->pat_on || !AREK_GLUE.insn_words) return H_PC;
    for (int i = b->pat_i; i < b->pat_n; i++) if (b->pat[i] == 0x80) return H_PC;
    return H_PC + 2 * AREK_GLUE.insn_words;
}
static uint32_t H_OOB_PC = 0;            /* 1.5.0: the instruction the bus model runs (H_PC moves into a handler taken at its start) */
static void (*h_frame_cb)(void) = 0;
static void (*h_frame_done_cb)(void) = 0;
static void (*h_wr_cb)(uint32_t off, uint32_t v) = 0;
static void (*h_pc_cb)(M68 *m, uint32_t pc) = 0;
/* 1.17.0 (engine_save / engine_load, arek_host_engine.c): the page asked for the state (H_SAVE_REQ) - tick_hook offers
 * every instruction it is about to run to h_save_cb, behind the boundary and the interrupts taken there; H_RESUME: the
 * state was put back - the next tick is that instruction's own and goes on where the state was taken. Not state. */
#ifndef AREK_KEEP
#define AREK_KEEP
#endif
AREK_KEEP static volatile int H_SAVE_REQ = 0; AREK_KEEP static int H_RESUME = 0;
AREK_KEEP static void (*h_save_cb)(M68 *m, uint32_t pc) = 0;
static void (*h_sample_cb)(int ch, double t, int value) = 0;
static ArekPaula H_PAULA;
/* 1.0.93 (SWIV, the user 2026-11-18): the host's voices - a second Paula of four channels that only sounds. A game's hook
 * plays a sound the machine would drop (SWIV's allocator rejects a request, or cuts one off) on it: host_voice_reg(v, reg,
 * value) writes AUDxLCH (0) / LCL (2) / LEN (4) / PER (6) / VOL (8) / DAT (0xA) of voice v 0-3 at the instruction's time,
 * host_voice_dma(v, on) starts / stops its DMA, host_voice_side(v, l, r) places it (default: 0 and 3 left, 1 and 2 right),
 * host_voice_busy(v) says whether it still plays. The same state machine as Paula's (arek_bus_paula.h): it reads the samples
 * from chip RAM, but its slots go into a map of its own (the machine's DMA, the blitter, the CPU never see them) and it
 * raises no interrupt - the machine's state is the same with the voices or without them. Mixed as channels 4-7
 * (arek_audio.h: the limiter while one sounds). A voice in DMA mode loops its block until host_voice_dma(v, 0). */
static ArekPaula H_VOICES;
static ArekBus H_VBUS;
static uint8_t H_VOWN[HOST_MAXLINES * HOST_HPOS];
/* 1.0.94 (SWIV KIT-GAP 22: 21 of its 23 sounds are made by the driver into the voice's own record): the voices' own memory -
 * HOST_VMEM_SIZE bytes at the voices' address HOST_VMEM_BASE (AUDxLCH 0x0100), outside the machine; a game's hook writes
 * a sample there (host_voice_mem()) and a voice plays it as Paula plays chip RAM. Below the base a voice reads chip RAM. */
#define HOST_VMEM_BASE 0x01000000u
#ifndef HOST_VMEM_SIZE
#define HOST_VMEM_SIZE 0x10000u
#endif
static uint8_t H_VMEM[HOST_VMEM_SIZE];
/* 1.0.93: the mixer's sound kinds (host_aud_tag below) */
#define HOST_AUD_GROUPS 64
static double H_MIXLVL[HOST_AUD_GROUPS]; static uint8_t H_MIXSET[HOST_AUD_GROUPS];   /* a group never set has level 1 */
static int H_CHGRP[8];                                           /* channel -> group + 1 (0 = none) */
static int32_t H_AUDCOUNT[HOST_AUD_GROUPS][3];                   /* played / extra / dropped */
static double H_AUDBASE = 1;                                     /* 1.0.94: every channel's level times this (the page's headroom in Enhanced) */
static char *H_SHOT_PREFIX = 0; static long H_SHOT_FIRST = 0, H_SHOT_LAST = -1;

#ifndef FR_SET
#define FR_SET(k) ((void)0)                 /* a translation from before 1.0.82 */
#endif
static uint16_t h_rd16cb(void *ctx, uint32_t a) { (void)ctx; FR_SET(4); uint16_t v = (uint16_t)rd16_raw(a & 0x7fffe); FR_SET(1); return v; }   /* DMA: Copper, sprites, Paula */
static inline double h_now(void) { return arek_glue_time(); }
static inline double h_abs(void) { return H_PAULA.frame_base + h_now(); }
/* 1.0.55: the absolute colour clock of the chip-bus access a register hook is called for - its own slot; the model's time
 * is already behind the cycle. What happens in a later slot (the disk's DMA word that raises DSKBLK in slot 7, 9 or 11)
 * is not visible to a read in the slot before it: SWIV's poll loop left its 31st read one pass (13 colour clocks) early */
static inline double h_acc_abs(void) { return H_CIA_SYNC ? h_abs() - 2 + arek_glue_bus()->slotoff : h_abs(); }
/* 1.5.3 (ABTA G8): the E clock runs on the emulator's master clock since power-on (vAmiga syncWithEClock: (clock >> 2) % 10);
 * the host's absolute axis counts frames of 71 051 colour clocks. With "@clock" in state.txt (the capture's master clock)
 * H_EOFF puts the axis onto the emulator's clock - 0 for a game whose frames were all long, 1 591 951 colour clocks for
 * Tower Assault's level (short frames after the logo's interlace): its E phase was 2 off */
static double H_EOFF = 0, H_CLOCK0 = -1;
static double h_ephase(void) { double t2 = 2.0 * (h_abs() + H_EOFF); return fmod(floor(t2), 10.0); }
static int64_t h_eticks(void) { return (int64_t)floor((h_abs() + H_EOFF) / 5.0); }   /* E clock cycles: 10 CPU clocks = 5 CCK; 64 bits - in wasm32 a long passed 2^31 after ~151 000 frames (G47) */
/* the CIAs' timers: counted lazily in E ticks; an underflow reloads the latch, sets the ICR bit and, with the mask bit,
 * raises PORTS (CIA-A) or EXTER (CIA-B); one-shot mode stops the timer */
static uint8_t *h_cia_icr(int i) { return i ? &H_CIAB_ICR : &H_CIAA_ICR; }
static void h_cia_raise(int i) { if (*h_cia_icr(i) & H_CIA[i].mask) H_INTREQ |= i ? 0x2000 : 0x0008; }
static void h_cia_run(int i, int k) {
    HCiaTimer *t = &H_CIA[i].t[k]; int64_t now = h_eticks();
    if (!(t->cr & 1)) { t->e0 = now; return; }
    if (now <= t->e0) return;                              /* 1.0.52: also a timer that starts counting later (H_CIA_START) */
    int64_t n = now - t->e0; t->e0 = now;
    if (n <= t->cnt) { t->cnt = (uint16_t)(t->cnt - n); return; }
    *h_cia_icr(i) |= (uint8_t)(1 << k); h_cia_raise(i); t->fresh = 0;
    if (t->cr & 8) { t->cr &= ~1; t->cnt = t->latch; return; }   /* one-shot: stops */
    int64_t per = (int64_t)t->latch + 1, m = (n - t->cnt - 1) % per;
    t->cnt = (uint16_t)(t->latch - m);
}
/* 1.0.40: a running timer whose ICR mask bit is set underflows at a known time - H_CIA_DUE, the absolute CCK of the
 * earliest one (0: not yet worked out, -1: none). host_events runs the timers then, so the interrupt (PORTS / EXTER)
 * comes when the timer runs out and not when the game next touches the CIA: a timer that is only waited for by its
 * interrupt (a music routine on CIA-B) never fired before. Timers the game polls (no mask bit) stay lazy. */
static double H_CIA_DUE = 0;
static void h_cia_due(void) {
    int64_t best = -1;
    for (int i = 0; i < 2; i++) for (int k = 0; k < 2; k++) { HCiaTimer *t = &H_CIA[i].t[k];
        if ((t->cr & 1) && (H_CIA[i].mask & (1 << k))) { int64_t d = t->e0 + t->cnt + 1; if (best < 0 || d < best) best = d; } }
    H_CIA_DUE = best < 0 ? -1 : (double)best * 5.0;
}
/* 1.0.49 (SWIV): the CIAs of a captured state - state.txt's last line, 8 values for CIA-A then CIA-B: latch, counter
 * and control register of timer A, of timer B, the interrupt mask, the ICR. After host_init (which resets them). The
 * counters go on from the state's time; the emulator's own start delay of a few E ticks is not modelled. */
static void host_cia_state(const unsigned v[16]) {
    for (int i = 0; i < 2; i++) { const unsigned *c = v + 8 * i;
        for (int k = 0; k < 2; k++) { HCiaTimer *t = &H_CIA[i].t[k];
            t->latch = (uint16_t)c[3 * k]; t->cnt = (uint16_t)c[3 * k + 1]; t->cr = (uint8_t)c[3 * k + 2];
            /* 1.0.56: the emulator's counter is two E cycles ahead of the model's (which counts from the write that starts a
             * timer; the 8520 from two cycles later) - a running timer of a capture underflowed two cycles late (SWIV, a
             * capture in the game: the first level 6 entry 2 colour clocks late, the next ones right) */
            t->e0 = h_eticks() - ((H_CIA_SYNC && (t->cr & 1)) ? 2 : 0); t->fresh = 0; }
        H_CIA[i].mask = (uint8_t)(c[6] & 0x7f); *h_cia_icr(i) = (uint8_t)(c[7] & 0x7f); }
    H_CIA_DUE = 0; h_cia_due();
}
static void h_cia_poll(void) {
    if (H_CIA_DUE < 0 || h_abs() < H_CIA_DUE) return;
    double due = H_CIA_DUE;
    h_irq_mark();
    for (int i = 0; i < 2; i++) for (int k = 0; k < 2; k++) h_cia_run(i, k);
    if (H_CIA_SYNC) { H_EVT_T = due + H_CIA_IRQ_LAT; h_irq_mark(); }   /* 1.0.52: the request comes an E cycle after the model's underflow (vAmiga raises it in the cycle its counter reaches 0) */
    h_cia_due();
}
/* 1.7.5 (ABTA: the game seeds its random numbers with move.l $BFD802,d0 - CIA-B's event counter): the CIAs' 24-bit TOD
 * counters as vAmiga's (TOD.cpp). CIA-A counts at every frame's line 5, clock 84 (VBL_STROBE1), CIA-B at clock 102 of
 * every line (DAS_TICK). Reading the high byte freezes the three registers (unless CRB's ALARM bit is set), reading the
 * low byte frees them; writing the high byte stops the counter, writing the low byte starts it again; with CRB's ALARM
 * bit the writes set the alarm. Counter = alarm sets ICR bit 2 once. A read sees the value of 95 (CIA-A) / 210 (CIA-B)
 * colour clocks before it - in vAmiga only where the CIA runs (a timer counts): an asleep CIA stamps its increments with
 * the cycle it fell asleep in. The values come from the capture (`? ciaa tod`, state.txt "@tod"); without them a read
 * gives $FF as before 1.7.5 (an unknown register) until the game sets the counter. */
typedef struct { uint32_t val, alarm, latch, pre; int frozen, stopped, matching, known; double inc_t, next; } HTod;
static HTod H_TOD[2];
static void h_tod_check(int i, double t) {
    HTod *d = &H_TOD[i];
    if (!d->matching && d->val == d->alarm) { h_irq_mark(); *h_cia_icr(i) |= 0x04; h_cia_raise(i); H_EVT_T = t; h_irq_mark(); }
    d->matching = d->val == d->alarm;
}
static void h_tod_reset(void) {
    memset(H_TOD, 0, sizeof H_TOD);
    for (int i = 0; i < 2; i++) { H_TOD[i].stopped = 1; H_TOD[i].matching = 1; H_TOD[i].val = 0x010000; H_TOD[i].inc_t = -1e300; H_TOD[i].next = -1; }   /* vAmiga's hard reset */
}
static void h_tod_run(double t) {
    for (int i = 0; i < 2; i++) { HTod *d = &H_TOD[i];
        if (d->next < 0) {                                /* the first tick behind the host's start */
            double line0 = h_abs() - fmod(h_now(), (double)HOST_HPOS);
            d->next = i ? line0 + 102 : H_PAULA.frame_base + 5.0 * HOST_HPOS + 84;
            if (d->next <= h_abs()) d->next += i ? (double)HOST_HPOS : (double)H_LINES * HOST_HPOS; }
        while (d->next <= t) {
            if (!d->stopped) { d->pre = d->val; d->inc_t = d->next; d->val = (d->val + 1) & 0xffffff; h_tod_check(i, d->next); }
            d->next += i ? (double)HOST_HPOS : (double)H_LINES * HOST_HPOS; } }
}
static uint32_t h_tod_seen(int i, double t) {
    const HTod *d = &H_TOD[i]; int awake = (H_CIA[i].t[0].cr & 1) || (H_CIA[i].t[1].cr & 1);
    return awake && t - (i ? 210.0 : 95.0) <= d->inc_t ? d->pre : d->val;
}
static int h_tod_peek(int i, int reg, uint8_t *v) {      /* registers 8-10; 0 = not known */
    HTod *d = &H_TOD[i]; if (!d->known) return 0;
    double t = h_abs(); h_tod_run(t);
    uint32_t x = h_tod_seen(i, t);
    if (reg == 10 && !(H_CIA[i].t[1].cr & 0x80) && !d->frozen) { d->latch = d->val; d->frozen = 1; }
    if (d->frozen) x = d->latch;
    *v = (uint8_t)(x >> (8 * (reg - 8)));
    if (reg == 8) d->frozen = 0;
    return 1;
}
static void h_tod_poke(int i, int reg, uint8_t v) {
    HTod *d = &H_TOD[i]; h_tod_run(h_abs());
    int sh = 8 * (reg - 8); uint32_t m = ~(0xffu << sh) & 0xffffff;
    if (H_CIA[i].t[1].cr & 0x80) d->alarm = (d->alarm & m) | ((uint32_t)v << sh);
    else { d->val = (d->val & m) | ((uint32_t)v << sh); d->pre = d->val; if (reg == 8) { d->stopped = 0; d->known = 1; } if (reg == 10) d->stopped = 1; }
    h_tod_check(i, h_abs());
}
/* state.txt "@tod CIA COUNTER ALARM LATCH FROZEN STOPPED" (hex, arek host state from the capture's `? ciaX tod`). After host_init. */
static void host_tod_state(const char *text) {
    for (const char *p = text; p && (p = strstr(p, "@tod ")) != 0; p += 5) {
        int i, fr, st; unsigned c, a, l;
        if (sscanf(p, "@tod %d %x %x %x %d %d", &i, &c, &a, &l, &fr, &st) != 6 || i < 0 || i > 1) continue;
        HTod *d = &H_TOD[i]; d->val = d->pre = c & 0xffffff; d->alarm = a & 0xffffff; d->latch = l & 0xffffff;
        d->frozen = fr; d->stopped = st; d->matching = d->val == d->alarm; d->known = 1; d->inc_t = -1e300; d->next = -1;
    }
}
/* 1.0.65 (SWIV, the second player's keys): the keyboard as vAmiga's (Keyboard.cpp, KBD_ACCURACY) sends raw key events
 * to CIA-A's serial port. host_key(code, down, t): a press of a key that is down and a release of one that is up are
 * dropped, the others wait in a queue of 10. An idle keyboard sends at once: the code rotated and inverted
 * (~(code << 1 | code >> 7)), a bit every 210 colour clocks (60 us), CNT rising 140 after the bit - the eighth edge 1610
 * colour clocks after the event. The CIA (serial port as input: CRA bit 6 clear) shifts the bits in; with the eighth
 * it sets ICR's SP bit two E cycles after the first E tick behind the edge and loads SDR one cycle later, PORTS when
 * the mask has SP. The keyboard then waits for the handshake - SP low for at least 1 us: CRA bit 6 set and cleared
 * again (any change of the bit also restarts the CIA's bit count) - and sends the next code at once. Without one for
 * 143 ms it loses sync: a 1 bit every 143 ms until a handshake comes, then $FD and $FE (each wants its handshake) and
 * the queue again. All times in absolute colour clocks; the E cycle of the ICR bit is from the emulator's source, not
 * measured (a game that polls once a frame is 7 lines away from it). A captured state starts with an idle keyboard. */
#define HKB_Q 10
enum { HKB_SEND = 0, HKB_SYNC = 1, HKB_STRM_ON = 2, HKB_STRM_OFF = 3 };
static struct { uint8_t q[HKB_Q]; int qn; uint8_t down[128]; int state, busy, ev, bit; double ev_t; uint8_t sr, ssr; int cnt;   /* ev: 0 none, 1 a byte's bits from ev_t, 2 the timeout at ev_t, 3 a sync pulse from ev_t */
                double sp_lo, sp_hi; double cia_icr, cia_sdr; uint8_t cia_val; int spmode; } H_KB;
#define HKB_NONE (-1e300)
#define HKB_TIMEOUT_CCK 500500.0                  /* 143 ms */
static void hkb_send(uint8_t code, double t) {     /* a byte goes out from t on: the event is the edge that completes the CIA's byte */
    H_KB.sr = (uint8_t)~((code << 1) | (code >> 7)); H_KB.busy = 1;
    H_KB.ev = 1; H_KB.ev_t = t; H_KB.bit = 0;
}
static void hkb_execute(double t) {
    switch (H_KB.state) {
    case HKB_SYNC: H_KB.busy = 1; H_KB.ev = 3; H_KB.ev_t = t; break;                       /* a sync pulse */
    case HKB_STRM_ON: hkb_send(0xfd, t); break;
    case HKB_STRM_OFF: hkb_send(0xfe, t); break;
    default:
        if (H_KB.qn) { uint8_t c = H_KB.q[0]; memmove(H_KB.q, H_KB.q + 1, (size_t)--H_KB.qn); hkb_send(c, t); }
        else { H_KB.busy = 0; H_KB.ev = 0; }
    }
}
static void hkb_cia_bit(int bit, double edge) {    /* CNT rises with `bit` on SP */
    if (H_KB.spmode) return;                       /* the port is an output: nothing is shifted in */
    if (H_KB.cnt == 0) H_KB.cnt = 8;
    H_KB.ssr = (uint8_t)((H_KB.ssr << 1) | (bit & 1));
    if (--H_KB.cnt == 0) { double e = (floor(edge / 5.0) + 1) * 5.0; H_KB.cia_val = H_KB.ssr; H_KB.cia_icr = e + 10.0; H_KB.cia_sdr = e + 15.0; }
}
static double hkb_due(void) {                      /* the next moment something happens, HKB_NONE = nothing */
    double d = 1e300;
    if (H_KB.ev) { double t = H_KB.ev == 1 ? H_KB.ev_t + 210.0 * H_KB.bit + 140.0 : H_KB.ev == 3 ? H_KB.ev_t + 140.0 : H_KB.ev_t; if (t < d) d = t; }
    if (H_KB.cia_icr > -1e299 && H_KB.cia_icr < d) d = H_KB.cia_icr;
    if (H_KB.cia_sdr > -1e299 && H_KB.cia_sdr < d) d = H_KB.cia_sdr;
    return d > 1e299 ? HKB_NONE : d;
}
static void hkb_run(double t) {
    for (;;) {
        double d = hkb_due(); if (d < -1e299 || d > t) return;
        if (H_KB.cia_icr > -1e299 && H_KB.cia_icr <= d) {                                  /* the CIA's SP bit */
            double at = H_KB.cia_icr; H_KB.cia_icr = HKB_NONE;
            h_irq_mark(); H_CIAA_ICR |= 0x08; h_cia_raise(0); H_EVT_T = at + (H_CIA_SYNC ? H_CIA_IRQ_LAT : 0); h_irq_mark(); continue; }
        if (H_KB.cia_sdr > -1e299 && H_KB.cia_sdr <= d) { H_KB.cia_sdr = HKB_NONE; H_CIAA_SDR = H_KB.cia_val; continue; }
        if (H_KB.ev == 1) {                                                                /* a byte: the next of its eight edges */
            hkb_cia_bit((H_KB.sr >> (7 - H_KB.bit)) & 1, d);
            if (++H_KB.bit == 8) { H_KB.ev = 2; H_KB.ev_t += 1680.0 + HKB_TIMEOUT_CCK; }      /* SP back to 1; the watchdog for the handshake */
            continue; }
        if (H_KB.ev == 2) { H_KB.state = HKB_SYNC; hkb_execute(H_KB.ev_t); continue; }      /* no handshake: out of sync */
        if (H_KB.ev == 3) { hkb_cia_bit(0, H_KB.ev_t + 140.0); H_KB.ev = 2; H_KB.ev_t += 210.0 + HKB_TIMEOUT_CCK; continue; }
        return;
    }
}
static void hkb_spline(int high, double t) {       /* CRA bit 6 changed: the SP line as the keyboard sees it, and the CIA's bit count */
    hkb_run(t);
    H_KB.spmode = !high; H_KB.cnt = 0; H_KB.cia_sdr = HKB_NONE;
    if (high) { if (H_KB.sp_hi <= H_KB.sp_lo) H_KB.sp_hi = t; } else { if (H_KB.sp_lo <= H_KB.sp_hi) H_KB.sp_lo = t; }
    if ((H_KB.sp_hi - H_KB.sp_lo) * 8.0 / 28.0 >= 1.0) {                                    /* low for 1 us or more: a handshake */
        switch (H_KB.state) { case HKB_SYNC: H_KB.state = HKB_STRM_ON; break; case HKB_STRM_ON: H_KB.state = HKB_STRM_OFF; break;
                              case HKB_STRM_OFF: H_KB.state = HKB_SEND; break; default: break; }
        hkb_execute(t);
    }
}
static void host_key(int code, int down, double t) {
    code &= 0x7f; hkb_run(t);
    if (down ? H_KB.down[code] : !H_KB.down[code]) return;
    if (H_KB.qn >= HKB_Q) return;
    H_KB.down[code] = (uint8_t)(down != 0); H_KB.q[H_KB.qn++] = (uint8_t)(code | (down ? 0 : 0x80));
    if (!H_KB.busy) { H_KB.state = HKB_SEND; hkb_execute(t); }
}
static void hkb_reset(void) { memset(&H_KB, 0, sizeof H_KB); H_KB.cia_icr = H_KB.cia_sdr = HKB_NONE; H_KB.sp_lo = H_KB.sp_hi = -1e300; }

/* the CIA and register a byte read reaches, or -1. 1.7.5: vAmiga's decode (Memory::peekCIA8) - register = A8-A11, CIA-A
 * on the odd byte where A12 is low, CIA-B on the even byte where A13 is low; any A1-A7 (Tower Assault reads CIA-B's TOD
 * at $BFD802). Before, only $BFEx01 and $BFDx00 were known. */
static int h_cia_reg(uint32_t a, int *i) {
    unsigned sel = (a >> 12) & 3;
    if (a & 1) { if (!(sel & 1)) { *i = 0; return (int)((a >> 8) & 15); } }
    else if (!(sel & 2)) { *i = 1; return (int)((a >> 8) & 15); }
    return -1;
}
static void h_sample(void *ctx, int ch, double t, int value) { (void)ctx; ara_event(ch, t, value); if (h_sample_cb) h_sample_cb(ch, t, value); }
static void h_vsample(void *ctx, int ch, double t, int value) { (void)ctx; ara_event(4 + ch, t, value); }   /* 1.0.93: the host's voices */
static void h_vstate(void *ctx, int ch, double t, int st) { (void)ctx; if (st == AREK_PAULA_000) ara_event(4 + ch, t, 0); }   /* a stopped voice is silent (Paula would hold its last byte: a DC offset in the mix) */
static uint16_t h_vrd16(void *ctx, uint32_t a) {                  /* 1.0.94: a voice's word - the host's memory from HOST_VMEM_BASE, else chip RAM */
    (void)ctx;
    if (a >= HOST_VMEM_BASE) { uint32_t o = ((a - HOST_VMEM_BASE) % HOST_VMEM_SIZE) & ~1u; return (uint16_t)(H_VMEM[o] << 8 | H_VMEM[(o + 1) % HOST_VMEM_SIZE]); }
    const ArekBus *b = arek_glue_bus(); return b->rd16(b->ctx, a & b->chipmask);
}
static void h_voices_bus(void) {                                /* 1.0.93: the voices' own map, the machine's geometry and chip RAM */
    const ArekBus *b = arek_glue_bus();
    H_VBUS.hpos = b->hpos; H_VBUS.lines = b->lines; H_VBUS.maxlines = b->maxlines; H_VBUS.own = H_VOWN;
    H_VBUS.rd16 = h_vrd16; H_VBUS.ctx = 0; H_VBUS.chipmask = 0xfffffffeu;   /* 1.0.94: the whole address (chip RAM or the host's memory) */
    memset(H_VOWN, 0, sizeof H_VOWN);
}
/* AUDx: level 4 (HOST_L4). 1.7.1 (ABTA KIT-GAP G14): at the model's time t (vAmiga's AUDxIR + DMA_CYCLES(1)), not at the
 * instruction boundary where the host ran Paula up to now - the request looked up to an instruction late on the IPL
 * pins, and the level-4 handler came an instruction later (Tower Assault V50, frame 8930: after the jsr, +16 colour clocks) */
static void h_audio_irq(void *ctx, int ch, double t) { (void)ctx; h_irq_mark(); H_INTREQ |= (uint16_t)(0x80 << ch); H_EVT_T = t; h_irq_mark(); }

/* 1.0.64 (SWIV: a wave table the game rewrites while a channel loops over it): Paula's events were run at instruction
 * boundaries, so a word whose slot lies inside an instruction was fetched after that instruction's stores - also the
 * store that comes in a later slot than the fetch. The channel played the new word one period early (two samples of
 * some 70 000). With the timing model every CPU access first lets Paula fetch what its slot lies before */
static void h_access_cb(void) {
    double ta = h_acc_abs();
    if (ta >= H_PAULA.frame_base + (double)H_LINES * HOST_HPOS) return;   /* behind the frame's end (an access carried over): the frame rolls first - its audio slots are planned from Paula's state at the roll */
    for (int ch = 0; ch < 4; ch++) { const ArekPaulaChan *c = &H_PAULA.ch[ch];
        if (AREK_PAULA_HAS(c->req) && arek_paula_slot(&H_PAULA, ch, c->req) < ta) { arek_paula_run(&H_PAULA, ta); break; } }
}

static void host_reset(void);
/* the host starts: t0 = beam time of the first instruction (line * 227 + slot); the environment can recalibrate */
static void host_init(double t0) {
    host_reset();
    if (getenv("HOST_IRQ_POLL")) H_IRQ_POLL = atof(getenv("HOST_IRQ_POLL"));
    if (getenv("HOST_CPU_SPEED")) { int n = atoi(getenv("HOST_CPU_SPEED")); if (n >= 2 && n <= 16) H_CPU_NUM = n; }
    if (getenv("HOST_CIA_SYNC")) H_CIA_SYNC = atoi(getenv("HOST_CIA_SYNC"));
    if (getenv("HOST_CIA_START")) H_CIA_START_N = atoi(getenv("HOST_CIA_START"));
    if (getenv("HOST_CIA_IRQ")) H_CIA_IRQ_LAT = atof(getenv("HOST_CIA_IRQ"));
    if (getenv("HOST_IPL_PIPE")) H_IPL_PIPE = atof(getenv("HOST_IPL_PIPE"));
    if (getenv("HOST_COP_LAT")) H_COP_LAT = atof(getenv("HOST_COP_LAT"));
    H_VBL_LAT = H_IRQ_POLL >= 0 ? 0 : 10;
    if (getenv("HOST_VBL_LAT")) H_VBL_LAT = atof(getenv("HOST_VBL_LAT"));
    if (getenv("HOST_IRQ_PRE")) H_IRQ_PRE = (uint32_t)atoi(getenv("HOST_IRQ_PRE"));
    if (getenv("HOST_IRQ_CYC")) H_IRQ_CYC = (uint32_t)atoi(getenv("HOST_IRQ_CYC"));
    if (getenv("HOST_IRQ_ACC")) H_IRQ_ACC = (uint32_t)atoi(getenv("HOST_IRQ_ACC"));
    if (getenv("HOST_CIA_LOG")) H_CIA_LOG = fopen(getenv("HOST_CIA_LOG"), "w");
    if (getenv("HOST_CIA_A")) H_CIA_A = atoi(getenv("HOST_CIA_A"));
    if (getenv("HOST_CIA_B")) H_CIA_B = atoi(getenv("HOST_CIA_B"));
    if (getenv("HOST_IRQ_E")) H_IRQ_E = atoi(getenv("HOST_IRQ_E"));
    if (H_LOF0 >= 0) { H_LOF = H_LOF0; H_LINES = H_LOF ? 313 : 312; }   /* 1.5.3: the captured field */
    H_LOF_LONG = getenv("HOST_LOF_LONG") && atoi(getenv("HOST_LOF_LONG"));
    if (getenv("HOST_LINES")) { H_LINES = atoi(getenv("HOST_LINES")); H_LOF = H_LINES == 313; H_LINES_FORCED = 1; }
    arek_glue_init(HOST_HPOS, H_LINES, HOST_MAXLINES, OWN, CREG, h_rd16cb, 0);
    { static uint32_t AT[HOST_MAXLINES * HOST_HPOS]; memset(AT, 0xff, sizeof AT); arek_glue_bus()->dma_at = AT; }   /* 1.5.0: the DMA words for the floating bus (1.5.2: in every build) */
    arek_glue_frame(H_LINES);
    arek_glue_set_time(t0);
    { ArekBus *b = arek_glue_bus(); if (b->cop_int >= 0 && t0 >= b->cop_int) H_COP_DONE = 1;
      H_COP_IDX = 0; while (H_COP_IDX < b->cop_irq_n && b->cop_irq[H_COP_IDX].t <= t0) H_COP_IDX++; }   /* 1.0.5: a start past the copper's INTREQ write of this frame (the state carries that COPER) - no second one (Turrican II KIT-GAPS 2) */
    arek_paula_init(&H_PAULA, arek_glue_bus(), h_sample, 0);
    H_PAULA.irq_cb = h_audio_irq;
    AREK_GLUE_ACCESS_CB = H_CIA_SYNC ? h_access_cb : 0;
    arek_paula_frame(&H_PAULA, (double)H_FRAME0 * (H_LINES_FORCED ? H_LINES : 313) * HOST_HPOS);   /* 1.5.3: the absolute axis of state.txt (frames of 71 051, as @audio) - a short first field must not move it */
    H_EOFF = H_CLOCK0 >= 0 ? H_CLOCK0 / 8.0 - h_abs() : 0;            /* 1.5.3: the capture's master clock */
    memset(&H_VBUS, 0, sizeof H_VBUS); h_voices_bus();             /* 1.0.93: the host's voices start silent */
    arek_paula_init(&H_VOICES, &H_VBUS, h_vsample, 0);
    H_VOICES.state_cb = h_vstate;
    arek_paula_frame(&H_VOICES, H_PAULA.frame_base);
    ara_reset();
    for (int c = 0; c < 8; c++) { H_CHGRP[c] = 0; ARA_LVL[c] = H_AUDBASE; }   /* 1.0.93: no sound tagged yet (the groups' levels and the base stay: the page's) */
}
/* 1.0.93: the host's voices (see H_VOICES) */
static void host_voice_reg(int v, int reg, uint16_t value) {
    reg &= 0xe; v &= 3;
    if (reg == 0 || reg == 2) {                                   /* 1.0.94: the whole address - chip RAM, or the host's memory from HOST_VMEM_BASE */
        arek_paula_run(&H_VOICES, h_abs()); ArekPaulaChan *c = &H_VOICES.ch[v];
        c->lc = reg == 0 ? (c->lc & 0xffffu) | ((uint32_t)value << 16) : (c->lc & 0xffff0000u) | (value & 0xfffeu);
        return;
    }
    arek_paula_write(&H_VOICES, h_abs(), 0xa0 + 16u * (uint32_t)v + (uint32_t)reg, value);
}
static uint8_t *host_voice_mem(void) { return H_VMEM; }          /* 1.0.94: HOST_VMEM_SIZE bytes, a voice's address HOST_VMEM_BASE + offset */
static void host_voice_dma(int v, int on) { arek_paula_write(&H_VOICES, h_abs(), 0x096, (uint16_t)((on ? 0x8000 : 0) | (1 << (v & 3)))); }
static void host_voice_side(int v, double l, double r) { ara_gain(4 + (v & 3), l, r); }
static int host_voice_busy(int v) { const ArekPaulaChan *c = &H_VOICES.ch[v & 3]; return c->on || c->st != AREK_PAULA_000; }
/* 1.0.93: the mixer's sound kinds. A game's hook names the kind (group 0-63, the game's own numbering - SWIV: the
 * groups of its mixer window; it may give its extra voices groups of their own so the page can set them apart) of the sound
 * that starts on channel ch (0-3 Paula, 4-7 the host's voices) at the start: host_aud_tag(ch, group) - from that instant
 * the channel plays at the group's level (arek_audio.h ara_level_at, in time with the samples; group -1 = none, level 1).
 * host_aud_dropped(group): a sound of that kind the game did not play. host_aud_mix(group, level) (the page through
 * engine_aud_mix, once a frame at most) sets a group's level, also for the sounds of it playing now. H_AUDCOUNT[group]
 * counts played (0-3) / extra voice (4-7) / dropped - the page's lights (engine_aud_counts). Nothing here touches the
 * machine; with every level at 1 the mix is the plain one. 1.0.94: host_aud_base(level) (the page through
 * engine_aud_mix(-1, level)) multiplies every channel's level, tagged or not. */
static double h_mixlvl(int g) { return g >= 0 && g < HOST_AUD_GROUPS && H_MIXSET[g] ? H_MIXLVL[g] : 1.0; }
static void h_aud_level(int ch) { ara_level_at(ch, h_abs(), H_AUDBASE * h_mixlvl(H_CHGRP[ch] - 1)); }
static void host_aud_tag(int ch, int group) {
    ch &= 7; int g = group >= 0 && group < HOST_AUD_GROUPS ? group : -1;
    H_CHGRP[ch] = g + 1; h_aud_level(ch);
    if (g >= 0) H_AUDCOUNT[g][ch < 4 ? 0 : 1]++;
}
static void host_aud_dropped(int group) { if (group >= 0 && group < HOST_AUD_GROUPS) H_AUDCOUNT[group][2]++; }
static void host_aud_mix(int group, double level) {
    if (group < 0 || group >= HOST_AUD_GROUPS) return;
    H_MIXLVL[group] = level < 0 ? 0 : level > 4 ? 4 : level; H_MIXSET[group] = 1;
    for (int c = 0; c < 8; c++) if (H_CHGRP[c] == group + 1) h_aud_level(c);
}
/* 1.0.94: every channel's level times `level` - tagged or not (a page's headroom in Enhanced: SWIV plays it at vAmiga's level) */
static void host_aud_base(double level) { H_AUDBASE = level < 0 ? 0 : level > 4 ? 4 : level; for (int c = 0; c < 8; c++) h_aud_level(c); }
#define ARD_DMACON_KNOWN 1               /* 1.0.40: the host's DMACON is the machine's - 0 is all DMA off, not "unknown" */
#include "arek_display.h"
/* after CREG holds the capture's registers: the picture starts from them, drawn from the current line on */
/* 1.11.1 (Alien Breed: Tower Assault, ABTA KIT-GAP G22): state.txt "@copper PC N INS1 INS2" (arek host state, from the
 * capture's `r copper`: COPPC, the words of the instruction fetched, COPINS1 / COPINS2). A capture in the middle of a
 * frame finds the Copper somewhere in the list it took at the frame's start. The host ran the list at COP1LC again from
 * clock 0 - right as long as COP1LC had not been written in that frame. Tower Assault's level 48: the VBL handler set
 * the game's list ($417A, 5 planes from line 52) for the next frame, the capture stopped on line 164, and the host
 * mapped the rest of the frame with 5 planes (the wait loop 12 passes a line, the original 15 - the next VBL two colour
 * clocks late). After host_init; the display takes it in host_display_init. */
static int H_COPST_ON = 0; static uint32_t H_COPST_PC = 0; static int H_COPST_N = 0; static uint16_t H_COPST_W1 = 0, H_COPST_W2 = 0;
static void host_copper_state(const char *text) {
    const char *p = text ? strstr(text, "@copper ") : 0; unsigned pc, n, w1, w2;
    H_COPST_ON = 0;
    if (!p || sscanf(p, "@copper %x %u %x %x", &pc, &n, &w1, &w2) != 4) return;
    H_COPST_ON = 1; H_COPST_PC = pc; H_COPST_N = (int)n; H_COPST_W1 = (uint16_t)w1; H_COPST_W2 = (uint16_t)w2;
    ArekBus *b = arek_glue_bus(); double t0 = h_now();
    b->cap_on = 2; b->cap_pc = pc; b->cap_n = (int)n; b->cap_c1 = (uint16_t)w1; b->cap_c2 = (uint16_t)w2; b->cap_slot = (uint32_t)(t0 > 0 ? t0 : 0);
    b->remap = 1; arek_bus_frame_map(b); b->remap = 0;         /* the first frame's map again, the Copper from here */
    H_COP_DONE = 0; H_COP_IDX = 0;                             /* its INTREQ writes: the ones still to come */
}
static void host_display_init(void) {
    ard_reset();                                       /* 1.0.43: no register, pointer or sprite of an earlier run */
    for (int i = 0x40; i < 0xe0; i++) { uint32_t off = 2u * i;
        if ((off >= 0x080 && off <= 0x086) || (off >= 0x08e && off <= 0x094) || (off >= 0x0e0 && off <= 0x10a) || (off >= 0x120 && off <= 0x1be)) ard_write(off, CREG[i]); }
    ard_frame_start(); ARD_NEXT = (int)(h_now() / HOST_HPOS); ARD_LAST = H_LINES - 1;
    for (int k = 0; k < 8; k++) { ard_sprite_line(&ARD_SPR[k], ARD_NEXT); ard_sprite_line(&ARD_SPRI[k], ARD_NEXT); }   /* 1.13.6: the first line's own update (made on the line before since) */
    if (H_COPST_ON) ard_copper_state(H_COPST_PC, H_COPST_N, H_COPST_W1, H_COPST_W2, (long)ARD_NEXT * ARD_CCKS);   /* 1.11.1 */
}

/* 1.5.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G6): the floating bus. A read of an address no memory answers
 * (recomp --oob bus) gives what vAmiga gives (MEM.UNMAPPING_TYPE FLOATING, its default): Memory::dataBus, the word the
 * last bus cycle moved - the CPU's (a prefetch, an operand read or write) or Agnus's (a bitplane, sprite, Copper, audio
 * or disk word). The access does not wait for a free slot (vAmiga does not ask Agnus for the bus) and takes 2 colour
 * clocks. The word: the last DMA transfer in the slots after the CPU's previous bus cycle and before the read's own
 * slot (whether that slot counts the measurement does not tell: both gave the same 768 words), else that cycle's - a
 * prefetch read the word at pc + 2 + 2 * (the instruction's program-stream reads so far), a data cycle moved the word
 * bus_value_hook kept. A bitplane word comes from the display
 * model (its pointers at the fetch of that line; the Copper's writes on the current line before the slot are not seen),
 * the others from the bus map (ArekBus.dma_at). A blitter's slot is not known: the word before it is taken and the read
 * counted (H_OOB_GUESS). Measured: a synthetic disk reads $200000 in 768 places of a frame with 4 bitplanes, a sprite,
 * an audio channel and the Copper (tests/test_host_oob.py) - every word equal to vAmiga's. */
static uint32_t H_DBUS = 0;              /* the last word a CPU data cycle moved */
static long H_OOB_N = 0, H_OOB_GUESS = 0;
void bus_value_hook(uint32_t v) { H_DBUS = v & 0xffffu; }
static int h_oob_dma(ArekBus *b, long s, uint32_t *w) {   /* the word DMA moved in slot s: 1 a word, 0 none, -1 not known */
    uint8_t o = b->own[s];
    if (o >= AREK_BUS_BITPLANE && o < AREK_BUS_BITPLANE + 6) {
        int H = b->hpos, v = (int)(s / H), k = o - AREK_BUS_BITPLANE, n = 0;
        for (long q = (long)v * H; q <= s; q++) if (b->own[q] == o) n++;
        uint32_t pt;
        if (v == ARD_FPT_V) pt = ARD_FPT[k];
        else if (v >= ARD_NEXT) pt = ARD_BPL[k];
        else return -1;
        *w = rd16_raw((pt + 2u * (uint32_t)(n - 1)) & b->chipmask) & 0xffffu; return 1;
    }
    if (o == AREK_BUS_COPPER || (o >= AREK_BUS_SPRITE && o < AREK_BUS_SPRITE + 8) || (o >= AREK_BUS_AUDIO && o < AREK_BUS_AUDIO + 4) || o == 3) {
        uint32_t at = b->dma_at ? b->dma_at[s] : AREK_BUS_AT_NONE;
        if (at == AREK_BUS_AT_NONE) return o == AREK_BUS_COPPER ? 0 : -1;
        *w = (at & AREK_BUS_AT_VAL) ? (at & 0xffffu) : (rd16_raw(at & b->chipmask) & 0xffffu); return 1;
    }
    if (o == AREK_BUS_BLITTER) return -1;
    return 0;                                            /* free, refresh, the CPU, the Copper's blocked clock */
}
/* the word on the bus before an access of the CPU: the last DMA transfer in the slots after the CPU's previous bus cycle
 * up to `rs`, else that cycle's word (a prefetch: pc + 2 + 2 * np; a data cycle: H_DBUS) */
static uint32_t h_bus_word(ArekBus *b, long rs, long prev, int pk, int np) {
    { long cap = (long)b->maxlines * b->hpos; if (rs >= cap) rs = cap - 1; }
    { double ta = H_PAULA.frame_base + (double)rs + 1; arek_paula_run(&H_PAULA, ta); }
    { int ln = (int)(rs / HOST_HPOS); if (ln > ARD_NEXT) ard_until(ln); }
    long lo = prev >= 0 && prev < rs ? prev : rs - 16;   /* no earlier cycle in this frame: 16 slots back */
    if (lo < -1) lo = -1;
    static int dbg = -1; if (dbg < 0) dbg = getenv("HOST_OOB_DEBUG") ? atoi(getenv("HOST_OOB_DEBUG")) : 0;   /* 1.7.1: the slots the word was looked for in */
    if (dbg) fprintf(stderr, "oob frame %ld read slot %ld (line %ld h %ld) prev %ld kind %d np %d:", H_FRAME0 + H_FRAME, rs, rs / b->hpos, rs % b->hpos, prev, pk, np);
    if (dbg > 1) { fprintf(stderr, " [around"); for (long s = rs - 6; s <= rs + 4; s++) { uint32_t w = 0; int r = h_oob_dma(b, s, &w); fprintf(stderr, " %ld:%d%s%04x", s % b->hpos, b->own[s], r > 0 ? "=" : r < 0 ? "?" : "-", w); }
                   fprintf(stderr, " fpt_v %d next %d bpl", ARD_FPT_V, ARD_NEXT); for (int k = 0; k < 6; k++) fprintf(stderr, " %06x/%06x", ARD_FPT[k], ARD_BPL[k]); fprintf(stderr, "]"); }
    for (long s = rs; s > lo; s--) {
        uint32_t w = 0; int r = h_oob_dma(b, s, &w);
        if (dbg) fprintf(stderr, " %ld:%d%s%04x", s % b->hpos, b->own[s], r > 0 ? "=" : r < 0 ? "?" : "-", r > 0 ? w : 0);
        if (r > 0) { H_DBUS = w; if (dbg) fprintf(stderr, "\n"); return w; }
        if (r < 0) H_OOB_GUESS++;
    }
    if (dbg) fprintf(stderr, " -> %s\n", prev >= 0 && pk == AREK_BUS_K_DATA ? "data word" : "prefetch");
    if (prev >= 0 && pk == AREK_BUS_K_DATA) return H_DBUS;
    H_DBUS = rd16_raw(H_OOB_PC + 2u + 2u * (uint32_t)np) & 0xffffu;   /* the prefetched word */
    return H_DBUS;
}
static inline int h_bus_np(const ArekBus *b) { return b->pat_on ? b->pat_np : (b->in_l > 0 ? (int)b->in_l - 1 : 0); }   /* without the patterns: the instruction's words before it */
#if OOB_FLOAT
uint32_t oob_read_hook(uint32_t a) {
    (void)a;
    ArekBus *b = arek_glue_bus();
    H_OOB_N++;
    if (!AREK_GLUE.ready || b->last_slot < 0) return H_DBUS;
    double t0 = b->last_t0; long prev = b->prev_slot; int pk = b->prev_kind, np = h_bus_np(b);
    arek_glue_set_time(arek_bus_undo_last(b)); if (!b->pat_on && b->in_da) b->in_da--;   /* no slot, no wait: 2 colour clocks */
    { double tc = ceil(t0); arek_glue_slow(tc + 2 - t0); }
    arek_bus_pat_oob(b);                                  /* 1.7.2: the instruction's other data cycles there take none either */
    /* 1.7.1 (ABTA KIT-GAP G13): the read's own slot counts - Moira reads one colour clock into the bus cycle (sync(2),
     * access), Agnus has run that slot's DMA by then. Tower Assault V31, frame 8915: the prefetch in slot 108, the read
     * at 110 gives BPL5's word fetched in 110 ($199E), the host took 109's (BPL3, $0000). tests/test_host_oob.py's 768
     * reads give the same words either way. */
    return h_bus_word(b, (long)ceil(t0) + b->slotoff, prev, pk, np);
}
/* 1.7.2 (ABTA KIT-GAP G15): a write no memory takes - vAmiga's poke to MemSrc::NONE only puts the word on the bus (the
 * translation's BUS_VALUE did); it asks Agnus for no slot. The host took one and waited for a free one: Tower Assault
 * V33, frame 9158 - clr.b (a1) with A1 = $8078D0A7 (read and write unmapped) 8 colour clocks instead of 6, every such
 * clear 2 more, the next read of $2A25xx 36 later and another word. */
void oob_write_hook(uint32_t a) {
    (void)a;
    ArekBus *b = arek_glue_bus();
    if (!AREK_GLUE.ready || b->last_slot < 0) return;
    double t0 = b->last_t0;
    arek_glue_set_time(arek_bus_undo_last(b)); if (!b->pat_on && b->in_da) b->in_da--;   /* no slot, no wait: 2 colour clocks */
    { double tc = ceil(t0); arek_glue_slow(tc + 2 - t0); }
    arek_bus_pat_oob(b);                                  /* clr.b (a1): the translation's call took the read's cycle, the write is the pattern's rest */
}
#endif
/* 1.7.3 (ABTA KIT-GAP G16): the CPU writes a word the Copper fetches later in this frame - vAmiga's Copper reads its
 * list as it stands then; the host's map had been worked out from the list at the frame's start. Before the write: the
 * word as it was and the write's slot to the bus model; after it: the frame worked out again from there on (Tower
 * Assault V29, frame 9489: the split's WAIT rewritten from line 83 to 81, the Copper's MOVEs two lines late in the host,
 * the CPU 8 colour clocks behind by line 85 and 44 by line 197) */
/* 1.10.1 (Shadow of the Beast III, KIT-GAP G2): the runtime calls chip_write_hook before every byte it stores in chip RAM
 * and chip_wrote_hook behind a CPU write. One write is one word: the word and what it held are kept at the first byte,
 * and behind the write the bus model hears of it only when the word has changed (a list rebuilt with the values it had
 * asks for nothing). A word left over from a store without the second call (a blit worked out at once) is settled at
 * the next write. */
static uint32_t H_COPW_W = 0xffffffffu, H_COPW_T = 0; static uint16_t H_COPW_OLD = 0;
static void h_copw_settle(void) {
    if (H_COPW_W == 0xffffffffu) return;
    uint32_t w = H_COPW_W; H_COPW_W = 0xffffffffu;
    if ((uint16_t)rd16_raw(w) == H_COPW_OLD) return;
    ArekBus *b = arek_glue_bus();
    if (arek_bus_ram_write(b, w, H_COPW_T, H_COPW_OLD)) arek_bus_remap(b, H_COPW_T);
}
void chip_write_hook(uint32_t a) {
    ArekBus *b = arek_glue_bus();
    if (!AREK_GLUE.ready || a < b->cop_lo || a >= b->cop_hi) return;
    if (H_BLQ_LOG) return;                              /* 1.10.1: a blit being worked out - its words come at their slots (h_blit_wr) */
    uint32_t w = a & ~1u;
    if (H_COPW_W == w) return;                          /* the word's second byte */
    h_copw_settle();
    H_COPW_W = w; H_COPW_OLD = (uint16_t)rd16_raw(w);
    H_COPW_T = (uint32_t)(b->last_slot >= 0 ? b->last_slot : (long)h_now());
}
void chip_wrote_hook(void) { h_copw_settle(); }
/* 1.5.2 (Alien Breed: Tower Assault, ABTA KIT-GAP G7): a read of a write-only custom register (all but $002-$01E and
 * $07C) writes the word on the bus into it and gives that word - vAmiga's peekCustomFaulty16 (from UAE): `tst.w
 * COPJMP1` restarts the Copper. The read waited for its slot as any custom access; DMA in the slots it waited counts. */
static int h_faulty_read(uint32_t off, uint32_t *v) {
    if ((off >= 0x002 && off <= 0x01e) || off == 0x07c) return 0;
    ArekBus *b = arek_glue_bus();
    uint32_t w = (!AREK_GLUE.ready || b->last_slot < 0) ? H_DBUS : h_bus_word(b, b->last_slot - 1, b->prev_slot, b->prev_kind, h_bus_np(b));
    hw_write(off, w);
    *v = w; return 1;
}

/* 1.10.0: the blitter's D words in time (see H_BLQ_MAX above) */
#ifdef AREK_BLIT_HOOK
void blit_wr_hook(uint32_t a, uint16_t v) {
    if (!H_BLQ_LOG || H_BLQ_N >= H_BLQ_MAX) return;
    a &= 0xfffffeu;
    if (a + 1 >= MEMSZ) { H_BLQ_A[H_BLQ_N++] = H_BLQ_NONE; return; }
    H_BLQ_A[H_BLQ_N] = a; H_BLQ_O[H_BLQ_N] = (uint16_t)((MEM[a] << 8) | MEM[a + 1]); H_BLQ_V[H_BLQ_N] = v; H_BLQ_N++;
}
void blit_end_hook(void) {
    if (!H_BLQ_LOG) return;
    H_BLQ_LOG = 0; H_BLQ_I = 0;
    for (int i = H_BLQ_N - 1; i >= 0; i--) if (H_BLQ_A[i] != H_BLQ_NONE) { MEM[H_BLQ_A[i]] = (uint8_t)(H_BLQ_O[i] >> 8); MEM[H_BLQ_A[i] + 1] = (uint8_t)H_BLQ_O[i]; }
    if (H_BLQ_N) { H_BLQ_BLITS++; H_BLQ_WORDS += H_BLQ_N; }
}
#endif
/* slot: where the blitter writes the word (1.10.1: a word of the Copper's list reaches the bus model with that slot, as a
 * CPU write does - chip_write_hook) */
static void h_blit_store(int i, uint32_t slot) {
    uint32_t a = H_BLQ_A[i];
    if (a == H_BLQ_NONE) return;
    ArekBus *b = arek_glue_bus(); int list = a >= b->cop_lo && a < b->cop_hi; uint16_t old = (uint16_t)((MEM[a] << 8) | MEM[a + 1]);
    MEM[a] = (uint8_t)(H_BLQ_V[i] >> 8); MEM[a + 1] = (uint8_t)H_BLQ_V[i];
    if (list && old != H_BLQ_V[i] && arek_bus_ram_write(b, a, slot, old)) arek_bus_remap(b, slot);
}
static void h_blit_flush(void) {
    uint32_t now = (uint32_t)(arek_glue_bus()->last_slot >= 0 ? arek_glue_bus()->last_slot : (long)h_now());
    H_BLQ_FLUSHED += H_BLQ_N - H_BLQ_I; while (H_BLQ_I < H_BLQ_N) h_blit_store(H_BLQ_I++, now); H_BLQ_N = H_BLQ_I = 0;
}
static void h_blit_wr(ArekBus *b, uint32_t slot, int last) {
    (void)b;
    if (last) { if (H_BLQ_I < H_BLQ_N) h_blit_flush(); H_BLQ_N = H_BLQ_I = 0; return; }
    if (H_BLQ_I >= H_BLQ_N) return;
    { int ln = (int)(slot / HOST_HPOS); uint32_t a = H_BLQ_A[H_BLQ_I];
      if (ln > ARD_NEXT) ard_until(ln);                    /* the lines the beam has passed keep the picture they had */
      if (a != H_BLQ_NONE && ln < H_LINES) ard_wrote(a, (uint16_t)((MEM[a] << 8) | MEM[a + 1]), ln, (int)(slot % HOST_HPOS)); }   /* and the line it is in the words fetched before */
    h_blit_store(H_BLQ_I++, slot);
}
static void h_blit_irq(ArekBus *b, uint32_t slot) { (void)b; H_BLIT_IRQ_T = H_PAULA.frame_base + (double)slot + 1.0; }
/* BLTSIZE: what an unfinished blit has left goes to memory, the new blit's words are kept back when the model times it */
static void h_blit_begin(void) {
    if (H_BLIT_NOW < 0) H_BLIT_NOW = getenv("HOST_BLIT_NOW") ? atoi(getenv("HOST_BLIT_NOW")) : 0;
    h_blit_flush();
    H_BLQ_LOG = !H_BLIT_NOW && H_CIA_SYNC && AREK_GLUE.ready && !(CREG[0x042 >> 1] & 1);
}

/* the runtime's hooks: custom registers it does not model, every register write, the CIAs */
#ifdef HOST_FLOPPY                       /* 1.0.53: drive DF0 and the disk controller, for a game that reads the disk with its own loader */
#include "arek_host_disk.h"
#include "arek_host_floppy.h"
#endif
static void h_premap_next(int off, uint16_t v); static int H_NEXTMAP;
/* 1.13.4 (Shadow of the Beast III, KIT-GAP G9): ADKCON's state - bit 15 of a write sets or clears, ADKCONR ($010) reads it
 * back. The runtime kept the word written and read the cell $010; the game's loader saves ADKCONR and puts it back
 * (its copy in RAM: $1500 in the original, $0000 here). From the state's $09E. */
static uint16_t H_ADKCON = 0;
int hw_read_hook(uint32_t off, uint32_t *v) {
    double t = h_now(); long tt = (long)t; int vp = (int)(tt / HOST_HPOS), hp = (int)(tt % HOST_HPOS), lof = H_LOF;
    /* 1.0.40: the frame rolls at an instruction boundary; a read made past the frame's end inside the instruction is
     * already in the next field - line 0 on, not a line 313 (whose low byte $39 a wait for line $39 took for its line) */
    /* 1.0.55, with the timing model: the position is the one of the access's own slot (not of the time behind it) and
     * Agnus reports it five colour clocks ahead; in the first two of a line still with the old line number (vAmiga's
     * peekVHPOSR / peekVPOSR). SWIV's level 6 handler adds VHPOSR to its random seed: every entry at the original's
     * colour clock, the value 4 too low, another branch nine frames later */
    if (H_CIA_SYNC) { ArekBus *bb = arek_glue_bus(); long sl = bb->last_slot >= 0 ? bb->last_slot : tt - 2 + bb->slotoff; if (sl < 0) sl = 0;
        vp = (int)(sl / HOST_HPOS); hp = (int)(sl % HOST_HPOS); }
    if (vp >= H_LINES) { vp -= H_LINES; if (ARD_R[0x100 >> 1] & 0x0004) lof ^= 1; else if (!H_LINES_FORCED && H_LOF_LONG) lof = 1; }
    if (H_CIA_SYNC) { int v0 = vp; hp += 5; if (hp >= HOST_HPOS) { hp -= HOST_HPOS; vp++; } if (vp >= H_LINES) vp = 0; if (hp <= 1) vp = v0; }
    switch (off) {
    case 0x004: *v = (lof << 15) | ((vp >> 8) & 1); return 1;                   /* VPOSR (OCS PAL Agnus id 0) */
    case 0x006: *v = ((vp & 0xff) << 8) | (hp & 0xff); return 1;                 /* VHPOSR */
#ifdef HOST_FLOPPY
    case 0x01e: hfl_run(h_acc_abs()); *v = H_INTREQ; return 1;                      /* INTREQR: a loader polls DSKBLK here */
    case 0x01a: *v = hfl_dskbytr(); return 1;                                    /* DSKBYTR */
#else
    case 0x01e: *v = H_INTREQ; return 1;                                         /* INTREQR */
#endif
    case 0x010: *v = H_ADKCON; return 1;                                         /* 1.13.4: ADKCONR (a translation older than 1.13.4 asks here) */
    case 0x00a: *v = H_JOY0; return 1;
    case 0x00c: *v = H_JOY1; return 1;
    case 0x016: *v = H_POTGOR; return 1;
    }
    return h_faulty_read(off, v);                       /* 1.5.2: a write-only register */
}
static struct { uint16_t off, v; } H_LATE[32]; static int H_LATE_N;   /* 1.0.63: display registers written behind the frame's end */
void hw_write_hook(uint32_t off, uint32_t v) {
    if (off == 0x09e) { if (v & 0x8000) H_ADKCON |= (uint16_t)(v & 0x7fff); else H_ADKCON &= (uint16_t)~v; }   /* 1.13.4 */
#ifdef HOST_FLOPPY
    hfl_reg_write(off, (uint16_t)v);
#endif
    arek_bus_cpu_write(arek_glue_bus(), off);                     /* the CPU's write is the later one (G50) */
    { ArekBus *bb = arek_glue_bus(); bb->journal_on = H_CIA_SYNC;
      { static int now_ = -1; if (now_ < 0) now_ = getenv("HOST_REMAP_NOW") ? atoi(getenv("HOST_REMAP_NOW")) : 0; bb->lazy = !now_; }   /* 1.13.3: the map kept back until it is looked at (HOST_REMAP_NOW=1: at every write, as until 1.13.2) */
      /* 1.5.2 (ABTA KIT-GAP G7): the register takes effect where vAmiga's recordRegisterChange puts it - the write's slot
       * + 2 colour clocks for DMACON, + 4 for DIWSTRT / DIWSTOP / DDFSTRT / DDFSTOP / BPLCON0 (OCS Agnus); it took effect
       * one clock behind the slot: Tower Assault's `move.w #$8380,DMACON` at h 52 let the waiting Copper fetch at 60 (then
       * overwritten as the past) instead of 61, and the CPU's next access was not delayed (10 colour clocks, vAmiga 11).
       * COPJMP1 / COPJMP2 by the CPU: from the clock behind the CPU's slot the Copper asks for the bus (vAmiga COP_REQ_DMA
       * scheduled in the access: a free even clock, the fetch two clocks later - the bus map's state 6); it fetched at once */
      uint32_t at = (uint32_t)h_now(), now = at; int dly = off == 0x096 ? 2 : (off >= 0x08e && off <= 0x094) || off == 0x100 ? 4 : off == 0x088 || off == 0x08a ? 1 : -1;
      if (H_CIA_SYNC && dly >= 0 && bb->last_slot >= 0) { now = (uint32_t)bb->last_slot; at = now + (uint32_t)dly; }   /* the past ends with the write's own slot */
      if ((arek_bus_cpu_reg_at(bb, off, (uint16_t)v, now, at) || (off >= 0x080 && off <= 0x086)) && H_NEXTMAP) h_premap_next((int)off, (uint16_t)v); }   /* 1.0.56: the re-map cleared the next frame's first lines behind the end; 1.7.5: COPxLC - the next frame's Copper starts there */   /* 1.0.52: DMA registers written in the middle of a frame (with the timing model) */
    if ((off >= 0x080 && off <= 0x086) || (off >= 0x08e && off <= 0x094) || (off >= 0x0e0 && off <= 0x10a) ||
        (off >= 0x120 && off <= 0x1be)) {
        ard_until((int)(h_now() / HOST_HPOS));
        /* 1.0.63: a write behind the frame's end (the instruction began before it) is the next frame's - the display's
         * Copper latches COP1LC when the frame starts, and took a list flipped in clock 15 a frame early (SWIV, landscape 4) */
        if (H_CIA_SYNC && h_now() >= (double)H_LINES * HOST_HPOS && H_LATE_N < (int)(sizeof H_LATE / sizeof H_LATE[0])) { H_LATE[H_LATE_N].off = (uint16_t)off; H_LATE[H_LATE_N].v = (uint16_t)v; H_LATE_N++; }
        else { ARD_WR_V = (int)(h_now() / HOST_HPOS); ARD_WR_C = (int)((long)h_now() % HOST_HPOS); ard_write(off, (uint16_t)v); ARD_WR_V = -1; }   /* 1.13.6: the line and the cycle of the write (a sprite's VSTART / VSTOP are compared at it) */
    }
    if ((off == 0x088 || off == 0x08a) && !(H_CIA_SYNC && h_now() >= (double)H_LINES * HOST_HPOS)) {   /* 1.7.5: COPJMP1 / COPJMP2 by the CPU (arek_display.h ard_copjmp) */
        ard_until((int)(h_now() / HOST_HPOS));
        { ArekBus *bb = arek_glue_bus(); long sl = H_CIA_SYNC && bb->last_slot >= 0 ? bb->last_slot : (long)h_now();
          ard_copjmp((int)((off - 0x088) >> 1), (sl / HOST_HPOS) * ARD_CCKS + sl % HOST_HPOS + 1); } }   /* the renderer counts ARD_CCKS a line */
    if (off == 0x02a) H_LOF = (v >> 15) & 1;                   /* 1.5.3: VPOSW's LOF bit - the field's length from the next frame on (vAmiga: at once) */
    if (off == 0x02e) { ard_until((int)(h_now() / HOST_HPOS)); ARD_CDANG = (int)((v >> 1) & 1); arek_glue_bus()->cdang = ARD_CDANG; }   /* 1.0.47: COPCON */
    if (off == 0x096) ard_until((int)(h_now() / HOST_HPOS));   /* the lines before a DMACON write see the old value (the runtime applies it) */
    if (off == 0x058) h_blit_flush();                         /* 1.13.0: what an unfinished blit has left is in memory before a hook looks at the new one (the scene recorder takes the word under an object there) */
    if (h_wr_cb) h_wr_cb(off, v);
    if (off == 0x09a || off == 0x09c) { h_irq_mark(); H_EVT_T = h_abs(); }
    if (off == 0x09a && (v & 0x8000)) { uint16_t up = (uint16_t)(v & 0x7fff & ~CREG[0x09a >> 1]); for (int k = 0; k < 15; k++) if (up & (1u << k)) H_ENA_T[k] = h_abs(); }   /* 1.10.0 */
    if (off == 0x09c) {
        if (v & 0x0780) arek_paula_run(&H_PAULA, h_abs());      /* 1.0.43: Paula up to the write first - a request it raises inside this instruction is older than the write that clears it (it survived the acknowledge) */
        if (v & 0x8000) H_INTREQ |= v & 0x7fff; else H_INTREQ &= ~(v & 0x7fff);
        h_cia_raise(0); h_cia_raise(1); }                       /* 1.0.69 (Turrican II KIT-GAP 38): PORTS / EXTER follow the CIAs' interrupt lines - a bit cleared while its CIA still asks (ICR not read) is set again at once, as Paula has it */
    if (off == 0x058) { H_BLIT_PEND = 1; h_blit_begin(); }                                             /* 1.0.5: BLTSIZE by the CPU - INTREQ BLIT when the bus model's blit ends */
    if (off == 0x034) { for (int k = 8; k <= 14; k += 2) if (v & (1u << (k + 1))) H_POTGOR = (uint16_t)((H_POTGOR & ~(1u << k)) | (v & (1u << k))); }   /* POTGO: an output pin reads back (G40) */
    if ((off >= 0x0a0 && off < 0x0e0) || (off == 0x096 && (v & 0x000f)) || (off == 0x09c && (v & 0x0780))) arek_paula_write(&H_PAULA, h_acc_abs() + (H_CIA_SYNC ? (off == 0x096 ? 2 : off == 0x09c ? 1 : 0) : 0), off, (uint16_t)v);   /* 1.0.56: at the write's slot (with the timing model); 1.0.60: the chip takes DMACON two colour clocks later and INTREQ one (vAmiga recordRegisterChange) - a channel switched on at slot 225 starts in the next line */
}
/* the E clock (10 CPU clocks = 5 CCK): a CIA access waits for its phase.
 * 1.0.51 (SWIV KIT-GAPS 7), with -DHOST_IPL_MODEL=1 (or HOST_CIA_SYNC=1 in the environment): vAmiga's rule
 * (Agnus::syncWithEClock, OCS) - at the access the CPU waits until E clock position 2, and takes the position of the
 * next E cycle when that one is less than 6 clocks away: 6 to 15 clocks, then the bus cycle. The position at a frame's
 * start is (2 * frame) mod 10 (142 102 CPU clocks a frame). The access is placed where the 68000 makes it: the model
 * performs an instruction's prefetches first, the 68000 reads its operand BEFORE the last prefetch (4 clocks earlier);
 * the write of a read-modify-write instruction (bclr, addq to memory) comes after that prefetch. Measured on SWIV's
 * VBL handler against vAmiga: bclr #6,$BFEE01 20 colour clocks (the old rule: 17), move.b $BFED01,d0 12 (10).
 * Without the switch: the rule fitted on three instructions (H_CIA_A + ((H_CIA_B - phase) mod 10) clocks). */
static long H_CIA_RD_N = -1, H_CIA_UNDO_N = -1;
/* 1.0.70 (Turrican II KIT-GAP 37), with the model: the counter a READ sees. The model counts from the write that starts a
 * timer, the emulator's 8520 two E cycles later, so a running counter reads two higher than the model's - and it never
 * reads 0: in the cycle it would, the latch is there already and stays two cycles (latch 20: ... 2 1 20 20 19 ...). A
 * timer just started or loaded shows its latch until it counts. Measured against the emulator: 176 reads of timer A
 * (continuous with and without FORCE LOAD, one-shot, stopped, beside ICR reads) - 57 were equal, now all; a game that
 * reads the low byte of a free-running timer as a random number (Turrican II's shake) got another one. */
static uint16_t h_cia_seen(const HCiaTimer *t) {
    if (!H_CIA_SYNC || !(t->cr & 1)) return t->cnt;
    uint32_t x = (uint32_t)t->cnt + 2, l = t->latch;
    if (x <= l) return (uint16_t)x;
    if (x == l + 1 || t->fresh || l < 2) return t->latch;
    return (uint16_t)(x - l - 1);
}
static void h_cia_wait2(int write) {
    if (H_CIA_SYNC) {
        int rmw = write && H_CIA_RD_N == H_TICKS;                              /* this instruction read a CIA before: its write comes last */
        if (!write) H_CIA_RD_N = H_TICKS;
        ArekBus *bb = arek_glue_bus(); int redo = !rmw && H_CIA_UNDO_N != H_TICKS && !bb->in_defer && !bb->pat_on;   /* 1.0.53: with the table's order the last prefetch has not been made yet */
        arek_glue_set_time(arek_bus_undo_last(bb)); if (bb->in_da) bb->in_da--;   /* the runtime counted this access as one on the chip bus (bus_access_hook): it is not */
        if (redo) { H_CIA_UNDO_N = H_TICKS; arek_glue_set_time(arek_bus_undo_last(bb)); }   /* the last prefetch comes after this access */
        long clk = (long)floor(2.0 * h_now()) + 2;                             /* the sync is worked out 2 clocks into the bus cycle */
        /* 1.5.3 (ABTA G8): the phase on the absolute axis, where every frame adds its own length (a short frame 141 648 CPU
         * clocks, 8 mod 10) - 2 x frame + clk took every frame as long: equal for long frames, 4 off a short one */
        long long ca = (long long)floor(2.0 * (h_abs() + H_EOFF)) + 2;
        int e = (int)((ca % 10 + 10) % 10), d = ((2 - e) % 10 + 10) % 10; if (d < 6) d += 10; (void)clk;
        if (H_CIA_LOG) fprintf(H_CIA_LOG, "%06x %.1f %d %d\n", H_PC, h_abs(), e, d + 4);
        arek_glue_slow((d + 4) * 0.5);
        if (redo) arek_glue_set_time(arek_bus_access(bb, arek_glue_time()));
        return;
    }
    if (H_CIA_A < 0) { arek_glue_slow(7); return; }
    int ph = (int)h_ephase(); int clk = H_CIA_A + ((H_CIA_B - ph) % 10 + 10) % 10;
    if (H_CIA_LOG) fprintf(H_CIA_LOG, "%06x %.1f %d %d\n", H_PC, h_abs(), ph, clk);
    arek_glue_slow(clk * 0.5);
}
static void h_cia_wait(void) { h_cia_wait2(0); }
/* a register of CIA i: what a read gives (a = the address, for the unknown count) and what a write does - 1.7.5: by CIA
 * and register, the byte and word hooks below decode the address as vAmiga does */
static uint8_t h_cia_peek(int i, int reg, uint32_t a) {
    if (i == 0) hkb_run(h_abs());
    if (reg >= 4 && reg <= 7) { h_cia_run(i, (reg - 4) >> 1); h_cia_due(); uint16_t c = h_cia_seen(&H_CIA[i].t[(reg - 4) >> 1]); return (uint8_t)((reg & 1) ? c >> 8 : c); }
    if (reg == 13) { h_cia_run(i, 0); h_cia_run(i, 1); h_cia_due(); uint8_t *icr = h_cia_icr(i), r = (uint8_t)(*icr | ((*icr & H_CIA[i].mask) ? 0x80 : 0)); *icr = 0; return r; }
    if (reg == 14 || reg == 15) { int k = reg - 14; h_cia_run(i, k); h_cia_due(); return H_CIA[i].t[k].cr; }
    if (reg >= 8 && reg <= 10) { uint8_t v; if (h_tod_peek(i, reg, &v)) return v; }
#ifdef HOST_FLOPPY
    if (i == 0 && reg == 0) { hfl_run(h_abs()); return (uint8_t)((H_CIAA_PRA & 0xc3) | (hfl_pra() & 0x3c)); }   /* /CHNG /WPRO /TK0 /RDY from the drive */
    if (i == 1 && reg == 1) return HFL.prb;
#else
    if (i == 0 && reg == 0) return H_CIAA_PRA;
#endif
    if (i == 0 && reg == 12) return H_CIAA_SDR;
    H_IO_UNKNOWN++; H_IO_LAST = a; return 0xff;
}
static void h_cia_poke(int i, int reg, uint8_t v) {
#ifdef HOST_FLOPPY
    /* CIA-B PRB: motor, select, side, direction, step. 1.7.5 (ABTA, the game's first read a byte late): vAmiga writes the
     * CIA at the E clock's sync point (Agnus::syncWithEClock ran the events up to it), the host's time is one colour clock
     * further at the end of the access - a drive selected with its motor in the colour clock of a byte missed that byte's
     * turn of the disk, and every word of the read came 56 colour clocks late (another line with three disk slots) */
    if (i == 1 && reg == 1) { double ta = H_CIA_SYNC ? h_abs() - 1.0 : h_abs(); hfl_run(ta); hfl_prb(HFL.prb, v, ta); }
#endif
    if (reg >= 4 && reg <= 7) {                         /* the latch; the high byte loads a stopped timer (and starts a one-shot) */
        int k = (reg - 4) >> 1; HCiaTimer *t = &H_CIA[i].t[k]; h_cia_run(i, k);
        if (reg & 1) { t->latch = (uint16_t)((t->latch & 0xff) | (v << 8)); if (!(t->cr & 1)) { t->cnt = t->latch; if (t->cr & 8) { t->cr |= 1; t->fresh = 1; t->e0 = h_eticks() + H_CIA_START + H_CIA_SYNC; } } }   /* 1.0.55: a start that also loads counts one E cycle later (vAmiga: the load clears CountA2) */
        else t->latch = (uint16_t)((t->latch & 0xff00) | v);
    } else if (reg >= 8 && reg <= 10) h_tod_poke(i, reg, v);
    else if (reg == 13) { if (v & 0x80) H_CIA[i].mask |= v & 0x7f; else H_CIA[i].mask &= (uint8_t)~v; h_cia_raise(i); }
    else if (reg == 14 || reg == 15) {                 /* control: START (0), ONESHOT (3), FORCE LOAD (4, not stored) */
        int k = reg - 14; HCiaTimer *t = &H_CIA[i].t[k]; h_cia_run(i, k);
        if (v & 0x10) { t->cnt = t->latch; t->fresh = 1; if (H_CIA_SYNC && (t->cr & 1)) t->e0 = h_eticks() + 1; }   /* a forced load skips a count */
        if ((v & 1) && !(t->cr & 1)) { t->fresh = 1; t->e0 = h_eticks() + H_CIA_START + ((v & 0x10) ? H_CIA_SYNC : 0); }
        if (i == 0 && k == 0 && ((v ^ t->cr) & 0x40)) hkb_spline(!(v & 0x40), h_abs());   /* 1.0.65: the serial port's direction - the keyboard's handshake */
        t->cr = (uint8_t)(v & 0xef);
    }
    if (reg >= 4 && reg <= 15) h_cia_due();           /* a latch, the mask or a control register changed what is due */
    if (i == 0 && reg == 2) H_CIAA_DDRA = v;
    if (i == 0 && reg == 0 && (H_CIAA_DDRA & 2)) { H_LED_OFF = (v >> 1) & 1; H_CIAA_PRA = (uint8_t)((H_CIAA_PRA & ~2) | (v & 2)); }
    if (i == 0 && reg == 12) H_CIAA_SDR = v;           /* SDR is loaded by a write: the keyboard handshake writes $FF and reads it back (G53 - a held key repeated) */
}
/* 1.13.2 (Shadow of the Beast III, KIT-GAP G5): a read in the CIA area that selects no CIA for its byte gives the byte of
 * the CPU's instruction register (vAmiga Memory::peekCIA8 / peekCIA16, cpu.getIRD()) - the host gave $FF. The register
 * holds the running instruction's opcode until its last prefetch and the next instruction's from then on: the word at
 * h_pc0(). The game unpacks a file to $BFFFC4 on a machine without the memory it expects and reads it back with
 * `move.b -(a1),-(a2)`: $15 $21 $15 $21 ... in the original. */
static inline uint16_t h_ird(void) { return (uint16_t)rd16_raw(h_pc0()); }
uint8_t cia_read_hook(uint32_t a) {
    h_cia_wait();
#ifdef HOST_CIA_READ
    { uint8_t hv; if (HOST_CIA_READ(a, &hv)) return hv; }
#endif
    int i, reg = h_cia_reg(a, &i);
    if (reg < 0) { H_IO_UNKNOWN++; H_IO_LAST = a; return (uint8_t)((a & 1) ? h_ird() : h_ird() >> 8); }
    return h_cia_peek(i, reg, a);
}
void cia_write_hook(uint32_t a, uint8_t v) {
#ifdef HOST_CIA_WRITE
    if (HOST_CIA_WRITE(a, v)) { h_cia_wait2(1); return; }
#endif
    if (H_CIA_SYNC) h_cia_wait2(1);                     /* 1.0.52: the write lands after its wait for the E clock - a timer it starts, starts then */
    int reg = (int)((a >> 8) & 15);                    /* 1.7.5: vAmiga pokeCIA8 - CIA-A where A12 is low, CIA-B where A13 is low, either byte */
    if (!(a & 0x1000)) h_cia_poke(0, reg, v);
    if (!(a & 0x2000)) h_cia_poke(1, reg, v);
    if (!H_CIA_SYNC) h_cia_wait2(1);
}
/* 1.7.5: a word access is one access with one wait for the E clock (vAmiga peekCIA16 / pokeCIA16): CIA-B on the high byte
 * where A13 is low, CIA-A on the low byte where A12 is low, $FF for a CIA that is not selected. Tower Assault's
 * move.l $BFD802,d0 (two words: CIA-B's TOD low byte, $FF) waited twice per word as two byte reads */
uint16_t cia_read16_hook(uint32_t a) {
    h_cia_wait();
    int reg = (int)((a >> 8) & 15); unsigned sel = (a >> 12) & 3; uint8_t hi = 0xff, lo = 0xff;
#ifdef HOST_CIA_READ
    int hh = HOST_CIA_READ(a & ~1u, &hi), hl = HOST_CIA_READ(a | 1u, &lo);
#else
    int hh = 0, hl = 0;
#endif
    if (!hh && !(sel & 2)) hi = h_cia_peek(1, reg, a);
    if (!hl && !(sel & 1)) lo = h_cia_peek(0, reg, a | 1u);
    if (sel == 3 && !hh && !hl) { H_IO_UNKNOWN++; H_IO_LAST = a; return h_ird(); }   /* 1.13.2: no CIA at all - the instruction register (vAmiga peekCIA16) */
    return (uint16_t)(hi << 8 | lo);
}
void cia_write16_hook(uint32_t a, uint16_t v) {
#ifdef HOST_CIA_WRITE
    int hh = HOST_CIA_WRITE(a & ~1u, (uint8_t)(v >> 8)), hl = HOST_CIA_WRITE(a | 1u, (uint8_t)v);
#else
    int hh = 0, hl = 0;
#endif
    h_cia_wait2(1);
    int reg = (int)((a >> 8) & 15);
    if (!hl && !(a & 0x1000)) h_cia_poke(0, reg, (uint8_t)v);
    if (!hh && !(a & 0x2000)) h_cia_poke(1, reg, (uint8_t)(v >> 8));
}

/* the next frame's map behind the end of the current one, so an instruction crossing the frame end sees the refresh
 * and the copper of line 0 (measured: a cmpi on 312:219 takes 18 CCK in the original, 11 without this) */
static uint8_t OWN_NEXT[HOST_MAXLINES * HOST_HPOS];
/* 1.7.5 (ABTA, the game's start on line 310: COP1LC, then DMACON $83D0): the write that asks for the map again is not
 * in the registers yet - the next frame was mapped with DMA still off, no Copper on line 0, and the instruction across
 * the frame's end took slot 0 (vAmiga: refresh and Copper up to clock 6, the CPU in 7; 7 colour clocks) */
/* 1.20.1 (Turrican II): the copy of the model is malloc'ed, not a local. ArekBus has been 445 KB since 1.13.3 (the
 * Copper's fetched and written words by address: 1.10.1, 1.13.3) and the compiler puts this function into its callers:
 * host_events and h_bus_ahead each had a 445 KB frame, and a thread has 512 KB of stack on macOS and iOS - the native
 * engine in a thread ended in the stack's guard page. Scratch, written whole before it is read: not state (AREK_KEEP) */
static void h_premap_next(int off, uint16_t v) {
    ArekBus *b = arek_glue_bus(); AREK_KEEP static ArekBus *tp = 0; static uint16_t R2[0x100];
    if (!tp && !(tp = (ArekBus *)malloc(sizeof *tp))) return;   /* no memory: the next frame's first lines stay as the frame's roll maps them */
    ArekBus *t = tp; *t = *b;
    memcpy(R2, b->regs, sizeof R2); t->regs = R2; t->own = OWN_NEXT; t->lines = H_LINES;
    t->cap_on = 0;                                        /* 1.11.1: the next frame's Copper starts at COP1LC, whatever the capture's stood at */
    if (off == 0x096) { if (v & 0x8000) R2[0x096 >> 1] |= v & 0x7fff; else R2[0x096 >> 1] &= (uint16_t)~v; }
    else if (off >= 0) R2[(off & 0x1fe) >> 1] = v;
    memcpy(t->spr_ve0, b->spr_ve_end, sizeof t->spr_ve0); /* 1.0.73: the next frame starts with the sprites' VSTOP of this one's end */
    arek_bus_frame_map(t);
    for (int k = 0; k < 2 * HOST_HPOS; k++) { uint32_t j = (uint32_t)H_LINES * HOST_HPOS + k;
        if (j >= (uint32_t)HOST_MAXLINES * HOST_HPOS) break;
        uint8_t o = b->own[j];                            /* 1.7.5: what an earlier premap put there goes (the CPU's, the disk's, audio and the blitter stay) */
        if (o == AREK_BUS_REFRESH || (o >= AREK_BUS_BITPLANE && o <= AREK_BUS_COPPER)) b->own[j] = o = 0;
        if (!o) b->own[j] = OWN_NEXT[k]; }
}
/* the events of time: the end of the frame (VERTB), the copper's INTREQ write (COPER) */
/* 1.0.56: called by the bus model at a CPU access and while it waits (for a blit that holds the bus, for lines): the
 * disk's slots up to 160 colour clocks past the slot the wait has reached, before the blitter gets there. The disk's
 * slots were only marked 160 colour clocks ahead of the instruction's start and a longer blit took them: it ended two
 * slots early for every line it crossed (SWIV in the game, loading while it draws).
 * 1.0.58: and the next frame's first lines behind the map's end, when the instruction that reaches the last two lines
 * began before them (a lea waiting for a blit from line 310 on: no Copper, no refresh behind the frame's end) */
static void h_bus_ahead(ArekBus *b, uint32_t slot) {
    if (!H_NEXTMAP && (double)slot >= (double)H_LINES * HOST_HPOS - 2 * HOST_HPOS) { h_premap_next(-1, 0); H_NEXTMAP = 1; }
#ifdef HOST_FLOPPY
    hfl_ahead(H_PAULA.frame_base + (double)slot, 160.0);
#endif
    b->ahead_to = slot + 96;
}
static void host_events(void) {
    double len = (double)H_LINES * HOST_HPOS;
    if (!H_NEXTMAP && h_now() >= len - 2 * HOST_HPOS) { h_premap_next(-1, 0); H_NEXTMAP = 1; }
#ifdef HOST_FLOPPY
    { double fe = H_PAULA.frame_base + len, ta = h_abs(); hfl_run(ta < fe ? ta : fe); if (ta < fe) hfl_ahead(ta, 160.0); }   /* the disk up to now (to the frame's end before it rolls) and its slots ahead */
#endif
    { ArekBus *bb = arek_glue_bus(); bb->ahead = h_bus_ahead; bb->ahead_to = (uint32_t)h_now() + 96; }   /* 1.0.56: and further ahead inside a long instruction */
    if (h_now() >= len) {
        /* 1.0.69 (Turrican II KIT-GAP 35): the Copper's INTREQ writes of the frame that ends, when no instruction boundary
         * fell between the write and the frame's end - the CPU stood behind a blit from line 235 into the next frame and the
         * request of line 236 was forgotten with the roll (4 interrupts served of the original's 6, the music 2 frames
         * late after every death). They are requested at their own times, so the instruction that ends the wait takes them */
        { ArekBus *cb = arek_glue_bus();
          arek_bus_settle(cb);                               /* 1.13.3: the frame that ends, as its map is in the end (the --own dump, the Copper's requests) */
          if (!H_COP_DONE && cb->cop_int >= 0) { h_irq_mark(); H_INTREQ |= 0x0010; H_COP_DONE = 1; H_EVT_T = H_PAULA.frame_base + cb->cop_int + H_COP_LAT; h_irq_mark(); }
          while (H_COP_IDX < cb->cop_irq_n) { h_irq_mark(); H_INTREQ |= cb->cop_irq[H_COP_IDX].bits; H_EVT_T = H_PAULA.frame_base + cb->cop_irq[H_COP_IDX].t + H_COP_LAT; h_irq_mark(); H_COP_IDX++; } }
        if (H_OWN_DUMP) { fwrite(&H_FRAME, sizeof H_FRAME, 1, H_OWN_DUMP); fwrite(OWN, 1, (size_t)H_LINES * HOST_HPOS, H_OWN_DUMP); }
        arek_paula_run(&H_PAULA, H_PAULA.frame_base + len - 1e-9);
        arek_paula_run(&H_VOICES, H_PAULA.frame_base + len - 1e-9);   /* 1.0.93 */
        /* 1.20.2 (Turrican II): the blitter up to the frame's end HERE, while the display is still in that frame. The bus
         * model does it at its roll (arek_bus_frame), which comes after ard_frame_start: a D word written between the
         * CPU's last bus cycle and the frame's end reached h_blit_wr with its line of the old frame (311, 312) and the
         * new frame's ARD_NEXT of 0 - ard_until drew the whole new frame at once, before the CPU did anything in it.
         * The game's grid of a level's end is drawn by blits across the frame's end: in 6 of its 201 frames (913, 935,
         * 938, 941, 952 and 955 ended so) the display had the frame drawn before the cells of beam lines 1-25 (51 of
         * 5 760 cells). The map is the one arek_bus_frame would see (the sound's slots are in it); no instruction
         * runs in between, so the words reach memory at the same point of the program as before */
        { ArekBus *cb = arek_glue_bus(); if (cb->bl.on) arek_bus_blt_advance(cb, (uint32_t)(cb->lines * cb->hpos) - 1); }
        ard_until(ARD_LINES);
        { long fr = H_FRAME0 + H_FRAME;
          if (H_SHOT_PREFIX && fr >= H_SHOT_FIRST && fr <= H_SHOT_LAST) {
              ard_to_rgb(); char pth[600]; snprintf(pth, sizeof pth, "%s_%06ld.raw", H_SHOT_PREFIX, fr);
              FILE *sf = fopen(pth, "wb"); if (sf) { fwrite(ARD_RGB, 1, sizeof ARD_RGB, sf); fclose(sf); } } }
        if (h_frame_done_cb) h_frame_done_cb();
#ifdef AREK_DISCOVER
        arek_discover_frame();                            /* 1.19.0: an unknown module's area is dumped when it has settled (the translation's runtime) */
#endif
        ard_frame_start();
        if (ARD_R[0x100 >> 1] & 0x0004) { H_LOF ^= 1; H_LINES = H_LOF ? 313 : 312; }   /* LACE (by the CPU or the Copper, G39): the fields alternate long / short */
        else if (!H_LINES_FORCED) { if (H_LOF_LONG) H_LOF = 1; H_LINES = H_LOF ? 313 : 312; }
        /* 1.5.3 (ABTA KIT-GAP G8): without LACE the field keeps its length (vAmiga Beam: `if (lofToggle) lof = !lof`) - Tower
         * Assault leaves the logo's interlace in a short field and plays on 312-line frames; up to 1.5.2 every field became
         * long again (G35, HOST_LOF_LONG=1), one line more a frame, and the VBL took another instruction of a wait loop */
        for (int i = 0; i < H_LATE_N; i++) ard_write(H_LATE[i].off, H_LATE[i].v);   /* 1.0.63: in the new frame - after the Copper took its list and the field's length was decided */
        H_LATE_N = 0;
        ARD_LAST = H_LINES - 1;
        arek_glue_frame(H_LINES);
        arek_paula_frame(&H_PAULA, H_PAULA.frame_base + len);
        h_voices_bus(); arek_paula_frame(&H_VOICES, H_PAULA.frame_base);   /* 1.0.93 */
        arek_glue_bus()->ahead_to = 0; arek_glue_frame_carry();     /* 1.0.56: an access that waited for a blit across the frame's end, after the audio slots are planned */
        { ArekBus *bb = arek_glue_bus(); if (bb->poll_carried) { H_POLL_T = H_PAULA.frame_base + bb->pat_poll; bb->poll_carried = 0; } }   /* 1.0.61: the carried cycle sampled the interrupt level in the new frame */
        H_FRAME++; H_COP_DONE = 0; H_COP_IDX = 0; H_NEXTMAP = 0;
        if (H_VBL_LAT <= 0 && H_IRQ_POLL < 0) H_INTREQ |= 0x0020; else H_VERTB_PEND = 1;
        if (h_frame_cb) h_frame_cb();
    }
    if (H_VERTB_PEND && h_now() >= H_VBL_LAT) { h_irq_mark(); H_INTREQ |= 0x0020; H_VERTB_PEND = 0; H_EVT_T = H_PAULA.frame_base + H_VBL_LAT; h_irq_mark(); }
#ifdef HOST_FLOPPY
    hfl_run(h_abs()); hfl_ahead(h_abs(), 160.0);                                 /* after a frame roll: in the new frame's map */
#endif
    arek_glue_bus()->ahead_to = (uint32_t)h_now() + 96;
    h_cia_poll();
    if (H_TOD[0].known || H_TOD[1].known) h_tod_run(h_abs());   /* 1.7.5: an alarm when its count comes */
    { double kd = hkb_due(); if (kd > -1e299 && kd <= h_abs()) hkb_run(h_abs()); }   /* 1.0.65: the keyboard's bytes reach the CIA when they are due */
    ArekBus *b = arek_glue_bus();
    arek_bus_fresh(b, h_now());                              /* 1.13.3: the Copper's interrupt times are the map's - a map kept back, when the clock has reached it */
    /* 1.0.70: with the model the request has the Copper's own time - its write lands a colour clock after its slot, as a CPU
     * write does (vAmiga: the same pokeINTREQ) - not the time of the instruction boundary that noticed it */
    if (!H_COP_DONE && b->cop_int >= 0 && h_now() >= b->cop_int) { h_irq_mark(); H_INTREQ |= 0x0010; H_COP_DONE = 1; H_EVT_T = H_PAULA.frame_base + b->cop_int + H_COP_LAT; h_irq_mark(); }
    while (H_COP_IDX < b->cop_irq_n && h_now() >= b->cop_irq[H_COP_IDX].t) { h_irq_mark(); H_INTREQ |= b->cop_irq[H_COP_IDX].bits; H_EVT_T = H_PAULA.frame_base + b->cop_irq[H_COP_IDX].t + H_COP_LAT; h_irq_mark(); H_COP_IDX++; }   /* 1.0.6: the Copper's other INTREQ bits (e.g. RBF: level 5) at their times*/
    b->blit_wr = h_blit_wr; b->blit_irq = h_blit_irq;
    if (H_BLIT_PEND) {                                           /* 1.0.5: INTREQ BLIT when the blit the CPU started ends */
        int busy = arek_bus_bbusy(b, h_now());                   /* the blitter up to now */
        if (H_BLIT_IRQ_T > -1e29) {                              /* 1.11.2: at the request's own clock */
            if (h_abs() >= H_BLIT_IRQ_T) { h_irq_mark(); H_INTREQ |= 0x0040; H_BLIT_PEND = 0; H_EVT_T = H_BLIT_IRQ_T; H_BLIT_IRQ_T = -1e30; h_irq_mark(); } }
        else if (!busy && !b->bl.on) { H_INTREQ |= 0x0040; H_BLIT_PEND = 0; }   /* line mode has no slots in the model: at once, as before */
    }
    if (!H_BLIT_PEND && H_BLQ_I < H_BLQ_N) (void)arek_bus_bbusy(b, h_now());   /* 1.10.0: BBUSY is off before the last word is out - the blitter up to now */
}

/* 1.0.43: a start is a clean start. Everything of the host the state does NOT carry goes back to its first value, so a
 * second run in the same process (the page's restart: engine_stop, engine_init, engine_run) is the first run again -
 * before, the frame count went on, the CIA timers kept their latch, mode and mask, a pending blit raised BLIT at the
 * first instruction, a stop in a short field started the next run with 312 lines. What the state carries (INTREQ,
 * CIA-A PRA / SDR / ICR, the joysticks, POTGOR, the first frame's number) is set by the caller before host_init. */
static void host_reset(void) {
    static const HCia cia0 = { { { 0xffff, 0xffff, 0, 0 }, { 0xffff, 0xffff, 0, 0 } }, 0 };
    H_LINES = 313; H_LOF = 1; H_LINES_FORCED = 0;
    H_FRAME = 0; H_COP_DONE = 0; H_COP_IDX = 0; H_BLIT_PEND = 0; H_LATE_N = 0; H_IRQ_DEPTH = 0; H_VERTB_PEND = 0; H_NEXTMAP = 0;
    H_BLQ_N = H_BLQ_I = 0; H_BLQ_LOG = 0; H_BLIT_IRQ_T = -1e30;
    H_CIA[0] = cia0; H_CIA[1] = cia0; H_CIAB_ICR = 0; H_CIAA_DDRA = 0x03; H_CIA_DUE = 0; hkb_reset(); h_tod_reset();
    H_IO_UNKNOWN = 0; H_IO_LAST = 0; H_IRQS = 0; H_PC = 0;
    RET_PC = NO_RET;
    H_JDEPTH = 0;
    H_CPU_NUM = 16; H_CPU_PREV = -1; H_CPU_CREDIT = 0;
    H_ADKCON = CREG[0x09e >> 1] & 0x7fff;                 /* 1.13.4: the state's ADKCON */
    if (getenv("HOST_FASTLOAD")) H_FASTLOAD = atoi(getenv("HOST_FASTLOAD"));   /* 1.18.0: natively, any host program - fast loading from the start */
#ifdef HOST_FLOPPY
    hfl_reset(); if (getenv("HOST_ADF0") && !AHD_IMG[0]) ahd_set_file(0, getenv("HOST_ADF0"));   /* natively: the disk of DF0 from a file */
    HFL.dmacon = CREG[0x096 >> 1]; HFL.adkcon = CREG[0x09e >> 1]; if (CREG[0x07e >> 1]) HFL.dsksync = CREG[0x07e >> 1];
    HFL.dskpt = ((uint32_t)(CREG[0x020 >> 1] & 0x1f) << 16) | (CREG[0x022 >> 1] & 0xfffeu);
#endif
    H_PEND_INIT = 0; H_EVT_T = -1e30; for (int i = 0; i < 7; i++) { H_PEND_ON[i] = 0; H_PEND_T[i] = -1e30; }
    for (int i = 0; i < 16; i++) H_ENA_T[i] = -1e30;
}

/* an interrupt at an instruction boundary: the highest enabled level above the mask; SR and PC to the stack, the
 * translated handler runs, its rte restores SR. Levels: 1 TBE DSKBLK SOFT, 2 PORTS, 3 COPER VERTB BLIT, 4 AUD0-3 (the
 * Paula model's requests: the first word after DMA on, the last word of every block), 5 RBF DSKSYNC, 6 EXTER. Only the
 * levels the host defines (HOST_Lx) are taken, the highest pending first. */
static const uint16_t H_LEVEL_MASK[7] = { 0, 0x0007, 0x0008, 0x0070, 0x0780, 0x1800, 0x2000 };
/* the entry (the stack frame, SR, the entry's time) and the exit; the handler is called directly through H_ENTER so a
 * browser build with ASYNCIFY_IGNORE_INDIRECT can sleep in a wait loop inside it (Alien Breed II, G37) */
static void h_enter_pre(M68 *m, uint32_t pc, int level) {
    uint32_t sr = sr_get(m);
    if (H_IRQ_E >= 0) { int ph = (int)h_ephase(); arek_glue_add_clocks((uint32_t)(((H_IRQ_E - ph) % 10 + 10) % 10)); }
    if (H_CIA_SYNC) {      /* 1.0.52, with the timing model: the 44 clocks as the 68000 spends them (Moira execInterrupt + jumpToVector) - 6 idle, PC low
                            * to the stack, 8 idle (the autovector), SR and PC high, the vector's two words, a prefetch, 2 idle, a prefetch.
                            * Beside the Copper's slots at a frame's start the accesses wait where the original's do (SWIV: entry slot 34, not 32) */
        ArekBus *bb = arek_glue_bus(); double tt = arek_glue_time() + 3.0;
        tt = arek_bus_access(bb, tt); tt += 4.0;
        for (int k = 0; k < 5; k++) tt = arek_bus_access(bb, tt);
        tt += 1.0; tt = arek_bus_access(bb, tt);
        arek_glue_set_time(tt);
    } else
    { ArekBus *bb = arek_glue_bus(); double tt = arek_bus_insn(bb, arek_glue_time(), H_IRQ_CYC, H_IRQ_ACC, H_IRQ_PRE);
      arek_glue_set_time(arek_bus_insn_end(bb, tt)); }
    sr_super(m);                                   /* 1.4.0 (ABTA G4): from user mode the frame goes to the supervisor stack */
    m->a[7] -= 4; wr16_raw(m->a[7], pc >> 16); wr16_raw(m->a[7] + 2, pc & 0xffff);
    m->a[7] -= 2; wr16_raw(m->a[7], sr);
    m->srhi = (m->srhi & ~0x0700u) | 0x2000u | ((uint32_t)level << 8);
    { static long dbg = -1; if (dbg < 0) dbg = getenv("HOST_IRQ_DEBUG") ? (atol(getenv("HOST_IRQ_DEBUG")) > 1 ? atol(getenv("HOST_IRQ_DEBUG")) : 12) : 0;   /* 1.7.1: HOST_IRQ_DEBUG=N, the first N (1: 12) */
      if (H_IRQS < dbg) { double t = h_now(); fprintf(stderr, "irq level %d frame %ld line %d h %.1f intreq %04x pc %06x pend_t %.1f poll_t %.1f\n", level, H_FRAME0 + H_FRAME,
                                (int)(t / HOST_HPOS), t - (double)(int)(t / HOST_HPOS) * HOST_HPOS, H_INTREQ, pc, H_PEND_T[level] - H_PAULA.frame_base, H_POLL_T - H_PAULA.frame_base); } }
    H_IRQS++; H_IRQ_DEPTH++;
}
static void h_enter_post(void) { H_IRQ_DEPTH--; }
#define H_ENTER(m, pc, level, handler) do { h_enter_pre(m, pc, level); handler(m); h_enter_post(); } while (0)
/* rte as the translation does it; HOST_ACK_HANDLER(name, bits) = a handler that only acknowledges INTREQ bits, for a
 * level the game leaves to Kickstart (otherwise its request would be taken again and again) */
static void h_rte(M68 *m) { uint32_t sp = m->a[7], sr = rd16_raw(sp); m->a[7] = sp + 6; sr_write(m, sr); }   /* 1.4.0: pop, then S */
#define HOST_ACK_HANDLER(name, bits) void name(M68 *m) { H_INTREQ &= (uint16_t)~(bits); h_rte(m); }
HOST_ACK_HANDLER(host_ack_audio, 0x0780)
/* 1.0.6: HOST_VECTOR_HANDLER(name, vec) = a handler that jumps through the game's own vector in RAM (the game changes
 * $6c / $70 / $74 at run time - an intro and a level with different handlers): call_addr() of the translation reaches
 * the handler as any other entry; the handler's rte returns here (Turrican II). -DHOST_L3=host_vec_l3 etc. */
/* 1.0.82: a vector that still points into the Kickstart ROM ($F80000-$FFFFFF: a start from the disks before the game set
 * its own - the state at the loader's entry, arek host boot) is answered as the ROM's handler would leave it for a game
 * without servers: the level's INTREQ bits acknowledged, rte - not a call of an address the translation cannot have. */
#define H_VEC_ROM(v) (((v) & 0xffffffu) >= 0xf80000u)
#define HOST_VECTOR_HANDLER(name, vec) void name(M68 *m) { uint32_t v_ = ((uint32_t)rd16_raw((uint32_t)(vec)) << 16) | rd16_raw((uint32_t)(vec) + 2); \
    if (H_VEC_ROM(v_)) { H_INTREQ &= (uint16_t)~H_LEVEL_MASK[((vec) - 0x60) >> 2]; h_rte(m); return; } \
    call_addr(m, v_); }
HOST_VECTOR_HANDLER(host_vec_l1, 0x64)
HOST_VECTOR_HANDLER(host_vec_l2, 0x68)             /* 1.0.12: CIA-A / PORTS - the keyboard (Turrican II KIT-GAPS 19) */
HOST_VECTOR_HANDLER(host_vec_l3, 0x6c)
HOST_VECTOR_HANDLER(host_vec_l4, 0x70)
HOST_VECTOR_HANDLER(host_vec_l5, 0x74)
HOST_VECTOR_HANDLER(host_vec_l6, 0x78)
/* 1.0.48 (SWIV KIT-GAPS 4), with recomp --resume: HOST_VECTOR_JUMP(name, vec) = the handler is entered by a JUMP, as the
 * 68000 enters it - no C frame waits for its rte. For a game whose handlers leave on another stack by other means than
 * their own rte: a scheduler called by jsr that ends in rts on the next task's stack, a sound handler that moves a7
 * from channel to channel. Called from C, such an rts above the routine's entry reads as a plain return, the C callers
 * return one after another and the interrupted routine goes on with a foreign stack. Entered by a jump, the frame the
 * host pushed is all there is: the handler's rte (or whatever ends it) goes on at the stacked PC through TASK_RUN.
 * -DHOST_L3=host_jmp_l3 etc. Not for a host that takes interrupts inside a C routine of its own which must go on
 * afterwards (host_spend in an extern): its frame is dropped too and the interrupted instruction runs again - the
 * routine has to remember where it was. "Inside an interrupt" (H_IN_IRQ, the trace's tick records) is kept by the
 * level: a handler entered at level n is over at the first instruction that runs below n. */
#define H_IN_IRQ (H_IRQ_DEPTH || H_JDEPTH)
#ifdef AREK_RESUME
#define HOST_VECTOR_JUMP(name, vec) void name(M68 *m) { \
    uint32_t v_ = ((uint32_t)rd16_raw((uint32_t)(vec)) << 16) | rd16_raw((uint32_t)(vec) + 2); \
    if (H_VEC_ROM(v_)) { H_INTREQ &= (uint16_t)~H_LEVEL_MASK[((vec) - 0x60) >> 2]; h_rte(m); return; } \
    if (H_JDEPTH < 8) H_JLEV[H_JDEPTH++] = (uint8_t)((m->srhi >> 8) & 7); \
    task_jump(m, v_); }
HOST_VECTOR_JUMP(host_jmp_l1, 0x64)
HOST_VECTOR_JUMP(host_jmp_l2, 0x68)
HOST_VECTOR_JUMP(host_jmp_l3, 0x6c)
HOST_VECTOR_JUMP(host_jmp_l4, 0x70)
HOST_VECTOR_JUMP(host_jmp_l5, 0x74)
HOST_VECTOR_JUMP(host_jmp_l6, 0x78)
#endif
static void h_irq_mark(void) {
    double t = H_EVT_T > -1e29 ? H_EVT_T : h_abs(); H_EVT_T = -1e30;
    if (!H_PEND_INIT) { H_PEND_INIT = 1; t = -1e30; }              /* what the state brings is on the pins already */
    uint16_t intena = CREG[0x09a >> 1], pend = (intena & 0x4000) ? (uint16_t)(intena & H_INTREQ & 0x3fff) : 0;
    for (int level = 1; level <= 6; level++) { int on = (pend & H_LEVEL_MASK[level]) != 0;
        if (on && !H_PEND_ON[level]) {
            /* 1.10.0: not before the enable of the bit that asks (or of INTEN) - the earliest of the level's bits */
            double r = 1e300; uint16_t bits = (uint16_t)(pend & H_LEVEL_MASK[level]);
            for (int k = 0; k < 14; k++) if (bits & (1u << k)) { double c = t; if (H_ENA_T[k] > c) c = H_ENA_T[k]; if (H_ENA_T[14] > c) c = H_ENA_T[14]; if (c < r) r = c; }
            H_PEND_T[level] = r; }
        H_PEND_ON[level] = (uint8_t)on; }
}
/* 1.4.0 (ABTA G4): state.txt's "@sp SSP USP" line (arek host state, from the capture's ISP / USP and A7) - both stack
 * pointers: a7 stays the active one of the state's SR, the other goes to m->osp, and S changes swap them from here on.
 * Call after the state's SR is loaded (sr_set). Without the line the host keeps one stack, as before 1.4.0. */
static inline void host_sp_state(M68 *m, const char *text) {
    const char *line = text ? strstr(text, "@sp ") : 0; unsigned ssp, usp;
    if (!line || sscanf(line, "@sp %x %x", &ssp, &usp) != 2) return;
    m->split = 1;
    if (m->srhi & 0x2000u) { m->a[7] = ssp; m->osp = usp; } else { m->a[7] = usp; m->osp = ssp; }
}
/* 1.0.53: state.txt's "@drive CYL BYTE DUE MOTOR PRB" line (arek host state, from the capture's `? df0` and events) - the
 * drive where the original's stood. After host_init. Without HOST_FLOPPY: ignored. */
static void host_drive_state(const char *line) {
#ifdef HOST_FLOPPY
    int cyl = 0, motor = 0; long off = 0; double due = 55; unsigned prb = 0xff;
    if (!line || sscanf(line, " @drive %d %ld %lf %d %x", &cyl, &off, &due, &motor, &prb) < 3) return;
    host_floppy_start(cyl, off, due);
    HFL.prb = (uint8_t)prb; HFL.side = (prb & 4) ? 0 : 1;
    if (motor) { HFL.motor = 1; HFL.sw_speed = 100.0; HFL.sw_t = h_abs(); }
#else
    (void)line;
#endif
}
/* 1.0.60: state.txt's "@audio CH ON ST IP REQ PERFIN LC PTR LEN AUDLEN PER VOL VOLLATCH DAT OUT ENHI ENLO INTREQ2 [REQ2]" lines
 * (arek host state, from a capture made with a build that has vamiga-audstate-899da5d.patch): Paula's four channels where
 * the original's stood - a channel in the middle of a sample goes on fetching in its slots. REQ / PERFIN: absolute colour
 * clocks, -1 = none; REQ2 (1.0.64, may be missing): a second request, raised in the capture's line while REQ waits for
 * its slot. After host_init. Without the lines the channels are idle until the game starts them (SWIV, a
 * capture in the desert: 34 audio slots a frame in the original, none in the host, the first difference 33 lines on). */
/* 1.5.3: state.txt's "@lof N" (arek host state, from the capture's `? agnus beam`): the field the original stood in -
 * the driver calls this before host_init */
static void host_clock_state(const char *text) { const char *p = text ? strstr(text, "@clock") : 0; double c; if (p && sscanf(p, "@clock %lf", &c) == 1) H_CLOCK0 = c; }
static void host_lof_state(const char *text) { const char *p = text ? strstr(text, "@lof") : 0; int n; if (p && sscanf(p, "@lof %d", &n) == 1) H_LOF0 = n ? 1 : 0; }
static void host_audio_state(const char *text) {
    int any = 0;
    for (const char *p = text; p && (p = strstr(p, "@audio")) != 0; p += 6) {
        int ch, on, st, ip, enhi, enlo, i2, used = 0; double req, perfin, req2 = -1; unsigned lc, ptr, len, audlen, per, vol, voll, dat, out;
        if (sscanf(p, "@audio %d %d %d %d %lf %lf %x %x %x %x %x %x %x %x %x %d %d %d%n", &ch, &on, &st, &ip, &req, &perfin, &lc, &ptr, &len, &audlen,
                   &per, &vol, &voll, &dat, &out, &enhi, &enlo, &i2, &used) != 18 || ch < 0 || ch > 3) continue;
        if (used) { const char *q = p + used; while (*q == ' ' || *q == '\t') q++; if (*q == '-' || (*q >= '0' && *q <= '9')) sscanf(q, "%lf", &req2); }   /* on the same line only */
        ArekPaulaChan *c = &H_PAULA.ch[ch];
        c->on = on; c->st = st; c->ip = ip; c->req = req < 0 ? AREK_PAULA_NONE : req; c->req2 = req2 < 0 ? AREK_PAULA_NONE : req2; c->perfin = perfin < 0 ? AREK_PAULA_NONE : perfin;
        c->lc = lc; c->ptr = ptr; c->len = (uint16_t)len; c->audlen = (uint16_t)audlen; c->per = (uint16_t)per;
        c->vol = (uint16_t)vol; c->vol_latch = (uint16_t)voll; c->dat = (uint16_t)dat; c->out = (uint16_t)out;
        c->en_hi = enhi; c->en_lo = enlo; c->intreq2 = i2; c->bcount = 0;
        c->sample = (int8_t)(st == AREK_PAULA_011 ? (out & 0xff) : (out >> 8));
        any = 1;
    }
    if (any) for (int ch = 0; ch < 4; ch++) arek_paula_predict(&H_PAULA, ch, h_abs());
}
static void host_irq(M68 *m, uint32_t pc) {
    h_irq_mark();
    uint16_t intena = CREG[0x09a >> 1];
    if (!(intena & 0x4000)) return;
    uint16_t pend = intena & H_INTREQ & 0x3fff;
    if (!pend) return;
    int ipl = (m->srhi >> 8) & 7;
    for (int level = 6; level > ipl; level--) {
        if (!(pend & H_LEVEL_MASK[level])) continue;
        if (H_IRQ_POLL >= 0 && H_POLL_T < H_PEND_T[level] + H_IPL_PIPE) continue;   /* not yet on the IPL pins when this instruction sampled them */
        switch (level) {
#ifdef HOST_L6
        case 6: H_ENTER(m, pc, 6, HOST_L6); return;
#endif
#ifdef HOST_L5
        case 5: H_ENTER(m, pc, 5, HOST_L5); return;
#endif
#ifdef HOST_L4
        case 4: H_ENTER(m, pc, 4, HOST_L4); return;
#endif
        case 3: H_ENTER(m, pc, 3, HOST_L3); return;
#ifdef HOST_L2
        case 2: H_ENTER(m, pc, 2, HOST_L2); return;
#endif
#ifdef HOST_L1
        case 1: H_ENTER(m, pc, 1, HOST_L1); return;
#endif
        default: break;                                   /* a level the host does not serve stays pending */
        }
    }
}

/* an instruction boundary: finish the previous instruction's internal cycles first (arek_bus_insn_end is idempotent),
   so interrupts, time events and records see the time of its end (measured: VBL only after the bmi of a wait loop) */
static void h_boundary(void) {
    { ArekBus *bb = arek_glue_bus(); arek_glue_set_time(arek_bus_insn_end(bb, arek_glue_time()));
      bb->cpu_fast = H_CPU_NUM != 16;
      if (H_CPU_NUM != 16 && H_CPU_PREV >= 0) { double now = h_abs(), dt = now - H_CPU_PREV;
          if (dt > 0) { H_CPU_CREDIT += dt * (16 - H_CPU_NUM) / 16.0; double w = floor(H_CPU_CREDIT);   /* whole colour clocks only: the accesses stay on the slots' grid */
                        if (w > 0) { H_CPU_CREDIT -= w; arek_glue_set_time(arek_glue_time() - w); } } }
      H_CPU_PREV = h_abs();
      if (bb->poll_valid) { H_POLL_T = H_PAULA.frame_base + bb->pat_poll; bb->poll_valid = 0; bb->poll_back = 0; }   /* 1.0.55: by the instruction's pattern */
      else { H_POLL_T = H_PAULA.frame_base + bb->acc_t[bb->poll_back & 3] + H_IRQ_POLL; bb->poll_back = 0; }   /* where the instruction that just ended sampled the IPL pins: H_IRQ_POLL colour clocks into its last bus cycle (1.0.53: by that cycle's start, not by the instruction's end - idle clocks may follow it) */
      bb->order2 = H_CIA_SYNC; { static int po = -1; if (po < 0) po = getenv("HOST_BUS_PAT") && !atoi(getenv("HOST_BUS_PAT")); bb->pat_off = po; } }
    host_events();
    arek_paula_run(&H_PAULA, h_abs());
    { int ln = (int)(h_now() / HOST_HPOS); if (ln > ARD_NEXT) ard_until(ln); }
}
void tick_hook(M68 *m, uint32_t pc, uint32_t clocks) {
#ifdef AREK_TICK_UNIT
    const uint8_t *(*unit)(uint32_t, const uint16_t **, const uint8_t **) = BUS_UNIT;   /* 1.7.5: a handler taken below ticks its own */
#endif
    if (H_RESUME) { H_RESUME = 0; goto resumed; }   /* 1.17.0: a loaded state stands behind this instruction's boundary */
    h_boundary();
    H_PC = pc; H_TICKS++;
    while (H_JDEPTH && (int)((m->srhi >> 8) & 7) < H_JLEV[H_JDEPTH - 1]) H_JDEPTH--;   /* a handler entered by a jump is over */
    if (h_pc_cb) h_pc_cb(m, pc);          /* before an interrupt is accepted: as the emulator's breakpoint (pc reached) */
    /* 1.6.1 (ABTA KIT-GAP G11): the handler's rte is an instruction boundary too - its end (the rte's last cycles, where
     * it sampled the IPL pins), then a level still pending is taken at once, before the instruction at pc (Moira: the
     * next execute() checks the IRQ first). Tower Assault's VBL handler raises COPER itself: the host ran one more
     * instruction of the main loop first (6-9 colour clocks late, another instruction interrupted), and recorded the pc
     * reached after the rte before the rte's end (-10) */
    for (int k = 0; k < 16; k++) {
        long n0 = H_IRQS; host_irq(m, pc);
        if (H_IRQS == n0) break;
        h_boundary(); H_PC = pc;
        while (H_JDEPTH && (int)((m->srhi >> 8) & 7) < H_JLEV[H_JDEPTH - 1]) H_JDEPTH--;
        if (h_pc_cb) h_pc_cb(m, pc);      /* after the rte the pc is reached again: the breakpoint fires twice */
    }
#ifdef AREK_TICK_UNIT
    BUS_UNIT = unit;
#endif
    if (H_SAVE_REQ && h_save_cb) h_save_cb(m, pc);   /* 1.17.0: the state as it stands here, if pc is a save point */
resumed:
    H_OOB_PC = pc;
    arek_glue_insn(pc, clocks);
}

/* 1.0.8 (Turrican II KIT-GAPS 12): an --extern routine that replaces a loader or a decruncher in C spends the time the
 * original took - the game's phase against its interrupts stays. cck = the ELAPSED time from the routine's entry to its
 * return as measured in the original (clocks per decrunched byte, frames per track...), INCLUDING the interrupt handlers
 * taken meanwhile: the spend ends when the host's clock reaches entry + cck, whatever ran inside (a handler longer
 * than what is left ends it right after). access_every > 0 = one CPU access into the slot map every so many CCK (the
 * original's loop took slots: the blitter beside it slows down), 0 = none. Time moves in steps of HOST_SPEND_STEP CCK;
 * at every step the frame's events run and an interrupt is accepted as at an instruction boundary (its handler runs
 * inside the spend, like in a WAIT_LOOP). The routine's own memory effect goes before or after the call (a disk read
 * writes its buffer after, as the hardware). Natively and in the engine alike. host_elapsed() = the host's clock in CCK
 * (absolute, across frames) for an extern that wants to stop at a measured end itself. */
#ifndef HOST_SPEND_STEP
#define HOST_SPEND_STEP 32.0
#endif
double host_elapsed(void) { return h_abs(); }
void host_spend(M68 *m, double cck, double access_every) {
    if (H_FASTLOAD) return;                                  /* 1.18.0: fast loading - the routine's work is done, its time is not spent */
    H_SPEND_ON++;
    const double end = floor(h_abs() + cck + 0.5); double acc = 0;   /* 1.0.53: on a whole colour clock - the 68000's bus cycles sit on them; a fraction (13.5 frames = x.5 colour clocks) left every later access half a slot late */
    while (h_abs() < end) {
        double left = end - h_abs(), step = left < HOST_SPEND_STEP ? left : HOST_SPEND_STEP;
        { ArekBus *bb = arek_glue_bus(); double t = arek_glue_time() + step;
          if (access_every > 0) { acc += step; while (acc >= access_every) { acc -= access_every; t = arek_bus_access(bb, t); } }
          arek_glue_set_time(t); }
        host_events();
        arek_paula_run(&H_PAULA, h_abs());
        { int ln = (int)(h_now() / HOST_HPOS); if (ln > ARD_NEXT) ard_until(ln); }
        H_POLL_T = h_abs();                                  /* 1.0.53: inside an extern there is no instruction to sample the level: now (the stale value of the last instruction held every interrupt back for the whole spend) */
        host_irq(m, H_PC);                                   /* a handler taken here advances the clock: its time counts */
    }
    H_CPU_PREV = h_abs();                                    /* 1.0.51: the original's time, not the CPU's work - not scaled */
    H_SPEND_ON--;
}
#endif
