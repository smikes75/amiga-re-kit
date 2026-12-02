# The bus model per DMA slot (`arek.bus`, kit 0.5.15; audio DMA 0.7.0)

A recompiled game (path B) runs its logic from its own 68000 code, but *when* things happen inside a
frame - on which instruction the VBL interrupt lands, when a blit ends, whether the original ran over
the frame - depends on the Amiga's bus: every DMA slot of every line belongs to refresh, audio,
bitplanes, sprites, the copper, the blitter or the CPU. `src/arek/bus/` is a model of that bus, slot by
slot, extracted from the Alien Breed project (`docs/NATIVE.md` 5m there) where it took the rebuild's
logic on a long route from "mostly right" to 100 % of frames equal to the original.

| file | what | licence |
|---|---|---|
| `arek_bus.h`, `arek_bus.c` | API, state, the CPU (accesses into free slots), the current instruction, BLTSIZE / BBUSY, the start of a frame | MIT (the kit) |
| `arek_bus_vamiga.c` | the DMA map of a frame (refresh, sprites, bitplane order, the copper's state machine) and the blitter's microprograms (SlowBlitter) | **MPL-2.0, derived from vAmiga (Dirk W. Hoffmann)**, see THIRD-PARTY.md |
| `arek_bus_glue.h` | the model behind a kit translation's hooks (`-DTICK_HOOK -DBUS_HOOK`, `recomp --bus-table`) | MIT |
| `arek_bus_replay.c`, `arek_bus_check.c` | the blitter and the fixed DMA map against a recorded bus log (`arek selftest bus`) | MIT |

`arek bus copy DIR` puts them into a project. Nothing in them is from a game.

## What it does and does not

Input: the game's custom registers (the host's array; the model reads DMACON, BPLCON0, DDFSTRT/STOP,
DIWSTRT/STOP, SPRxPT, COP1LC, BLTxxx and writes the copper's DMACON writes back), the copper list in
chip RAM (through a read callback), and the CPU's instruction stream: per instruction its clocks, the
bus accesses it makes at once (prefetch) and the internal cycles before them; per operand access one
call. Output: `own[line * hpos + slot]` with the owner of every slot (codes as `VAHL_BUSLOG`), the
CPU's time after each call, `cop_int` (the slot of the copper's INTREQ write), BBUSY at a given
slot, counts of CPU accesses and waits.

Done: refresh (1/3/5/226), sprites (DMA from line 25, slots 0x15 + 4n), lores and hires bitplane
order within the 8-slot group from DDFSTRT to DDFSTOP for the lines of the display window, the
copper (reads on even free slots, WAIT with the comparator at h + 2, the blocked slot 0xE0,
registers it wrote last frame apply from the next), the blitter cycle by cycle for all 16 channel
combinations (STRT1/STRT2 wait for a free slot, the first D write is locked, BBUSY clears at the
last REPEAT), BLTPRI and the yield after two CPU waits (BLS), the CPU taking its slot after the
Agnus events of the cycle.

Not done: disk DMA (the host marks its slots), NTSC (227/228 alternating, 262/263 lines), copper SKIP, the line and fill modes of the blitter (time only estimated), ECS/AGA.

## Geometry

Explicit, never a constant: `hpos` (PAL 227 slots - the bus log's arrays have 228 entries, entry 227
is never used), `lines` per frame (313 for a long frame, LOF = 1, which is what a cold VAHeadless
starts with - `arek selftest bus` sees 313; 312 after LOF was cleared - the Alien Breed and Superfrog
logs have 312), `maxlines` (capacity; lines past the frame hold the accesses that ran over),
`chipmask`. The host passes `lines` to `arek_bus_frame` every frame. Where the 312 comes from (Alien
Breed, measured from a cold start with `VAHL_REGLOG_POS`): the Kickstart writes VPOSW $8001 (LOF 1);
the game's loader then runs a copper list with BPLCON0 $C204 (hires, LACE) for exactly 205 frames, and
with LACE the emulator toggles LOF at the end of every frame - 205 is odd, so the game inherits LOF 0.
The length of a frame is a legacy of what ran before: take it from the record, never assume 313.

## API

```c
void   arek_bus_init(ArekBus *b, int hpos, int lines, int maxlines, uint8_t *own, uint16_t *regs, arek_bus_rd16_fn rd16, void *ctx);
void   arek_bus_frame(ArekBus *b, int lines);                       /* start of a frame: finish the blitter, build the DMA map */
double arek_bus_insn(ArekBus *b, double t, uint32_t cycles, uint32_t accesses, uint32_t pre);   /* an instruction starts */
double arek_bus_data(ArekBus *b, double t);                        /* one operand access to the chip bus */
double arek_bus_slow(ArekBus *b, double t, double cck);            /* an access off the chip bus (CIA, E clock) */
double arek_bus_insn_end(ArekBus *b, double t);                    /* the instruction's remaining internal cycles */
double arek_bus_blit(ArekBus *b, double t, uint16_t con0, uint16_t con1, uint16_t size);   /* BLTSIZE written */
int    arek_bus_bbusy(ArekBus *b, double t);
/* b->blit_wr (1.10.0): NULL, or the host's - called at the slot where the blitter writes a D word (last = 1: the step
   that ends the blit). The host stores the blit's next word there (docs/HOST.md, "The blitter's words in time"). */
void   arek_bus_mark(ArekBus *b, uint32_t k, uint8_t who);         /* a slot of the host's own DMA model (audio) */
```

Time is the host's: a `double` in CCK slots from the start of the frame (the CPU counts internal
cycles in halves); every function takes the CPU's time and returns the new one, so the host can add
what the model does not know (interrupt entry, instructions without a table entry, disk waits).

## With a kit translation

`arek recomp ... --timing --bus-table` adds the bus table `{words, extra, flags}` per instruction word, in segments of the image that hold code (`bus_tab_row(pc)`; 0.7.0, before that a dense `BUS_TAB`)
for every translated instruction (`arek.m68k.timing.bus_table_entry`): its words (each a prefetch
read), the accesses the 68000 makes that the translation does not (the prefetch after a jump, the
return address rts does not read, the read before clr, movem's extra read ...), and flags the glue
resolves from the clock count at run time (a taken short branch and an expired dbcc read one more
word; jumps spend their internal cycles before their accesses; -(An) and d8(An,Xn) wait 2 cycles;
jsr/bsr push two words after). The runtime always has the hooks `BUS_ACCESS` (every CPU access to
the chip bus, in rd8/rd16/wr8/wr16), `BUS_BLIT` (BLTSIZE) and `BUS_BBUSY` (DMACONR bit 14); they are
empty unless the translation is built with `-DBUS_HOOK`.

Overlay modules and libraries (`--lib`, 1.0.72): give them `--timing --bus-table` too. A module then carries its own
table and registers it (`bus_rows_register(lo, hi, row function, fingerprint)`); `bus_tab_row(pc)` of the main
translation answers a pc outside its own table from the module `overlay_call` entered last (a library: always),
and the glue takes that module's pattern tables (`BUS_ROW_VAR`, `BUS_ROW_PAT`). Without it a module's
instruction has no row - one bus access, no pattern - and its code runs too fast beside DMA. Regenerate the main
translation and all modules with the same kit.

Since 1.0.55 a row has six bytes: `words, extra, flags`, the order / sample rules of 1.0.53, and the index of the
instruction's **bus pattern** (`BUS_VAR`, `BUS_PAT` beside the table; `arek.m68k.buspat`). A pattern is the sequence
the 68000 really makes, measured on Moira: clocks without the bus, program reads, data accesses, the clocks that
depend on the data, and where the interrupt level is sampled; an instruction whose sequence depends on the outcome
(a branch, dbcc, scc) has one pattern per clock count and the glue picks it by the count the translation charged.
The model plays the pattern (`arek_bus_pat_begin`) when the host switches the cycle-exact order on (`bus.order2`,
i.e. `-DHOST_IPL_MODEL=1` of the kit's host): each access waits for its own free slot in the pattern's order. Without
the switch, for a row without a pattern and for a translation with shorter rows the model works as before (all
prefetches, then the data accesses, then the idle clocks). `arek difftest --moira DIR --bus-patterns FILE` measures
the table again.

```c
/* game.c = arek recomp --timing --bus-table ... ; then once: */
#include "arek_bus_glue.h"
static uint8_t OWN[313 * 227]; static uint16_t REGS[0x100];
arek_glue_init(227, 313, 313, OWN, REGS, my_rd16, ctx);        /* REGS: the custom registers as the host keeps them */
/* per frame */
arek_glue_frame(lines);                                          /* the CPU's time wraps; an overrun carries over */
run_frame(&m);                                                   /* the translated frame routine; the hooks move the time */
if (arek_glue_time() >= lines * 227) /* the original would not have finished this frame */;
```

Build with `cc -DTICK_HOOK -DBUS_HOOK -I lib game.c lib/arek_bus.c lib/arek_bus_vamiga.c`. The
verification driver then reports `bus <time>` in its log. The host decides what an interrupt does
with the time (the VBL is the frame boundary; `cop_int` is the copper's): the entry costs 44 clocks with
7 bus accesses (`arek_glue_interrupt()`: 3 stack writes, 2 vector reads, 2 prefetches compete for slots),
the handler's instructions count like any others. A host with its own
`tick_hook` defines `AREK_GLUE_NO_TICK` and calls `arek_glue_insn(pc, clocks)` from it. The runtime's
blitter (`run_blit`) moves its words raw - they are the blitter's slots in the model, not CPU accesses
(Superfrog found 0.5.15 counting them: KIT-GAPS 28; 0.5.17 then moved movem.w and rte's SR read raw by
mistake, 0.5.18 counts them again: KIT-GAPS 29 - the extension words an indirect jump re-reads stay raw,
they are prefetch and in the bus table). Audio DMA slots come from the host's Paula model (`arek_bus_mark`).

An instruction that crosses the frame's end (1.0.56): the host premaps the next frame's first lines behind the map's
end, the audio slots are planned there too, and an access that still finds no slot one line past the end (a blit that
holds the bus) is left open - after `arek_glue_frame()` and after the host has planned its own DMA in the new map it
calls `arek_glue_frame_carry()` and the access waits on there. `ArekBus.ahead` (optional): while an access waits, the
model asks the host for the DMA slots it marks itself (the disk's) before the blitter reaches them.

A read of DMACONR by such a carried cycle (1.0.73): `bus_bbusy_hook()` answers for the slot the cycle gets in the next
frame - it plays the roll and the carry on a copy of the model (without the host's own DMA of the next frame) - and no
longer for the cap. Other registers read by a carried cycle (the beam, a CIA) are still read at the cap.

Rules of the fixed DMA added in 1.0.73: a Copper jump's two extra steps (COP_JMP1 holds the bus, COP_JMP2 waits for a
free cycle, then the fetch); sprite slots on a vertical-blank line behind a DMACON write that changes SPREN or DSKEN on
that line (for sprites whose VSTOP equals the line; `spr_ve0` / `spr_ve_end` carry VSTOP from frame to frame - a host
that premaps the next frame on a copy copies `spr_ve_end` into the copy's `spr_ve0`).

DMA registers written by the CPU inside a frame (1.0.52, `journal_on`): the map is built at the frame's start;
`arek_bus_cpu_reg(b, off, value, now)` - called BEFORE the caller stores the value in `regs` - notes a write to DMACON
(DMAEN, BPLEN, COPEN, SPREN), COPJMP1/2, DIWSTRT/STOP, DDFSTRT/STOP, BPLCON0 or COPxLC with its colour clock and works
the rest of the frame out again (what has been stays; COPxLC alone changes nothing until a COPJMP or the next frame,
unless the Copper has not fetched yet in this frame). It returns 1 when the map changed - the host then premaps the
next frame's first lines again. A write whose clock is at or behind the frame's length (1.0.63: the instruction began
before the end, or its cycles were carried over) is the next frame's: it is kept with the value the register had,
the next frame's map starts from that value and takes the write at its clock - a Copper list set in clock 15 of a
frame runs from the frame after, as the Copper took COP1LC in clock 0.

## Audio DMA (Paula), kit 0.7.0 / 0.7.1

`arek_bus_paula.h` (header-only, MIT) marks the audio slots ($0D + 2n of every line) the way Paula uses them,
outputs the channels' bytes and raises their interrupt requests, so a host has the complete slot map, the sound
and level 4. It is the hardware's state machine (the HRM's states 000 / 001 / 101 / 010 / 011) written from the
behaviour measured by the Alien Breed II project against `VAHL_BUSLOG` / `VAHL_AUDLOG` and by `arek selftest
audio` (four channels, periods 124-300, lengths 4-32 words, DMA switched on and off at two points of the frame, a
period and volume change while playing; since 0.7.1 the program polls INTREQR, records every request with the beam
position and clears it, so the interrupt times are measured too):

- DMA on in state 000 loads the length counter and raises a request; a request raised in line v is served in the
  channel's slot of line v + 1, even if DMA was switched off meanwhile. The request waits in Paula until line v
  ends and then in Agnus until the slot (1.0.64): one raised in line v + 1 before that slot is a second request,
  served in line v + 2 - with a period below 114 (a word shorter than a line) every line has the channel's slot.
  A request raised in the same line as a waiting one is the same request. The first word (001 -> 101) is discarded:
  the pointer goes back to AUDxLC, the counter counts it (unless it is 1), the interrupt request is raised and the
  next word requested. The second word (101 -> 010) starts the output: byte 0 = its high byte, the volume latched;
  then a byte every AUDxPER CCK (0 = 65536): 010 -> 011 the low byte, 011 -> 010 the high byte of the next word,
  which also requests the word after it. A word arriving in 010 / 011 counts the length; the one that finds the
  counter at 1 (the block's last word) reloads it and the pointer from AUDxLEN / AUDxLC and marks the interrupt,
  which is raised at the next high byte. INTREQ sees a request one CCK after its event.
- Audio has priority on the bus: the slots a channel will use up to the end of the frame are marked ahead, so a blit
  scheduled by BLTSIZE does not take them; a register write re-plans them.
- Output: each word enables one high and one low byte; a byte whose turn comes before a new word arrived is skipped
  while the period runs on, so a word fetched early costs the previous word's low byte. AUDxVOL takes effect at the
  next high byte (min 64).
- DMA off in 001 / 101 stops the channel at once; in 010 / 011 the word finishes (the pending low byte is output)
  and at its end the channel stops when its interrupt request is still pending (AUDxIP) - or keeps looping in the
  CPU's mode when the request was cleared: the buffer plays again and the request is raised on every word. A word
  written to AUDxDAT by the CPU in 000 with the request clear starts the same loop (CPU-driven sound); DMA switched
  on in 010 / 011 continues with the pointer and counter as they are (no first-word discard). So the model takes
  the INTREQ writes as well (`$9C`; a game that only ever leaves the bits set never sees the CPU's mode).
- Self-test (VAHeadless 899da5d, 120 frames, compared from the first full setup, the program clearing every
  request it sees so the channels loop in the CPU's mode between the DMA phases): **audio DMA slots 37 376
  agree / 0 disagree; output samples ch0 25 097, ch1 13 068, ch2 9 944, ch3 21 021 - every one exact in time and
  value; interrupt requests 53 541 detected / 53 542 in the model, 53 482 detections explained by a request at
  most 300 CCK before them** (the rest lag up to about 650 CCK at the program's own register bursts at line 100;
  0.7.0 measured 18 356 slots and every sample exact with the bits never cleared, which hid the CPU's mode).

A host: `arek_paula_init(&P, &bus, sample_cb, ctx)`, `P.irq_cb = ...`; after every `arek_bus_frame`:
`arek_paula_frame(&P, absolute time of the frame start)`; `arek_paula_write(&P, t, off, v)` for every write to
$DFF0A0-$DFF0DE, DMACON and INTREQ (from `hw_write_hook`); `arek_paula_run(&P, t)` at instruction boundaries and at
the end of the frame; `sample_cb` gets every byte * volume with its absolute time, `irq_cb` every request
(`arek_bus_paula_check.c` shows the whole loop; `arek_host.h` raises INTREQ bit 7 + channel for level 4).

## Measured

- Known limit: the frame map reads the sprites' POS/CTL from chip RAM when the frame starts; a game
  that rewrites sprite data during the frame gets a map with a fixed number of sprite slots (Alien
  Breed II: 247-378 slots in the log, 264 in the model). A host that needs those slots marks them itself.

- `arek selftest bus` (a synthetic program: 5 lores planes, a sprite, a copper list with waits,
  three blits in a loop with BLTPRI and stack traffic between them; VAHeadless 899da5d with the
  kit's patches): **120 frames, fixed DMA slots 2 560 080 agree / 0 disagree; 2 442 blits all end on
  the slot of the log; blitter slots 3 646 720 agree / 0 disagree.** Without BLTPRI the CPU polling
  BBUSY makes the blitter yield every few slots; the replay frees the CPU's slots and cannot
  reproduce that, so the self-test keeps BLTPRI on, as games do around their blits.
- Alien Breed SE92 (the project the model came from, 2026-10-25): extracted without a change of
  behaviour (24 342 frames of recorded model calls replayed, 0 different); the blitter against the
  bus log of level 2: 47 540 blits end on the same slot, 7 017 630 blitter slots equal; the rebuild's
  logic 100 % of frames on the long2 route, RAM 99.99 %.
- Cost: native ~0.47 ms per frame of a game (8.7 million instructions/s); in WebAssembly inside the
  Alien Breed core ~0.65 ms per frame on an M-series Mac. A rebuild on a slow PC must measure its
  own budget before it makes the model its default.

## Calibration (where the constants come from)

| constant | value | from |
|---|---|---|
| refresh | slots 1, 3, 5, hpos - 1 | vAmiga, bus log |
| audio | slot 0x0D + 2n of the line after the request; first word discarded; a request per high byte | Alien Breed II, `arek selftest audio` (0.7.0) |
| sprites, in their slots (1.11.2) | a sprite's two cycles are worked out when they come: on the line that equals VSTOP the next POS / CTL words are fetched, in effect two slots later (dropped when SPRxCTL took effect in the slot before); the Copper's MOVE to SPRxPOS / SPRxCTL is in effect two slots behind its second word - a sprite re-armed on its VSTOP line before its slots fetches nothing there; the switch for the next line in slot $DF | vAmiga executeFirstSpriteCycle / pokeSPRxPOS / updateSpriteDMA; Shadow of the Beast III's bus log (frames 11585-11587: every slot) |
| sprites | DMA from line 25, slots 0x15 + 4n and 0x17 + 4n; POS/CTL on line 25 always; data from the line that equals VSTART until the line that equals VSTOP (its slots bring the next POS/CTL) - a VSTOP that never comes leaves the DMA on to the frame's last line (1.0.66); on a line with bitplane DMA no sprite slot from DDFSTRT - 1 on (DDFSTRT $24: sprite 3 one word, sprites 4-7 none) | vAmiga, bus log; Alien Breed II against the bus log (0.7.0); SWIV (1.0.62, 1.0.66) |
| -(An) writes | no 2-cycle wait before `move ..,-(An)` and `movem regs,-(An)`; reads through -(An) and every d8(An,Xn) keep it | MC68000 UM table 8; Alien Breed II per instruction against the original (0.7.0) |
| bitplanes lores | planes in the 8-slot group at 7/3/5/1/6/2, DDFSTRT to DDFSTOP | vAmiga SequencerBpl, bus log |
| bitplanes hires | 4/2/3/1 twice per group | vAmiga |
| DDFSTOP written in an open window | in effect 4 slots behind the write (the Copper's MOVE, the CPU's write): a stop still to come is dropped, the new one counts when it is still to come (the unit that begins there is the last), no stop left = the hardware stop $D8; a stop that has come keeps the window (1.9.1) | vAmiga Sequencer::setDDFSTOP; Tower Assault's bus log, frame 7701 line 0 (window from $88, MOVE DDFSTOP $D0 in slot 152: 10 units); the other cases from the source |
| copper | reads on even free slots, next step 2 slots later, WAIT compares h + 2, slot 0xE0 blocked | vAmiga CopperEvents, bus log |
| blitter's interrupt (1.11.2) | asked for when the blit's last step is first tried (`ArekBus.blit_irq`), Paula's request one colour clock on - not when BBUSY goes off (the last round) | vAmiga Blitter::exec (BLTDONE); Shadow of the Beast III's bus log |
| blitter | SlowBlitter microprograms for 16 channel sets; STRT1/STRT2 wait for a free slot; first D write locked; BBUSY clears at the last REPEAT | vAmiga, `arek selftest bus`, Alien Breed |
| CPU | its slot 1 cycle after the bus cycle starts (Moira SYNC), an access 2 slots, internal cycles = (clocks - pre - 4 * accesses) / 2 slots | Moira, Alien Breed |
| BLS | after 2 slots of CPU waiting the blitter yields without BLTPRI | vAmiga, Alien Breed |
| the CPU takes its slot after the Agnus events of the cycle | the blitter sees CPU slots as free | Alien Breed (replay: otherwise no match) |

The frame map follows the Copper's own jumps: MOVE COPJMP1 ($088) restarts at COP1LC, MOVE COPJMP2 ($08A) at COP2LC (1.0.7, Turrican II's intro).

A CPU access waiting for a free slot (a blit holding the bus with BLTPRI) stops at most one line past the frame end:
the host rolls the frame and the blit goes on in the next frame's real DMA map, where its slots are recorded (1.0.7,
Turrican II's intro: a 9 280-word blit started at line 262 ends ~line 32 of the next frame; before, the wait ran to the
end of the host's overflow rows, the blit finished there unrecorded and the CPU re-entered the new frame 32 lines late).
