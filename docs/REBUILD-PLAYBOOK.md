# REBUILD-PLAYBOOK - a whole game in the browser, the method the rebuilds settled on (kit 1.0.20)

`docs/METHOD.md` says how to read a disk and translate a routine; `docs/HOST.md` describes the host and the engine;
`docs/WB-RECIPE.md` the display and sound stack. This page is the path BETWEEN them: the order of the milestones, what
each one needs from the kit, and the lessons three rebuilds paid for - Alien Breed II (Opus, 2026-10), Superfrog
(Sonnet, 2026-10) and Turrican II (Sonnet to M5, Opus from M6, 2026-11; 29 kit gaps, all fixed by 1.0.19). Every lesson
here was measured in one of them; nothing in this page is game data, and every address a new game needs is measured
again. An agent starting a new game reads this page after `arek-agent.md` and before writing its own plan.

## The knowledge base (kit 1.0.25)

When a knowledge base is set up (`AREK_KB`: `arek kb search`, `get`, `add`; the same as the MCP tools `kb_search`, `kb_get`,
`kb_add`), it is part of the method:

- **before working around a problem**, `arek kb search` with the words of what you see (the log line, the divergence, the
  address); a record of another game that matches is a lead - its fact is a hypothesis for your game, re-measure it;
- **after every milestone**, `arek kb add` what you learned that the next game can use: a problem and how it was found and
  solved, a game or engine fact with its measurement, a procedure. One lesson per record, English, short, no game data;
- **a kit gap** goes to `docs/KIT-GAPS.md` and to the kit session as before; when the kit fixes it, its record says the
  version (`status: fixed`, `fixed_in`).

Proposals land in the base's inbox and become records after review. A brief that measures a model on a clean start
(no knowledge of other games) leaves `AREK_KB` unset.

## Tasks with stacks of their own, and the CPU itself (kit 1.0.26)

A game that switches tasks by loading another a7 and doing `rte` or `rts` (a scheduler with a ring of task records) needs
`arek recomp --resume`; without it the stacked PC of a sleeping task is not an entry and the run stops at `unknown
routine`. TRAP handlers are found through their vectors at run time: make them roots. When the translation and the
original differ in a way no routine explains, `arek difftest` tells whether the kit's 68000 is at fault before anyone
reads the game's code.

## The milestones

| | milestone | done when | the trap the rebuilds met |
|---|---|---|---|
| M0 | inventory | hashes, boot block, `arek adf map/regions`, the crack's layers, the input sequence that leaves the intro | `arek shot` / `bpstate` times are seconds, not frames; a crack shows several screens each waiting for a mouse click |
| M1 | packers and the boot chain | every stage unpacked and equal to RAM byte for byte (`arek bpstate` + `arek diff`); the catalogue, the main file, its address | an unknown packer is a decrunch routine to read, not a format to guess; a stage that is not a plain decrunch (a loader jumping through a table) |
| M2 | code | `arek walk`, `hwscan`, `xref`, `arek roots`: entry, main loop, VBL, interrupts, frontiers listed; the loop and the VBL confirmed with breakpoints at run time | the crack's trainer hook crashes the game after the intro (NOP it in measurements, replace it with an extern in the build) |
| M3 | translation | `arek recomp --timing --bus-table --auto-soft` of the resident code, `arek host copy`, host_trace equal to the original's trace with and without input (`arek trace run --inputs` + `arek fuzz`; line 0 in the same frame on both sides: `arek trace inputs-frame ORIG.vtr` gives it, `host_trace --inputs-first` takes it); `--cover` | overlays: one module per area at a time, two simultaneous modules = two `--overlay` areas; an audio interrupt the game needs from frame 11 on |
| M4 | the chipset from the kit | `arek selftest bus/audio/display` 0 disagreements, `arek render --compare` 0 px, the host's picture = the emulator's shots | a frame-exact input shifts the frame numbering by one against the recording |
| M5 | parity of the first level | `arek parity suite.json`: state 100 % tick by tick, picture and sound measured and the differences explained; AND a boot from the disks compared with the original's RAM at the first passes of the main loop | the original with `--inputs` needs a breakpoint with a small v (a spin loop records 800 000 passes); VAHL_REGLOG logs from the run's start (cut it); **a parity scenario that starts from a captured state never runs the game's initialisation** - Turrican II built a table wrong at start (kit 1.0.23's `move.l (-16,a4),(a4)+`) and every scenario passed, because the captured state already held the original's table |
| M6 | the whole game natively | every level and transition natively from the disks through the host's disk extern; the game's own unpacker as an extern; module discovery (below) | a self-modifying unpacker (a C port verified against `arek t2` byte for byte); the module registry built from the base of the overlay, not from the entry address |
| M7 | web | `arek host engine --thread`, native = wasm (chip RAM hash after thousands of frames), the page by `WB-RECIPE.md`, the disks chosen by the visitor, `arek web seal`, `arek web test/replay/smooth` | timing: interrupts, a blit over the frame's end, the disk's load times (below); module coverage (random input never reaches bosses, ends, the story) |
| M8 | the public build | two builds from one commit (public and test with Debug), English only, no comments, no name, no support block, `arek web check`, deployed to the test area first | see the checklist at the end - Turrican II reached M9 with none of it in its build script |
| M9 | Enhanced | the scene record from the engine, smooth motion at any display rate; the wider view and the earlier enemies only when the owner asks | see "Smooth only" and "Margins" below |

Turrican II's wall time: M0-M5 3 h 30 min with Sonnet, M0-M7 30 h 15 min including the kit's releases, M9 two days.
Record the start and end of every milestone, the kit version and the decoder hash, and a model switch with its time.

## Start from the disks without a Kickstart (M6-M7)

The web page must start from the visitor's disks only: no captured RAM, no state of the original in the build.

1. **Measure what the loader hands the main program at its entry**: `arek bpstate --address ENTRY --set-at N` on the
   original - the registers (Turrican II: d0 = the free-memory block chain the boot block built, d1, SR), the stack, the
   Copper list the loader left (the game may append to it and wait for ITS interrupt), what the game reads of ExecBase
   and of low memory `$0-$3FF`. Superfrog's lesson: a game reads low memory through null pointers (an object without an
   animation pointer read `$000006`); log every read below `$400` in the host over all levels and provide ONLY those
   words - never a kilobyte of the emulator's RAM.
2. **A synthetic start state**: zero chip and slow RAM, zero custom registers, supervisor, INTENA = INTREQ = 0, DMACON as
   after the Kickstart (from the reglog), the beam time and the frame counter the original had at the entry
   (`arek_host_engine_node.js` `synthState()`, or `arek host pack` of a folder with an empty `chip.bin`).
3. **An entry routine in the project's externs** (`HOST_ENTRY=game_boot`): read the main file from the disk image by the
   catalogue (`arek_host_disk.h`), build what the loader passed (the memory block, the registers, the Copper list, COP1LC),
   set the stack and call the translated entry. Interrupts through the vectors in RAM (`HOST_L3=host_vec_l3`,
   `HOST_VECTOR_HANDLER`): an intro and a game that rewrite `$6c/$70/$74` at run time need no special case.
4. **The crack's hook as an extern**: the trainer's `jsr` in the main file is translated as it is on the disk and the
   target replaced (`--extern ADDR=game_trainer`) by a routine that writes what the trainer wrote (a level choice, no
   cheats). The page's level choice goes through the same words, set by an event at an exact frame - not by poking the
   game's variables directly (Turrican II: its demo mode drew over the trainer's operands; the words moved to slow RAM
   past the game's memory block).
   A trainer that REWRITES instructions of the game by its options (SWIV's crack: `add` and `addq` into `tst`, a `divu`
   into `bra.s`): `arek recomp --smc ADDR=WORDS` for each place (1.0.66) - one translation for every choice of options,
   not one per choice. Measured on SWIV: 9 000 frames of random play, the trace equal byte for byte to the translation
   of the patched image with the options on and to the unpatched one's with them off.
   A hook whose immediate OPERANDS the trainer writes (the number of missiles, the rate of fire) stays translated
   code with `--live ADDR` per instruction (1.0.67), not an extern that reads them: with the timing model an extern's
   TICKs have no rows in the bus table (its accesses stand in other slots beside DMA) and an interrupt inside it has no
   address to resume at. SWIV with such an extern left the original in two landscapes and stopped in a third.
   **Measured instead of written (kit 1.0.82)**: steps 1-3 for the memory are `arek host boot`. Build the host with
   `-DAREK_FIRSTREAD` and `HOST_ENTRY` = the translated entry, run the game's scenarios from the original's state at the
   entry (`arek host state` of the capture) with `AREK_FIRSTREAD=LOG` each: every byte read before the run wrote it, by
   the CPU (c), the blitter (b) or DMA (d: Copper, sprites, Paula). `arek host boot STATE OUT --reads LOG... --disk
   DF0.adf` takes, of their union, the bytes the state does not hold as zero, finds them on the disks (copy rules with
   an FNV-1a: another version of the disk is refused) and keeps the rest as the residue in `OUT/arek_boot.h`, beside
   `OUT/state` (the state with zero RAM). `-DAREK_BOOT_GO=f_xxxxxx` and `HOST_ENTRY=arek_boot` (natively the disks from
   `$AREK_DF0..3`); a project with more to do (a trainer extern) calls `arek_boot_mem()` in its own entry. Measured on
   SWIV from its capture at $152, seven landscapes x 30 000 frames: 1 648 bytes, 483 of them from the disk in 3 copies
   (the loader at $D95E6 -> $10E, split exactly at the crack's three fixes), 1 307 in the build - the TRAP #0 vector,
   the trainer's bytes at $EE and $7FF00, the memory list at $102 (all four as SWIV's hand-written `game_boot` has
   them) and 1 253 bytes of the crack's screen at $40000-$50000 that the game reads before it clears it (SWIV zeroes
   them; without them the records are equal too - the screen, not the logic); every record of the 137 485 equal to the
   run from the full state (registers, SR, PC, frame, beam). More than 4 KB in the build = data the boot chain
   unpacked: take the entry earlier or port the unpacker.
5. **The disk routine as an extern** (`--extern ADDR=game_read`, `engine_set_disk` images), the game's unpacker as a C
   port when it is self-modifying, and the **load times of the original** for every read and unpack (measured with
   `arek trace`, by arguments, not by a formula): `host_spend(m, cck, 0)` in the extern keeps the main program in the same
   phase against the interrupts as the original - without it the intro's blits came a frame late and the logo broke. A
   fast-load flag (a byte in slow RAM the page sets) skips the spending for the player.

## Module discovery (M6-M7): overlays that the game loads at run time

Levels and the intro are overlay modules loaded into the same area; the translation registers each one by the
fingerprint of its image at the area's base (`--overlay BASE:SIZE`, `--lib --prefix --overlay-module`). Two levels
that begin with the same code (a shared engine at the area's base, the level's own code further on) need a second
window in the fingerprint, `--overlay BASE:SIZE:KEY+ADDR:LEN` (1.12.0) - the sign is an `unknown routine` in ANOTHER
level's file and `arek discover` stopping with "again after it was added"; find the window by comparing the areas of
the two levels (a place that differs between them and does not change while the level runs). The loop that
found every module of Turrican II (its `tools/modules.py`, 160 lines):

1. The host runs with `-DOVERLAY_HOOK -DUNKNOWN_HOOK`; an unknown module or routine dumps the area's image
   (`ovl_<fingerprint>.bin`) and appends `fingerprint base length address` to `unknown.txt`, then exits.
2. A registry (`mods.json`) keeps per module: name, base, roots, `dynamic` sites, `indirect` tables, `jtab` tables,
   `bad` roots. `sync_registry()` turns every new line of `unknown.txt` into a root (a resident address below the
   overlay area goes into the main translation's roots instead).
3. `arek roots IMAGE --base B --json` once per module gives the static candidates (pointer tables, `lea`/`pea` bases,
   immediates, `bra.w` slot tables); `arek recomp --auto-soft --refusals ref.json` drops the ones that lead into data.
4. A refusal's frontiers decide the next try: `jmp $T(pc,dN)` with `bra.w` slots at T → `--jtab`; the same with inline
   code after the slots → `--indirect SITE=T,T+4,...` (one `--indirect` with all tables - a repeated switch replaced the
   previous one); `jsr/jmp (aN)` or `(d,aN,dN)` → `--dynamic SITE` (1.13.1: a `jmp` there is run by a loop in
   the routine's entry - a coroutine of such jumps, an unpacker's bit reader, needs no tail calls of the C compiler,
   which WebAssembly does not make); a table whose slot 0 is unused (`jmp $T(pc,d0)` with
   d0 >= 4) → the slots from T + 4; a routine that still refuses → `bad`.
5. The host is linked; an undefined `_f_XXXXXX` is a resident routine a module calls that the main translation lacks →
   a root of the main translation, rebuilt, linked again (a loop of at most a few rounds).
6. Coverage runs: random input (`arek fuzz`), a walk to the right with jumps and fire, every level started from the
   disks, every level finished at once (a "level complete" flag poked at the start) so the transitions, the bosses'
   screens and the end run, the intro and the story for tens of thousands of frames. Coverage is not proof - say which
   paths no input reached.
7. Native = wasm: `arek_host_engine_mt ... --dump` against the harness after 1 500 / 3 000 / 6 000 frames, chip RAM
   identical; a native build without `--thread` runs tens of frames further for the same N (no marked wait loops), so the
   check line is always the threaded one.

Levels that use data an earlier level left in memory (Turrican II 3-3 drew the pattern 3-2 loaded) start from the
world's first level and finish it at once until the chosen level is loaded - the page's "chain" event.

### `arek discover` (kit 1.0.81): the run-time half of the loop, the same for every game

Steps 1, 2 (the run side) and 6 above are now one command; the translation side (roots, refusals, flow arguments) stays
the project's build, which `arek discover` runs. The project builds its host with `-DAREK_DISCOVER` (no hooks of its own):
the first target the translation does not know ends the run with one JSON line in `$AREK_UNKNOWN` - a routine (exit 40:
the target, and the C file, function and line of the place that met it) or an overlay module (exit 41: base, size,
entry, key, fingerprint, its area dumped beside the record) - after writing the coverage to `$AREK_COVER`. From
1.24.0 there is a third record, a module's routine whose code is not what the RAM holds (exit 42, below).
`arek discover DISCOVER.json` then, scenario by scenario: a fresh folder per run, the same input until the scenario runs
clean (exit 0 and the output matches `clean`, e.g. the frame count); a routine inside the resident ranges is appended
to the project's roots file, one inside an overlay area to its module roots file, a module to `modules.json` with its
dump; an odd target or one outside both is a wild jump - reported with the place, never added; the same target again
after the build means the build did not read the file - stopped. Where every address came from is in `found.jsonl`.
The config, the rules and the record are in `src/arek/discover.py`. SWIV, its 69 run-time roots taken away: see
CHANGELOG 1.0.81 for what the command found again.

A module that is still being loaded when it is first called (kit 1.19.0, Shadow of the Beast III G20). The first call
into an area can come from an interrupt while the main code is still copying the module's files there - the game's
music during a copy of 23 frames; the dump of that moment is half a module and its translation runs into the middle
of instructions. On a host (which counts frames) the run therefore goes on for `settle` frames (the config, or a
scenario; default 50; `AREK_DISCOVER_SETTLE`; 0 = at once) with the calls into the unknown module skipped, and the
area is dumped then - if the module's key bytes are still the same; if they changed, the first dump is kept and
discover says so (the key must be bytes that change last). The record tells `settled`, `changed` (bytes of the area
that changed meanwhile) and `ended` (`frames`, `exit`, `unknown XXXXXX` when another unknown target cut the wait).
Measured on the game: the dump after 40 frames differs from the area at the end of its transition in 89 bytes of
variables; the dump of the first call differed in 71 thousand bytes of 33 pages.

An area whose parts are loaded apart (kit 1.24.0, Shadow of the Beast III G24). One key over an area says "this
whole area is module X". When the area holds two files the game loads independently - that game's music at `$B000`
and the world's files from `$28800` on - the key knows only the pairs a run has met, and every other pair is an
`unknown module` with both halves translated: the title's music under a world (MUSIC + FX OFF in the menu - the world
loads no music), the end screens' music over what a world left. The sign: an unknown module whose dump is, part by
part, modules already known. Such parts are areas of their own, an `--overlay` each (HOST.md: two modules loaded at
once need two areas), and a module per part:
- the dumps stay. A part's module is the same dump with `--prefix NAME:LO:HI` cut to the part and
  `--overlay-module LO:KEY`; a call from one part into the other becomes an `overlay_call` by itself, so each part
  runs the module that is there now;
- a part with nothing constant at its base takes `KEY` 0 and windows only:
  `--overlay b000:1d800:224+b4da:2 28800:3ef00:0+52400:256+5fe8c:20`. A window lies inside its own part, or
  `arek discover`, which dumps the area a call fell into, could not make the next module of it;
- where to cut is the game's knowledge - which files it loads together and where their code is. The first guess for
  that game (music and data below `$5FE8C`, the zones' code above) was wrong: two paths ended on an unknown routine,
  for the worlds load code between `$28800` and `$3F800` too. Translate every dump for every part once and compare
  the translations: parts whose routines are the same text are one module, the rest are the modules of the part;
- each part needs a key of its own that tells its modules apart, and a part of a whole has less to tell them by: the
  music's first 224 bytes are the same in worlds 1 and 2, whose players differ in 271 bytes further on
  (`cmp.b #39,d1` against `#71` at `$B4D8`, hence the window `+b4da:2`). With the 224 bytes alone seven of 41 paths
  ran the other world's player and ended "OK" with another trace - the check below stops exactly those seven.
Measured on the game's twelve dumps: 16 part modules instead of 12 whole ones plus 10 further keys written by hand,
40 of 41 paths (the scenarios, the worlds' and the game's end, every world and sub-area without music) with the same
host trace byte for byte; the one that differs is a jump no player can make, where the old keys ran one music's
routine over another music's code.

A module that is not the code in the RAM (kit 1.24.0). A module is taken by its fingerprint - a few hundred bytes -
and a module that differs only outside them ran the translation of the one registered first. Under `arek discover`
(`-DAREK_DISCOVER`) every routine of a module now begins by comparing the bytes of its instructions, as the
translation was made from them, with the RAM (`AREK_CODE(module, entry, "ADDR:HEX.HEX;ADDR:HEX")`, once a frame; nothing
in a game's build). The first difference ends the run with a record - the module, the routine, the instruction, the
address, the image's byte and the RAM's - and exit 42; discover stops the scenario with status `other code` and
says what to do: another module with the same key bytes → a further window at that address for the area
(`--overlay BASE:SIZE:KEY+ADDR:LEN`); an instruction the program rewrites → `--live` / `--smc`. Only routines that
run are compared, so a root that led into data (a "routine" nobody enters, whose bytes change) costs nothing; what
the translation reads from the RAM anyway (`--live`, `--operand`) and the places it knows as rewritten (`--smc`) are
left out. `"code_check": false` in the config (or a scenario) runs without it.

Two more rules from the same game (1.19.0):
- a root `--auto-soft` drops keeps its NAME in the main translation (`void f_XXXXXX(M68 *m) { unknown_call(...); }`).
  A module given a root in data translates the bytes as code, and their last "instruction" may jump to an address of
  the main part where no code is; step 5's loop added it to the main roots, the main part dropped it, and the link
  failed the same way thirty times (G22). Reached at run time the stub is an unknown target;
- an interpreter's dispatch - `jmp (0,a3,d0)` to a table plus the command word, hundreds of possible targets, every
  handler going back to the loop - is `--indirect SITE:in=LO-HI`: the targets (`LO-HI` = every instruction that starts
  in the range) are labels of the ONE routine that holds the site, the dispatch a switch of gotos. Plain
  `--indirect SITE=...` makes a routine of every target, each a copy of the loop and all other handlers (the game's
  main part: 4.4 -> 30.5 MB of C); with `:in` and the handlers taken out of the roots it is 4.3 MB with all 469
  targets translated (G19). A handler left in `--auto` is again a copy of it all - `arek recomp` names them.

### Changes to the game by address (kit 1.0.81), not by the generated text

A rebuild that changes the game (a wider band, a widened object activation, a Debug option) used to patch the generated C
by its exact text - Superfrog re-fitted 50 such patches at every kit upgrade (2-4.5 h each), Turrican II's shipped once
without them when the code generator changed. Now they are flow arguments kept by the instruction's address:
`--operand ADDR=EXPR` (the immediate or register source operand read as a C expression), `--hook ADDR=NAME[:before|after|
instead|skip]` (`void NAME(M68 *m)` around the instruction, instead of its body - its time kept - or `int NAME` that skips
it), `--declare TEXT` (the declarations they use). An address inside the translation that is not an instruction's start
fails the translation; one outside it (a module's) is a note. SWIV's band (`tools/patch_band.py`, four places) as four
`--operand`s: the same records as the text patch over 20 000 frames, the band on and off.

Kit 1.0.84: the changes may stand in a file, `arek recomp --flow-file FILE` (one a line: `operand ADDR=EXPR`, `hook
ADDR=NAME[:KIND]`, `declare TEXT`, # comments), added to the ones on the command line.

### Where the screen ends: `arek edges` (kit 1.0.84)

A band under the window (or a taller picture) plays like the rest of the screen only when every place that decides by the
old edge decides by the new one - the player's limit, the deletion line, where the objects that come from below are
made, where an enemy fires. SWIV found two such places by hand, each after the user saw the band misbehave. `arek edges
EDGES.json` lists them at once: the translation writes every constant it translated (`--immediates FILE`), the ones in
a range of values (the screen's height and the margins) become `constant + knob` in one build (the driver writes the
flow file), the project's scenario runs once with every knob at 0 and once per executed candidate with its knob at the
shift. The report per candidate: the reads, the range of the register the constant meets (a screen coordinate runs from
below 0 to past the edge; a ring index, a counter or a width does not), whether the run changed, the project's metrics
(regexes over its output). The config, the build's contract and the knobs' runtime are in `src/arek/edges.py`.

SWIV, the in-game state of level 1, 2500 frames of random play, 200..340 shifted by +64: 3586 constants, 118 candidates,
34 executed, 30 change the run. Both edges found by hand are among them - $1853C `addi.w #248,d1` (the player's limit) and
$15460 `subi.w #256,d1` (meets -48..327: the deletion line) - and the ranges sort the others: $14DCC / $14DE6 `cmpi.w
#256` meet a screen y (0..450, 44..299), the 320s of $12EC8 / $12F14 / $12F2E the ring of 320 rows, $1851C `cmpi.w #316`
an x. A constant that changes the run is a place the game decides by that number, not yet an edge: what it decides the
project checks with its own tools, then keeps the edges in its own flow file (`operand 1853c=(248 + band())`).

Read the ranges in level coordinates too (1.0.85: `place` in the report). $14F1E `addi.w #256,d7` meets -6614..-6048 -
no screen coordinate, so the first sorting of that list passed it over - and it is an edge: d7 is the camera's position
in the level, the sum the line below which the player's bullets are deleted. The side shots are made at the player's
height, so in the band they vanished the next frame (the user saw three shots become one). `screen` = the range lies on
the constant's own scale, `world` = wholly outside it (an offset from a position that moves: a camera), `wide` = across
it (a counter, a long run). A `world` constant that changes the run is as much a candidate as a `screen` one.

## The page (M7): events at exact game frames

The engine in its thread is held at the frame of the next event (`engine_allow(min(n, event.f))`); the event (keys, a
poke, a mode switch) is applied while the engine waits at that frame, then the permit continues. The same game at 50, 60,
120 and 144 Hz (`arek web replay`), and the same game in a Node measurement (`arek_host_engine_node.js` uses the rule:
an event at f runs after frame f is done, before frame f + 1). Rules the rebuilds learned:

- an event may be passed by frames already permitted: take it at `done >= f`, never only at `==` (the game waited for
  ever);
- `engine_aud_low` (the thread computes on under 15 ms of sound reserve without a permit) only while no event is pending
  and no tool holds the game (`WBLONGRUN.hold(n)`): it passes any frame limit;
- `takt.stamp(n)` is the time of the frame the clock counted as done: a record of frame n made at the end of frame n is
  `stamp(n + 1)` - Turrican II gave every record the previous frame's time and lost 50-90 % of its pairs;
- read the engine's picture BEFORE `takt.tick` grants new frames, and never from a resize or menu handler while the
  thread runs; without smooth motion the page must still draw every game frame (one grant, one read, one present);
- `prepare()` for `arek web replay` drives the engine directly to a fixed game frame (not through the display's clock);
  `done()`/`inputs()` count from that frame;
- the first key leaves the intro at a measured frame; "reached levels" are read from the game's own level words after
  the disk reads of a level start, kept in localStorage; every storage access in try/catch, IndexedDB with error handlers.

## The scene record (M9): what the engine gives wb-scene

Start from a measurement (1.22.0): `arek scene analyse` reads one run of the trace host (`--displog`) and reports the layers with
their speeds, the panels, the regions of objects, the Copper's colours and the camera's memory cells, with a draft of the
adapter - `docs/SCENE-ANALYSE.md`. What follows is what it cannot see.

`-DENGINE_FRAME_RECORD=game_record` (HOST.md): once per finished frame, before it is published. What Turrican II had to
find in RAM, and where the lessons are:

- **the camera** in pixels (tile column/row words plus the fine scroll), measured against the picture with
  `arek bpstate` dumps of consecutive frames; the picture of frame n may show the camera of frame n - 2 (a ring of
  buffers drawn ahead) - measure the delay, do not assume it;
- **the clean window**: the buffer the game restores objects from (a clean copy, `+$c000` in Turrican II) found through
  the Copper's bitplane pointers; the Copper simulated from COP1LC (the chain of COP1LC/COP2LC and the strobes) gives the
  palette per row and the sprites per row as the beam would see them; BPLCON1 the odd/even delays;
- **objects** by a pc hook on the draw routine (the object list node address is the id; the image from the descriptor,
  the mask and BLTSIZE), the HUD as screen-fixed objects, the player's shots too (they were in `over` first, without
  interpolation); **the pass** = the draw set shown in the frame, objects interpolate between passes
  (Turrican II draws 0.95-1.00 passes per frame - measure yours: a draw rate of 25 Hz halves the pairs);
- **sprites** per line from the Copper's and the CPU's writes, only occurrences the hardware would show (a beam parked
  beyond the display window stays out - the kit does not clip to the DIW);
- **the map** by columns or rows as the game stores it, tiles decoded into the atlas (4 slots of 16 x 16 per 32 x 32
  tile, 1 024 slots), cell changes recorded per frame; tiles the game recomputes (parallax, water) go through the draw
  set and are applied when their buffer is shown; a per-row colour (the sky) found in RAM as consecutive words gives
  `window.palTop` rows for the margins;
- **`valid`** must look at the hardware's DIW and the game's screen, not only the Copper list: the high-score table, the
  grid transition, the black screen with the score after a death all keep the level's Copper list;
- the ring of records: read at most 24 frames back (the slot 31 back is the one the engine writes next);
- the check: `WBSCENE.reference(compose(record))` against the engine's picture in the window, 0 px over tens of frames
  of every level, and the map drawn from the atlas against the clean window (0 px except the game's own animated
  cells); `arek web replay` EQUAL; `arek web smooth --gpu` 0 dropped, camera jitter 0.000 px, 0 % missing pairs.

### Smooth only (no wider view)

The owner may want only the motion (Xenon 2's brief): `extX = extY = 0`, the Original picture, interpolated. The scene
still needs the map record: between two game frames the view's camera sits between the two cameras and the rows (or
columns) the game has not drawn yet come from the map - without a map they are black for a frame. Objects by passes,
sprites by pairs (wb-scene 2.4 anchors each per pair: a sprite standing in the world goes with the ground, one holding
its screen position stays), `palAnchor: 'screen'` when the Copper colours belong to screen rows. Keep the game's own
choices behind Debug switches until the owner decides: `subpixel`, `camMean`, `latC / latO`, `lock`.

### Margins and earlier enemies (only when asked)

The wider view draws the margins from the map and keeps the enemies alive there; Turrican II's method (the generated C
patched with "constant + f(n)" where n = 0 is the original, every substitution checked by its occurrence count) and its
audit lessons: an object kept past its removal check stops dead at the window's edge (keep only what still moves or
animates); removal paths that do not go through the common "remove" routine let objects vanish inside the margin
(widen every bound, measured per type); a vertical band of 0 leaves pop-ins above and below; objects drawn over the ring
buffer's edge leave noise - draw them through the scene only; the death and transition screens need their own `valid`.
Everything measured: "enemy should be in the view and has no object" per level and region, Original hash equal to the
build without patches, replay EQUAL with a different hash per mode.

## The public build (M8): the checklist the build script enforces

The public bundle and the test bundle come from one commit; the script FAILS on a violation, it does not warn:

1. `arek web strip --drop DEBUG` with the markers `<!--@DEBUG{-->` / `<!--@}DEBUG-->` and `//@DEBUG{` / `//@}DEBUG`
   on lines of their own (a marker on a line with markup is not a marker: the menu stays, dead);
2. no Czech (or any other) diacritics in the HTML, the JS and - the trap - the C strings compiled into the wasm
   (`strings engine_mt.wasm`); comments stripped (terser for comments only, nothing renamed); no personal name, no
   support block, no `?x=` switch the sealed build would honour;
3. `manifest.json` next to the page (what `arek web check` needs: the files, their hashes, the sealed engine) and
   `arek web check` 0 problems; the engine only sealed (`arek web seal --set DISK1,DISK2 --gzip`), never an unsealed wasm
   on the web; `_headers` with COOP / COEP and no-cache;
4. `arek web test --quick`, `arek web replay`, `arek web fidelity` (1.23.0: the game's speed on every kind of display, the page's own
   drawing against the Original by layers), `arek web smooth --gpu` and the scene check as one command with
   thresholds (`tools/check.sh`), run before every deployment; a measurement script without a threshold is not a check;
5. the test area first (password), the public page only after the owner played it; game files never on a host where they
   could become public, not even for ten minutes.

## Reproducibility

- every root list, module registry and patch count lives in the repository or is regenerated by a script in it; a file a
  deleted tool once wrote (Turrican II's `roots_static.txt`) makes a fresh clone build a different C;
- paths to disks only through `local.conf`, never `local/...` in a script; the kit only from PyPI, pinned in `.venv`;
- one engine loader for measurements (`arek_host_engine_node.js`), not a copy in every script; one check script with
  thresholds; the build's intermediate C in one place per variant (a NOPATCH build must not overwrite the patched one);
- traces of parity runs (`.vtr`, gigabytes) deleted after the measurement is written down.
