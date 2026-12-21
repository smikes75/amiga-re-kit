# The host of a translation (`arek.host`, kit 0.7.0)

Path B of the kit translates the game's 68000 code to C (`arek recomp`). The translation is only
the CPU's work: it reads and writes RAM and the custom registers, counts clocks, and calls hooks.
Everything the chipset does around it - when the bus is free, when a frame ends, when an
interrupt lands, what the CIAs answer, what Paula fetches and outputs, what Denise shows - is the
*host*. Every project wrote its own; `arek host copy DIR` gives the one the Alien Breed II project
measured against the original per instruction, with the kit's models behind it:

| file | what |
|---|---|
| `arek_host_pre.h` | the macros before the translation: `TICK_HOOK`, `BUS_HOOK`, `HW_HOOK`, `CIA_HOOK`, `AREK_GLUE_NO_TICK`, `main` renamed |
| `arek_host.h` | time from the bus model (`arek_bus_glue.h`), the beam (VPOSR/VHPOSR), INTREQ and the interrupt levels 1-6 (entry cost 44 clocks / 7 accesses after the E-clock phase), CIA-A (PRA/SDR/ICR/DDRA, the LED bit, the E-clock cost of every access), Paula (`arek_bus_paula.h`) and the sound (`arek_audio.h`), the picture (`arek_display.h`), the next frame's map behind the current one, shots; a write to CIA-A SDR ($BFEC01) is stored (the keyboard handshake writes $FF and reads it back - G53, kit 0.9.5) |
| `arek_display.h` | `arek.display` in C, line by line as the beam passes, with CPU writes in mid-frame; the DDFSTRT delay and the sprite slot rule (below); `arek selftest display --c`: 0 of 204 060 pixels differ |
| `arek_host_disk.h` | the game's disk reads from images given at run time (`AHD_EXTERN`, below) |
| `arek_host_engine.c` | the engine of a web page: Emscripten ASYNCIFY, frames on demand, picture / sound / inputs / disks through its API; natively the check line (below) |
| `arek_host_engine_check.js` | the wasm engine in Node, printing the check line of the native build |
| `arek_host_engine_node.js` | the harness (1.0.20): the wasm engine in Node for a project's measurements - loader, synthetic start state, keys and events at exact frames, hang guard |
| `arek_audio.h` | the four channels' bytes as 48 kHz stereo int16 (left 0 + 3, right 1 + 2); 0.8.6: `ARA_GAIN[ch][side]`, `ara_gain(ch, l, r)` at once or `ara_gain_to(ch, l, r)` ramped across the next `ara_until()` - an effect fading a channel or moving it across the stereo picture (Alien Breed II G52); the default matrix keeps the old integer mix bit for bit; 1.0.93 (SWIV): eight channels - 4-7 are the host's voices (`arek_host.h`), a stereo-linked compressor-limiter (-6 dBFS, ratio 8, knee 6 dB, attack 3 ms, release 150 ms) only while a voice sounds or a gain or a level is above 1, and a mixer level per channel as a timed event (`ara_level_at(ch, t, level)`); without them the mix is the plain one bit for bit |
| `arek_host.h` host voices (1.0.93) | four output-only voices for the sounds a game would drop (SWIV's allocator rejects or cuts them): `host_voice_reg(v, reg, value)` (AUDxLCH / LCL / LEN / PER / VOL / DAT at the instruction's time), `host_voice_dma(v, on)`, `host_voice_side(v, l, r)`, `host_voice_busy(v)` - a second Paula state machine reading chip RAM with its own slot map: no DMA slot, no interrupt, no write, the machine's state is the same with them or without; the sound kinds: `host_aud_tag(ch, kind)` at a sound's start (the channel plays at the kind's level from that instant), `host_aud_dropped(kind)`, the page's levels through `engine_aud_mix(kind, level)` and the counters `engine_aud_counts()` (played / extra / dropped per kind, the mixer's lights); 1.0.94 (SWIV KIT-GAP 22): the voices' own memory - `host_voice_mem()`, `HOST_VMEM_SIZE` bytes at the voices' address `HOST_VMEM_BASE` (AUDxLCH 0x0100), where a game's own port of its sound generator writes the sample a voice plays; `host_aud_base(level)` / `engine_aud_mix(-1, level)` - every channel's level times a base (a page's headroom in Enhanced) |
| `arek_host_trace.c` | the driver: the game from a state of the original with inputs per frame, records in the trace format, `--pclog`, `--own`, `--reglog`, `--audlog`, `--shots` |
| `arek_display_render.c` | one frame from a RAM image with the C renderer (the tests and the self-test) |

## Building a host

```
arek recomp image.bin --base 0 --auto ROOTS... --timing --bus-table --slow c00000:80000 -o game.c
arek bus copy lib && arek host copy lib
cc -O2 -I lib -DGAME_SRC='"game.c"' -DTICK_PC=0xc01c72u -DHOST_ENTRY=f_c01c72 -DHOST_L3=f_c13e1c \
   lib/arek_host_trace.c lib/arek_bus.c lib/arek_bus_vamiga.c -lm -o host_trace
```

`HOST_L3` is the translated level-3 handler (the vector at $6C, measured with `arek bpstate`);
`HOST_L1`, `HOST_L2`, `HOST_L4`, `HOST_L5`, `HOST_L6` likewise when the game enables those levels
(a level without a handler stays pending; level 4 comes from the Paula model's interrupt requests - the first
word after DMA on and the end of every block - as a sound driver that chains blocks through AUDxINT needs).
The host calls a handler directly (`H_ENTER`), never through a pointer, so a browser build with
`ASYNCIFY_IGNORE_INDIRECT` can sleep in a wait loop inside the handler (Alien Breed II, G37).
`host_spend(m, cck, access_every)` (1.0.8): an `--extern` routine that replaces a loader or a decruncher in C spends
the ELAPSED time the original took from entry to return (measured: clocks per decrunched byte, frames per track),
including the interrupt handlers taken meanwhile - the spend ends when the host's clock reaches entry + cck; time moves
in steps, the frame's events run and interrupts are taken inside, as in a WAIT_LOOP (`host_elapsed()` = the clock in CCK); `access_every` > 0 adds one CPU access to the slot map
every so many CCK (the original's loop took slots; the blitter beside it slows down). The routine's own memory effect
goes before or after the call. `host_trace --reglog-regs 040-076,09c` chooses the registers the host's reglog records
(the default: DMACON, INTENA, INTREQ, ADKCON, AUDx), the syntax of `trace run --reglog-regs`.
The PC of a record is the one vAmiga logs (1.9.1, ABTA KIT-GAP G21): Moira's pc0, the instruction's address up to its
last prefetch and the next instruction's from there on. A write made behind that prefetch - `clr`, the
read-modify-write instructions, a move to `-(An)` - carries the address behind the instruction (`clr.w $dff0d8` at
$C19906: its 0 with $C1990C, the bus word its read writes with $C19906). The host takes it from the instruction's bus
pattern (no program-stream cycle left); with `HOST_BUS_PAT=0` every record has the instruction's own address.

`HOST_VECTOR_HANDLER(name, vec)` makes a handler that jumps through the game's own vector in RAM
(`host_vec_l1/l2/l3/l4/l5/l6` for $64-$78 are ready: `-DHOST_L2=host_vec_l2` for the keyboard's CIA-A, 1.0.12) - for a game that changes its
handlers at run time, an intro and a level (1.0.6, Turrican II). A vector that still points into the Kickstart ROM
($F80000-$FFFFFF - a start from the disks at the loader's entry, before the game set its own) is answered as the ROM would
leave it for a game without servers: the level's INTREQ bits acknowledged, `rte` (1.0.82; before, a call of an address
the translation cannot have). With `recomp --resume`, `host_jmp_l1..l6` (`HOST_VECTOR_JUMP(name, vec)`, 1.0.48) enter the
handler by a JUMP, as the 68000 does: no C frame waits for its `rte`. Use them when a handler leaves on another stack by
other means than its own `rte` - a scheduler called by `jsr` that ends in `rts` on the next task's stack, a sound handler
that moves a7 from channel to channel (S.W.I.V.). Called from C (`host_vec_lN`), such an `rts` onto a higher stack reads as a plain
return, the handler's C frame returns and the interrupted routine goes on with a foreign stack (`unknown routine`,
accesses outside RAM some frames later). Not for a host whose own C routine takes interrupts and must go on afterwards
(`host_spend` in an extern): its frame is dropped as well and the interrupted instruction runs again - the routine has to
remember where it was. The trace's tick records skip such a handler by its level (`H_IN_IRQ`). A game whose tick IS the handler's entry (one record per VBL) passes it as
`-DHOST_L3_PC=0x...` - as `TICK_PC` alone it is inside the interrupt and only the first record is written. Overlays: inside a module (`--lib --prefix NAME:LO:HI --overlay-module`), a direct bsr / jsr to its own range is an
ordinary call - walked and translated (1.0.11); only targets outside it in an overlay area go through `overlay_call`.
The module fingerprint (`overlay_fp`, 256 bytes of RAM) is a raw read of the host, not a CPU access - until
1.0.6 it was bus-counted and every `overlay_call` cost emulated time (Turrican II: 7 modules = 9 lines of the frame,
seen as a loop 2-8 lines slower than the original). Overlays (1.0.15): `overlay_call` first takes a loaded module whose EXTENT (its image, cut by --prefix) covers the
address and whose fingerprint matches - of several, the nearest base - so a level module whose code runs past its
area is reached through pointers too (Turrican II); otherwise, as before, one area holds ONE module at a time -
`overlay_call` takes the first registered module whose base lies in the area and whose fingerprint matches, for any
address of the area; two modules loaded at once (an intro and a music block) need two areas (`--overlay A:n B:m`).
Modules that begin alike (1.12.0): the fingerprint is the first KEY bytes at the module's base - two modules with the
same code there and other code further on have one fingerprint, the second runs the first's translation and ends on an
`unknown routine` of the first's file (Shadow of the Beast III: worlds 1 and 2, equal for $6000 bytes). Give the area
the bytes that tell them apart: `--overlay BASE:SIZE:KEY+ADDR:LEN` (hex address, decimal length, up to four windows);
the fingerprint goes on over them, a module translated with that `--overlay` registers with them, and the record of an
unknown module carries them (`"more": "+ADDR:LEN"`). The window must hold what the module holds for as long as it is
called (code or constant data, not variables) - a window that changes shows as an `unknown module` at once. Two
modules registered under one fingerprint at one base are named on stderr at start-up.
Parts of an area that the game loads apart (1.24.0, the same game: its music and its world's files) are two modules
loaded at once - an `--overlay` each, a module per part cut out of the same dump with `--prefix`; one key over both
knows only the pairs it has met (`docs/REBUILD-PLAYBOOK.md`, module discovery). And a module taken by its
fingerprint may still be other code: with `-DAREK_DISCOVER` a module's routines compare their instructions' bytes
with the RAM when they are entered and end the run at the first difference (a record of kind `code`, exit 42).
`HOST_ACK_HANDLER(name, bits)` makes a handler that only acknowledges INTREQ bits, for a level the
game leaves to Kickstart (`-DHOST_L4=host_ack_audio` is predefined for the audio requests the Paula
model raises); without it the request would be taken again and again.

The CIAs: CIA-A PRA / DDRA / SDR / ICR as before, and both CIAs' timers A and B (the latch, one-shot
or continuous, START, FORCE LOAD, the ICR status and mask; an E tick = 5 CCK; CIA-A raises PORTS,
CIA-B EXTER), which a loader waiting on CIA-B timer A needs (G38). 1.0.40: a running timer whose ICR mask bit
is set raises its interrupt when it runs out (`H_CIA_DUE`, checked with the other events at every
instruction) - before, the timers were only counted when the game touched a CIA register, so a timer waited
for by its interrupt alone (a music routine on CIA-B) never fired; a timer the game polls is still counted
lazily. The delay between the underflow and the interrupt is not measured against the emulator. Other CIA registers answer $FF
and count in `H_IO_UNKNOWN` unless the host defines `HOST_CIA_READ(a, &v)` / `HOST_CIA_WRITE(a, v)`
(return 1 when handled). POTGO's output bits read back in POTGOR (G40), and LACE is taken from the
renderer's registers, so the Copper's BPLCON0 alternates the fields too (G39). `TICK_PC` is the pc of the game's tick (the main loop's
head, where the records are taken) and `HOST_ENTRY` the translated routine the run starts in. A
game that uses no slow RAM leaves `--slow` out; the driver follows `SLOWSZ`.

The state the driver starts from comes from a capture of the original:

```
arek bpstate --address 0xc01c72 --set-at 293 --end 300 --ram-len 0x80000 --region 0xc00000:0x80000 ... --out cap/s0
arek host state cap/s0 state0            # chip.bin, slow.bin, creg.bin, state.txt (SR, beam time, INTREQ, CIA-A port, frame; 1.0.49: the timers, masks and ICRs of both CIAs when the capture has them)
./host_trace state0 run.vtr 1490 inputs.txt --skip-stack 0xfa0
arek trace compare orig.vtr run.vtr      # or arek parity suite.json
```

`cpu.json` gives D/A, PC, the beam, the custom registers (`creg.bin`) and, when the build prints
them, SR (`Flags`) and CIA-A; a trace armed at the same stop supplies SR otherwise (`--trace`).

## What the host does on every instruction (`tick_hook`)

1. finishes the previous instruction's internal cycles, so time events and records see its end;
2. `host_events`: two lines before the end of the frame the next frame's map is laid behind the
   current one (an instruction crossing the frame end sees the refresh and the Copper of line 0:
   measured 18 CCK, not 11); at the end: Paula to the end, the picture, shots, `h_frame_done_cb`,
   the new frame (`arek_glue_frame`, `arek_paula_frame`), VERTB pending, `h_frame_cb` (inputs);
   VERTB becomes visible `H_VBL_LAT` (10) CCK into the frame; COPER when the Copper wrote INTREQ;
   a run that starts after that write (a state taken mid-frame) does not raise that frame's COPER again
   (1.0.5); BLIT when a blit the CPU started (BLTSIZE) ends as the bus model sees it (1.0.5; a blit the Copper
   starts does not set it yet);
   a blit crossing the frame end keeps running in the next frame (the CPU's slot wait stops one line past the end, 1.0.7);
   the Copper's other INTREQ bits (any `MOVE INTREQ,SET|bits` in its list, e.g. RBF = level 5 as an intro's
   timing interrupt) are raised at their times too (1.0.6; up to 8 writes a frame);
3. Paula's events up to now, the picture up to the current line;
4. `h_pc_cb(m, pc)` - the emulator's breakpoint fires here, before an interrupt is accepted, and
   again after the handler's rte;
5. an interrupt if a level above the mask is pending and enabled: the E-clock phase (`H_IRQ_E`),
   44 clocks with 7 accesses on the bus, SR and PC to the stack, the translated handler, its rte;
6. the instruction's own accesses and internal cycles through the bus model (`arek_glue_insn`).

The runtime's hooks the host answers: `hw_read_hook` for VPOSR, VHPOSR, INTREQR, JOY0DAT, JOY1DAT,
POTGOR; `hw_write_hook` for every register write (the picture, INTREQ, Paula, `h_wr_cb`);
`cia_read_hook` / `cia_write_hook` for CIA-A PRA ($BFE001: fire buttons, the LED output bit),
SDR, ICR, DDRA; every other CIA byte reads $FF and is counted (`io_unknown`). A CIA access costs
`H_CIA_A + ((H_CIA_B - phase) mod 10)` CPU clocks, phase = (2 x absolute CCK) mod 10, fitted on
three instructions; `HOST_CIA_A=-1` restores the fixed 7 CCK of the glue.

Environment for calibration: `HOST_VBL_LAT`, `HOST_IRQ_PRE`, `HOST_IRQ_CYC`, `HOST_IRQ_ACC`,
`HOST_IRQ_E`, `HOST_CIA_A`, `HOST_CIA_B`, `HOST_CIA_LOG`, `HOST_LINES` (312 for a short frame),
`HOST_IRQ_DEBUG`.

## The picture (`arek_display.h`)

The same model as `arek.display` (Copper MOVE/WAIT/SKIP, lowres bitplanes 1-6, dual playfield,
EHB, sprites with attached pairs and priorities, vAmiga's colours), drawn line by line when the
host's beam has passed the line, so a CPU write to a display register applies from that line.
The rules the Alien Breed II project and `arek selftest display` measured, in both renderers
(kit 0.7.0, 0.7.1):

- with DDFSTRT not a multiple of 8 the first pixel is delayed by `(scroll + 2 * (DDFSTRT & 7)) & 15`
  (measured for BPLCON1 $88 $FF $99 $77 $33 $11 against `VAHL_SHOTS`);
- the sprites' DMA as vAmiga's Agnus and Denise do it: on line 25 (with sprite DMA on) VSTOP of
  every sprite is forced to 25, so its control words are fetched; VSTART turns the data DMA on,
  VSTOP off - decided for the line to come near the end of the line before (vAmiga's event in cycle
  $E1; $DF among the writes, a word arrives two cycles behind its write), and again at every write
  to SPRxPOS / SPRxCTL (1.13.6: a sprite the Copper sets up on its first line, before its slots, is
  fetched on that line; a CTL written behind the update does not take a stop back); the words are
  taken in the sprite's slots of the line ($15 + 4n: POS or the first
  data word, $17 + 4n: CTL or the second; lines 25-310) after the Copper's writes before them
  (a DMACON write at the start of the line counts for its slots); a data word arms Denise, a CTL
  word (by DMA or a register write) disarms it;
- a slot is not served without DMACON SPREN and DMAEN (a Copper write to DMACON sets or clears
  its bits) or, on a line with bitplane DMA, from `DDFSTRT - 1` on (DDFSTRT $24: sprite 3 gets
  one word, sprites 4-7 none); the missing word keeps the old register, which the screen shows
  as a striped sprite and a vertical line, as the emulator does, and a sprite whose VSTOP passes
  while its slots are not served keeps showing its last data (to the end of the vertical display
  window; nothing is drawn outside the window). `ARD_SPR_FULL = 1` draws the sprites as if the
  bitplanes took no slot (a rebuild's enhanced mode); `ARD_LAST` is the frame's last line (the
  host sets it from its LOF), where sprite DMA stops;
- HAM6 (bits 4-5 = palette / blue / red / green from the previous pixel, the chain starting at
  COLOR00 on every line), hires (2 words per 8-CCK block, 4 planes, the first pixel at
  `2 * DDFSTRT + 9`, the Copper's slots in 4-CCK blocks), the Copper gets every even slot of a fetch
  group no plane takes (0 and 4 always, 2 below 6 planes, 6 below 5); the Copper runs the emulator's state machine as the bus
  model does (FETCH, MOVE or WAIT_OR_SKIP, WAIT1, WAIT2, each in a free even cycle two cycles
  after the last, the comparator on the beam two colour clocks ahead of the current line), so a
  WAIT whose words end a line is first compared on the next one: WAIT 255,$DE then WAIT $21,0
  passes on line 289, as Alien Breed II measured (G36, 0.7.2).

`ard_overlay(lo, hi, bytes, on)` lets the renderer read a window of chip RAM from a copy the host
computes (smooth scrolling between the game's ticks without touching the game's RAM);
`ard_line_cb` / `ard_spr_cb` / `ard_spri_cb` hand a rebuild the lines and the sprites (a wider
view, sprites at full DMA).

## Disk images at run time (`arek_host_disk.h`)

A rebuild that ships no game data reads the game's files from disk images the visitor gives
the page (or a file on the command line natively). The game's read routine is replaced with
`arek recomp --extern ADDR=name` by a few lines of the project that call `ahd_read(disk,
sector, count, dest)` - which registers carry the disk, the first sector, the count and the
destination, the disk identities and any sector remapping are the project's, not the kit's:

```c
AHD_EXTERN(game_read, m->d[4] == 0x123111u ? 0 : 1, (int16_t)m->d[1], (uint16_t)m->d[2], m->a[0])
/* = void game_read(M68 *m): the sectors to A0, D0 = 0 (or -1 when the image is missing), rts */
```

The replacement stands for the whole routine, however the game reaches it: a `bsr`/`jsr` calls it, and
a `bra`/`bcc` or a fall-through from the routine above it (code with no `rts` between) becomes the same
call followed by the caller's return - `{ name(m); return; }` - so the replacement must leave the
registers and the stack as the routine's own `rts` would. `--extern` may be repeated.

`ahd_set(n, bytes, len)` keeps image n (`AHD_DISKS`, 4), `ahd_set_file` natively; `AHD_READS`,
`AHD_FAIL`, `AHD_LAST_*` for the page's diagnostics; `AHD_LOG=1` prints every read (native).

## A data disk the game writes (`arek_host_datadisk.h`, `wb-datadisk.js`)

Team17's games save the high-score table by hand: OPTIONS -> HISCORE SAVE / LOAD -> "please insert your
custom datadisk into internal drive and press fire" -> one sector of a disk in DF0 through the game's own
disk routine (unit, sector, count, mode and buffer in registers). A rebuild has no drive, so the original
answers DISK ERROR. The header is the disk: `AHDD_SECTORS` sectors (default 1) in the host, behind the
game's routine replaced with `--extern`; the registers and the result are the project's:

```c
#define AHDD_SECTORS 1
#include "arek_host_datadisk.h"
AHDD_EXTERN(game_dsk_io, m->d[0] & 3, (uint16_t)m->d[1], (uint16_t)m->d[2], m->d[3] & 1, m->a[0])
/* = void game_dsk_io(M68 *m): D0 = 0 when the sectors moved, AHDD_FAIL (30, TDERR_SeekError) otherwise, rts */
```

A game whose one routine also reads its own disks (Superfrog) writes the extern itself: when the data disk
is in the drive (`ahdd_in()`) and the unit is 0, `ahdd_io(sector, count, write, addr)`, otherwise `ahd_read()`
of `arek_host_disk.h`. The disk starts in the drive (`AHDD_INSERTED`, default 1 - right for a dedicated
routine as Alien Breed II's); such a game reads sector 0 of every unit at start, so it compiles with
`-DAHDD_INSERTED=0` (or calls `ahdd_insert(0)` before the game runs) and inserts the disk with
`ahdd_insert(1)` around its "insert datadisk" prompt. An empty drive reads as zeros and still takes a write -
what a blank disk does; the game decides what a sector without its marker means (its own DISK ERROR on LOAD,
a plain SAVE). The disk answers at once where the original took seconds: a menu then reads the fire button
still held from the prompt as the next choice and shows the prompt again - the page or the engine holds the
button as released after the disk call until the real release (Superfrog).

The page keeps the sectors in localStorage with `wb-datadisk.js`: the header exports `ahdd_buf`,
`ahdd_size`, `ahdd_set`, `ahdd_gen` (EMSCRIPTEN_KEEPALIVE on their own, no EXPORTED_FUNCTIONS entry needed),
`WBDATADISK.host(M)` maps them; an engine in a worker gives `open()` its own `host` adapter over the shared
memory instead (the sectors, the generation and the flag - Superfrog). `open({ key, host, label, log })` gives
`load()` (after the engine's init, before the game runs), `poll()` (once per frame: the game wrote, the write
is saved) and `clear()`, plus a two-click clear button. Natively `ahdd_sync(path)` once per frame keeps a file equal to the disk. What the
game does with the table beyond SAVE / LOAD - an automatic save after a name is entered, the table's address
and format - is the project's (Alien Breed II has it in its engine).

## The engine of a web page (`arek_host_engine.c`)

The translated game on the host, driven frame by frame by the page, which reads every frame's
picture (`engine_rgb`, vAmiga's 716 x 285 screenshot layout; `engine_pix` the 12-bit colours;
`engine_dac(1)` (1.0.66) gives `engine_rgb` the colours of the Amiga's converter - a component
times 17, as wb-scene's `x17` - from the next frame on; the default is vAmiga's monitor, which a
screenshot of the emulator holds and which is darker by 25 of 255 on average;
`engine_picture(0)` (1.0.86) leaves the picture out from the next frame the engine starts on - no
pixels, no RGB - while the Copper, the DMA slots, the sprite lines and the scene hooks run on, for a
page that draws from the game's state: SWIV natively 3.3 -> 2.3 ms a frame, the chip RAM of 6 000
frames byte-equal; `engine_picture(1)` brings it back from the next whole frame, the hash then
covers the chip RAM only, natively `--no-picture`)
and sound (`engine_aud_ring`, 48 kHz stereo, `engine_fr_aud0` / `engine_fr_naud` per frame)
and gives the inputs (`engine_keys` bits R L U D F on port 1, `engine_keys2` port 0,
`engine_key` a raw key code) and the disk images (`engine_set_disk`). Built with Emscripten
ASYNCIFY the game is a coroutine in the page's thread: when it has finished more frames than
`engine_allow(n)` permits, its next wait loop (the translation's `WAIT_LOOP`: the beam, a
counter an interrupt bumps) sleeps in `js_wait()` until the page allows more and calls
`Module.__engineResume()`; meanwhile the page draws. ASYNCIFY instruments only the callers of
`js_wait`, so the game sleeps in wait loops only (as the Superfrog and Alien Breed II rebuilds).
A run-time target the translation does not know (`-DUNKNOWN_HOOK`, an unknown overlay module)
sets `engine_error` and the game sleeps at its next wait loop instead of exiting.
With `--thread` the game runs in its own thread over shared memory (pthreads, no ASYNCIFY; the page needs
COOP / COEP) and waits in the same wait loops. Its first frame needs no permission: right after `engine_run()`
the thread computes frame 0 and `engine_done()` is 1 before the page has allowed anything, so a page counts its
inputs from the engine's start, not from `engine_done()` read after it (JUMP-amiga, 1.1.0).
Natively (`--native --thread`, `--lib`) the game's thread is made with the stack of a main thread, 8 MB
(`--define ENGINE_STACK=bytes` for another size; 1.20.1, Turrican II): a thread's default is 512 KB on macOS and
iOS, and up to 1.20.0 the host itself put a 445 KB copy of the bus model on it - the engine ended in the stack's
guard page (exit 138) where the same game ran without `--thread` and in WebAssembly (8 MB there).

```
arek host state cap/s0 state0 && arek host pack state0 state0.bin      # the state as one file (engine_init)
arek host engine web/eng --game game.c --l3 f_c13e1c --entry f_c01c72 --src externs.c [--ovl overlays.c] [--dynamic] --run
arek host engine out --game game.c --l3 ... --entry ... --native --run  # the same file with cc: the check line
out/arek_host_engine state0.bin 300 --disk 0 disk1.adf                  # frames 300 frame 599 hash ...
node lib/arek_host_engine_check.js web/eng state0.bin 300 disk1.adf     # must print the same line from wasm
```

`--src` is the project's file with its extern routines and hooks (included after the host),
`--ovl` its overlay modules, `--dynamic` goes on at the popped return address when the entry
routine returns (a level loop returning to a dispatcher). The native build runs N frames with
the check's keys and prints the frames done, the last frame's number and the FNV-1a hash of its
picture and chip RAM (`--shot`, `--dump` keep them); the Node script does the same through the
page's API, so the wasm build is held against the native one on every change. The synthetic
test builds both (`tests/test_host_engine.py`, emcc and node when installed).

### The engine in an app: `--lib` (1.2.0)

For a native app (AmiBounce's iPhone prototype, KIT-GAP 5) the same file builds as a static library
with the game in its own thread exactly as `--thread`, without `main()` (`-DENGINE_LIB`), plus a
header with every API function for the app (a Swift bridging header):

```
arek host engine ios/core --game game.c --l3 ... --entry ... [--src externs.c] --lib --target arm64-apple-ios17.0 --run
#   -> ios/core/libarek_engine.a + ios/core/arek_engine.h   (--target arm64-apple-ios17.0-simulator, none = this Mac)
```

The app drives it as a page drives `engine_mt.js`: `engine_init` (the packed state), `engine_set_disk`,
`engine_run` (starts the thread), then per frame `engine_allow(n)`, `engine_done()`, `engine_keys`, the
picture (`engine_rgb`, `engine_pix`), the sound ring (`engine_aud_ring` / `engine_aud_written` /
`engine_aud_read`) and the memory (`engine_peek8` / `engine_poke8`, e.g. a level from an editor written
after `engine_init`, before the first frame). An iOS target goes through `xcrun -sdk iphoneos` (or
`iphonesimulator`). Every native build (`--native`, `--lib`) has `-ffp-contract=off`: wasm has no fused
multiply-add, and clang on arm64 would fuse `a * b + c` and part from the page. `ENGINE_ASYNC` is the
Emscripten ASYNCIFY build only; natively it stops with an error naming `ENGINE_LIB`. Measured
(AmiBounce, 9 levels by its bot, 32 024 frames): the library's hash of picture + chip RAM equals the
wasm page's in every frame. The macOS linker's note "reducing alignment of section __DATA,__common"
does not change the result.

### The game's state as a block of bytes: `--save-pc`, `engine_save`, `engine_load` (1.17.0)

A page's "save state / load state" (Alien Breed Tower Assault). A translated game keeps everything in static
variables - the 68000's registers, the memory, every model of the kit in the middle of whatever it is doing, the
project's own hooks. A state is those variables as they stand, byte for byte: no list of them and no format per
model. `arek_state.h` marks the region (`AREK_STATE_ON` ... `AREK_STATE_OFF` around the translation, the kit's
headers and the project's `--src` file in `arek_host_engine.c`): every variable defined in it - file scope or
`static` inside a function, initialised or not - goes into sections of its own (`#pragma clang section`), and the
engine copies the sections out and back. Constants stay where they are. Outside the region: the engine's own
variables (what the page counts, the sound ring, the pending requests) and whatever is marked `AREK_KEEP` - the
disk images (`AHD_IMG`: malloc'ed copies of the visitor's files, never part of a state) and the bus glue's scratch
buffer.

```
arek host engine web/eng --game game.c --l3 ... --entry ... --thread --save-pc c00abc --run
#   -> state region: 23863056 bytes (a saved state is that and the registers); build 9e94a16bc5602396
```

`--save-pc ADDR` (repeatable, or with commas): a **save point** - the entry of a translated routine that the game's
main context passes while it can be saved, typically the head of its main loop. Clang only (Emscripten is clang),
with the game in its own thread: `--thread`, `--native`, `--lib`. The coroutine build (ASYNCIFY), a translation with
tasks (`--resume`) and other compilers build as before and `engine_save()` answers -1. Without `--save-pc` nothing
changes: the same sections, the same code.

The state is taken in `tick_hook`: when the page has asked and the game's main context - no interrupt handler
running - is about to execute the instruction at a save point, behind that boundary's events and the interrupts
taken there. Anywhere in a frame: the beam, the Copper, a blit, the drive and Paula are in the block as they stand.
`engine_load` puts the variables back and `engine_run` calls the save point's routine; its first `tick_hook` goes on
exactly where the state was taken. The native stack is empty then, so only the 68000's stack says where that routine
returns to: when it does, the engine does what it does when its entry returns - the run ends, or with `--dynamic` it
goes on at the return address, which has to be a translated entry. A main loop that never returns needs neither.

The page's side (all calls are in `ENGINE_API`; `-1` from `engine_save` = this build has none):

```
M._engine_save();                                   // ask. The frames go on.
// ... once M._engine_saved() > 0 (the block's size; a save point was reached):
block = M.HEAPU8.slice(M._engine_save_data(), M._engine_save_data() + M._engine_saved());
M._engine_save_free();                              // also takes back a request no save point has answered
id = M._engine_save_id();                           // 16 hex digits (a C string): the key of this build's states

// later - in this session, or in a new one of the same engine_mt.wasm behind engine_init(state):
M._engine_stop();  /* wait for */ M._engine_parked();          // not in a new session: nothing runs yet
p = M._engine_alloc(block.length); M.HEAPU8.set(block, p);
r = M._engine_load(p, block.length);                // 0; -1 not a state / cut off, -2 another build's, -3 the engine runs
// the disks (engine_set_disk, a project's own insert) - the drive takes what it finds as the disk that was in it
M._engine_load_disk();                              // 1: DF0's image is, byte for byte, the one of the save
M._engine_allow(0); M._engine_run();                // engine_done() counts from 0 again, the sound ring from its start
```

What a page does behind a load: set its own settings again (`engine_picture`, `engine_dac`, the mixer, the CPU
speed - they are state as they stood at the save), release the keys the visitor does not hold (a key held at the
save is held in the game), and start its own frame bookkeeping anew (the frame numbers of `engine_done` restart;
`engine_fr_frame` goes on). A page that draws through wb-scene calls `scene.reset()` (or makes a new Scene): the
frames it holds are of another time, and a scene record's counters come back with the state - the map's atlas
generation is the number the GPU copy already has, so without the reset the atlas is not sent again and the margins
show tiles of the moment before the load (Tower Assault's page: black squares at the edges). A request stays open until a save point comes: in a menu or a loader that never passes
one, `engine_saved()` stays 0 - give up with `engine_save_free()`.

A project's own variables (its `--src` file, files its translation includes) are in the state without a line of
code. The exception is a pointer to malloc'ed memory - it would come back pointing at a block of another session:
mark it `AREK_KEEP` (the macro is defined before the translation is included) and set it again behind
`engine_load`. Function pointers and pointers to other static variables are fine: in WebAssembly they are the same
numbers in every session of one file.

A state belongs to one build. `engine_save_id` is a hash of the engine's object file and of the region's size: the
same sources built again by the same compiler take the same states, anything else is refused (-2). Natively a state
is valid in the process that made it (the variables hold addresses). The block is the region and 168 bytes (a head and the registers) - 5.0 MB
for the synthetic test, 23.9 MB for Tower Assault with its scene recorder and atlas - mostly zeros: a page may
compress it (`CompressionStream`) before it stores it.

The WebAssembly build with save points is made in steps (`engine_build`): `arek_host_engine.c` alone into
`OUT/obj/arek_host_engine.o`; `OUT/arek_state_tab.c` from that object (`host.wasm_state_region`: clang puts all
variables under the pragma of a WebAssembly object into one data segment, which the linker moves as a whole - the
region is found by one symbol's place in it; the build stops when the object does not look like that); the link. The
linked file does not grow by the region (3.6 MB for Tower Assault). Natively the linker gives the sections' bounds.

Measured. The synthetic test (`tests/test_host_engine_save.py`: a loop that never waits, a subroutine, Paula
playing, a colour written all through the frame): the state taken in the middle of a frame, natively with and
without a thread - the run behind the load has the frame number, the memory, the picture and the samples of the run
that was never interrupted; in WebAssembly the same in the instance that saved and in a new instance of the same
file; a cut block, another build and a running engine are refused; a subroutine as the save point returns through
`--dynamic`, and without it the run ends there. Tower Assault (the project's level states and sources, read-only;
the kit session's scratch builds; save point $C00ABC, the head of the level's main loop): natively four levels
(states V05, V20, V33, V48; the state taken after 300 frames, 300 more behind it, the check's joystick pattern) -
memory, picture and 1.15 MB of samples equal to the uninterrupted run's; level 1 (V01) the same from frames 2 and
100, and no state at all between frames 300 and 600 of that input, where the game is not in its main loop. In
WebAssembly (node, V05 and V33, the state after 60 frames, 140 behind it): the same frame, memory and sound in the
saving instance and in a new one. 3 000 frames of V05 without a request: the hash of 1.16.3, with and without
`--save-pc`.

## Measured

- Alien Breed II (2026-10-26, the project the host comes from): the loop step with this host 745/745
  ticks = the whole RAM as the original (random joystick, seed 1); per-instruction timing exact on
  the first 9 365 passes of 10 148 breakpoints, the pc sequence equal for 50 579 passes; audio DMA
  20 199 / 20 199 slots; 94 of 181 frames pixel-identical before the sprite rule, the rest the one
  sprite the rule explains.
- Kit self-tests on this host's models: `arek selftest bus` 0 disagreements, `arek selftest audio`
  0 disagreements and every sample exact, `arek selftest display --c` 0 pixels.
- 1.0.40, measured with `arek selftest display` (lines $74-$79 of its disk): without bitplane DMA (DMACON BPLEN
  or DMAEN off) a line fetches nothing, the bitplane pointers stay where they are and the line shows the
  background; sprites show from the line's first bitplane word on, so a line without a fetch (also one with no
  planes) shows none. In a host DMACON = 0 is the machine's state (`ARD_DMACON_KNOWN`), not "unknown": nothing
  is fetched, sprites included. The Copper still runs with COPEN off (not measured yet).
- 1.0.69, measured with `arek selftest display` (lines $66-$69 of its disk): a write to SPRxDATA arms the sprite
  with that word (also without any DMA), SPRxDATB sets the other word, SPRxCTL disarms - so a Copper list that
  switches sprite DMA off and zeroes the two registers leaves no stripe of the sprite's last line. In the host
  (not the renderer): the Copper's INTREQ writes that fell into an instruction crossing the frame's end (the CPU
  behind a blit) are requested at the roll with their own times, and PORTS / EXTER are set again after any INTREQ
  write while their CIA still asks (ICR & mask), as vAmiga's `Paula::setINTREQ` does.
- 1.0.70, measured with `arek selftest display` (sprite 5 on lines $66-$69) and the emulator's register log: a Copper
  write to a sprite's registers behind the line's sprite slots counts from its pixel on - SPRxDATA / SPRxDATB from
  lowres pixel 2c + 2, SPRxPOS / SPRxCTL from 2c + 3 (c = the cycle of the write). A sprite whose first pixel lies
  before it has loaded its shifter and keeps the line's picture; one that starts at or behind it shows the new words,
  or nothing when disarmed; a start moved right behind a loaded picture draws the sprite a second time. `ard_spr_cb`
  still gets the line's sprites as the slots left them (cycle $34). And the Copper's slots inside the bitplane
  fetch: every even slot no plane takes, slot 4 of a fetch group included (it counted as taken below 6 planes - a
  MOVE inside the fetch came 2-6 cycles late; 144 WAIT positions at 1-6 planes equal the emulator's now).
- 1.0.73: a Copper MOVE to COPJMP1 / COPJMP2 costs two more steps before the new list's first fetch (the emulator's
  COP_JMP1 - the bus held, not used - and COP_JMP2 - a free cycle): 4 colour clocks, in the renderers and in the bus
  model (36 positions against the emulator's register log).
- 1.0.70 with `-DHOST_IPL_MODEL=1`: a read of a running CIA timer's counter gives the emulator's value (the model's
  count + 2, never 0: the latch shows for two E cycles; a timer just started or loaded shows the latch) - 176 reads of
  a boot program equal the emulator's; and the Copper's INTREQ write is requested at its own slot + 1 colour clock
  (as a CPU write; `HOST_COP_LAT`). Measured on Turrican II's Copper handler (level 4-1, 26 frames): 18 entries on the
  original's colour clock, the others within -2 .. +6 (the phase of the wait loop it interrupts), 25 of 26 values
  read from CIA-A's timer equal. A game whose handler reads a counter or the beam needs the switch: without it an
  interrupt is taken at the first instruction end after its event, also when that instruction sampled the level
  before a bus cycle that then waited behind DMA.
- 1.0.43: `host_init` starts from a clean host (`host_reset`, `ard_reset`): what the state does not carry - the frame
  count, the CIA timers, a pending blit, the field length, the renderer's registers and sprites - is as at the first
  start, so the page's restart repeats the first run (the native engine's `--twice` prints both hashes). Raw keys
  (`engine_key`) wait in a ring of 32 and reach the game one per frame.
- 1.0.40: VPOSR / VHPOSR read past the frame's end inside an instruction (the frame rolls at the instruction's
  boundary) give line 0 on of the next field, not line 313.
- 1.0.64, with the timing model: Paula's events run at instruction boundaries, and before every CPU access whose slot
  lies behind a pending audio fetch (`AREK_GLUE_ACCESS_CB` of `arek_bus_glue.h`): a word is read before a store that
  comes in a later slot of the same instruction (a wave table rewritten while it plays). Not behind the frame's end.
- 1.0.63, with the timing model: a display or DMA register written past the frame's end inside an instruction is
  the next frame's write - the bus model starts that frame from the old value and takes the write at its clock
  (`docs/BUS.md`), the picture gets it after the new frame's Copper has started and the field's length is decided
  (a Copper list flipped in the frame's first clocks shows from the frame after, as in the original).
- Not modelled: NTSC, the blitter's line mode on the bus, the CIA TOD counters (a game that seeds its
  random numbers from CIA-B TOD gets the value from the capture: `docs/METHOD.md` §5; a build
  from the disks answers it through `HOST_CIA_READ`), disk DMA. Paula's audio interrupts (kit 0.7.1) and
  the CIA timers (kit 0.7.2) are modelled, see above.

### The Node harness (1.0.20, `arek_host_engine_node.js`)

A project's measurements (coverage runs, scene checks, pop-in counts) drive the wasm engine from Node; Turrican II's tools
repeated the loader, the synthetic state and the key schedule ten times. The harness in `arek host copy`'s folder does it once:

```js
const H = require('./lib/arek_host_engine_node.js');
const eng = await H.open('build/web/out', { state: H.synthState({ sr: 0x2000, entry: 0x1246, time: 39601, frame: 2645 }), disks: ['d1.adf', 'd2.adf'] });
eng.schedule('300:16,310:0,1000:1').at(1, () => eng.poke8(0xc7fff0, 1));   // keys from a frame on; an event after frame 1
await eng.run(2500, (f) => { if (f % 500 === 0) console.log(f, eng.hash()); });
eng.peek16(0x17e); eng.pix(); eng.dump(0, 0x80000);
```

`open` finds `engine_mt.js` or `engine.js`; `synthState()` writes the bytes of `arek host pack` (zero RAM unless `chip` / `slow` /
`creg` are given); an event at frame f runs after frame f is done, before frame f + 1 is allowed - the page's rule, so a
measurement and a replay see the same game; `run` throws `{ code: 'hung' | 'error' }` instead of waiting for ever. The
synthetic test drives both wasm builds with it and compares the native check line (`tests/test_host_engine.py`).

### A scene record from the threaded engine (1.0.16)

`-DENGINE_FRAME_RECORD=my_record` (with `--define` of `arek host engine`): the project's `void my_record(int n)` in its
`--src` file runs once per finished frame, after the picture and the samples and BEFORE the frame is published - the
page sees `engine_done() > n` only when record n is complete. The project keeps its own ring of `engine_nfr()` (32)
records in the wasm memory (shared with the page in the threaded build), exports its address with a KEEPALIVE
function, and the page reads record `n % engine_nfr()` through `HEAPU8` for every frame it hands to `scene.frame()`.
What a record holds is the wb-scene contract (docs/WB-RECIPE.md): the clean window, its palette rows, the camera and
limits, the map cells and atlas, the objects with ids and pass times, the sprites, the HUD.

## The disk as hardware: `-DHOST_FLOPPY=1` (1.0.53)

A game that reads the disk with its own loader (DSKLEN, DSKSYNC, its own MFM decoder) can keep that loader translated:
`arek_host_floppy.h` models drive DF0 and Paula's disk controller after vAmiga. No `--extern` for the read routine, no
`host_spend`, no measured read times - the time a read takes follows from where the disk stands.

- the image: `AHD_IMG[0]` (`engine_set_disk(0, ...)` in the page, `HOST_ADF0=disk.adf` for `host_trace` and the native engine);
- a disk change (1.4.0, Tower Assault's "INSERT DISK 2"): a new image in DF0 while the game runs - `engine_set_disk(0, ...)`
  on a page, `ahd_set(0, ...)` / `ahd_set_file(0, ...)` natively, an empty one for an ejected disk - is read at once (the
  track is encoded again) and /CHNG is low until the next step with a disk in, as vAmiga's drive does. Change the image
  through these calls, not by writing `AHD_IMG[0]`: the model sees the change by `AHD_GEN[0]`;
- the registers: DSKPT, DSKLEN, DSKSYNC, ADKCON (WORDSYNC), DMACON (DSKEN), DSKBYTR, INTREQ DSKBLK / DSKSYN; CIA-B PRB
  ($BFD100: /MTR /SEL0 /SIDE DIR /STEP) and CIA-A PRA bits 2-5 ($BFE001: /CHNG /WPRO /TK0 /RDY) - do not serve these two
  addresses in a project's `HOST_CIA_READ` / `HOST_CIA_WRITE` any more;
- the start: `arek bpstate` records the drive (`cpu.json` "drive": cylinder, head, bit offset, motor) and `arek host state`
  writes it as `@drive ...`; a start without a state calls `host_floppy_start(cylinder, byte, 0)`. The byte clock itself needs
  no state (1.0.55): a byte is served when the absolute colour clock (frame x 71 051 + line x 227 + slot) is 1 modulo 56, in
  every run of the emulator - so state.txt's frame number must be the frame of the run you compare with (a capture and a
  trace are two runs and may reach the same instruction in different frames);
- **an extended ADF** (1.16.0, Shadow of the Beast III's original): the image may be a `UAE-1ADF` file - every track either
  AmigaDOS sectors (encoded like an ADF's) or the raw MFM the head reads, with its own number of bits. A raw track is
  served bit for bit; its turn is as long as the track (`HFL_TLEN` bytes, a byte every 56 colour clocks as ever), bits that
  do not fill the last byte are followed by the track's first ones, a track the image holds no bit of reads as zeros, and
  a track of 128 000 bits or more is not read (the emulator takes such an image for an HD disk and refuses it). Measured
  against the emulator with a loader that reads the words behind a track's one sync word: four tracks of a format of
  their own (the standard length, shorter, longer, bits not a multiple of 8) and eight raw tracks of the game's original
  disks - the same words. `ahd_read()` gives the sectors of such an image's sector tracks only. Python: `arek.eadf`,
  `arek adf info`;
- limits: reading only, DF0 only, bytes read as 0 for 12 ms after a step; no IPF (flux timing, weak bits).

Use it with `-DHOST_IPL_MODEL=1` (the E clock of the CIA accesses and the interrupt timing belong to the same measurement).

### Fast loading (1.18.0)

Loading is the one place where a rebuild does not keep the original's time (the user's decision of 2026-12-03: the
wait for the drive is the annoying part of the machine). Everything above stays as it is for parity runs - fast
loading is a switch on top, off by default:

- `engine_fast_load(1)` (a page; from the next frame), `--fast-load` (the native check), `HOST_FASTLOAD=1` (the
  environment of any native host program). With it the drive's motor is at speed at once, the head needs no time to
  settle, and a DMA read gets its words **at once**: the bytes pass the head and the words go to memory through the
  drive's own state machine - the sync word, the FIFO, the track's end with its index pulse - without waiting for
  the byte clock and the disk's DMA slots (`hfl_fast`). The last 4 words (`HFL_FAST_TAIL`) are left to the clock, so
  the block's end (DSKBLK) comes some 450 colour clocks behind the DSKLEN write: a loader that clears the request
  after it started the read still finds it (the emulator's own turbo drive waits 512). The head ends where the read
  left it. When nothing can come - no disk, the motor off, a track without the sync word - the read stays with the
  drive's clock. A routine replaced in C spends none of the original's time (`host_spend` returns at once);
- what stays is the game's own work on what it read (decoding the track, unpacking). A page runs that without the
  clock: `takt.tick(ts, done, paused, turbo)` of wb-takt 1.8 grants `turbo` frames beyond what is done in every
  display frame while the engine says it loads, with the picture off (`engine_picture(0)`) and the sound muted, and
  shows the newest frame or a sign of its own; the first tick without `turbo` starts the clock anew and the page
  resets its scene;
- `engine_loading()`: bit 0 the drive's motor runs, 1 a disk read is under way, 2 a word came from the disk in the
  last 50 frames, 3 a replaced routine spends the original's time, 4 the project says so (`-DENGINE_LOADING=fn`, a
  function `int fn(void)` of the project's file: a level being set up behind the last read). The motor alone is no
  sign of loading - games leave it running at a prompt: a page asks `engine_loading() & ~1`. `engine_disk_idle()`
  gives the frames since the last word for a page with a threshold of its own.

The picture, the sound and the frame numbers of a run with fast loading are not the original's; what the game has
in memory when the load is over is. Measured on Tower Assault's boot (the project's sources, loader state and
disks, read-only; the kit session's scratch builds; no input, to the game's request for disk 2): with the drive's
time 3 059 frames, the motor running in 1 646 of them (949 of those a read under way, 275 the head settling, 63
waiting for a sync word; the rest the loader's own decoding); with fast loading 2 237 frames, the motor in 824 - the
same 460 800 words read, and of the 1 MB of memory 11 775 bytes differ: the track buffer (12.8 KB of raw MFM, read
from another place of the track's turn), 8 bytes of counters and two stretches of stack. Unpaced in WebAssembly
(node, the threaded build): 327 frames a second with the picture, 527 without, 599 with fast loading - 6.5, 10.5 and
12 times the game's 50; a browser's thread computes a frame about three times slower. With the switch off the
boot's 6 000 frames have the hash they had before the change.

Not measured: a loader that needs the track's time itself (a copy protection that measures a track's length, a
read by polling DSKBYTR - that one keeps the drive's clock); the original Shadow of the Beast III disks; a write.

## Input lines: by the frame number or as the emulator takes them

`host_trace STATE OUT.vtr N INPUTS.txt` applies line k of the inputs file in frame k of the run (`--inputs-first F`:
line 0 in the frame numbered F). The emulator (`arek trace run --inputs`) takes the next line at the first breakpoint
hit of a frame on lines 0-99 (`--inputs-v` there). The two agree while the breakpoint is hit in that window in every
frame. A game whose VBL handler can start lower - behind a long blit, with interrupts masked - makes the original skip
a line in such a frame and stay one behind: give the host the same rule with `host_trace ... --inputs-v 0:99` (1.0.61;
the tick's pc is the breakpoint). With `--inputs-first F` the count starts as if every frame from F to the state's had
taken one.

Raw keys (1.0.65): a line may hold key events - `K<hh>` a key pressed, `k<hh>` released, hh = its raw code in two
lower-case hex digits (`K60` left shift down, `k4c` cursor up released; `K4eK60` two in one line, in that order) - and
`S` for space held, in the emulator's lines (a build with `vamiga-keys-899da5d.patch`) and in `host_trace`'s alike.
They are events of the frame whose line they stand in, not held states. In the host they go through its keyboard
(`host_key(code, down, t)` in `arek_host.h`), written after vAmiga's: an idle keyboard sends at once, the code rotated
and inverted reaches CIA-A's SDR 1610 colour clocks later (eight bits of 210) plus the CIA's cycles and sets ICR's SP
bit (PORTS with the mask bit); the next event waits for the game's handshake - CRA bit 6 set and cleared - and without
one for 143 ms the keyboard resyncs as the real one does ($FD, $FE after the handshake). A press of a key that is down
and a release of one that is up are dropped; ten events wait at most. Measured on SWIV, whose VBL routine polls ICR
once a frame and holds the handshake for a frame: 5 619 records of 5 619 equal with shift, cursor keys, two events in
a line and a press and release in neighbouring frames. Not measured: the E cycle in which the SP bit appears (taken
from the emulator's source) and PORTS as an interrupt. A captured state starts with an idle keyboard and no key down.
The engine's `engine_key` keeps its simpler path by default (one event a frame, SDR at once); `engine_keyboard(1)`
(1.0.66; natively `--keyboard`, in Node `open(dir, { keyboard: true })`) sends its events through this keyboard instead -
all that wait at the frame's start, in their order - so a recording of the page replays in the original with `K` / `k`
tokens in the same frames. SWIV's engine: left shift and cursor up given in one frame are in the loader's key matrix a
frame later than by the direct path and two frames after that (the game shakes hands once a frame), both releases
likewise; nothing lost.

## A capture in the middle of a game: what state.txt carries

`arek host state CAPTURE OUT` writes, after the registers and the frame number: the CIAs' timers (1.0.49; a running
timer goes on from the emulator's counter), `@drive` for a host with the floppy model (1.0.53), and `@audio` (1.0.60) -
one line per Paula channel: on, state, AUDxIP, the pending request and the next period event in absolute colour
clocks, the pointers, the length / period / volume latches and counters, the data word and the output word, and
(1.0.64) a second request - one raised in the capture's line while the first still waits for its slot; a request
that is only in Paula yet (`audDR`, raised in the capture's line) is written as the pending request. The audio
lines need a capture made with an emulator build that has `vamiga-audstate-899da5d.patch` (docs/HEADLESS.md); without
them a channel that is in the middle of a sample at the capture is silent in the host and takes no DMA slots until the
game starts it again - the bus is then freer than the original's and instruction times drift within the first frame.

### Where the Copper stands (`@copper`, 1.11.1)

A capture in the middle of a frame finds the Copper somewhere in the list it took at the frame's start. Up to 1.11.0
the host ran the list at COP1LC again from clock 0 - right as long as COP1LC had not been written in that frame.
`arek host state` now writes `@copper PC N INS1 INS2` from the capture's `r copper` (COPPC, the words of the instruction
fetched - a capture made before 1.11.1 does not say: 4 -, COPINS1 / COPINS2), and the first frame's map starts the
Copper there (`ArekBus.cap_*`: a WAIT goes on waiting, a MOVE that is whole has been made) and the sprites as the
capture's registers have them on its line (the DMA's pointers, VSTART / VSTOP from SPRxPOS / SPRxCTL, data running
between the two); the display's Copper alike (`ard_copper_state`). The next frame starts at COP1LC as always.
Tower Assault's level 48: the VBL handler set the game's list for the next frame, the capture stopped on line 164 -
the host mapped the rest of the frame with the new list's five planes (the wait loop 12 passes a line, the original
15). Make the state again with `arek host state` (the capture itself has the values already).

### User mode: two stack pointers (`@sp`, 1.4.0)

A game that runs in user mode (Alien Breed: Tower Assault from its loader on: USP $C7FB00, SSP $C7FF00) puts an
interrupt's frame and its handler's pushes on the supervisor stack. The translation's `M68` has `osp`, the stack
pointer of the other mode, and `split`, set when both are known: state.txt's `@sp SSP USP` line (`arek host state`
writes it from the capture's `r cpu` - A7 is the active pointer, the stored ISP or USP the other one; a capture made
before 1.4.0 has them in its capture.log, which is read) or a `move.l An,usp`. Then `move to SR`, `andi / ori / eori
#,SR` and `rte` that change S swap a7 and `osp` (`sr_write`), an interrupt or a TRAP from user mode enters on the
supervisor stack (`sr_super`), and `move.l usp,An` reads `osp`. A host's own code that loads SR keeps `sr_set` (no
swap). Without `@sp` (a zeroed `M68`, an older state) there is one stack, exactly as before 1.4.0 - a game that stays
in supervisor mode is not touched either way.

A privileged instruction in user mode (1.13.4): with both stacks modelled, move to SR, andi / ori / eori to SR, rte
and move USP check S first - in user mode they are exception 8, as on the 68000: SR and the instruction's own address
onto the supervisor stack, S set, T cleared, on at the vector $20; 34 clocks with the bus cycles of a TRAP (Moira:
`SYNC(4)`, the frame's three words, the vector's two, two prefetches), a 34-clock variant of the instruction's row in
the bus table. Shadow of the Beast III's loader enters supervisor mode that way (`move.l a0,$20.w ; move #$2700,sr`
with a0 = the next instruction) - without the exception every register write behind it was 9 colour clocks early and
the frame was missing from the stack. The vector's target has to be a root (`arek discover` finds it). A handler that
returns with an rte in supervisor mode lets the instruction run; one that returns in user mode would take the
exception again for ever - the run stops with a message. Without `@sp` the modes are not modelled and nothing checks.

### Register writes as vAmiga times them (1.5.2)

Measured on Tower Assault's boot against vAmiga's bus log (ABTA KIT-GAP G7):

- a CPU write to DMACON takes effect in the bus map 2 colour clocks after the write's slot, DIWSTRT / DIWSTOP /
  DDFSTRT / DDFSTOP / BPLCON0 4 clocks after it (vAmiga `recordRegisterChange`, OCS Agnus). A Copper that waited in
  FETCH with COPEN off then takes the first free clock, an odd one too - `move.w #$8380,DMACON` at h 52: the Copper's
  first fetch in 61, the CPU's next access waits (11 colour clocks, as vAmiga; the kit had 10);
- a COPJMP1 / COPJMP2 by the CPU makes the Copper ask for the bus from the next clock: a free even clock, the fetch two
  clocks later (vAmiga `COP_REQ_DMA`); the old list's next fetch is dropped;
- a read of a write-only custom register (all but $002-$01E and $07C) writes the word on the bus into it and returns
  that word (vAmiga `peekCustomFaulty16`, from UAE): `tst.w COPJMP1` restarts the Copper;
- the vertical DIW flip-flop goes off on VSTOP or on line 312 and on at VSTART, and a frame passes it to the next: after
  a short frame (312 lines) with a VSTOP beyond it (Tower Assault's DIWSTOP $40C1 = line 320) bitplane DMA and the
  picture continue from line 0. After a start from a state the flip-flop is not known: the window decides, as before.
  `arek render` (one frame from a capture) keeps the window.

Tower Assault's boot (`tools/pcs_cmp.sh` of the project: 74 passes of 17 instructions from $70008, frames 844-1175) is
equal to vAmiga clock for clock (1.5.1: 1 of 74).

1.5.3: the bus map opens a line's fetch window at DDFSTRT also without planes, and a BPLCON0 written inside it (by the
Copper or the CPU, + 4 colour clocks) changes the planes from there to the window's end, the groups aligned to DDFSTRT
(the logo's Copper list sets BPLCON0 $C204 in slot 132 of line 0: hires 4 planes from 136). Tower Assault's boot to frame
2599 (`pcs_cmp.sh 54 1760 70326 7012c c008ca`): 113 358 of 113 361 passes equal (1.5.2: 1 806). The picture keeps its
decision at DDFSTRT (the logo resets the bitplane pointers after line 0, so nothing visible differs).

### The field and the master clock of a capture (`@lof`, `@clock`, 1.5.3)

- Without LACE a field keeps its length, as vAmiga's (`if (lofToggle) lof = !lof`): Tower Assault leaves its logo's
  interlace in a short field and plays on 312-line frames. Up to 1.5.2 every field became long again without LACE (G35,
  Alien Breed II) - `HOST_LOF_LONG=1` keeps that. A write to VPOSW sets LOF (the length from the next frame on).
- `arek host state` writes `@lof N` (the capture's field, from `? agnus beam`) and `@clock C` (the master clock). The host
  starts in that field and puts the E clock on the emulator's clock (vAmiga `(clock >> 2) % 10`): its absolute axis
  counts frames of 71 051 colour clocks, which equals the emulator's clock only while every frame was long (SWIV's
  captures: 0 colour clocks apart; Tower Assault's level: 1 591 951, the E phase 2 off). The CIA's E phase is taken on
  that axis (2 x frame + clock took every frame as long: 4 off after a short one).
- `@audio`'s PERFIN is kept as its distance from the capture's clock on the host's axis (it was the master clock
  itself: 1.6 million colour clocks back for Tower Assault, Paula's period in another phase, a word a line early).

Measured on Tower Assault's level 1 (state at frame 8900, `lv1.st`; ABTA KIT-GAP G8): the wait loop and the VBL of
frame 8902 equal to vAmiga (the VBL took `beq` instead of `tst.w`, the stacked PC $C0A39E for $C0A398) - 1 282 passes
of the loop, the VBL and the tick equal (1.5.2: 2); the next difference is in frame 8902's VBL handler (10 colour clocks).

### Input lines at the original's breakpoints (`--inputs-pc`, `--inputs-index`, 1.6.0)

`arek trace run --inputs` takes the next line at the first hit of ANY of its breakpoints on lines 0-99 of a frame. Tower
Assault traces with breakpoints at its VBL entry ($C008CA, line 0) and its tick ($C00ACE, line ~59); the VBL handler
reads JOY1DAT before the tick, so a host that took the line at TICK_PC saw every input a frame late (ABTA KIT-GAP G10).
`host_trace ... --inputs-v 0:99 --inputs-pc c008ca,c00ace` takes it at the first pass of any of these pcs (inside
interrupts too), as the original. A frame without a hit in the window takes no line (Tower Assault frames 8513 and 8514,
the VBL at lines 136 and 117): from a state captured in frame F, `--inputs-index $(arek trace inputs-index ORIG.vtr
--frame F)` starts at the line the original had reached (6 299 for Tower Assault's level 1, not F - first = 6 301).

### A level still pending at the rte (1.7.0)

A handler's rte is an instruction boundary: Moira's next `execute()` checks the IRQ before the instruction at the stacked
PC, so a level still pending - Tower Assault's VBL handler raises COPER itself (`move.w #$8010,INTREQ`) - is taken at
once. The host ran one more instruction of the interrupted code first (6-9 colour clocks late, another instruction
interrupted; ABTA KIT-GAP G11) and recorded the pc reached after the rte before the rte's end (10 colour clocks early).
tests/data/irq_after_rte.s: 71 colour clocks from the handler's last VHPOSR read to the next entry, the same stacked PC,
in all 341 records on vAmiga - and now in the host.

### The blitter's words in time (1.10.0)

The runtime works an area blit out at the BLTSIZE write, word by word in memory. Up to 1.9.1 the host took that as
written: memory held the whole blit from that clock on, where the original's blitter was still on its way. From
1.10.0 the words reach memory when the blitter writes them:

- the runtime tells the host every D word before it stores it (`blit_wr_hook`, `BLIT_HOOK` in `arek_host_pre.h`) and
  the blit's end (`blit_end_hook`); the host puts the words that were there back and keeps the new ones in a queue;
- the bus model steps the blitter's microprogram slot by slot and calls `ArekBus.blit_wr` where a D word goes out
  (vAmiga's SlowBlitter: the word held since the round before, the first round's write is locked, the last word goes
  out in the step that ends the blit); the host stores the queue's next word there. The blitter is brought up to the
  CPU's clock at every bus access and at every instruction boundary, so a record, a CPU read of the target and a dump
  see the original's memory;
- the picture: the lines the beam has passed are drawn before a word is stored, and in the line the beam is in a
  bitplane word fetched before the store keeps the word that was there (`ard_wrote` / `ard_rd_at` in
  `arek_display.h`: a plane's fetch slot in its unit of 8 against the store's slot);
- a new BLTSIZE writes at once what an unfinished blit has left. Line mode has no slots in the model: at once, as
  before. `HOST_BLIT_NOW=1` writes every blit at once (the same slots and times; for a comparison).

Measured on Tower Assault: a VBL handler entered while a glyph is being drawn - the original has 3 of its 11 rows in
memory at the record, the host had 11 (boot scenario: the 5 records with another chip RAM hash are equal; without
the stack page 8873 / 8873). Level 29: an object drawn by blits beside the fetch of its three lines, 32 pixels of a
frame - equal. Not done: the CPU's own writes to a line the beam is in (drawn with the line's end, as before); a
blit that reads a word it wrote a round before sees the new word (the hardware the old one).

**A blit across the frame's end (1.20.2).** Two places took a blit's words out of their time there:

- the frame's roll. The host closes the picture's frame (`ard_until(ARD_LINES)`, `ard_frame_start`) and then lets the
  bus model roll (`arek_bus_frame`), which first brings the blitter up to the old frame's end. A D word between the
  CPU's last bus cycle and the frame's end reached the host there - with its line of the old frame (311, 312) and
  the display already in the new one: the display drew the whole new frame at that moment, and nothing the blitter
  or the CPU did in that frame was in its picture. The host now brings the blitter up to the frame's end before it
  closes the picture's frame (no instruction runs in between: the words reach memory at the same point of the
  program);
- a DMACONR read whose bus cycle is carried over the frame's end. BBUSY is taken from a copy of the model that plays
  the roll and the carry (1.0.73). The copy kept the host's `blit_wr` and `blit_irq`: playing it stored the words the
  blit had left for real - they were in memory at that read, lines before their slots - and could set the BLIT
  request's time from the copy's slots. The copy has no callbacks now.

Measured on Turrican II (the grid drawn over a level's end, 201 frames with 5 760 cells): in 6 frames the display had
drawn the whole frame before the cells of beam lines 1 - 25 (51 cells) - none now.

**Translate again** (the hooks are in the runtime); a translation made before 1.10.0 runs as before, every blit at once.

### A list rebuilt every frame: what asks for a new map (1.10.1)

The bus model keeps the words the Copper fetched in a frame and works the frame's map out again when the CPU changes
one that is still to come (1.7.3). Shadow of the Beast III rebuilds a list of 2 300 instructions every frame while the
Copper runs it: a new map at every byte written, 0.45 s a frame (27 times the run time), and the records (4 096
fetches, 512 writes) full long before the frame's end. From 1.10.1:

- a write is one word (the runtime's hook comes a byte at a time) and counts only when the word has changed - a list
  written again with the values it had asks for nothing;
- the data word of a MOVE the map does not read is not kept: a colour, a bitplane pointer, BPLCON1-3, a modulo,
  BPLxDAT, a COPJMP strobe, a MOVE that stops the Copper. The first words, the WAITs and the MOVEs to DMACON, DIW,
  DDF, BPLCON0, the sprite registers, COPxLC and INTREQ are;
- the records are kept by address (12 288 words, 8 192 writes a frame);
- the two control words the sprite DMA fetches are kept like the Copper's words: written before their fetch they ask
  for a new map, behind it they are read as they stood;
- a word the blitter stores in the list (in time, 1.10.0) reaches the model with the store's slot.

Measured on that game (its translation, 5 500 frames from the loader): 581 s -> 29 s; 119 maps worked out again in
the whole run; a frame keeps 2 940 words and 29 writes at most. The maps of frames 0 - 4 419 are 1.10.0's but for
one frame (4 310, the first with the game's list: sprites 0 and 1 on lines 156 - 222; 1.10.0's record of writes was
full there) - not measured against vAmiga yet. Tower Assault's scenarios unchanged (boot 8873 / 8873, level 29 8832 /
8832, six levels). `HOST_STATS=1` prints the counts at the end of a `host_trace` run.

### The map when it is looked at (1.13.3)

The title and the menu of the same game rewrite 349 words the map reads every frame - in lines 4 - 39, while the Copper
fetches them from line 66 on. Each write worked the frame's map out again: 214 maps a frame, 0.27 ms each, 14 frames a
second (natively and in the browser; the game itself ran 184). The map can only be another from the changed word's
next fetch on, so the bus model keeps that slot (`ArekBus.dirty`: the word's first fetch of the frame when it is still
to come, the next slot for a word that was fetched and will be again - a list run in a loop) and works the map out
once, before anything looks at that slot: a CPU access (`arek_bus_access`), the blitter (`arek_bus_blt_advance`), the
frame's end (`arek_bus_frame`, and the host before its `--own` dump), the host's look at the Copper's interrupts
(`arek_bus_fresh(b, slot)`). The words written meanwhile are in the write record as before; a map asked for by a
register write (`arek_bus_cpu_reg_at`) takes them along. Measured on that game from the loader to the title, 5400
frames: 220 064 maps -> 1 212 (220 451 writes kept back), the title's 1000 frames 60.6 s -> 3.2 s; the trace and the
bus map of every frame byte-equal to those with a map at every write; the page in a headless Chromium keeps its 50
frames a second in the title (12.6 before). `HOST_REMAP_NOW=1`: a map at every write, as
until 1.13.2 (for a comparison); the model's own switch is `ArekBus.lazy` (the host sets it).

### A level rises when its request and its enable are there (1.10.0)

The host hears of a request (VERTB, a CIA, Paula) at the instruction boundary behind it, of the CPU's INTENA write at
the write itself - so the two can reach it in the other order. A level then took the time of the request the host
heard of last. It rises at the later of the two: the host keeps when the CPU set each INTENA bit (`H_ENA_T`) and a
level that goes on is not on before the enable of the bit that asks, or of INTEN. Tower Assault, level 29 from the
boot, frame 9365: `move.w #$C000,INTENA ; rts` with the write in colour clock 9 and VERTB waiting since clock 0 - the
handler is entered behind the rts as in the original (the host: before it, 8 colour clocks early).

### A read in a DMA slot; an audio request's time (1.7.1)

A read of unmapped memory sees the DMA of its own slot: Moira reads one colour clock into the bus cycle (`sync(2)`, then
the access), and Agnus has run that slot by then (ABTA KIT-GAP G13: Tower Assault V31, frame 8915 - the prefetch in slot
108, the read at 110 gives BPL5's word fetched there, $199E; the host took slot 109's, BPL3's $0000, and two object tables
went apart a frame later). With 4 lowres planes a read never starts in a bitplane's slot (tests/data/floating_bus.s: the
same 768 words either way); tests/data/floating_bus5.s has 5: 767 of 768 (650 with the slot before). The one left reads
on the frame's last line (vAmiga $0000, the host the prefetched word) and is open. `HOST_OOB_DEBUG=1` prints the slots
each read looked in, `=2` the words around it and the bitplane pointers.

An audio interrupt request (level 4) is on the IPL pins from the Paula model's time (vAmiga's AUDxIR + DMA_CYCLES(1)) -
it was taken from the instruction boundary where the host ran Paula up to now, up to an instruction late (ABTA KIT-GAP
G14: V50, frame 8930 - the level-4 handler after a jsr instead of before it, +16 colour clocks, an object's graphics
apart six frames later). tests/data/aud_irq.s: AUD3 blocks of 3 words at period 123, a main loop of mixed instructions,
the handler stores VHPOSR and the stacked PC - all 512 vAmiga records (43 before). `HOST_IRQ_DEBUG=N` prints the first N
interrupt entries (1: 12) with the request's and the IPL sample's times.

A write to unmapped memory takes no slot either (1.7.2, ABTA KIT-GAP G15): vAmiga's poke of MemSrc::NONE only puts the
word on the bus. The translation's write calls `oob_write_hook` (`recomp --oob bus`), which takes its cycle back as a
read's; a data cycle of the same instruction the translation did not ask for - clr's read before its write, a peek of
the same address - takes none (`arek_bus_pat_oob`). Tower Assault V33, frame 9158: `clr.b (a1)` with A1 = $8078D0A7 in a
line with 5 lowres planes took 8 colour clocks instead of 6 and the run went apart a frame later; fixed, 730 records to
frame 9388 equal with whole-RAM hashes. tests/data/oob_write.s: 8 kinds of write to $200000 at 128 places - 768 of 768
(23 before). A translation made before 1.7.2 keeps the old runtime: translate again.

The Copper's list as the CPU changes it (1.7.3, ABTA KIT-GAP G16): vAmiga's Copper fetches its list from RAM as it
stands; the host's bus model works a frame's Copper out at the frame's start (and again at a CPU write to a register
that steers DMA). A CPU write to a word the Copper fetches later in the same frame now reaches the model
(`chip_write_hook` / `chip_wrote_hook` from the translation's runtime, `COP_RAM_HOOK` in arek_host_pre.h): the word
before the write and its slot are kept (`arek_bus_ram_write`; a fetch before that slot reads the old word when the frame
is worked out again) and the frame is worked out from the write on (`arek_bus_remap`). Tower Assault V29, frame 9489:
the split's WAIT rewritten from line 83 to 81 while the Copper waited on line 52 - in the host the Copper's MOVEs came
two lines late, the CPU 8 colour clocks behind by line 85, 44 by line 197, the object tables apart from frame 10036;
fixed, 2356 records to frame 10277 equal (one RAM snapshot during a blit apart). tests/data/cop_ram.s: 129 of 129
vAmiga records (none before). Translate again: the hooks are in the runtime.

clr and Scc read before they write (1.7.4, ABTA KIT-GAP G17): Moira's 68000 clr / Scc make a read of the operand,
then the prefetch, then the write. In a custom register the read has an effect - a write-only register takes the word
on the bus (peekCustomFaulty16, 1.5.2) - so the translation reads there first (`rmw_read8/16/32`; elsewhere the read
changes nothing and is not made). Tower Assault's sound handler clears AUD3VOL with `clr.w $dff0d8`: vAmiga writes
$33FC (the prefetched next opcode) and 0 four colour clocks later; the host wrote one 0 and 75 frames of the scenario
set's sound went apart. V02: 1573 of 1573 sound frames (1572 before). tests/data/clr_wo.s: clr.w / clr.b / st of
AUD0VOL and clr.w COLOR00 give vAmiga's two writes ($303C, then 0 or $FFFF 4 colour clocks later). Translate again.
In a CIA the read is made too (1.13.5, Shadow of the Beast III KIT-GAP G11): it is an access of its own with its own
wait for the E clock, so `st (a5)` / `clr.b (a5)` on a CIA register take 16 clocks more than a `tst.b (a5)` (the write
behind a read and a prefetch always waits 12) and the byte lands that much later. The game's loader deselects the
drive with `st (a5)` on CIA-B's PRB; with the write 6 colour clocks early one byte of the disk less had passed under
the head, and every read behind it ran 56 colour clocks late - DSKBLK a line off in a quarter of them. A read of the
ICR by such an instruction clears it, as on the machine.

The boot from the disks (1.7.5, the rest of ABTA KIT-GAP G7), measured on Tower Assault instruction by instruction
against vAmiga from the loader's entry (frame 844) to the game:
- a module's instructions take the module's bus rows (`BUS_UNIT`): its TICK names its table, the main translation's
  bus_tab_row asks it first. The loader at $C000A2-$C000B8 shares its addresses with the game's code in the main image
  and was timed by the game's rows (16 colour clocks late at $C002BC, frame 1210); the host's tick_hook keeps the unit
  across an interrupt taken inside it.
- the next frame's first lines (premapped behind the frame's end) are mapped again with the write that asks for it - a
  DMACON $83D0 on line 310 was not in the registers yet (no Copper on line 0, 7 colour clocks) - and after a COPxLC write.
- the display's Copper stands without COPEN (vAmiga: no bus for it; arek_display.h and arek.display alike, DMACON 0 =
  unknown runs it as before), takes a COP1LC / COP2LC write at once in a frame that began with Copper DMA off
  (Copper::pokeCOP1LC, activeInThisFrame), and a COPJMP1 / COPJMP2 by the CPU restarts it at the strobe
  (`ard_copjmp`). The game's new list (BPLCON0 without LACE) ran in frame 2598 only on vAmiga; the host toggled the
  field (313 lines, vAmiga 312) and the E clock's phase was 4 CPU clocks off from frame 2600.
- the CIAs as vAmiga decodes them (register = A8-A11, CIA-A where A12 is low, CIA-B where A13 is low, Memory::peekCIA8
  / pokeCIA8); a word access is one access with one wait for the E clock (`cia_read16_hook` / `cia_write16_hook`,
  CIA_HOOK16; peekCIA16: $FF for a CIA not selected; 1.13.2: a byte no CIA is selected for - both where A12 and A13 are high - is the
  instruction register's, the word at `h_pc0()`, as vAmiga's `getIRD()`); the 24-bit TOD counters (CIA-A at line 5 clock 84 of every
  frame, CIA-B at clock 102 of every line; latch on the high byte, stop / start by the writes, the alarm sets ICR bit
  2). The capture prints `? ciaa tod` / `? ciab tod`, `arek host state` writes "@tod CIA COUNTER ALARM LATCH FROZEN
  STOPPED"; a state without them reads $FF there as before. Tower Assault seeds its random numbers with
  `move.l $BFD802,d0` (CIA-B's TOD low byte twice, $FF beside it): equal now (the state was apart from frame 2600).
- a write to CIA-B's PRB reaches the drive at the E clock's sync point, one colour clock before the end of the access
  (vAmiga writes the CIA there): a drive selected with its motor in the colour clock of a byte turns for that byte -
  the game's first read came 56 colour clocks late (the line with three disk slots 19 lines off).
- a disk change puts the head at the track's start (vAmiga DCH_INSERT: head.offset = 0): the first read of disk 2
  began with another sector.
Tower Assault's boot scenario (boot2, 8873 records, from the loader's state to frame 10277): state 99.1 % (0 % before,
the first difference at frame 4507 now - a blit's timing in the game, as below), picture 5/5, sound 99.8 % (66.8 %).
The level scenarios are unchanged (V02, V05, V10, V20, V33, lv1). Translate again and capture the loader's state again
(the TOD).

A PC-relative operand is a read of the program stream (1.7.7): Moira reads it with the fetch function code and the
instruction's bus pattern holds it as a prefetch; the translation read it as a data access, which took the pattern's
first data cycle. In `move <d16(pc) or d8(pc,xn)>,<memory or register>` (42 shapes) that cycle is the write's, and the
write itself came last, behind the final prefetches. Tower Assault's player starts a channel with
`move.w $c19454(pc),$96(a6)` (DMACON $8008): vAmiga's write in slot 224 of line 17, the host's in slot 0 of line 18,
channel 3's first word three lines later and the CPU beside it 2-8 colour clocks off from frame 4505. The translation
now reads such an operand with `rd8_pc / rd16_pc / rd32_pc` (BUS_PCREL): with a pattern the host's bus_access_hook
makes no cycle for it. boot2: all 8873 records at vAmiga's colour clock (62 were not), state 99.7 % (99.9 % without
the stacks), the differences left are five snapshots of chip RAM and the stack page from frame 9811. Translate again.

Known: a blit's writes land earlier than vAmiga's (a record taken while a blit runs - V50's VBL at line 0 during a blit
started on line 311 - shows its rows written; the next record agrees); a level taken inside a wait loop the translation
runs as one step (`btst #6,DMACONR` / `bne`) can stack the loop's other instruction (same time, another PC).

### The input line at a capture (`@input`, 1.7.0)

`arek trace run --inputs ... --capture-at F` records where VAHL_INPUTS stood at the stop: cpu.json `inputs_taken` (lines
taken, the stop's own hit included) and `inputs_frame_taken` (the stop's frame has had its line), counted in the run's
own trace. `arek host state` writes `@input N T`; host_trace with `--inputs-v` starts there (unless `--inputs-index`):
line N goes in at the next hit, and not in the state's frame when T = 1. EVERY breakpoint hit in the window takes a line -
the capture address's too: in Tower Assault's V11 run $C00ABC alone took it in frames 8562 and 8587 (the VBL came below
line 99), so a comparison run without that breakpoint was two lines behind. `arek host state CAP OUT --inputs-pc PC...`
counts only those breakpoints' hits (the comparison run's; the state notes when the stop address took lines alone);
the comparison run and host_trace's `--inputs-pc` then name the same set. A capture made before 1.7.0 is counted from the
trace next to the capture folder. `HOST_INPUTS_DEBUG=1` prints where host_trace takes each line.

### `host_trace --range` (1.5.3)

`host_trace STATE OUT.vtr FRAMES ... --range START:LEN[h] ...` writes these ranges instead of 0:MEMSZ and slow RAM (hex,
`h` = a hash, as `arek trace run --range`; several after one `--range` or comma-separated; chip and slow RAM, else 0):
Tower Assault's stacks at the top of slow RAM are left out with `0:80000h c00000:7f000h c7f000:1000`.

### The display's log of a run: `host_trace --displog` (1.22.0)

`host_trace STATE OUT.vtr FRAMES ... --displog PREFIX` writes what the display model did in every frame of the run
(`arek_displog.h`): `PREFIX.dl` - a header (`ARDL`, version 1, 313 lines, 456 columns), then per frame every display
register write (`W`: line, cycle or `$ffff` from outside the Copper, register with bit 15 set when the Copper made
it, value), every line's bitplane fetch (`L`: line, planes, hires, words, the two playfields' first columns,
BPLCON0-2, BPL1MOD, BPL2MOD, DDFSTRT, DDFSTOP, DIWSTRT, DIWSTOP, the six pointers) and the frame's end (`E`: its
number); `PREFIX.px` - per frame and line 456 bytes of the playfield's colour index **before** sprites and priorities
(253 no bitplane data, 254 not drawn, 255 outside the window) and 456 words of the sprites' bits (channel k at bits
2k), covered or not. 3 bytes a pixel, 428 KB a frame. Lowres lines only. The log hangs on three hooks the model has
from 1.22.0 - `ard_wr_cb` (every write as it takes effect), `ARD_SRC_I` / `ARD_SRC_S` (the pixel's sources, filled
only when the pointers are set) and the frame's end; without `--displog` nothing is allocated and the picture, the
trace and the self-tests are what they were. `arek scene analyse PREFIX` reads it (`docs/SCENE-ANALYSE.md`).

### Reads of unmapped memory: the floating bus (`recomp --oob bus`, 1.5.0)

On an A500 nothing answers at $200000-$BFFFFF (outside chip, slow RAM, the CIAs and the custom chips); vAmiga gives
such a read `Memory::dataBus` - the word the last bus cycle moved (MEM.UNMAPPING_TYPE FLOATING, its default). Tower
Assault reads $2A25E0 in some levels and gets $0240 (the prefetched `andi.w`), $FFFF or $E7FF (bitplane words).
`--oob stop` (the default) ends the run there, `--oob zero` gives 0, `--oob bus` gives the same word as vAmiga:

- the CPU's last bus cycle: a prefetch read the word at pc + 2 + 2 * (the instruction's program-stream reads before
  this access) - `move.w (a3),d0` the next word, `move.w $200000,d0` the word after its address; an operand read or
  write moved its value (`move.w d2,-(a1)` then a read gives D2), a byte its low half;
- unless DMA moved a word after that cycle and before the read: a bitplane word (the display model's pointers), a
  sprite or Copper word (the bus map's `dma_at`), an audio word (Paula), a disk word. A blitter's word is not known: the
  model takes the word before it and counts the read in `H_OOB_GUESS`;
- the read takes no slot and does not wait (vAmiga does not ask Agnus for the bus): 2 colour clocks. A byte read gives
  the word's low byte; a write is dropped and its word stays on the bus.

Measured with `tests/data/floating_bus.s` (4 bitplanes, a sprite, an audio channel, the Copper; 768 reads of $200000 in
8 forms across the frame, one per line): the host with `-DHOST_IPL_MODEL=1` gives the same 768 words and the same VHPOSR
after each as vAmiga 899da5d. Without HOST_IPL_MODEL the program-stream reads are counted from the instruction's words
(coarser). A translation without a host (the verification driver) gives the last data word the CPU moved. Limits: a
Copper write to a bitplane pointer on the read's own line, before the read, is not seen.

What answers where (1.5.1, vAmiga's A500 map): chip RAM and its mirrors up to $1FFFFF, the CIAs at $A00000-$BFFFFF
(their mirror $A0-$BE included), slow RAM, the custom chips at $DFF000 and their mirrors - from the end of the
translation's slow RAM to $D7FFFF, $D80000-$DBFFFF and $DE0000-$DFFFFF (the register: address & $1FE, reads and writes;
Tower Assault reads JOY0DAT as $C8xx0C). A translation without `--slow` keeps $C00000-$D7FFFF outside, so a missing
`--slow` still stops. Outside: $200000-$9FFFFF, $DC0000-$DDFFFF (the clock), the ROM and its mirror ($E00000-$E7FFFF,
$F80000-$FFFFFF - no ROM in a translation) and the rest.

## Instruction times equal to the original's: `-DHOST_IPL_MODEL=1` (1.0.50 - 1.0.60)

Without the switch a host is exact in frames and close in lines: an interrupt is taken at the first instruction end
after its event. A game whose behaviour depends on WHERE in a line or in a loop an interrupt lands (a loader's poll
loop, a raster split made by the CPU, a counter read in a handler) needs more, and the switch turns on what was
measured against vAmiga instruction by instruction (`arek trace run --break PC...`, host_trace `--pclog`):

- the interrupt level is sampled in one particular bus cycle of every instruction and reaches the processor three
  colour clocks after INTREQ / INTENA change; the entry takes its 44 clocks in Moira's order of idle clocks and
  accesses; VERTB is requested at colour clock 0 of the frame, a CPU write to INTREQ / INTENA lands a clock after its slot;
- a CIA access waits for the E clock (10 CPU clocks, its position at a frame's start = 2 x frame mod 10) and its
  write lands after the wait; a timer's interrupt is requested in the E cycle its counter reaches 0; a start that also
  loads the timer (the high byte in one-shot mode, FORCE LOAD) counts one E cycle later;
- VHPOSR / VPOSR: the position of the access's slot plus five colour clocks, the line number changing at clock 2;
- Paula takes a CPU write to DMACON two colour clocks after its slot and one to INTREQ after one (a channel switched
  on in the last two slots of a line starts in the next line);
- a CPU write to DMACON, DIWSTRT / DIWSTOP, DDFSTRT / DDFSTOP, BPLCON0 or COPJMP re-plans the rest of the frame's
  slots; an idle Copper takes a new COP1LC;
- every instruction's bus cycles in the processor's own order (the bus patterns of `arek recomp --bus-table`,
  docs/BUS.md) - the translation must be regenerated with the kit that builds the host.

`HOST_BUS_PAT=0` in the environment (host_trace, the native engine) switches the patterns off, to see what they
change. The state a comparison starts from must be the original's at that frame, with its frame number
(`arek trace run --capture-at`, docs/HEADLESS.md), and the inputs of the original's run (`M` / `m` for port 0's
button). Measured on SWIV's boot with `-DHOST_FLOPPY=1`, from the capture to the title (1 824 frames, 45 disk reads,
the music's level 6 interrupts): 22 780 instruction times of 22 780 at 14 addresses, 1 687 863 of 1 687 863 at 28
addresses over the first 600 frames. Not measured: the interrupts of the blitter and the audio channels (the Copper's: Turrican II, 1.0.70 above).
