# Changelog

One line per release, newest first: the subject of the release's commit. The reasons and the measurements are in
the commit messages (`git show vX.Y.Z`) and in `docs/`. Before 1.0.41 this list did not exist; it is made from the history.

Version numbers (from 1.1.0, Semantic Versioning): the last number for fixes only, the middle one for new features that
break nothing (a new option, module or command), the first one for a change the games have to follow. Up to 1.0.101 every
release raised the last number, features included.

## 1.28.0 (2026-12-25)

- wb-kresba 1.8 (Shadow of the Beast III's KIT-GAP G32): `game.cover(wy, x0, w, out, ob)` is told the object it is asked for - a game can have
  things behind the foreground on some rows only and others behind it everywhere, on the same rows at once. The masks of covered
  objects share one image data. The picture is the same (`docs/WB-KRESBA.md`, 1.8).
- wb-kresba 1.8 (KIT-GAP G33, Safari): within one paint no canvas is changed after it was drawn from - every layer, the ground and every
  covered object have canvases of their own. WebKit waited for its graphics process at every such change. The picture is the same.
  With the next item the game's page went from 40 to 60 frames a second in Safari's engine at 2396 x 1296, from 25 to 60 at 3196 x 1728.
- wb-obraz 1.13 (KIT-GAP G33, Safari): `new Presenter(canvas, { gl: 'auto', source: '2d' })` for a page whose picture is made on a 2D canvas
  (wb-kresba). WebKit reads such a canvas back through the processor to make a texture of it, so there the presenter takes the 2D
  path; other browsers keep WebGL. Without the option nothing changes. On that path the presenter makes a small blur itself, as wide as
  the shader's: WebKit's CSS `blur()` has a smallest width, twice what the Enhanced default asks for (`docs/WB-PLYNULOST.md`, B).
- wb-obraz 1.13: the 2D path draws what the WebGL path draws under a pixel aspect and a stepless zoom too (up to 1.12 the columns were soft
  or uneven there); a `rect` picture with `smooth: true` is sampled linearly, as in WebGL, not bicubically.
- `docs/WB-PLYNULOST.md` (H): with an engine in its own thread `WBLONGRUN.hold(n)` also has to set `engine_aud_low(0)` while a limit stands -
  low on sound the engine computes on without a permit, past the limit too (Shadow of the Beast III).
- The package's page on PyPI: the link to the SWIV project led nowhere (the repository is private); the kit's website is there instead.
- 3185 tests (9 new).

## 1.27.0 (2026-12-25)

- wb-kresba 1.7: `objects[].pal = { lo, rgb }` - an object in colours of its own instead of the palette's rows (Shadow of the Beast III's
  KIT-GAP G29: things of two zones in one wide view; `docs/WB-KRESBA.md`, 1.7).
- wb-kresba 1.7 (KIT-GAP G30): the layers' strips keep their canvases - bands of different heights made a new one for every strip of every
  paint (world 2 at 8x: 178 -> 6.5 canvases, 50 -> 0.2 MB of image data a second); the kept images have a limit in MB beside
  the count (`opt.cacheMB`, default 2 x S x S, at least 16). The picture is the same.
- wb-kresba 1.7 (KIT-GAP G31): a strip's device rows that show the same row of the layer in the same palette are copied, a row of the
  layer's picture is taken in pieces instead of pixel by pixel. Five layers in bands at 7x: 1.6 -> 0.9 ms a paint (Node). The
  picture is the same.
- wb-scene 2.27 (Shadow of the Beast III's KIT-GAP G28): with `palAnchor: 'screen'` the picture of a layer with a `band` goes with
  the band where the view stops at a vertical limit; up to 2.26 the band cut up to `extY` rows off it and the background showed
  (`docs/WB-PLYNULOST.md`, 2.29). Without a band, with `ground` or without `extY` nothing changes.

## 1.26.0 (2026-12-23)

- wb-takt 1.9: `create({ display: 'even' })` - the picture's time on the display's own rhythm (Shadow of the Beast III's
  KIT-GAP G26). A browser's requestAnimationFrame mark is an estimate: Chrome in a window on a Mac gives marks 15.7-17.7 ms
  apart while its frames reach the display 16.667 ms apart, so a picture composed at "mark - latC" moved its camera 1.57-1.77
  px a display frame where the game moves 1.67. `view(ts)` now can follow the marks' rhythm (the mean of 60 intervals, then 5 %
  of what each mark says otherwise); the time never goes back and stays within 4 ms of the mark, exact marks give
  themselves to the bit, and the game's clock (`tick`) stays on the mark. A display without a steady rate (variable refresh)
  keeps its marks. Off by default: nothing changes in a page that does not ask for it.
- websmooth 1.13: `arek web smooth` also gives a step per DISPLAY FRAME, which shows what the marks hide; the run is judged on the
  basis on which its camera is more even, the report names the other when they differ, `--basis marks|frames` fixes it.
- wb-pagesim 1.2: `markDev` / `markRound` - marks off their frames' times, as a browser in a window gives them.
- Measured on a copy of the game's page (Chrome in a window, 60 Hz, worlds 1 - 4): the ground's step varies by 3.0-3.4 % ->
  0.1 %, the same as the page's own correction; key -> player 53 ms on average both ways. On 40 s of simulated marks 0.48 ms
  off, 95 % of the steps are within 0.05 ms at 60 and 120 Hz (1.32 by the marks), and as the marks give them on a variable
  rate. Not measured: a real 120 Hz or variable-rate display, Safari in a window.
- `smooth-demo.html?even=1`: the kit's synthetic page on the option.
- wb-scene 2.26 (KIT-GAP G27): `palAnchor: 'screen'` no longer moves the game's screen in the view with the camera's smoothing or
  when the game's camera shoots past a limit - the palette's rows and the layers' bands jumped by 1-6 rows for a view or two in a
  jump. A page with `palAnchor: 'screen'` and `camMean` gets this without a change (Turrican II, Shadow of the Beast III).
- wb-scene 2.26, wb-kresba 1.6: `palWorld: [lo, hi]` - the colours a game switches on rows of the world (the ground) while the rest of
  the palette stands on the screen's rows; off by default (`docs/WB-PLYNULOST.md`, 2.28).
- `scene-demo.html?palworld=1`: such a palette, for the GPU against the reference.
- 3170 tests (16 new).

## 1.25.0 (2026-12-23)

- wb-scene 2.25: `objects[].withCamera` - the thing the camera follows is composed as the camera is (Shadow of the
  Beast III's KIT-GAP G25). Its player was drawn at the camera's time (`lead`) as the mean of its own passes over
  `objMean`'s 50 ms, the camera as the mean over `camMean`'s 20 ms: in a view whose pair had not moved in the world
  yet - the bounce of a jump, its top, a start, a stop - the player was the difference of two different means, up to
  1.4 px off for a view or two, although the game held it at one screen position. With the flag the thing's place on
  the view is the mean, over the camera's own window at the camera's time (the camera's pair and fraction without
  `camMean`), of its position less the frame's camera, over the frames that carry it in an unbroken row (a jump and a
  change of `run` end it, a thing that blinks keeps it over `pairOlder` frames). A thing the game holds on the screen
  is a mean of one value: it stands to the last bit. What the limits or `fixedAxis` take from the camera after the mean
  is given to the thing, so it stays where it is in the world. Drawn on the view with one rounding, under `subpixel`
  after the shifted picture; drawn while the camera's newer frame has it, in that frame's order; `objMean`, `lead`,
  `steady` and the anchor per pair do not apply to it (`docs/WB-PLYNULOST.md`, 2.26).
- wb-kresba 1.5: a thing composed with the camera is drawn at the place `compose()` gives and is still cut by the
  foreground (`behind` / `cover`), which a thing anchored on the screen is not asked.
- Measured on a copy of the game's page with its own tools (headless Chromium, 60 Hz, 15 s of jumps in each of the
  worlds 1 - 4; views in which the game holds the player on one screen row): more than 0.1 px off 60 / 31 / 65 / 56 of
  902 / 480 / 903 / 903 (up to 1.38 px) -> 0 of them, the same as the page's own correction after `compose()`; the
  player's step in the world against its neighbours' at most 1.54 / 1.06 / 1.58 / 1.43 px -> 0.29; the other things'
  steps as they were. The camera's 20 ms for every thing (one `objMean`) held the player too and made the others worse
  (95 % of a step's difference from its neighbours 0.097 -> 0.254 px in world 4, 0.242 -> 0.750 in world 1).
- `scene-demo.html?withcam=1`: a thing held at one screen position with the flag, for the GPU path against the
  reference.
- 3154 tests (7 new: the thing stands where `lead` + `objMean` did not, a ramp at the camera's time by the mean and by
  the pair, the limits and a fixed axis, its row over blinks, jumps and a change of `run`, the order and a group,
  three GPU-against-reference pages; the subpixel and the wb-kresba tests gained a case each).

## 1.24.0 (2026-12-22)

- `arek discover` checks that a module taken by its fingerprint is the code the RAM holds (Shadow of the Beast III's
  KIT-GAP G24). A module is known by a few hundred bytes of its area; a module that differs only outside them ran
  the translation of the one registered first and nothing said so. With `-DAREK_DISCOVER` every routine of a module
  now begins with `AREK_CODE(module, entry, "ADDR:HEX.HEX;...")` - the bytes of its instructions as the translation
  was made from them, compared with the RAM once a frame (nothing in a game's build: the line is an empty macro
  there). The first difference ends the run with a record of kind `code` (module, routine, instruction, address,
  the image's byte, the RAM's) and exit 42; `arek discover` stops the scenario with status `other code` and names
  the two causes: another module with the same key bytes (a further window at that address) or an instruction the
  program rewrites (`--live`, `--smc`). Only routines that run are compared - a root that led into data is a
  "routine" nobody enters; `--live`, `--operand` and `--smc` places are left out. `"code_check": false` in the config
  or a scenario runs without it.
- The gap itself needed no new mechanism, only its recipe and its tests: an overlay area whose parts the game loads
  apart (that game's music at `$B000`, its world's files from `$28800` on) is two modules loaded at once - an
  `--overlay` each, a module per part cut out of the same dump with `--prefix`, `KEY` 0 and windows only for a part
  with nothing constant at its base. One key over both knew only the pairs a run had met: the title's music under a
  world (MUSIC + FX OFF) and the end screens' music over what a world left were `unknown module`
  (`docs/REBUILD-PLAYBOOK.md`, module discovery; `docs/HOST.md`).
- Measured on the game's twelve dumps and 41 paths (the scenarios, each world's and the game's end, every world and
  sub-area without music): 16 part modules instead of 12 whole ones and 10 further keys written by hand, 40 paths
  with the same host trace byte for byte, no key written by hand; the 41st is a jump no player can make, where the
  old keys ran one music's routine over another music's code - the new check names it on the old build (module m5,
  routine `$B000`), and is silent on the 40 others. With a key of the music's first 224 bytes alone - the same in
  worlds 1 and 2, whose players differ in 271 bytes further on (`cmp.b #39,d1` against `#71`) - seven of the 41
  paths run the other world's player and end "OK" with another trace; under the check the same seven stop at `$BB63`
  (module m1a, routine `$BB54`: translated from `$1E`, the RAM holds `$17`).
- Generated text: a module's translation gains one line a routine and nine lines of preamble, the main translation's
  `overlay_call` one line under an `#ifdef AREK_DISCOVER` of its own; a build without it compiles to what it was.
- 3147 tests (18 new: one key over two parts and the pairs it knows, parts as areas of their own with calls both
  ways, a part cut out of the whole dump, a part told by windows alone, other code under one key, a module's own code
  and a routine nobody enters, what the line leaves out, a routine of 1500 instructions, discover's stop).

## 1.23.2 (2026-12-20)

- New optional page hook `WBLONGRUN.hold(n)` (1.14; Turrican II's KIT-GAP of 1.23.0): the tool says where it reads
  next - no game frame beyond frame n as `done()` counts, `Infinity` = nowhere. Until now a page kept
  `arek web replay` exact on its own, by holding the game in `done()` (one frame past its count), and
  `arek web fidelity`, which asks `done()` after every tick, measured that hold as the game's speed: Turrican II at
  60 % on a 30 Hz display with the game itself at 100 %. Now `arek web replay` says `hold(N)` before its first tick,
  `arek web fidelity` says `hold(Infinity)` for the pace and the next frame to compare for the picture. A page with the
  hook clamps its permit and holds nothing in `done()`; a page without it is driven as before.
- With it the replay is exact where a display frame owes more than one game frame: the kit's scene page with
  `?ahead=2` ended on 303 for 302 at 30 Hz and DIFFERED (`&hold=0` shows it), told it ends on 302 at 30 / 50 / 144 Hz,
  EQUAL. The picture run walks frame by frame the same way - every frame asked for is compared (the two frames of
  slack stay for pages without the hook). The replay's hint for counts that differ names the hook; so does the
  pace's hint for "slow".
- The scene page carries the hook and shows the one trap: wb-takt grants a frame once, so when the limit rises the
  page gives the withheld permit itself (`docs/WB-PLYNULOST.md`, H).
- 3129 tests (3 new: a page that holds in `done()` told and untold, the scene page's replay and picture at two game
  frames a display frame, a hold that is lifted).

## 1.23.1 (2026-12-20)

- Fixed (Turrican II's KIT-GAP of 1.23.0): `arek web copy DIR --check` read an older kit's `wb-kresba.js` as "own, the
  page's own file", a plain `arek web copy DIR` kept it ("kept, not a kit file") and the next check passed with the
  old module in the folder. `status()` asked for the kit's name in the file's head before it asked `wb-kit.json`, and
  two modules - `wb-kresba.js` and `wb-scenerec.js` - never carried the name. Now the record decides first: a file
  the record knows byte for byte is `stale` whatever its head says, and a plain copy replaces it. Both modules carry
  the name from now on (a test holds every kit file to it), so their copies from 1.23.0 read as stale with the same
  module version - "another file of the same module version" - and are replaced like any other.
- The notes name the kit a file really came from: a file an earlier copy kept is on record with its own kit, and
  `stale` / `modified` say that one, not the kit of the last copy.
- Measured on a folder as kit 1.21.0 copied it (the 21 web files of the tag, wb-kresba.js 1.3 with the sha256 of
  the report): 1.23.0 `wb-kresba.js own`, plain copy keeps it, second check exit 0; 1.23.1 `stale from kit 1.21.0,
  module 1.3; this kit: 1.4`, plain copy replaces it, second check all current. A build that copies with `--force`
  was never affected.
- 3126 tests (2 new).

## 1.23.0 (2026-12-19)

- `arek web fidelity URL` (`arek.webfidelity`, `docs/WB-PLYNULOST.md` module J): the two questions `arek web replay`
  and `arek web smooth` leave open, as one check with one verdict. PACE - after the same time, has the game made the
  frames an Amiga would have? The page runs under the replay's virtual clock on 13 display schedules (30, 50, 59.94,
  60, 75, 100, 120, 144, 165 and 240 Hz, a rate that walks between 48 and 144 Hz, random delays of 25-400 ms, a rate
  that changes while the game runs) and once in real time, and the game's frames are counted against the time that
  passed. The rule: fps frames a second, or the lock's rate while the display sits within 0.6 Hz of k x fps; a display
  interval of up to two game frames is owed in full (real time on every display of 25 Hz and faster), over a longer
  delay the game may stand; never ahead of the clock; two frames of tolerance, one more a change of the lock.
  PICTURE - is the page's own renderer the Original's picture at the Original's view? The page hands over both
  pictures of a game frame and the layer of every pixel of its own (`WBLONGRUN.picture()`), the check plays a route
  and counts the pixels that differ by layer and by rows, keeps the worst frame as `original.png`, `enhanced.png`,
  `diff.png`, `layers.png` (`--out`), and passes with 0 - only when the picture moved and every frame was compared.
  `--only pace|picture`, `--schedules`, `--seconds`, `--fps`, `--frames`, `--every`, `--skip`, `--route`, `--init`,
  `--json`.
- The page's side of the picture: `WBSCENE.still(rec)` (wb-scene 2.24: one record alone at its own time, the window's
  size at scale 1, drawn by the reference, with the part of the model every pixel came from - `reference(c, { owner })`,
  `WBSCENE.OWNERS`) and `WBKRESBA.stages(ctx, w, h)` (wb-kresba 1.4: a recorder for `paint()`'s new `opt.stage` - back,
  every layer by its id, ground, objects, sprites, top). The kit's scene page carries the hooks (`fps`, `picture()`, the
  game's own picture written apart from wb-scene, `?ahead=N`, three faults to plant with `?bug=obj|spr|pal`).
- Fixed, found by the pace on its first game: `engine_waiting()` was the thread's flag alone and stayed set between
  `engine_allow()` and the thread's waking, so a page asked for its frame count right after a permit (`WBLONGRUN.done()`
  under a virtual clock) answered with the count from before it - Shadow of the Beast III counted at 71 % at 50 Hz.
  It now means asleep with nothing allowed. A native driver asking after every permit: 400 stale answers of 400 with
  the engine of 1.22.0, 0 now. Pages with an engine built earlier are measured right without a rebuild (the tool reads
  the count until two reads half a millisecond apart agree); a rebuild takes the fix into `arek web replay` as well.
- `arek web replay --hz` takes any rate (59.94 was refused as not a whole number); the virtual clock keeps the real
  one reachable (`__wbClock.real`).
- Measured. The kit's scene page: with one frame a display frame (`ahead: 1`, as it was since 0.9.0) 60 % of the
  game's speed at 30 Hz - a phone or a laptop saving power -, with two everything within the rule; 0 of 19 136 000
  pixels differ in 299 frames, the three planted faults found on their layers. Shadow of the Beast III (a scratch copy
  of its debug build with the hook, world 3): every steady rate 500-501 frames in 10 s, the delays stood through,
  510 on the walking rate with four changes of the lock (half a per cent fast: the lock's price on a display at its
  edge, reported, not changed); 844 of 33 177 600 pixels differ in 4 of 600 frames, all on the hardware sprites, 0 on
  its 16 other layers. Alien Breed: Tower Assault (its debug page as it stands): the pace within the rule on all 14
  schedules, 500-501 frames in 10 s at every steady rate.
- 3124 tests (12 new: the schedules and the rule, wb-scene's still picture against a picture written apart, the
  engine's waiting, the scene page and a bare page in Chromium, wb-kresba's stages, the command).

## 1.22.0 (2026-12-19)

- `arek scene analyse PREFIX` (`arek.scene`, MCP `scene_analyse`, `docs/SCENE-ANALYSE.md`): what a game's picture is
  made of, measured from ONE run of its trace host with no hint from the game. Until now every game's session found
  it by hand (the Copper list, the scroll routine, screenshots). The report: the rows that move as one layer and each
  layer's speed against the main band - the display's own step where bitplane pointers and BPLCON1 scroll the band
  and its pictures bear that out (every band the Copper gives pointers of its own by itself), the measured shift of
  the rows otherwise -, panels, regions of objects, sprite channels that move as layers; what a band is made of
  (planes, bytes a row, a ring of rows, two buffers shown in turn, objects drawn into it, a part that moves inside it
  by itself or at another speed); the colours written in mid-frame and whether their rows stand, move with the main
  band or their values scroll at a ratio of it; the memory cells that go with every layer (the camera: units per
  pixel and the error over the run, fine counters that wrap, counters of tiles, frames ahead of the picture, breaks,
  and a warning when the run went at one pace and a frame counter fits as well). `--json`, `--out`, and `--adapter
  FILE.js`: a draft of the page's scene adapter (window, camera cells, the table of layers for `wb-scene`'s
  `rec.layers`). It needs numpy - the new extra `amiga-re-kit[scene]`; the kit itself still installs nothing.
- `host_trace --displog PREFIX` (`arek_displog.h`): the display model's log of a run - every display register write
  with its line and cycle and whether the Copper made it, every line's fetch (planes, pointers, BPLCON0-2, modulos,
  DDF, DIW), and per pixel the playfield's index before sprites and priorities plus the bits of each sprite channel
  (3 bytes a pixel, 428 KB a frame). Three hooks in `arek_display.h` carry it (`ard_wr_cb`, `ARD_SRC_I` /
  `ARD_SRC_S`); without the option nothing is allocated and the picture is drawn as before (the six self-tests and
  the cross-game check are unchanged). `docs/HOST.md`.
- Measured on scratch builds of four games, against their own notes: Shadow of the Beast III (five worlds and a run
  of random play: the tile map as the main band, the floor strips of world 3 at 3/2, 2, 5/2 and 7/2, the sprite
  bands at their ratios, the fixed sky gradient, the camera words `$2C2` and `$2C4` / `$25C` with an error of
  0.00 px; the screen buffer of blitted objects is not taken for a scrolled layer), SWIV (a ring of 320 rows
  scrolled by the display, two buffers, the panel's fifth plane, the scroll counters - and the warning about a frame
  counter in the run without a pause), Turrican II (levels 1-1, 3-1, 3-3: the motion of the scrolled bitmap within
  1 % of the camera's - 10 232 px against 10 234 in 3-3 -, the waterfall as a part that moves 3 px a frame inside
  it, the fine counters of both axes with an error of 0.00 px and the counter of tiles, the sky's colours at half
  the camera's speed), Tower Assault (the playfield with its ring and two buffers, both panels, the camera words).
  Not seen: a layer drawn into the main band's own bitmap is named only as a part that moves inside it
  (`docs/SCENE-ANALYSE.md`, Limits).
- Tests (`tests/test_scene_analyse.py`, 13): a synthetic game in the trace host with `--displog` - a playfield the
  display scrolls both ways, a band with pointers of its own at half the speed, a panel, a sprite at a quarter of
  the speed and one that stands, a sky the Copper colours on five rows, the camera in two words and a counter for
  each slower layer: the log's records, the window, every layer with its speed, the colours, the cells (the camera
  first, 1 per px, error 0), the report's text, the adapter's draft, the CLI and the MCP tool; without a host:
  counters that wrap, a counter of tiles, a cell a frame ahead, a jump of the game, a new value, a clock that is no
  camera, what is no display log, a trace without memory.

## 1.21.0 (2026-12-15)

- `wb-scene` 2.23: `layers[].ground` / `back.ground` - a layer that is part of the map is composed at the view's
  camera (Turrican II on 1.20.2: a waterfall drawn as a layer over holes in the tiles stood 1 - 13 px off its tiles
  at the map's lower edge). A layer's camera was its own less the margins, the view's stops at the map's edge
  (`clampCam`); with `ground: true` the layer is the view's camera plus its offset from the game's camera
  (`cam - rec.cam`) and goes with the view - the edge, `camMean`, a fixed axis, `camView` -, its device pixel the
  ground's plus the offset's. The offset is interpolated between the frames as a layer's camera is (the water flows
  3 rows a pass). Layers without the flag, `reference()` and the GPU path are composed as before; the record's new
  field is optional. `docs/WB-PLYNULOST.md` 2.25, `docs/WB-KRESBA.md`.

## 1.20.2 (2026-12-10)

- A blit across the frame's end no longer makes the display draw the next frame at once (Turrican II on 1.20.1: the
  grid drawn over a level's end - in 6 of 201 frames the display had the whole frame drawn before the cells of beam
  lines 1 - 25, 51 of 5 760 cells; none now). The host closed the picture's frame and then let the bus model roll,
  which first brings the blitter up to the old frame's end: a D word between the CPU's last bus cycle and the
  frame's end reached the host with its line of the old frame (311, 312) and the display already at line 0 of the
  new one - `ard_until` drew the whole new frame. The host brings the blitter up to the frame's end before it closes
  the picture's frame; no instruction runs in between.
- A DMACONR read carried over the frame's end (1.0.73: BBUSY from a copy of the model that plays the roll and the
  carry) leaves the blit's words alone. The copy kept the host's `blit_wr` (1.10.0) and `blit_irq` (1.11.2): playing
  it stored the words the blit had left for real, before their slots (the game's first 1 100 frames: 45 such reads,
  48 717 words, up to line 252 of the next frame), and a blit that ended in the copy set the BLIT request's time.
  The copy has no callbacks now.
- On the game (a scratch build of its sources): the chip RAM after 1 500 and 3 000 frames is 1.20.1's with each fix.
  Two tests with a picture (`tests/test_host_blit_time.py`): a blit started on line 305 that reaches the picture in
  the next frame - 1.20.1 drew an empty picture, and with the BBUSY poll a full one; both now dark above the row
  where the blit overtakes the beam.

## 1.20.1 (2026-12-10)

- The native engine in a thread no longer ends in its stack's guard page (Turrican II, on its way from kit 1.1.0 to
  1.20.0: `arek host engine --native --thread` exit 138 between frames 1 500 and 2 000, the same game fine without
  the thread and in WebAssembly). `ArekBus` has been 445 KB since 1.13.3 (the Copper's fetched and written words by
  address, 1.10.1 and 1.13.3) and two functions copied it into a local: `h_premap_next` (arek_host.h; the compiler
  puts it into `host_events`, `h_bus_ahead` and `hw_write_hook`) and `arek_glue_bbusy_carried` (arek_bus_glue.h). A
  thread's default stack is 512 KB on macOS and iOS. The copies are malloc'ed (scratch outside the saved state), and
  the game's thread is made with 8 MB (`-DENGINE_STACK=bytes`; natively and in `--lib`, WebAssembly had 8 MB). No
  model's behaviour changes. On the game (a scratch copy of its sources): 1 500 frames give the line and the chip RAM
  of 1.20.0, 6 000 frames run - also with the thread left at 512 KB -, and the chip RAM after 3 000 frames equals
  its WebAssembly engine's (the step of its check that could not run).
- Docs: with the engine in a thread `takt.reset(done)` comes after the page has taken over every frame the thread
  finished (WB-PLYNULOST.md, WB-RECIPE.md; Alien Breed SE92: a key reached the drawn camera after 177 ms instead of 29).
- The suite: the browser tests of a smoothness module are timing tests whatever their names (tests/conftest.py) - four
  of test_web_smooth.py had no second try on a loaded machine.

## 1.20.0 (2026-12-04)

- The scene recorder: an object is the planes it wrote, also when B reads the destination (Alien Breed Tower Assault,
  KIT-GAP G27; `arek_scene.h`, `wb-scenerec.js` 1.2). The game ORs into the picture with `D = A | B` (BLTCON0 `$0DFC`,
  BLTBPT = BLTDPT, no C): an object's own light and the player's lamp into the fifth plane of its dark levels, which
  no cookie-cut touches. The recorder knew a masked blit by C = D only, so these were copies - the fifth plane was all
  background - and an object's pixel was a whole colour, so under the lamp the record had 0-15 where the screen has
  16-31 and the page left those pixels standing in `over` while the object moved. Now such a blit is a part of its object (kind 0 with C as the
  picture, kind 1 without), the record has the planes written for every pixel of an object (`ArsRec.pm`,
  `ars_layout(14)`), and `toScene` composes a pixel from them and the other planes of what is under it; objects gain
  `planes` and `pm`. A pixel the record does not explain is cut out of every object that covers it, not only of the
  top one. The record is 196 608 bytes longer (`ARS_POOL`); the new page with an engine before 1.20.0 (no `pm`) takes
  every pixel for a whole colour, as 1.1 did. On the game's page (its agent, a candidate before the upload; the scene
  from the kit's record alone against the engine's picture): samples without a difference 22/48 -> 48/48, 15/31 ->
  32/32 and 42/48 -> 48/48 in three dark levels, the pixels left to `over` 372 a sample -> 0, the other levels as
  before. Its page leaves the lights (`planes === 16`) to the window: as objects they cost smoothness.

## 1.19.1 (2026-12-03)

- The bus model drops a sprite's control word only on the line of the SPRxCTL write (Shadow of the Beast III,
  KIT-GAP G23). vAmiga drops the DMA's control word when SPRxCTL took effect one slot before it and forgets that write
  at every line's end; the model kept the slot for the whole frame. The game's Copper writes SPR0CTL in slot 20 of
  line 38 every frame: the control word sprite 0 fetched in slot 23 of line 96 was dropped, the old VSTOP stayed and
  the two words of line 256 were never fetched - two DMA slots the CPU had instead, 5 colour clocks of phase, and in
  11 of 771 records the VBL interrupted another instruction of a wait loop. Found, measured against the original's bus
  log and tried with this very change by the game's agent (771 and 1 066 records: all but the frames it pokes); the
  kit's test is its small example (tests/test_bus_g4.py).
- The suite's timing tests (a browser measured in real time) are run again on a loaded machine, after a wait for a
  calmer one, up to five times, and named at the end of the run with the loads they met (tests/conftest.py). Two game
  sessions' parity runs had them failing on released sources; a real break still fails every try.
- The first release that went through the cross-game check and a candidate (the user's word of 2026-12-03, after seven
  releases in a day): both active games translated and built with the last release and with the candidate, their
  scenarios against the original's stored traces - the same traces, 100 % - and the asking game's confirmation of a
  candidate wheel before the upload.

## 1.19.0 (2026-12-03)

- Four gaps of Shadow of the Beast III's second day (G19 - G22).
  `--indirect SITE:in=T1,LO-HI` (G19): the targets of a jmp are places inside the site's own routine - one function
  with a switch of gotos instead of a routine per target; `LO-HI` = every instruction that starts in the range. An
  interpreter's dispatch with 469 possible targets made the game's main part 30.5 MB of C with plain `--indirect`
  (every target a copy of the loop and of all handlers); with `:in` and the handlers out of the roots it is 4.3 MB,
  all targets translated (4.8 MB before, 69 of them). `arek recomp` names roots that are such targets.
  `arek discover` waits for a module's area to settle (G20): on a host the run goes on for `settle` frames (50)
  behind the first call into an unknown module, the calls skipped, and the area is dumped then - a module an
  interrupt called while the main code was still copying it was dumped half loaded. On the game: 89 bytes of
  variables differ from the area at the end of its transition, 71 thousand before.
  wb-scene 2.22 (G21): the camera mean carried past the newest frame stays inside `rec.limits` (a camera falling onto
  its lowest row stood 2.5 - 10 px below it for a view or two).
  A root `--auto-soft` drops keeps its name as a stub in the main translation (G22): a module that reaches it links
  (the game's build looped on an undefined `f_06a220` thirty times; in the kit session's scratch copy it now links
  in the second round). Docs: a layer anchored in the world keeps its `band` free (WB-KRESBA.md).

## 1.18.0 (2026-12-03)

- Fast loading, for every game (the user's decision: loading is the one place where the original's time need not be
  kept). `engine_fast_load(1)` / `--fast-load` / `HOST_FASTLOAD=1`: the drive of `-DHOST_FLOPPY=1` is at speed at
  once, the head does not settle, and a DMA read gets its words at once through the drive's own state machine
  (`hfl_fast`; the last 4 words by the clock, so DSKBLK comes ~450 colour clocks behind the DSKLEN write); a routine
  replaced in C spends none of the original's time (`host_spend`). `engine_loading()` / `engine_disk_idle()` tell a
  page when the game loads (the motor alone does not; `-DENGINE_LOADING=fn` for a project's own sign), and wb-takt
  1.8 `tick(ts, done, paused, turbo)` runs those frames without the clock. Off by default: parity runs keep the
  drive's time, and Tower Assault's boot has its old hash over 6 000 frames. Measured on that boot to its request
  for disk 2: 3 059 -> 2 237 frames (the motor in 1 646 -> 824), the same 460 800 words, the same memory but the raw
  track buffer, 8 bytes of counters and stack; unpaced in WebAssembly 10-12 times the game's speed in node.
  docs/HOST.md "Fast loading". Also there: a page resets its scene behind `engine_load` (Tower Assault's page).

## 1.17.0 (2026-12-03)

- The game's state as a block of bytes: `engine_save` / `engine_load` and `arek host engine --save-pc ADDR` (Alien
  Breed Tower Assault: a page's save state / load state). The state is every static variable of the engine's
  translation unit as it stands - the translation, the kit's models in the middle of a frame, the project's own
  file - collected by sections (`arek_state.h`, `#pragma clang section`), plus the registers; no list of variables,
  no format per model. It is taken when the game's main context is about to run the instruction at a save point (the
  entry of a translated routine, e.g. the head of the main loop) and put back with the engine stopped; `engine_run`
  then enters that routine and its first tick goes on where the state was taken. `AREK_KEEP` keeps a variable out
  (the disk images; a project's pointers to malloc'ed memory). A state belongs to one build (`engine_save_id`, a hash
  of the engine's object) and in WebAssembly is valid in every session of that file; the threaded builds only
  (`--thread`, `--native`, `--lib`), clang only - elsewhere `engine_save` answers -1 and nothing changes. The
  WebAssembly build finds the region in the engine's object file (`host.wasm_state_region`) and does not grow by it.
  Measured: the synthetic test natively and in WebAssembly (the same instance and a new one) - frame number, memory,
  picture and samples of the uninterrupted run; Tower Assault's level engine from the project's states - four levels
  natively (300 frames behind the state: memory, picture, 1.15 MB of samples equal), two in WebAssembly, and 3 000
  frames without a request with 1.16.3's hash. docs/HOST.md "The game's state as a block of bytes".

## 1.16.3 (2026-12-03)

- The Copper's words as it read them in a frame (Shadow of the Beast III, KIT-GAP G18). A page that draws frame n
  from a copy of memory made at the frame's end runs the Copper list as it stands then; a word the CPU changed after
  the Copper's fetch is a frame early there. The game rewrites three colour words of its list on line 145 that the
  Copper took on line 38: the picture from the state had a creature's new colours a frame before the engine's (389
  and 33 pixels, the game's agent's measurement). The display model now keeps every word the Copper fetched in the
  frame with its value: `ard_cop_restore(copy, len)` puts them back into such a copy, `ard_cop_seen()` lists the words
  memory no longer holds, `engine_cop_seen` / `engine_cop_words` for a page. Measured on the game's walk over the
  bridge (470 frames from its state, the kit's scratch host): 8 frames have such words - 11703 and 11727 with the
  three words the agent named ($E8C, $E90, $E94), four more with the same three, two with ten (a zone's colours);
  4 662 words fetched a frame. The picture and the parity are untouched.

## 1.16.2 (2026-12-03)

- `objects[].ground` (wb-scene 2.21; Shadow of the Beast III, KIT-GAP G17, second half): an object that is with the
  ground in every pair. The anchor per pair of 2.4 puts a thing on the screen when its screen position is the same in
  both frames of a pair. A shot that flies in the world passes its turn at the camera's own speed for a pass or two,
  went onto the screen and back, and each switch showed the two anchors' difference - 10 steps back and 20 holds in
  30 s of the game's page. With the flag: none. The other half of the gap needed no change: the game's player - a
  sprite the camera follows with integer steps of its own (1 0 1 1 1 1 1 2 1 2 1 2 ... against the player's 2 2 2)
  - is composed 26 ms behind the camera (latO 76, latC 50), so its ground anchor trails by its speed and the switch
  to the screen anchor jumped 1.2 px; `objects[].lead = latO - latC` (2.16) composes it at the camera's time. On the
  game's page (the kit's scratch copy, Chromium, 30 s, the route that turns every 400 ms): steps back 30 of 8 945 and
  holds 2.4 per mille as the page was; with the player's lead and the shot's flag 0 of 8 956 and 0.0, the player's
  holds 0.0.

## 1.16.1 (2026-12-03)

- `arek web smooth`: a smooth turn is no step back (websmooth 1.12; Shadow of the Beast III, KIT-GAP G17). A step
  counted as "against the motion" when it went against the mean of the 9 steps around it. The game's camera follows
  the player and catches up after a turn - 1.3 px a display frame before it, 2.8 behind it - so everything that
  stands in the world passes zero on the screen with its last small step against that mean: 14.7 per mille of back
  steps on a route that turns every 400 ms, 0.3 on one that does not, with nothing wrong in the picture. A step back
  is now a step against the motion on both its sides (the 4 steps before it and the 4 behind it); what a turn is not
  - an object that runs past its pass and comes back, a small step back before a jump - counts as before. On the
  game's five saved sample sets: 4.2 / 7.4 / 3.1 / 0.3 / 15.1 per mille become 3.4 / 3.3 / 2.8 / 0.0 / 3.0.

## 1.16.0 (2026-12-03)

- Extended ADF (`UAE-1ADF`: tracks as AmigaDOS sectors or as the raw MFM the head reads; Shadow of the Beast III,
  KIT-GAP G16 - the game's original, one sync word a track and a block of the whole track behind it, exists only in
  this form). The emulator reads the format by itself, the kit's check before a run refused the file for its size:
  `arek shot`, `arek trace run`, `arek bpstate`, `ADF1` and `dfN insert` take it now. The host's floppy model
  (`-DHOST_FLOPPY=1`) serves a raw track bit for bit with a length of its own, a sector track as an ADF's;
  `ahd_read()` reads sectors from sector tracks. New `arek.eadf` (what an image holds, a standard track's MFM, an ADF
  wrapped into the format) and `arek adf info` / `track` for such an image. Measured against the emulator with a
  loader that reads the words behind a track's one sync word, the track on a synthetic bootable disk: four tracks of
  a format of their own (standard length, 9 000 and 15 000 bytes, bits not a multiple of 8) and eight raw tracks of
  the game's original disks 1 and 2 - the host reads the same words; a wrapped ADF reads byte for byte and clock for
  clock like the plain one. The original's intro boots in the emulator through `arek shot`. Not done: IPF.

## 1.15.1 (2026-12-03)

- An attached pair of sprites is one sprite of the scene with four bits of colour (Alien Breed Tower Assault,
  KIT-GAP G25; `wb-scenerec.js` 1.1). `toScene` made a sprite of two bits of every hardware sprite and never looked
  at the record's attach bit: the game's player - sprites 0-3 as two attached pairs of 32 x 32 - was a grey shape in
  Enhanced while the engine's own picture was right. A pair is now one sprite, 16 + (the even sprite's bits | the
  odd one's << 2), as the display draws it. With it, from the project's own workaround: a sprite's lines at one place
  stay one sprite of the scene across up to 8 lines without data (a figure made of two uses of a sprite channel), and
  its id is its number and its order among that sprite's own runs - split and numbered the old way, a part of the
  player was paired with an older frame. Measured on the project's level 1 state (the kit's display lists the
  sprite lines as the recorder does): the player is two sprites of the scene at 273 / 289, lines 156-187, all 389
  pixels in the picture's colours (133 of 389 with 1.0).

## 1.15.0 (2026-12-03)

- Layers with a camera of their own for Enhanced (Shadow of the Beast III; the game's `docs/VRSTVY.md`). The scene
  knew one ground and one background layer under it (Xenon 2's `back`); this game is a tile map in playfield 2,
  objects in playfield 1, six bands of sprites the Copper multiplexes at 1/2 - 1/10 of the camera's speed, a COLOR00
  gradient fixed on the screen and a floor in five bands faster than the camera. `wb-scene` 2.20: `rec.layers` - any
  number of layers, each composed as `back` is (its camera between the frames with its fraction, the short way round
  a period, not across a jump, less the margins) into `c.layers`. `wb-kresba` 1.3 draws them from the game's state:
  colour 0 of every row, the layers under the ground bottom up, the ground with HOLES (index 255, a dual
  playfield's colour 0), the layers that are `over`, then the objects; `band` = the window rows a layer shows on,
  `cut` takes the ground off them; a layer's pixels from its record's picture or from `game.layer`; a fraction as
  the weighted sum of whole-pixel copies. Without layers the drawing is 1.2's. Measured on the game's world 3 from
  its state (the kit's copy, a scratch adapter: the ground from the map and the tiles, three layers from the sprite
  data - a fixed one, the clouds at 1/2, the hills at 1/4 - the row's colour 0 from the Copper list), painted by the
  module in Chromium against the original's picture: six frames standing and walking (camera 16 800 - 17 068), the
  52 window rows of the layers, 14 976 pixels a frame - none differs at scale 1 and 2. Not in it: `reference()` and
  the GPU path keep `back` only.

## 1.14.0 (2026-12-03)

- The Reflections run-length stream that stands alone (Shadow of the Beast III, KIT-GAP G15). The game's file
  loader calls its run-length routine by itself for files that never went through the LZ stage - 48 of its 79
  files: the maps of all five worlds, zone and object lists, tiles and code modules inside PowerPacker files. The
  decoder was there (the LZ block's second stage), the way to it was not, and `arek scan` called these files raw.
  `arek refl FILE -o OUT` takes whichever of the two forms fits (`--rle`: the stream alone), `arek scan` reports a
  file that is one stream (offset 0, at most three bytes behind the stream's end; `--deep`: every offset), the MCP
  tool `unpack` answers `reflections_rle`; `reflections.rle_info`, `info_auto`, `rle_fits`,
  `scan.reflections_rle_blocks`. Measured on the game's files: all 48 found and used up exactly, each result equal
  to the project's own port of the routine, the map of world 1 (3 000 -> 5 312 bytes) equal to the RAM it is
  loaded to.

## 1.13.6 (2026-12-03)

- A sprite starts and stops where its registers are written (Shadow of the Beast III, KIT-GAP G13). Agnus compares
  VSTART / VSTOP with the line when SPRxPOS / SPRxCTL are written, and sets the sprites' DMA for the line to come
  near the end of the line before (vAmiga: setSPRxPOS / setSPRxCTL, and the event in cycle $E1 - $DF among the
  writes, a word arrives two cycles behind its write). Both renderers did it at the line's start, the bus model has
  had the rule since 1.11.2. The game's Copper sets its parallax sprites up on the line they start and rewrites them
  four or five times a line: a sprite set up that way was never fetched (the mountains and clouds of every world),
  and a CTL written behind the update fetched one more row on the old VSTOP line. Measured on the game's five
  worlds, four pictures each, against the original's: 2 200 - 10 800 pixels a picture differed, now none. No need
  to translate again - copy the host library and build the host.
- A capture holds BPL1MOD / BPL2MOD (KIT-GAP G14). vAmiga's register dump does not print them, creg.bin held 0, and
  a game that sets a modulo once from the CPU drew from a state with the wrong one (the game's agent patched $0052
  in by hand). `arek trace run --capture-at` and `arek bpstate` log the two registers' writes over the run
  (VAHL_REGLOG / VAHL_REGLOG_REGS, no new emulator build) and take the last one before the stop; cpu.json names
  them in `regs_logged`. With `--reglog` the user's log is used and the two registers are taken out of it again.
  Capture again - an older cpu.json cannot be completed.
- `--capture-at` with `--at-frames` wrote the beam of the first `--at` into cpu.json (KIT-GAP G12): the stop's state
  is read from the stop's own dump only (`bpstate.stop_output`).

## 1.13.5 (2026-12-03)

- clr and Scc on a CIA register read before they write (Shadow of the Beast III, KIT-GAP G11). The 68000 reads the
  operand, prefetches, then writes; the runtime made that read only in custom registers. In a CIA it is an access
  with its own wait for the E clock: `st (a5)` on CIA-B's PRB is 34 clocks, the host's was 22 and its byte landed 6
  colour clocks early. The game's loader takes the drive's select off with it - a byte of the disk passed under the
  head before the original's write and not before the host's, every later word of a track came 56 colour clocks
  late, and DSKBLK a line off in a quarter of the reads (the game a frame ahead from frame 4943 on). With the read:
  the instructions around it at the original's clocks, all 44 reads of the boot with their first and last word in
  the original's slot (24 before), and the 21 reads from the game's start with DSKLEN and the DSKBLK loop's exit at
  the original's clock (3 a line off before). A read of the ICR by such an instruction clears it, as on the
  machine. Translate again.

## 1.13.4 (2026-12-03)

- A privileged instruction in user mode takes its exception (Shadow of the Beast III, KIT-GAP G10). The game's
  loader puts the address of its next instruction into the vector $20 and makes `move #$2700,sr` in user mode -
  its way into supervisor mode. The translation set SR and went on: no frame on the supervisor stack, and every
  register write behind it 9 colour clocks early. Move to SR, andi / ori / eori to SR, rte and move USP check the
  mode now (`PRIV_ENTER`): SR and the instruction's own address go onto the supervisor stack, S is set, the run
  goes on at the vector - 34 clocks with the bus cycles of a TRAP (Moira's sequence), a variant of the
  instruction's row in the bus table. Only where both stacks are modelled (a state with `@sp`, or a move to USP):
  a bare runtime started with SR = 0 is as before.
- ADKCON is a set / clear register and ADKCONR reads it back (KIT-GAP G9). The runtime kept the word written and
  read the cell $010; the loader's saved ADKCONR was $0000 for the original's $1500. The host answers $010 for
  translations made before, too.
- That game from its loader state against the original: the register writes behind the instruction at the
  original's clocks (330 of 331, 324 before), the frame at $C7FFFA and the saved ADKCONR as the original's at the
  first record of the game. Translate again.

## 1.13.3 (2026-12-03)

- The bus map is worked out again when it is looked at, not at every write to the Copper's list (Shadow of the
  Beast III, KIT-GAP G8). The game's title and menu rebuild their list in place every frame: 349 words the map
  reads, written in lines 4 - 39 and fetched from line 66 on - and every one worked the frame's map out again
  (0.27 ms): 14 frames a second, natively and in the browser. The bus model keeps the slot from which the map is
  another (the changed word's next fetch; `ArekBus.lazy`, `dirty`) and works the map out once, before a CPU access,
  the blitter, the frame's end or the host's look at the Copper's interrupts reaches that slot (`arek_bus_settle`,
  `arek_bus_fresh`). The game's boot to the title, 5400 frames: 220 064 maps -> 1 212, the title's 1000 frames
  60.6 s -> 3.2 s; the trace and the bus map of every frame byte-equal to the maps at every write
  (`HOST_REMAP_NOW=1`); the game's page in a headless Chromium keeps its 50 frames a second in the title (12.6
  before). Hosts only: no need to translate again.

## 1.13.2 (2026-12-03)

- A read in the CIA area that selects no CIA gives the instruction register's byte (Shadow of the Beast III,
  KIT-GAP G5). The host answered $FF; vAmiga gives the byte of the CPU's instruction register (the running
  instruction's opcode until its last prefetch, the next one's behind it) - both bytes where A12 and A13 are high,
  the odd byte on CIA-B's pages, the even byte on CIA-A's, the whole word for a word read with no CIA. The game,
  started in world 2 on a machine without the memory it expects, unpacks to $BFFFC4 and reads the bytes back: the
  256 bytes at $C00000 behind the load are the original's now ($15 $21 ..., the opcode of its `move.b -(a1),-(a2)`;
  196 of 256 before). The reads are still counted as unknown I/O.

## 1.13.1 (2026-12-03)

- A chain of `jmp (An)` resolved at run time runs in a loop (Shadow of the Beast III, KIT-GAP G7). A `jmp (An)`
  at a `--dynamic` site was `call_addr(m, An); return;`. The game's unpacker reads its bits as a coroutine
  (`lea back(pc),a4 ; jmp (a5)` and back with `jmp (a4)`): flat only where the C compiler makes a jump of the
  call - clang -O2 for a native host does, WebAssembly does not, and the engine's page overflowed the browser's
  stack five seconds into a world. A routine with such a jump is generated as a body and an entry: the body leaves
  the target and returns, the entry runs the targets one after another; an entry reached from such a loop runs its
  body only. The clocks, the bus rows and every other routine's text are as before. Translate again.

## 1.13.0 (2026-12-03)

- The scene recorder follows a ring that moves sideways, and takes a hint for a ring the window does not show
  wrapping (Alien Breed Tower Assault, KIT-GAP G23). `arek_scene.h` learnt a playfield's ring of rows from a frame
  that shows the Copper's wrap and kept its start. Tower Assault scrolls in eight directions through a ring of 304
  rows with 237 in the window: three of four level starts showed no wrap in 1500 frames - no record at all. And
  the ring's start moves 2 bytes for every 16 pixels of the camera's x; with the start kept, x came back by a row's
  width after a row's length and the objects of the rows at the seam were lost. Now the start is followed from
  frame to frame (the wrap when the window shows it, else the columns the top line moved; the second buffer counted
  from the first), `camx` is unwrapped, and `ArsConf` takes `ring_rows` and `ring_base[4]` (the page:
  `ars_ring_hint`) - with them a record from the first frame. Another screen shown from a hinted buffer's memory
  (planes nearer than the ring is long) stays `reason 1`. Tower Assault, four level starts, 1500 frames each: valid
  0 / 0 / 0 / 123 before, 1499 / 1499 / 1499 / 123 (the fourth leaves the playfield); a random walk of 3000 frames
  each: every playfield frame valid, no camera step over 4 pixels. SWIV, 6232 frames: every frame's record as before.
- The scene recorder with the blitter's words in time (a slip since 1.10.0). The host stores a blit's D words when
  the blitter writes them; the recorder read "the word the blit left" from memory when the object's routine
  returned - the last blit's words were not there yet, and an object's pixels came out of the background. It takes
  them from the host's queue now (`ARS_LEFT`), and the host stores what an unfinished blit has left before the
  hooks of the next BLTSIZE write run (the word under an object is read there). Tower Assault, pixels of the
  composed record that differ from the picture in 1500 frames: 2 531 313 -> 45 149, 295 043 -> 2 663, 21 578 -> 160
  (the rest is the same with every blit at once). Boot scenario and level 29: 8873 / 8873, 8832 / 8832 as before.

## 1.12.0 (2026-12-02)

- Overlay modules that begin alike: further windows in the fingerprint (Shadow of the Beast III, KIT-GAP G6). A
  module is known by the first KEY bytes at its base. The game's worlds 1 and 2 have the same code there (equal for
  $6000 bytes) and their own code further on: one fingerprint, world 2 ran world 1's translation and stopped on an
  `unknown routine` of world 1's file; `arek discover` had no module to add. `--overlay BASE:SIZE:KEY+ADDR:LEN`
  (up to four windows; hex address, decimal length): the area's fingerprint goes on over these bytes, a module
  translated with that `--overlay` registers with them (`--overlay-module BASE:KEY+ADDR:LEN` without it), the
  record of an unknown module carries `"more": "+ADDR:LEN"` and its fingerprint is the one the module will register
  under. Two modules registered under one fingerprint at one base are named on stderr at start-up, and discover's
  "again after it was added" for a target in an overlay area points at the option. Translations without windows
  are generated as before.

## 1.11.2 (2026-12-02)

- Sprites driven by the Copper and the blitter's interrupt at its own clock (Shadow of the Beast III, KIT-GAP G4).
  The bus map decided a sprite's two cycles at the line's start; the game re-arms sprites with MOVEs to SPRxPOS /
  SPRxCTL / SPRxPT on the very line of their VSTOP, before their slots - the map fetched "control words" out of
  sprite data and gave sprite 5 a hundred slots a frame the original leaves free. The cycles are worked out at
  their slots now, SPRxPOS / SPRxCTL take effect two colour clocks behind the write (the Copper's MOVE and the DMA's
  own control words; vAmiga Agnus::pokeSPRxPOS, executeFirstSpriteCycle, updateSpriteDMA in slot $DF), a blocked
  cycle reads nothing. And INTREQ BLIT is raised one colour clock behind the slot in which the blit's last step is
  first tried (`ArekBus.blit_irq`), not at the instruction boundary that finds BBUSY off - the game's handler, which
  starts the next blit of its queue, came an instruction early in two of three entries. That game, the original's
  bus log against the host's map from a state in level 1: frames 11585 - 11587 equal in every slot (268 against 382
  sprite slots and 2 298 CPU / blitter slots of frame 11586 before). Tower Assault unchanged (boot, level 29, 57
  level scenarios).

## 1.11.1 (2026-12-02)

- A start from a capture in the middle of a frame takes the Copper where the capture found it (ABTA KIT-GAP G22).
  The host ran the list at COP1LC again from clock 0; Tower Assault's level 48 was captured in a frame whose VBL
  handler had set the next frame's list, and the rest of that frame was mapped with the new list's five planes (the
  wait loop 12 passes a line, the original 15; the next VBL two colour clocks late, 10 records with another stack
  page). `arek host state` writes `@copper PC N INS1 INS2` from the capture's `r copper`; the first frame's map starts
  the Copper there and the sprites from the capture's registers (pointers, VSTART / VSTOP), the display's Copper too;
  the next frame's premapped lines start at COP1LC. Level 48: 2520 / 2520 (2510), the loop's 2219 passes of the
  capture frame at the original's clocks, both sides' bus maps equal slot by slot. Make the states again
  (`arek host state`; no new capture).

## 1.11.0 (2026-12-02)

- `arek recomp --live ADDR` for an instruction whose ABSOLUTE ADDRESS the program rewrites (Shadow of the Beast III,
  KIT-GAP G3: `lea $3e02.w,a0`, `lea $639ae.l,a0` at nine places - the menu walked the list the image names). An
  instruction without an immediate operand: the address is read from RAM when the instruction runs (abs.w
  sign-extended); with an immediate the option means the immediate, as before. A rewritten jump or call is refused
  with the pointer to `--indirect`. Clocks and bus row are the instruction's own.
- `--declare` texts are put behind a guard each: a project that includes its modules in one file had a definition
  in every one of them.

## 1.10.1 (2026-12-02)

- A Copper list rebuilt every frame no longer costs a new bus map at every byte (Shadow of the Beast III, KIT-GAP
  G2: 2 300 instructions rewritten while the Copper runs them, 0.45 s a frame). A CPU write to a word the Copper
  fetches counts once a word and only when the word changed; the data of a MOVE the map does not read (a colour, a
  bitplane pointer, BPLCON1-3, a modulo, BPLxDAT, a COPJMP strobe) is not kept; the fetched words and the writes are
  kept by address (12 288 and 8 192 a frame: 4 096 and 512 were full long before that game's frame ended); the
  sprite DMA's control words are kept like the Copper's; a word the blitter stores in the list reaches the model at
  its slot. That game: 5 500 frames 581 s -> 29 s, 119 maps worked out again in the run; one frame's map differs
  from 1.10.0's (the first with the game's list - 1.10.0's record was full there; not measured against vAmiga).
  Tower Assault unchanged (boot 8873 / 8873, level 29, six levels). `HOST_STATS=1`: the counts at a run's end.

## 1.10.0 (2026-12-02)

- The blitter's words reach memory when the blitter writes them. The runtime works an area blit out at the BLTSIZE
  write; the host now takes its D words back (`blit_wr_hook` / `blit_end_hook`, `BLIT_HOOK`) and stores them at the
  slots where the bus model's blitter writes D (`ArekBus.blit_wr`: the first round's write locked, the last word in
  the step that ends the blit). The picture keeps what the beam fetched: lines it has passed are drawn before a
  store, and in its own line a bitplane word fetched before the store keeps the word before (`ard_wrote`,
  `ard_rd_at`). A new BLTSIZE writes what is left at once; line mode at once as before; `HOST_BLIT_NOW=1` = 1.9.1.
  Tower Assault: a VBL handler entered in the middle of a glyph's blit - 3 of 11 rows in memory at the record as the
  original (the host had 11); level 29: 32 pixels of an object drawn by blits beside the beam.
- A jsr into a table of bra slots pushes its return address before the slot's instruction (recomp): an interrupt
  taken at that boundary stacks its frame below it. The push came behind the slot's TICK - the handler ran 4 bytes
  higher and left other bytes under the stack pointer (Tower Assault: `jsr (0,a5,d0)` at $C06956, 22 records of the
  boot scenario with another stack page, every time equal). A slot holding an rts writes the address too.
- An interrupt level rises at the later of its request and its enable (`H_ENA_T`): the host hears of a request at
  the instruction boundary behind it and of an INTENA write at the write. Tower Assault, level 29, frame 9365:
  `move.w #$C000,INTENA ; rts` with VERTB waiting - the handler behind the rts, as the original (8 colour clocks).
- Tower Assault with the three: boot scenario state 8873 / 8873 (8846), picture 5 / 5; level 29 from the boot 8832 /
  8832 (8826), picture 5 / 5 (4 / 5); level scenario V02 2497 / 2497 (2495); V05, V10, V20, V33, lv1 100 % as
  before. Times of 1.9.1's records, bus maps and sound unchanged. **Translate again.**

## 1.9.1 (2026-12-02)

- DDFSTOP written while a line's fetch window is open (ABTA KIT-GAP G20): the bus map kept the window it worked out
  where it opens. vAmiga applies the write 4 colour clocks behind its slot (Sequencer::setDDFSTOP): a stop still to
  come is dropped, the new one counts when it is still to come, with no stop left the window runs to the hardware
  stop $D8 (`arek_bpl_restop`, the Copper's MOVE and the CPU's write). Tower Assault, the first frame its game list
  runs in (7701): line 0 has a window from $88 with the old stop $D8 and the list's MOVE DDFSTOP $D0 in slot 152 -
  10 units as vAmiga's bus log, not 11; the VBL handler's COP1LC write no longer waits 8 colour clocks too long
  ($C008F2 at (1,14), AUD0PER (4,188), AUD0VOL (6,0)).
- The PC in the host's register log as vAmiga's (ABTA KIT-GAP G21): Moira's pc0 is the next instruction's address
  from the instruction's last prefetch on, so a write made behind it (`clr`, read-modify-write, a move to `-(An)`) is
  logged with the address behind the instruction. `host_trace --reglog` takes it from the bus pattern (`h_pc0`).
  Tower Assault's `clr.w $dff0d8` at $C19906: $C1990C as the original.
- Boot scenario, the full records of the register log (time, register, value, PC), frames 845 - 10276: 8 frames
  differed on 1.9.0, none now. State, picture and `arek parity`'s sound number unchanged (parity compares register
  and value per frame). Build the host again; no need to translate again.

## 1.9.0 (2026-12-02)

- The Reflections packer (Shadow of the Beast III, KIT-GAP G1): `arek.packers.reflections`, `arek refl`, the MCP
  `unpack` kind `reflections` (taken by `auto` too), `arek scan` / `scan_packed` report its blocks. A backwards LZ
  (bit longs read from the block's end, literal counts of 3 / 4 / 10 / 18 bits, copies of 2 .. 255 bytes with distances
  of 8 / 12 / 14 / 16 bits) and an optional run-length pass done in place on the LZ output, read from the game's own
  decruncher. No magic and no checksum: a block is a hit when the full unpack uses both streams up exactly (13 game
  disks scanned: the two blocks that lie whole in one sector found, no false hit, 0.4 s a disk at most). The
  run-length stream's first three bytes sit at its end and go back before anything is read; a port that fixes the
  result's first three bytes afterwards is wrong whenever those bytes hold a run code (19 of the game's 23
  run-length files). 25 files of the game unpack with both streams used up exactly; ten of them compared with the
  emulator's RAM after the game unpacked them: 0 bytes differ.

## 1.8.0 (2026-12-02)

- `arek trace run --at-frames` (ABTA KIT-GAP G19): the frame every `--at` second's commands ran in, printed and
  written to `FILE.at.json`. A script's waits count seconds of the master clock from where the commands before them
  ran and the commands run in line 0 of the next frame, so second T is not T x 49.92 frames (Tower Assault: second 80
  = frame 3950; short fields, a frame's rest lost at every wait). A rebuild applies the same events - a disk out of
  the drive, another one in - in those frames. The script asks the debugger for the beam before each second's
  commands; the trace is the same with and without (measured). docs/HEADLESS.md.

## 1.7.7 (2026-12-02)

- A PC-relative operand is a read of the program stream. Moira's bus pattern holds it as a prefetch; the translation
  read it as data and took the pattern's data cycle - in `move x(pc),<memory or register>` the write's, which then came
  behind the final prefetches (a bus cycle late, more beside DMA). The translation reads it with `rd8_pc / rd16_pc /
  rd32_pc` (BUS_PCREL) and the host makes no data cycle for it when the instruction has a pattern. Tower Assault's
  `move.w $c19454(pc),$96(a6)` (DMACON, a channel's start): slot 224 as vAmiga (slot 0 of the next line before). Boot
  scenario: every one of the 8873 records at vAmiga's colour clock, state 99.7 % (99.1 %); levels unchanged.
  Translate again.

## 1.7.6 (2026-12-02)

- The first release with 1.7.5's changes: v1.7.5 was tagged but not uploaded - its new TOD test looped through the
  record's pc and wrote a record a pass (16 GB a run; the release workflow's suite timed out on it). The test's tick
  happens once now (0.6 s, one record). No change to the kit's code.

## 1.7.5 (2026-12-02, tagged, not on PyPI: see 1.7.6)

- The boot from the disks as vAmiga's (the rest of ABTA KIT-GAP G7), measured on Tower Assault from the loader's entry:
  a module's instructions take its own bus rows (`BUS_UNIT`; the loader at $C000A2 was timed by the game's rows, 16
  colour clocks); the next frame's first lines mapped again with the DMACON / COPxLC write that changes them; the
  display's Copper stands without COPEN (C and Python renderers), takes COP1LC at once in a frame that began with Copper
  DMA off and a COPJMP by the CPU (the field stayed short as on vAmiga); the CIAs decoded as vAmiga (A8-A11, A12 / A13), a word access one access
  with one E-clock wait (`CIA_HOOK16`), the TOD counters (`? ciaX tod` in the capture, "@tod" in the state: the game's
  random seed); CIA-B's PRB reaches the drive at the E clock's sync point; a disk change puts the head at the track's
  start. Boot scenario: state 99.1 % (0 %), picture 5/5, sound 99.8 % (66.8 %); levels unchanged. Translate again,
  capture the loader's state again.

## 1.7.4 (2026-12-02)

- clr and Scc read a custom register before they write it (ABTA KIT-GAP G17). The 68000 reads the operand first
  (Moira: readOp, prefetch, writeOp); a write-only register takes the word on the bus (peekCustomFaulty16). The
  translation left the read out: Tower Assault's `clr.w $dff0d8` (AUD3VOL) wrote one 0 where vAmiga writes $33FC (the
  prefetched opcode) and 0 four colour clocks later - 75 frames of the scenario set's sound. Now `rmw_read8/16/32`
  before the write when the address is a custom register (elsewhere nothing). V02: 1573 of 1573 sound frames (1572),
  the state unchanged (2497 records, no time difference). tests/data/clr_wo.s: vAmiga's pairs of writes. Translate again.

## 1.7.3 (2026-12-02)

- The Copper fetches its list as the CPU left it (ABTA KIT-GAP G16). The bus model worked a frame's Copper out from the
  list at the frame's start; a CPU write to a word the Copper fetches later in that frame now reaches it (runtime hooks
  `chip_write_hook` / `chip_wrote_hook`, `COP_RAM_HOOK`; `arek_bus_ram_write`, `arek_bus_remap`): the frame is worked
  out again from the write, earlier fetches keep the word they read. Tower Assault V29, frame 9489: the split's WAIT
  rewritten from line 83 to 81, the Copper's MOVEs two lines late in the host, the CPU 44 colour clocks behind by line
  197 and the object tables apart from frame 10036; fixed, 2356 records to frame 10277 equal (62 time and 173 RAM
  differences before). tests/data/cop_ram.s: 129 of 129 vAmiga records (none before). Translate again.

## 1.7.2 (2026-12-02)

- A write to unmapped memory takes no bus slot (ABTA KIT-GAP G15). vAmiga's poke of MemSrc::NONE only puts the word on
  the bus; the host took a slot and waited, and clr's read before its write (a peek of the same address, which the
  translation does not make) took one too. New: the runtime's `oob_write_hook` (`recomp --oob bus`) takes the write's
  cycle back, and an instruction's other data cycles there take none (`arek_bus_pat_oob`). Tower Assault V33, frame
  9158: `clr.b (a1)` with A1 = $8078D0A7, 8 colour clocks instead of 6; fixed, 730 records to frame 9388 equal with
  whole-RAM hashes. tests/data/oob_write.s: 768 of 768 vAmiga records (23 before). Translate again: the runtime is in
  the translation.

## 1.7.1 (2026-12-01)

- A read of unmapped memory sees the DMA of its own slot (ABTA KIT-GAP G13). Moira reads one colour clock into the bus
  cycle; the host took the slot before. Tower Assault V31, frame 8915: BPL5's $199E in vAmiga, BPL3's $0000 in the host,
  two object tables apart a frame later; fixed: all 111 records to frame ~8956 equal with whole-RAM hashes.
  tests/data/floating_bus5.s (5 lowres planes: reads in a bitplane's slot): 767 of 768 vAmiga words (650 before); the
  one left, a read on the frame's last line, is open.
- An audio interrupt request comes at the Paula model's time (ABTA KIT-GAP G14). h_audio_irq set INTREQ without a time,
  so the request counted from the instruction boundary where the host ran Paula up to now - the level-4 handler up to an
  instruction late. V50, frame 8930: after a jsr instead of before it (+16 colour clocks), an object's graphics apart in
  frame 8936; fixed: the run goes the original's way to frame 9190 (442 records). tests/data/aud_irq.s: all 512 vAmiga
  records (time and stacked PC; 43 before).
- `HOST_OOB_DEBUG=1|2` (where a floating-bus read looked), `HOST_IRQ_DEBUG=N` (the first N interrupt entries with the
  request's and the IPL sample's times).

## 1.7.0 (2026-12-01)

- A level still pending at a handler's rte is taken at once (ABTA KIT-GAP G11). Tower Assault's VBL handler raises
  COPER itself; Moira takes it before the instruction at the stacked PC, the host after one more instruction (6-9
  colour clocks late: frames 8926, 9207-9209 - another instruction interrupted, the stacked PC the one strict-state
  difference). tick_hook now treats the rte as a boundary (its end, its IPL sample, then host_irq again) and records the
  pc reached after it at the rte's end (it was 10 colour clocks early: the "-10" at frame 8902). Probe
  tests/data/irq_after_rte.s: 71 colour clocks and the same stacked PC in all 341 vAmiga records; the host had 73-100.
- The input line at a capture (ABTA KIT-GAP G12): `trace run --capture-at` writes `inputs_taken` / `inputs_frame_taken`
  (VAHL_INPUTS at the stop, from the run's own trace) into cpu.json, `arek host state` writes `@input N T`, host_trace
  starts there (not in the state's frame when T = 1). `arek host state --inputs-pc PC...` counts only the comparison
  run's breakpoints - the capture address takes lines too (V11: $C00ABC alone in frames 8562 and 8587). Measured on
  Tower Assault V05 / V11 / V27: with the count by $C008CA / $C00ACE all records of the full-RAM comparison equal (10/10,
  8/8, 8/8). `HOST_INPUTS_DEBUG=1` prints where host_trace takes each line.

## 1.6.0 (2026-12-01)

- Input lines at the original's breakpoints (ABTA KIT-GAP G10). `arek trace run --inputs` takes the next line at the
  first hit of any of its breakpoints on lines 0-99; Tower Assault's VBL entry ($C008CA, line 0) reads JOY1DAT before
  the tick ($C00ACE, line ~59), and host_trace, taking the line at TICK_PC, saw every input a frame late (frame 8908:
  another branch at $C1BA1C). New: `host_trace --inputs-pc PC[,PC...]` - the line at the first pass of any of them in
  the window, inside interrupts too; `--inputs-index N` - the lines the original took before the state, counted by the
  new `arek trace inputs-index ORIG.vtr --frame F` (a frame without a hit in the window takes none: Tower Assault's
  level-1 state has 6 299, not frame - first = 6 301). Tests: the handler sees the line of its own frame with
  --inputs-pc and the previous one at the tick; the count over frames without a hit.

## 1.5.3 (2026-12-01)

- Bitplane DMA switched on within a line (ABTA KIT-GAP G7, part 2). Tower Assault's logo: the Copper writes BPLCON0
  $C204 in slot 132 of line 0 (after 32 sprite MOVEs), vAmiga fetches hires 4 planes from 136 to the window's end; the
  bus map decided the line's fetch at DDFSTRT (no planes then). The window now opens at DDFSTRT without planes too and a
  BPLCON0 written inside it (Copper or CPU, + 4) changes the planes from there. Tower Assault's boot to frame 2599:
  113 358 of 113 361 passes equal to vAmiga (1.5.2: 1 806); the rest is the loader's disk timing and frame 2599's VBL.
- The field and the master clock of a capture (ABTA KIT-GAP G8). Tower Assault's level 1 from a capture: the VBL took
  `beq` instead of `tst.w` of a wait loop (stacked PC $C0A39E for $C0A398, entry at (0,34) on both). Three causes, all
  measured: the host made every field long again without LACE (G35) - vAmiga keeps LOF, Tower Assault plays on
  312-line frames after its logo's interlace (now as vAmiga; HOST_LOF_LONG=1 for the old rule); the E clock's phase was
  worked out as 2 x frame (every frame long) - now on the absolute axis, put on the emulator's master clock by the
  state's `@clock` (SWIV's captures: 0 apart, nothing changes; Tower Assault's: 1 591 951 colour clocks, the phase 2
  off); `@audio`'s PERFIN was the master clock taken as the host's axis (1.6 million colour clocks back, channel 0's
  words a line early) - now its distance from the capture's clock. `arek host state` writes `@lof N` and `@clock C`.
  Measured: Tower Assault's level 1, 1 282 passes of the loop, the VBL and the tick equal to vAmiga (1.5.2: 2); frame
  8902's VBL equal; the next difference is in its VBL handler (10 colour clocks).
- `host_trace --range START:LEN[h] ...` (ABTA KIT-GAP G9): the record holds the ranges asked for, as `arek trace run
  --range` - Tower Assault's stacks at the top of slow RAM can be left out (`0:80000h c00000:7f000h c7f000:1000`).
- Synthetic tests: tests/test_bus_g7.py (BPLCON0 within the window, the state's `@lof` / `@clock`), the audio state
  with a clock off frame x 71 051, `host_trace --range` (tests/test_host_core.py), the field rule with and without
  HOST_LOF_LONG.

## 1.5.2 (2026-12-01)

- Register writes as vAmiga times them (ABTA KIT-GAP G7). Tower Assault's boot went apart from vAmiga at
  `move.w #$8380,DMACON` (frame 1175, line 132: the next instruction at h 62 in the host, 63 in vAmiga) and after
  `tst.w COPJMP1`. vAmiga's bus log of that line: the write in slot 59, the waiting Copper's first fetch in 61 (odd), the
  CPU's next access in 62. The bus map now applies a CPU write where vAmiga's recordRegisterChange does - DMACON + 2
  colour clocks behind the write's slot, DIW / DDF / BPLCON0 + 4 (`arek_bus_cpu_reg_at`: the effect from `at`, the past
  up to the write's slot); a COPJMP by the CPU makes the Copper ask for the bus from the next clock (a free even clock,
  the fetch two later - COP_REQ_DMA); a read of a write-only custom register writes the word on the bus into it and
  returns it (peekCustomFaulty16: `tst.w COPJMP1` restarts the Copper - the host keeps the bus's word in every build
  now); the vertical DIW flip-flop is cleared on VSTOP or line 312 only, in the bus map and in the picture, so a short
  frame passes it on (Tower Assault's logo: vAmiga fetches lines 0-299 of frame 1177 because DIWSTOP $40C1 = line 320
  was never reached in frame 1176; the kit started at 44). Measured: Tower Assault's `tools/pcs_cmp.sh` (74 passes from
  $70008, frames 844-1175) 74 equal to vAmiga's clock (1.5.1: 1); the first difference moves to pass 1806 (frame 1177,
  line 0: the logo's Copper list sets BPLCON0 in slot 132, vAmiga fetches from 136 - bitplane DMA switched on within a
  line after DDFSTRT, still open). Synthetic (tests/test_bus_g7.py): the waiting Copper fetches 2 clocks behind a DMACON
  write (1.5.1: 3, the first fetch lost in the past), a COPJMP's first fetch 4 clocks after the CPU's slot (1.5.1: 1), the
  flip-flop passes a 312-line frame and not a 313-line one, `move.w $dff108,d0` gives the prefetched $7237. A probe of
  DMACON and Copper strobes across 288 lines (6 kinds x 48 places): the action's clocks equal to vAmiga in 285.

## 1.5.1 (2026-12-01)

- The custom chips' and the CIAs' mirrors (ABTA, after 1.5.0). Alien Breed: Tower Assault reads $C8xx0C about 70 000
  times in level 20; on an A500 with 512 KB slow RAM that is no unmapped memory but the custom chips' mirror (vAmiga:
  MemSrc::CUSTOM_MIRROR from the end of slow RAM to $D7FFFF; CUSTOM at $D80000-$DBFFFF and $DE0000-$DFFFFF; CIA_MIRROR at
  $A00000-$BEFFFF) - 1.5.0 gave it the floating bus. The runtime now answers there as vAmiga: the custom register
  address & $1FE (reads and writes), the CIAs (CIA() = $A00000-$BFFFFF). Measured on vAmiga with a synthetic disk:
  DMACONR read through $C8, $D0, $D8, $DE and $DF0000 after a DMACON write through $C80096 ($2200 everywhere),
  $A0E001 = $BFE001, $A0D100 = $BFD100, JOY0DAT through $C8000C = $DFF00C. A translation without `--slow` keeps
  $C00000-$D7FFFF outside (a missing `--slow` still stops). Tower Assault's level 20 (scratch copy, `--oob bus`,
  11000 frames): reads outside RAM 70 193 -> 47, the run as before (1647 records), the 43 reads at $C0E6D4 unchanged.

## 1.5.0 (2026-12-01)

- The floating bus (ABTA KIT-GAP G6): `arek recomp --oob bus`. Alien Breed: Tower Assault reads $2A25E0 in levels 20,
  30, 31, 33, 41, 46 and 47 (`move.w (a3),d0 / andi.w #63,d0 / cmp.w #59,d0`); nothing answers there on an A500 and
  vAmiga gives the word last on the bus ($0240, $FFFF, $E7FF in frames 8445-8465). `--oob stop` ended the run, `--oob
  zero` gave 0 and the state went apart. Now a read of unmapped memory gives what vAmiga gives (Memory::dataBus): the
  CPU's last bus cycle - the prefetched word at pc + 2 + 2 * (program-stream reads before the access, from the bus
  pattern) or the value of its last operand read or write - unless DMA moved a word after it: bitplane (the display
  model's pointers at that line's fetch), sprite and Copper (the bus map records each slot's address, `ArekBus.dma_at`),
  audio (Paula's word), disk. The read takes no slot and does not wait (2 colour clocks); a byte read takes the low
  byte. The bus model keeps the kind of the CPU's last two cycles (`kind_next / last_kind / prev_kind`) and the
  instruction's program-stream reads (`pat_np`); the runtime calls `BUS_VALUE` on every CPU access and `OOB_READ16`
  for an unmapped word (only in `--oob bus` builds; `stop` and `zero` translations are as before). Measured with a
  synthetic disk (tests/data/floating_bus.s: 4 bitplanes, a sprite, audio, the Copper; 768 reads of $200000 in eight
  forms, one per line, across the frame) on vAmiga: prefetch 214, bitplane 355, the written word 33, sprite 8, audio 2,
  byte and Copper 156 - the host (HOST_IPL_MODEL) gives all 768 words and the VHPOSR after each equal.

## 1.4.0 (2026-12-01)

- User mode: two stack pointers (ABTA KIT-GAP G4). Alien Breed: Tower Assault runs in user mode from its loader on
  (SR $0004, USP $C7FB00, SSP $C7FF00; vAmiga enters its VBL with a7 = $C7FEFA); the kit had one a7, so every interrupt
  frame and the handler's movem landed under the user stack and the state could never be 100 % equal. The translation's
  `M68` gets `osp` (the other mode's stack pointer) and `split` (both known). `move to SR`, `andi / ori / eori #,SR`,
  `rte` swap a7 when S changes (`sr_write`); an interrupt (`h_enter_pre`) or a TRAP from user mode enters on the
  supervisor stack (`sr_super`; TRAP_END watches the supervisor stack); `move.l An,USP` / `move.l USP,An` are decoded and
  translated (4 cycles). `arek bpstate` keeps vAmiga's ISP / USP in cpu.json, `arek host state` writes `@sp SSP USP`
  (from capture.log for a capture made before 1.4.0), the native and the page engine load it (`host_sp_state`), and
  `arek host boot` carries it over. Without `@sp` and without a `move to USP` nothing changes: one stack as before -
  every supervisor-mode game and every host that zeroes its `M68` and loads SR with `sr_set`. Measured on Tower
  Assault's two captures (loader entry $C00000, game entry $C00004, both SR $0004): 1.3.0 writes no stack line, 1.4.0
  `@sp c7ff00 c7fb00`, the rest of state.txt and the RAM identical. Synthetic games (tests/test_host_stacks.py): ABTA's
  example - supervisor a7 $8000, USP $6000, `move #0,sr`, VBL - the frame at $7FFA-$7FFF and $5FFA-$5FFF untouched;
  a state with `@sp` in user mode the same; without `@sp` the frame under the one a7 as before; `trap #0` from user mode
  on the SSP and back to the user stack as the game left it. Measured in Tower Assault's own translation (ABTA's sources of
  the day, translated with 1.4.0 in a scratch copy, host_trace with HOST_FLOPPY from its loader capture, 35 VBL entries at
  $C008CA, frames 2599-2633): with `@sp` a7 at every entry $C7FEFA as in vAmiga, the frame there SR $0004 and a PC of the
  game; the same state without `@sp` (one stack, as up to 1.3.0) a7 $C7F9BC-$C7FAF2, under the user stack.
- HOST_FLOPPY: a disk change while the game runs (ABTA KIT-GAP G5). The drive model kept the encoded track of the old disk
  until the head moved and knew no /CHNG: Tower Assault read the identity of the old disk after "INSERT DISK 2" and asked
  again for ever. `ahd_set` counts the images of each slot (`AHD_GEN`); a new image in DF0 (`engine_set_disk(0, ...)`,
  `ahd_set_file`, an empty one = ejected) makes the model encode the track again and pull /CHNG low until a step with a
  disk in (vAmiga's dskchange); the image a run starts with is no change. Synthetic: a loader reads track 0 twice with a
  new image between - the second read gives the new disk's sectors and /CHNG is low (1.3.0: the first disk's sectors
  again). Measured in Tower Assault's translation as above, its disk swap through `ahd_set` instead of ABTA's
  workaround (`HFL.tvalid = 0; HFL.dskchange = 0`): the game takes disk 2 at frame 4100 and its pictures at frames 4300,
  4330 and 4357 are byte for byte those of ABTA's run with the workaround.

## 1.3.0 (2026-12-01)

- `arek imp` (ABTA KIT-GAP G1): the Imploder (`IMP!`) is the Atomik (`ATN!`) format under another magic, so the kit's
  decoder takes both (`arek.packers.atomik.MAGICS`; `pack(..., magic=b'IMP!')` for tests). `arek scan` verifies IMP!
  blocks by a full unpack (`imploder` in the report, "unpack: arek imp" at the signature), MCP `unpack` takes
  kind `imp` (auto by the magic), `wb-atn.js` and so `wb-content.js` / `arek web payload` take IMP! blocks too.
  Measured on Tower Assault's disk A: the main program at $98800, a 139 924-byte block -> 242 364 bytes, the stream used
  up exactly, a HUNK file (CODE 199 076, BSS, DATA, BSS, BSS) with no trailing bytes; the block at $2D88 1 964 ->
  25 017; the AGA program at $C0800 runs past the end of the image (its stream continues elsewhere); the two other
  `IMP!` hits ($232A, $2C22) are not blocks (sizes of a gigabyte, refused). Only the two measured magics are taken.
- `dfN insert PATH` events (ABTA KIT-GAP G2): RetroShell groups only double quotes - an unquoted path with spaces, a
  single-quoted or backslash-escaped one stopped the run ("Too many arguments", `VAHeadless ended with status 1`), a
  missing file said only "Unsupported file type". The kit checks the disk before the run (exists, ADF size) and hands
  the path on absolute in double quotes, whichever spelling was given (`shot.insert_event`). Measured on Tower
  Assault (disk A booted, disk B at 80 s, fire at 82 s): 1.2.1 with the unquoted TOSEC path - status 1; 1.3.0 unquoted
  and single-quoted - the same picture at 100 s as through a link without spaces (the credits). The double-quoted
  path worked already in 1.2.1 (the same picture).

## 1.2.1 (2026-11-27)

- `arek trace run` without a written trace (KRAK-amiga KIT-GAP 1): the error said only "is VAHL a build with a trace
  patch?", also when the patch was there and the game first passed the breakpoint after `--end` (KRAK-amiga starts at
  6.4 s, the run ended at 6 s) - the search went to the emulator. It now names the breakpoints / watchpoints that were not
  hit between `--arm` and `--end` when the run reached the end, says when the run stopped before `--end`, and asks about
  the patch only when VAHL could not be checked. The end picture is saved by an absolute path as `OUT.png` (a relative OUT
  put it into /tmp as a .raw, never next to the trace) and tells whether the run reached `--end`. Measured on KRAK-amiga's
  disk (VBL handler $1a70): `--arm 2 --end 3` - 1.2.0 the patch question, 1.2.1 "breakpoint $1a70 not hit between --arm
  2 s and --end 3 s (the run reached the end)"; `--end 9` - 11 records as before, OUT.png 716 x 285.

## 1.2.0 (2026-11-23)

- `arek host engine --lib [--target T]` (AmiBounce for iPhone, JUMP-amiga KIT-GAP 5): the engine of a page as a static
  library for a native app - `OUT/libarek_engine.a` (ENGINE_LIB: the game in its own thread as `--thread`, no `main()`) and
  `OUT/arek_engine.h` with every API function, generated from arek_host_engine.c; an iOS target through `xcrun -sdk
  iphoneos|iphonesimulator clang -target T`; every native build (`--native`, `--lib`) with `-ffp-contract=off` (wasm has no
  fused multiply-add; clang on arm64 would fuse and part from the page); `ENGINE_ASYNC` natively without a thread stops
  with an error naming ENGINE_LIB (it is the ASYNCIFY build). Measured: AmiBounce's 9 levels by its bot, 32 024 frames -
  the library's hash of picture + chip RAM equals the wasm page's in every frame; the simulator's library builds (arm64)

## 1.1.0 (2026-11-20)

- The version numbers follow Semantic Versioning from here on (see above); 1.0.101 is followed by 1.1.0.
- The parity tools, from JUMP-amiga's KIT-GAPs (the first game written for the kit, its browser page): `arek parity` /
  `parity.compare_shots` compare two pictures by their bytes first and skip equal rows (JUMP-amiga: 665 pairs took 6 min
  45 s; 256 of its pictures 19.6 s -> 0.3 s, the same result); `trace.fnv1a64` hashes long data in C through ctypes,
  built once into `$AREK_CACHE` (default ~/.cache/arek) with `$CC`, the Python loop without a compiler - the same value,
  55x faster on 512 KB (a full capture against `--range 0:80000h` hashes 512 KB a record); `compare_audio`: the
  rebuild's frames after the frame of the original log's last record are not compared (`beyond`; the original's run
  ended before the game wrote to Paula) and a scenario's `"until": N` leaves out the frames after N on both sides -
  SWIV's six suites' logs unchanged, a Turrican II capture pair 127 frames beyond; `--shot-frames FIRST:LAST:STEP`
  (every STEP-th frame; more than the build's 64 windows: the whole window, the frames between deleted); a pipe closed
  early (`arek trace show | head`) printed BrokenPipeError at the interpreter's last flush; HOST.md: the threaded
  engine computes frame 0 without a permission

## 1.0.101 (2026-11-20)

- `wb-kresba` 1.2 (Turrican II KIT-GAP): a composition with `c.palScreen` (wb-scene `palAnchor: 'screen'`, Turrican II
  KIT-GAP 27 - the Copper's colours belong to the screen's rows, the sky's gradient stands while the camera moves between
  two frames) is coloured as `WBSCENE.reference` colours it: every device row by the palette of its SCREEN row - the terrain
  at device rows (at a fractional camera one game row spans two screen rows), objects and sprites by the screen rows they
  are drawn on (off the game-row grid by device row). 1.1 coloured the terrain by world rows of frame B, so between two
  frames of a vertical scroll the sky's gradient sawed again. Without `palScreen` nothing changes (SWIV). Measured in
  Turrican II's page (:8946, build fed51c6, read only, compositions at 1/4, 1/2, 3/4 between two frames that differ
  vertically, on whole device pixels): 1-1 36 compositions, 1.1 off in 31 (2.27 M pixels), 1.2 in none; 2-1 24 and 5-1 53
  (no gradient there) 0 in both

## 1.0.100 (2026-11-20)

- `wb-kresba` 1.1 (Turrican II KIT-GAP, its step 4 - Enhanced drawn from the game's state): the view starts at
  compose()'s `cam`, which is already the view's top-left - 1.0 took `ext` off once more, so with margins the whole
  picture was `ext` px off (SWIV draws without margins and never showed it); the hardware sprites `c.sprs` are drawn as
  `WBSCENE.reference` draws them (after the objects, lower k on top, on the screen or with the ground per axis, a sprite
  fixed on the screen with its screen rows' palette; `opt.sprites: false` leaves them out); `opt.window` 'over' / 'all'
  puts the game's own window picture (`c.win.over`, with 'all' also `c.win.idx` at `window.origin`) into the terrain's
  indices in frame B's raster, after `game.indices`, below the objects - the page's safety net for what the state does
  not explain. Measured in Turrican II's own page (:8946, read only, kit module injected): 6 levels x 24 compositions
  with 72 / 48 px margins, 152-233 sprite occurrences per level and the window's `over` in 1-1 / 2-1 - painted by 1.1
  with a map adapter and `window: 'all'` they are `WBSCENE.reference` with 0 differing pixels; 1.0 differed in every
  composition (1-1: 10.6 M pixels in 24). SWIV (no margins, no sprites, no window option) draws as before

## 1.0.99 (2026-11-20)

- `arek roots`: a root that is an entry of a run of `bra.w` slots shorter than `--min-slots` brings the whole run
  (`--min-table`, default 3 - a pair of `6000 xxxx` also occurs in data; 0 turns it off); `roots.slot_table(data, base,
  a)` gives the run of an address. Turrican II, boss 3-2: the state machine jumps into a table of three `bra.w` at
  M02 $265a8 by a computed address; `lea` found the table's first entry only, the build stopped in that fight with
  "unknown routine 265b0" - no bot route and none of the 66 parity runs ever reached it (found by the Turrican session
  building the level at the boss; its own tools/modules.py had the same rule). Measured on all seven Turrican II modules
  (read only): M02 1135 -> 1137 roots, exactly $265ac and $265b0; M00, M01, M03, M04, M05, M06 unchanged (no false
  root from a `6000 xxxx` in data)

## 1.0.98 (2026-11-19)

- `arek_bus_paula.h`: a DMACON write takes effect before the channels' events of its own colour clock (SWIV KIT-GAP 25).
  vAmiga runs a register change first in a cycle (the REG slot); the model ran Paula up to and including the write's
  clock, so a period's end on the very clock a channel's DMA went off still went 011 -> 010 and raised a DMA request -
  vAmiga goes 011 -> 000 (AUDxIP set: no byte, no request, no interrupt). SWIV, frame 26 968: DMACON $0001 at 220:162,
  effective 220:164 = AUD0's period end (AUD0PER 375); the model's request took slot 221:13, a `bsr.s` the CPU made there
  ended 1 CCK late, the VBL of the next frame came an instruction earlier and the game's seed ($4380, VHPOSR in its CIA-B
  sound interrupt) differed - measured by SWIV down to the slot (the original's bus log and audio log against the
  host's). Before the fix a rule "DMA off = slot free" was tried and dropped: `arek selftest audio` fell to 1007 slots
  apart; vAmiga serves a pending audxDR in its slot whatever DMACON says (SequencerDas.cpp). Measured: the audio
  self-test unchanged (37376 slots, every sample, 53541 / 53542 / 53482); SWIV's native engine (scratch build of its
  game code, deleted) 9000 frames from the TOSEC start, keys alt: the state de9a9a40896e2f59 as before, the audio hash
  0b8c88c608a54ba3 -> 68ad4422afc1e922 - 32 sample values around frame 2 902, one channel ending on such a tie without
  its next byte; a synthetic test of the tie (the clock itself and one clock later)
- `arek web test` 1.6.1 (Turrican KIT-GAP 39): a fractional CRT period or content size (a page that drew the stepless
  zoom although `set()` asked `stepless: false`) is a §5.4 / §5.4b failure that names the values, not a TypeError.
  Measured on Turrican's test build d286455: 287 checks, 0 failures

## 1.0.97 (2026-11-19)

- `wb-nastaveni.js` 1.7 + `wb.css` 1.1: compact menus (the user: "the menus smaller, more compact - setting Display covers
  nearly the whole game, I do not see the changes at once"). A panel was as wide as the window as soon as it held a long
  note (`.wbpanel` had only a minimum width): now at most 400 px, the note wraps; dense rows (12 px, 1 px padding), the
  page's `.mode-picker` (Original / Enhanced) on one line; the six colour rows in one folded group 'Colours' whose summary
  says "changed" when one is not the default (`spec.groups: false` keeps them open); CRT detail and shape only while CRT is
  on; and while the player adjusts a row (drags a slider, changes a select, a check or a zoom button) the panel turns
  see-through except that row - held while the slider is pressed, 0.9 s after a change (`wb-peek`, `spec.peek: false`).
  Measured on a copy of SWIV's test build 6184feb (only the two kit files swapped, scratch, deleted), 1000 x 560 CSS px at
  dpr 2, Enhanced in the game: the Display panel 827 x 524 px before (over the game, cut at the bottom), 400 x 454 after
  (the game beside it), while dragging Blur only its row over the whole game

## 1.0.96 (2026-11-19)

- The machine profile `A500_OCS_512K` (SWIV KIT-GAP 24): vAmiga's `A500_OCS_1MB` with `mem set SLOW_RAM 0` before the disk
  goes in - an A500 with 512 KB chip only. SWIV's original kernel builds its memory list with TypeOfMem and moves its
  loader and the game into the first fast-type memory, $C00000 on a 1 MB machine, where nothing of the translation lies;
  the reference for the dumps from the internet (TOSEC, PNS) is the 512 KB machine. `MACHINE` in local.conf names a vAmiga
  setup or a kit profile (`config.MACHINES`, `config.machine(conf)`), `AREK_MACHINE` overrides it for one run of any
  headless tool (all of them build their script with `shot.build_script`), `bpstate`'s meta names the machine. Measured
  with the PNS image (the user's download, read only): a breakpoint on the loader's entry $152 stops at frame 621 with
  a0 = $100 on `A500_OCS_512K`; on `A500_OCS_1MB` it is never reached

## 1.0.95 (2026-11-19)

- `arek web test` 1.6 (SWIV KIT-GAP 23): every `wbObrazTest.set()` asks for `crtShape: 'lines'` and `stepless: false` - §5
  measures the whole-scale path with the line CRT, and a page whose defaults are the grid and the stepless zoom (SWIV's
  Enhanced since the user's new defaults) failed it (the grid: "columns off the period"; a fractional content size: a
  TypeError) unless its test hook left those keys out; the grid and the stepless zoom keep their own tests in the kit.
  Measured on SWIV's test build 115a4ff (Enhanced grid / fine / 2x / stepless by default): `arek web test --quick` 175
  checks, 0 failures, its hook's workaround not taken (the keys are now sent)

## 1.0.94 (2026-11-19)

- The host's voices get memory of their own and Enhanced a headroom (SWIV KIT-GAP 22 and the user's choice "only Enhanced
  quieter"). 21 of SWIV's 23 sound kinds are made by its driver into the voice's own record in chip RAM (noise, waves, the
  geyser's sine), so a dropped sound cannot be replayed from the game's data: `host_voice_mem()` - `HOST_VMEM_SIZE` (64 KB)
  bytes at the voices' address `HOST_VMEM_BASE` (AUDxLCH 0x0100), outside the machine, where a game's port of its
  generators writes what a voice plays (`host_voice_reg` takes the whole address; below the base a voice reads chip RAM as
  before). The kit's Paula is 7.75 dB louder than vAmiga's (one channel at full volume 0.496 of full scale against
  0.2032), so SWIV-projekt's defaults (shots 270 %) pressed the limiter to -10.3 dB on SCIFI: `engine_aud_mix(-1, level)`
  / `host_aud_base` multiplies every channel's level, tagged or not, and `wb-mixer.js` 1.1 sends `spec.headroom` as that
  base in Enhanced (1 in Original); `WBMIXER.VAMIGA` = 0.4096 is vAmiga's level, `forget()` resends everything to a new
  engine. The native engine's `--audmix K=LEVEL,...`. Measured on SWIV 231b324 (its tags, a scratch build of its game code
  on this kit, deleted): Original 9000 frames state 1d9c717cb9d076bc / audio 244549409091af6e as before; SWIV's
  mix_limit.js with the Enhanced defaults on SCIFI c1_l5 6000 frames the limiter's lowest gain 0.304 (-10.3 dB) at base 1,
  0.664 (-3.6 dB) at 0.4096, the FINAL arena 3000 frames the same two numbers, the sounds' counts the same in every run

## 1.0.93 (2026-11-18)

- Enhanced sound for SWIV (the user: SWIV-projekt's "pretty good Enhanced sound - playing the channels that would be dropped
  - and the audio mixer"): the host's voices, the sound kinds and `wb-mixer.js` 1.0. `arek_host.h`: four output-only
  voices (`host_voice_reg` / `host_voice_dma` / `host_voice_side` / `host_voice_busy`) - a second Paula state machine
  reading chip RAM with a slot map of its own, no DMA slot, no interrupt, no write; a stopped voice is silent (no DC
  offset). `arek_audio.h`: eight channels (4-7 the voices), a stereo-linked compressor-limiter (-6 dBFS, ratio 8, knee
  6 dB, attack 3 ms, release 150 ms - SWIV-projekt's values) only while a voice sounds or a gain or a level is above 1,
  letting go by its release; a mixer level per channel as an event in time with the samples (`ara_level_at`). The sound
  kinds: a game's hook tags the sound starting on a channel (`host_aud_tag(ch, kind)`, from that instant at the kind's
  level - an explosion after a shot on the same channel is never a frame at the shot's level) and counts the ones it
  drops (`host_aud_dropped`); the page sets a kind's level with `engine_aud_mix(kind, level)` (also for the sounds
  playing now) and reads `engine_aud_counts()`; `engine_aud_gain(ch, l, r)` places a channel (ramped over a frame),
  `engine_aud_limit_min()`; the native engine's `--audhash` / `--audout FILE`. `wb-mixer.js` 1.0: the page's groups
  (kind i on Paula, 32 + i on an extra voice), master and extra voices, 0-200 %, lights (played / extra voice / silenced),
  defaults / all 100 % / copy values, a double-click gives a row its default, only the player's own values are stored;
  Original all 100 %. `wb-zvuk-worklet.js` 1.1 (SWIV KIT-GAP 21, a click at the end of the game): a dropout holds the
  last level and fades it over 100 ms instead of jumping to zero, the sound comes back with a 5 ms crossfade. Measured on
  SWIV's native engine (build of its game code, scratch, deleted): 9000 frames from its state - the state hash
  1d9c717cb9d076bc and the audio hash 244549409091af6e (17 305 628 samples) the same as with kit 1.0.92, the limiter
  never in; the voices leave the machine's hash and chip RAM alone, tags at level 1 keep the mix bit for bit (synthetic)

## 1.0.92 (2026-11-18)

- `wb-obraz.js` 1.12 + `wb-nastaveni.js` 1.6: a stepless zoom (the user: "and how about a smooth zoom"). Plain stretching
  makes game pixels 2 and 3 device pixels at random and the rows ripple as SWIV scrolls; plain linear blurs. Now the game
  is drawn at the next whole scale as always (the framebuffer, wb-scene, the test pattern) and the presenter's last pass
  shrinks it to the real size with a linear sample - inside every game pixel one colour, its edge blended over at most one
  device pixel. `WBOBRAZ.stepless(zoom, W0, W, dpr, limit, par)` -> `{ S, shrink, real }` (zoom 0: the whole window),
  `Presenter.size(..., shrink)`, `contentSize(..., shrink)`, `Screen.crt({ ..., shrink })`: the canvas stays its backing on
  whole device pixels (§1 holds, no CSS resize), the Original CRT keeps one line per game row at the fractional period
  (lines and grid), the Enhanced grid stays in device pixels; shrink 1 = 1.11. The menu: `spec.stepless` (+
  `spec.zoomFit()`) adds 'Stepless zoom' (off by default), the slider then runs from 1x to the window in 0.01 steps, an
  exact zoom within 0.04 catches it, the buttons stay; off again - back to the nearest exact zoom. Measured in Chromium on
  the WebGL and the 2D path, dpr 1 and 2, at 2.37x / 2.5x / 4.62x: every game row of the row pattern has a device row of
  exactly its colour, no device row any other colour, one CRT line at the end of every game row; below 2x (1.6x) some rows
  are only blends - inherent. On SWIV's test build 3a3019e (read-only copy, wired as the README says), Chromium, first
  visit with the row on: dpr 1 1920x960 Original 3.55x (exact 3x), Enhanced 2.99x (exact 2x); dpr 2 1440x820 Enhanced
  2.53x (exact 2.5x); box = backing in every case

## 1.0.91 (2026-11-18)

- `wb-nastaveni.js` 1.5 + `wb-obraz.js` 1.11: zoom buttons and an automatic zoom (the user: "buttons 2x 3x under the
  slider, 2.5x if the resolution allows; detect the monitor and preset it"). With `zoom: 'snap'` the zoom row gets buttons:
  'auto' and the exact zooms from 1x up - the whole and half ones when two of them are exact here (a monitor at 100 %: 1 2
  3 4, a Retina: 1 1.5 2 2.5 3), else every exact one (Windows at 125 %: 1.6 2.4; at 150 %: 1.33 2); at most 7. 'auto'
  (zoom 0, formerly 'fit') is the largest exact zoom that fits the window and follows it (resize, full screen, a monitor of
  another scale); it is the default of a snap page that gives no zoom default, and a zoom the player has not chosen
  (`zoomOwn` in the store; a 1.4 store has none) follows the page's default. `WBOBRAZ.zoomSteps(W0, W, dpr, limit, par)`
  gives the exact zooms (SWIV's own k / dpr left the pixel width out), `WBOBRAZ.watchDpr(fn)` a devicePixelRatio change.
  Measured on SWIV's test build 3a3019e (read-only copy, the two modules swapped, its default 2.5 dropped): first visit at
  dpr 1 1280x720 2x (was 2.5 limited to 2x), 1920x1080 4x (was 3x), dpr 1.25 1536x864 2.4x, dpr 1.5 1280x720 2x, dpr 2
  1440x900 3x (was 2.5x), 2560x1440 5x (was 2.5x); a chosen 2x kept through a smaller window and a reload, 'auto' follows
  the window back; a 1.4 store with zoom 3 / 1.5 starts in 'auto'

## 1.0.90 (2026-11-18)

- `wb-pad.js` 1.1: the automatic controller choice (the user: "the automatic detection does not work well"). 'auto' took
  the first device the browser lists - often not the controller (a receiver, a headset, a virtual device) or the same
  controller listed twice. Now 'auto' gives player 1 the device used first (a button, the stick or the hat off where it
  rests - centred on a standard mapping, as first seen on any other device) and player 2 the next one used, in the poll it
  is first used, so no input is lost; a device nobody used is never given, nor the twin of another player's device
  (first used in the same poll, until the two differ - used or not, the directions - for 10 polls in a row; among twins
  the standard-mapped one). `status()` reads the devices itself, names each player's slot as the menu does ("Controller
  2") and the devices nobody uses, and asks for a button while no player has one. `create({ reserve: [1] })` +
  `button(i, n)`: a page's own buttons, no longer auto fire (Turrican II: B = Space); a chosen fire button does nothing
  else (not the d-pad, not the up button). Measured on SWIV's test build cdb0ab7 (read-only, its own two-player wiring,
  only the module swapped and fake devices in the browser), stick right for 0.7 s: one controller - 1.0 and 1.1 alike,
  the helicopter +21; a receiver listed before the controller - 1.0 gave player 1 the receiver (left held, the
  helicopter did not move) and player 2 the controller (the jeep drove right), 1.1 player 1 the controller (+27) and
  player 2 nothing; one controller listed twice - 1.0 drove the jeep with the helicopter's stick, 1.1 not. Node test
  with fake devices (README, WB-RECIPE.md)

## 1.0.89 (2026-11-17)

- `wb-pad.js` 1.0: gamepads and joysticks for every page - the games' own pad.js (Alien Breed II: two players, Superfrog:
  a jump button) made general. `WBPAD.create({ players: 2 }).poll()` once a frame gives each player's joystick bits (right
  1, left 2, up 4, down 8, fire 16 - SWIV's and Alien Breed II's order - or the page's own `bits`); a standard controller
  moves by the d-pad and the left stick past 0.4 and fires by A / B / X / the right trigger, any other by axes 0 / 1, the
  hat on axis 9 and buttons 0-3, 7; per player a chosen controller ('auto': player 1 the first connected, player 2 the
  next), a fire button that fires alone and an up (jump) button that no longer fires; `rows()` are wb-nastaveni 1.4 rows
  (Controls: controller, fire, jump), `fromMenu()` applies them, `status()` names the controllers. Measured on SWIV's test
  build (read-only, the module and a fake controller only in the browser, its bits turned into SWIV's own keys): the
  helicopter moves as on the keyboard - right +108 / +108, left -102 / -102, up -113 / -120, down +96 / +97 world px in
  0.7 s (the pad / the keys; the scroll alone -11), A fires. Node test with fake controllers (README, WB-RECIPE.md)

## 1.0.88 (2026-11-17)

- `wb-obraz.js` 1.10: the CRT in Enhanced without the darkened edges (the user's wish for all games): `Screen.crt()` sets
  `--crt-edge` 0 on the game element in Enhanced - inline, so a page's own copy of the vignette rule obeys it too - and
  takes it away in Original, where the edges stay by the detail (fine .25, standard .5, strong .65);
  `new Screen(game, canvas, { edgeEnhanced: true })` keeps them in Enhanced, `info().crtEdge` says which. Measured on the
  game pages (read-only builds, only the module swapped in the browser): SWIV, Xenon 2 and Turrican II - Original's
  vignette unchanged (.65 / .5 / .65), Enhanced's from .65 / .5 / .65 to 0. Chromium test on the demo page (WB-RECIPE.md)
- SWIV adopted `wb-kresba.js` 1.0 (its commits 330504b, eb3b2b9, not deployed): every paint compared with its own
  `sw_draw.js`, 51 044 paints in all 7 landscapes, two players, the title and the options screen - 0 pixels and 0
  positions differ, no kit gap; `arek web smooth` 3x each path (Chrome, 60 Hz, TOWN): object jitter max 0.004-0.008 px
  on both, paint median 0.95-1.11 ms against 0.88-0.97 ms; its own drawing code removed (sw_draw.js 181 -> 110 lines,
  the adapter and the record)

## 1.0.87 (2026-11-17)

- `wb-kresba.js` 1.0: Enhanced drawn from the game's state (decision 2026-11-17) - wb-scene's composition painted on a 2D
  canvas: the terrain by world rows from the game's adapter (its buffer, its map), the objects by their picture's identity
  (`frame(ob)`: the disk's graphics, a frame built at run time), the foreground cover cut out of an object behind it at its
  fractional position, shadows and flashes in a colour of the row, the palette per world row (per screen row for what is
  fixed on the screen), extras after an object, stage hooks; a fractional camera on both axes; returns where each object
  was drawn and the paint's time for `arek web smooth`. It is SWIV's `sw_draw.js` made general: on SWIV's page (read-only)
  every 10th paint of `sw_draw.js` painted again by `wb-kresba.js` with an adapter of sw_draw's rules - SCIFI, GRASS, RIVER
  (twice), DESERT, 6 193 paints, 0 pixels differ, the drawn positions equal (water in 379 of them, 763 objects behind the
  foreground, 1 444 rotor discs, 7 969 shadows). Chromium test: at a whole camera the reference picture pixel for pixel
  (WB-KRESBA.md)

## 1.0.86 (2026-11-17)

- `engine_picture(0)` (natively `--no-picture`, Node `picture(false)` / `open({ picture: false })`): the engine leaves the
  chips' picture out from the next frame it starts on - no pixels, no RGB - while the Copper, the DMA slots, the sprite
  lines and the scene hooks run on; for a page that draws from the game's state (SWIV's Enhanced picture since
  2026-11-17). SWIV natively, 6 000 frames: 3.3 -> 2.3 ms a frame, the chip RAM byte-equal; `engine_picture(1)` gives the
  picture again from the next whole frame; the hash then covers the chip RAM only (SWIV KIT-GAPS 19, HOST.md)
- `arek roots`: kind `ofs`, offset tables found from the code that reads them - `lea BASE,An` + `adda.w Dx,An` (x1 / x2,
  an `add.w Dx,Dx` / `lsl.w` before doubles it) with a `lea TABLE` up to 64 bytes before, or a relative jump table
  `move.w (T,pc,Dx),Dx` + `jmp` / `jsr (T,pc,Dx)`; the table and its base are reported on stderr. SWIV's image: one
  table, $16422 base $16564, 73 coroutines and nothing else - 12 of them were missing until the end of the game and 60
  of the 74 its bot found by playing are static now (METHOD.md)

## 1.0.85 (2026-11-16)

- wb-scene 2.19: an object or a sprite fixed on the screen takes the palette of its screen row (the band row less the
  window's top), not of the world row under it - on both paths. SWIV's HUD has a colour gradient over screen rows 9-13;
  as the view's camera moved against the window by -2..+1 rows the gradient slid over the HUD. SWIV's record, 711
  display frames: the HUD changed colour with nothing changed in 62 of them with 1.0.84, in 0 now; nothing else moved
  (WB-PLYNULOST.md 2.21)
- `arek web smooth` (websmooth 1.11): `drawMs()`, the page's own drawing time per display frame, reported as median /
  95 % / max and the frames over half a display interval - a page that draws the composition with a renderer of its own
  (SWIV's JavaScript picture) shows the same positions on both paths; its cost on the main thread is what differs
- `arek edges`: the report says where the range a constant meets lies against the constant (`place`: `screen`, `world` -
  wholly outside it, an offset from a moving position such as the camera in level coordinates - or `wide`). SWIV
  $14F1E `addi.w #256,d7` (the bullets' deletion line, 256 below the camera) met -6614..-6048 and was passed over as no
  screen edge (REBUILD-PLAYBOOK.md)

## 1.0.84 (2026-11-16)

- `arek web smooth` (websmooth 1.10) judges holds: a moving object or the player that stands still for 1-3 display frames
  between steps of one direction and then catches up, per mille of the moving frames (limit 0.5 each; player() is sampled
  at every display frame, the samples' sixth element; wb-pagesim 1.1 `player(c)`). The jitter left the catch-up out as a
  jump and SWIV passed at 0.03 px while its player stood still twice every 160 ms. Real Chrome, 60 Hz, 30 s: SWIV
  e86d703 player 57.6 per mille, objects 1.9 (its object ids held a flag the game toggles - the scene lost the pair);
  Xenon 2 0 and 0 (WB-PLYNULOST.md 2.20)
- wb-nastaveni 1.4: `spec.rows`, the game's own rows built and kept like the kit's - select, check, range, button; per mode
  or for both (`perMode: false`), only in some modes, only while another row has a value (`when`), marked "changes the
  game" (the row or some options); `display` / `sound` rows after the kit's, any other section (Debug) into
  `spec.hosts[section]` or a fieldset of its own
- `arek edges CONF` (arek.edges): which constants decide where the game's screen ends - every constant of the code in a
  range of values (`arek recomp --immediates FILE`) becomes constant + a knob in one build (`arek recomp --flow-file FILE`:
  operand / hook / declare lines), the project's scenario runs once with the knobs at 0 and once per executed candidate
  with its knob at the shift; the report: reads, the range of the register the constant meets, whether the outcome
  changed, the project's metrics. SWIV (in-game state of level 1, 2500 frames of random play, 200..340, +64): 3586
  constants, 118 candidates, 34 executed, 30 change the run - both edges SWIV found by hand among them ($1853C addi.w
  #248 the player's limit, $15460 subi.w #256 the deletion line, meeting -48..327: a screen y); the ranges sort the rest
  ($14DCC / $14DE6 cmpi.w #256 meet a screen y 0..450 / 44..299; the 320s of $12EC8 / $12F14 / $12F2E the ring of
  320 rows; $1851C #316 an x)
- wb-vtr.js 1.0: VTR2 records from JavaScript - a rewrite without the original's RAM projects its fields onto the
  original's addresses for `arek trace compare --range` (SWIV-projekt's question)

## 1.0.83 (2026-11-15)

- wb-scene 2.18, `rec.camView` (SWIV's request): the camera the view interpolates, fractions allowed; `rec.cam` stays the
  window's position and the objects' / sprites' screen anchor. `window.origin`: idx's top-left in the world with
  idx.length / w rows (rows above cam for a view that leads the shown buffer); over, or and palette rows stay on cam.
  SWIV's page loop with camView = its 16.16 scroll read at every frame: camera jitter 0.0185 -> 0.0000 at 60 Hz,
  0.160 -> 0.0000 at 50 Hz, 0.0041 -> 0.0000 at 144 Hz; objects 0.114 -> 0.110 / 0.156 -> 0.130; player 0.365 -> 0.357
  (WB-PLYNULOST.md 2.19). A page may edit a composition's objs[].a and draw it with scene.draw(..., c)
- `arek web smooth --headed --channel chrome --init JS|@FILE` (websmooth 1.8): the real Chrome with a window, not
  throttled behind other windows; a script before the page's own
- `arek discover`: a scenario's own `roots` / `module_roots` (Xenon 2: a module of its own per level)

## 1.0.82 (2026-11-15)

- The start from the disks without a Kickstart, measured: `-DAREK_FIRSTREAD` logs every byte a run reads before it
  wrote it ($AREK_FIRSTREAD: "lo hi kinds", c the CPU, b the blitter, d DMA - Copper, sprites, Paula);
  `arek host boot STATE OUT --reads LOG... --disk ADF...` (arek.hostboot) takes, of their union, the bytes the state at
  the entry does not hold as zero, finds them on the disks (copy rules with an FNV-1a - another version of the disk is
  refused) and keeps the rest as the residue: OUT/state (zero RAM, the registers, CIAs, drive as captured) and
  OUT/arek_boot.h (`arek_boot_mem()`, `arek_boot_check()`, with `-DAREK_BOOT_GO=f_xxx` the HOST_ENTRY `arek_boot`).
  SWIV from its capture at $152, seven landscapes x 30 000 frames: 1 648 bytes - 483 from the disk in 3 copies (the
  loader split at the crack's three fixes), in the build the TRAP #0 vector, the trainer's bytes, the memory list (as
  SWIV's hand-written game_boot has them) and 1 253 bytes of the crack's screen the game reads before it clears it;
  all 137 485 records equal to the run from the full state (registers, SR, PC, frame, beam)
- A vector still in the Kickstart ROM ($F80000-$FFFFFF) is acknowledged by `host_vec_lN` / `host_jmp_lN` (the level's
  INTREQ bits, rte) instead of calling an address the translation cannot have

## 1.0.81 (2026-11-15)

- `-DAREK_DISCOVER`: the first target a translation does not know ends the run with one JSON line in `$AREK_UNKNOWN`
  (exit 40 a routine: the target and the C file, function, line that met it; exit 41 an overlay module: base, size,
  entry, key, fingerprint, its area dumped beside the record) after the coverage to `$AREK_COVER`
- `arek discover DISCOVER.json` (arek.discover): the run-time loop the five rebuilds each wrote by hand - scenario by
  scenario, a fresh folder per run, the same input until clean (exit 0 and the output shows `clean`), a routine to the
  project's roots file, one in an overlay area to its module roots, a module to `modules.json` with its dump; odd or
  outside the code = a wild jump, reported and never added; the same target after the build = the build did not read
  it, stopped; where each address came from in `found.jsonl`. SWIV with its 69 run-time roots taken away, seven
  landscapes (L0 with the trainer, L1-L6), 30 000 frames each: clean after 72 runs in 78 minutes without a hand, 65
  roots - 60 of SWIV's 69 (the other 9 are on paths these scenarios do not take) and 5 its list lacks ($1aaee $1acfa
  $1ae2e $1af02 $1b028): with SWIV's own 69 the same L4 run stops at $1acfa, L5 at $1ae2e
- Changes to the game by address, not by the generated text: `arek recomp --operand ADDR=EXPR` (the immediate or
  register source operand read as a C expression), `--hook ADDR=NAME[:before|after|instead|skip]`, `--declare TEXT`;
  an address in the translation that is not an instruction's start fails the translation, one outside it is a note.
  SWIV's band (`tools/patch_band.py`, four text patches) as four `--operand`s: the same VTR over 20 000 frames, band on
  and off (REBUILD-PLAYBOOK.md)

## 1.0.80 (2026-11-15)

- wb-scene 2.17: passes that stopped - frames still coming in time and no new pass (also as `rec.next`) for longer than
  the longest of the last 8 intervals between passes + half a frame - stop the objects at the newest pass: no
  extrapolation, objMean's window not carried past it (SWIV's own pause key P: every moving helicopter ran on and stepped
  back 1.7-8.7 px, about one pass; now 0 of 64 in the real Chrome, play unchanged - back steps 1.3-2.3 per mille against
  1.9-2.6). `passStop: false` keeps the old behaviour. WB-PLYNULOST.md 2.18 with the first measurement in the real Chrome
  with a window: SWIV's records 6-7 ms after their time (max 15-16), none extrapolated in play

## 1.0.79 (2026-11-13)

- wb-scene 2.16, `objects[].lead` (ms, optional): an object composed at the objects' time + lead from its own pair of
  passes - the player nearer to the keys than the enemies (SWIV KIT-GAP 13: one latO 76 for the enemies' smoothness
  cost the player 41 ms). In SWIV's page loop lead 36 on the player: reversal -> picture 50 -> 17 ms (engine 5 ms),
  33 -> 0 ms (15 ms), the player's knocks of the old latency back, set 4 unchanged 0.116 / 0.055
- `arek web smooth` 1.9: the key -> player probe waits for a standing player and a move in the key's direction (SWIV:
  a respawn's blinking answered the old probe - 7-15 ms where the page had 39-80 ms)

## 1.0.78 (2026-11-13)

- The page's latencies measured and simulated (SWIV: the helicopters' knocking in Enhanced was the page's timing, not
  objMean - an engine thread in Chromium 14-16 ms a game frame against 4-6 ms in Node, records 20-40 ms after the clock's
  expectation, objects past their newest pass and 2.5-10 px back). `arek web smooth` 1.8 counts the objects' steps
  against their motion and judges them (<= 4 per mille of the moving steps; SWIV's page 1.9 / 2.6 with ahead 4, latC 50,
  latO 76, 6.2 / 6.6 with ahead 2, 30 / 40), reports the steps over 1 px, the mean jitter over the objects and the page's
  `late()`; `--samples FILE` judges samples made without a browser. wb-takt 1.7: `takt.late()` (how long after its time
  a frame reached `stamp()`), `create({ now })`. New `wb-pagesim.js` 1.0: the page's loop without a browser (the clock, an
  engine of the given ms a frame, the page's own feed, compose every display frame), from SWIV's page_sim.js.
  WB-PLYNULOST.md 2.16: latO >= the pass period + how late a pass reaches the page (a high percentile), + objMean's tau
- `arek host state` says when a capture has no audio state (SWIV KIT-GAP 11: the host started Paula's period latches at
  0, the original had 1 - a channel enabled before its period ran at 65536 and the run left the original at f2503)

## 1.0.77 (2026-11-13)

- The host's scene recorder `arek_scene.h` + `wb-scenerec.js` 1.0: wb-scene's record from what the game does to the
  hardware with one hint of the game (the routine that draws one object, its register, the offsets of its logical x and
  y; optional the pass's start, the end of its logic and the game's camera words). The kit finds the window, the row
  palettes, the HUD planes, the camera (the ring of rows the Copper's pointers run through), the objects (blits masked by
  A inside the routine, all parts of a call one picture, placed in the shown ring), the clean playfield under them,
  which of them a frame shows, the sprites, `rec.next`. `arek_display.h`: `ard_fetch_cb`, a line's bitplane fetch
  - SWIV (the user's "make it systemic, separate bitplanes, objects, sprites"): against its own 307-line recorder in one
    engine, 1000 frames: camera at one constant offset, 14 181 objects at its place to the pixel, 0 unexplained pixels
    (its 72), wb-scene's motion of all 42 common objects equal to three decimals

## 1.0.76 (2026-11-13)

- wb-scene 2.15, `objects[].group` (optional, any value): the parts of one thing move as one piece - the first paired
  part of a group leads, every other part (paired or not, on the screen too) takes its shift from its own record's
  position. A part that was not there in the pass before had no pair and stood while the others slid
  - SWIV (the user: "the helicopters split at diagonal motion"): a helicopter is one object per part of its picture,
    a blade part drawn every other pass, another copy in the band below the window. fuzz_23 4100-4400, 60 Hz: 272 splits
    >= 0.5 px in 350 display frames (up to 5.3 px), 578 with objMean; with group = the node: 0, also with the band

## 1.0.75 (2026-11-13)

- wb-scene 2.14, `objMean: { tau, step }`: every object's world position as the mean over its own passes within tau ms
  of the objects' time (`rec.next` included) - `camMean` for each object, off unless set. Only an unbroken row of the
  object's passes counts: it ends where the id is missing, where it jumps farther than `jumpMax` and where its new
  optional `run` changes. Ground targets stand; screen-anchored axes, `screen` and `steady` objects are not touched
  - SWIV (the user saw the helicopters knock with passTime + next): the game moves them by whole pixels a pass,
    unevenly. 60 Hz, latency 40 ms, tau 50: world-anchored objects y / x 0.198 / 0.102 -> 0.133 / 0.059 (frames
    4100-4400) and 0.258 / 0.128 -> 0.212 / 0.087 (4200-5200), the helicopter of set 4 0.215 / 0.134 -> 0.158 / 0.083;
    the player unchanged. A line fitted through the passes was measured too (better on the short stretch, worse on the
    long one) and is not offered

## 1.0.74 (2026-11-13)

- `arek adf build OUT.adf --payload FILE --load ADDR [--entry] [--stack] [--memtop]` (`adf.build_boot`): a bootable
  880 KB disk that loads one absolute memory image and jumps to it - the boot block asks the trackdisk device for the
  image (from disk offset 1024) into a temporary chip RAM buffer, switches the motor off, takes the machine over
  (supervisor mode, SR $2700, INTENA / INTREQ / DMACON $7FFF), moves the image to its address (a mover run from
  $100, either direction, so buffer and image may overlap) and jumps with a6 = $DFF000 and a7 as asked. No memory
  or a read error: a red screen. The disk has no file system. Asked for by the Atari 8-bit port (part 3 of its
  brief: Dan Strikes Back on the A500)
  - measured in the emulator (Kickstart 1.3): images of 1 000 bytes, 300 KB at $1000 and at $35000, 400-460 KB at
    $400 - loaded byte for byte, the padding zero, SR $2700, a6 / a7 right; on 512 KB chip + 512 KB slow and on
    512 KB chip alone. 470 KB on 512 KB alone does not fit the temporary buffer (the red screen)
  - the source is `headless/adf_boot.s`; a test checks that it assembles to the bytes the kit writes

## 1.0.73 (2026-11-13)

Three rules of the emulator the models did not have, found on one pass of Turrican II's level 3-3 that took two
frames in the host and one in the original (a blit across the frame's end, the game waiting for it):

- bus model and both renderers: a Copper MOVE to COPJMP1 / COPJMP2 takes two more steps before the new list's first
  fetch - one that holds the bus without using it, one that waits for a free cycle (4 colour clocks; the models
  fetched from the new list at once)
  - the emulator's register log, a jump behind a WAIT at 12 positions with 4, 5 and 6 planes, the cycle of the MOVE
    behind it: 0 of 36 equal before (4 clocks early), 36 now
- bus model: sprite slots in the vertical blank behind a DMACON write. Lines 0-24 and the last line have none, but
  a write that changes SPREN (or DSKEN) puts the new bits into the rest of THAT line's slots: a Copper list that
  switches sprite DMA on at the top of line 0 gives every sprite whose VSTOP is that line (0 behind a list's end)
  its two control-word fetches there. The model keeps every sprite's VSTOP across frames for it
- arek_bus_glue.h: DMACONR read by a bus cycle that found no slot before the frame's end is answered for the slot
  the cycle gets in the next frame (the roll and the carry played on a copy of the model). BBUSY was taken at the
  cap, a line past the frame's end: still set although the blit ends before the cycle is served - a `btst` / `bne`
  wait went round once more
  (an engine without a thread no longer gets a wait-loop round there to hand the frame over - any other wait loop does)
- Turrican II, level 3-3 from the start with its route, 1 043 passes, host with `-DHOST_IPL_MODEL=1`: every pass in
  the original's frame (pass 670 and all behind it were a frame late); passes that begin on the original's colour
  clock 614 of the first 670 -> 1 001 of 1 043, within 10 clocks 1 040. Level 3-3 from another place, 654 passes:
  600 -> 623 on the clock, the Copper handler's entry 660 -> 686 of 719 frames

## 1.0.72 (2026-11-13)

- `arek recomp --bus-table` for an overlay module or a library (`--lib`): the module carries its own bus table
  (rows and patterns under its name) and registers it (`bus_rows_register`); the main translation's `bus_tab_row`
  gives a pc outside its own table the row of the module `overlay_call` entered last. The switch was ignored for
  `--lib`: a module's instructions had no row, so the bus model gave each ONE bus access and no pattern, and level
  code ran too fast wherever display DMA or the blitter takes slots. Main translation and modules must be
  regenerated together (a module made by 1.0.72 does not link with an older main)
  - found on Turrican II (a pass of level 3-3 took one frame in the host and two in the original): the host's slot
    map against the original's bus log - 38 lines equal, then `lea d16(pc),a2` in the level's module with one access
    instead of two. That run, 654 passes, host with `-DHOST_IPL_MODEL=1`: every pass in the original's frame (one was
    not), a pass begins on the original's colour clock 400 -> 600 times, the Copper handler is entered on it in 453 ->
    660 frames of 719 and ends on it in 508 -> 675
  - arek_bus_glue.h takes the pattern tables of the row it got (`BUS_ROWSRC`; an older translation still builds)

## 1.0.71 (2026-11-13)

- `arek recomp --timing`: a jump into a table of `bra` slots (`--jtab ...:bra`) counts the slot's own instruction -
  the bra (10 clocks, two prefetches) or the rts (16) the 68000 runs between the jump and its target. The
  translation went from the jump straight to the target and the slot's clocks and bus cycles were missing. A
  translation must be regenerated to get them; nothing changes without `--timing`
  - found on Turrican II (the rest of KIT-GAP 37): its music player dispatches every command through such a table,
    so the Copper handler that calls it ended 4-38 colour clocks early. Level 4-1, 26 frames, host with
    `-DHOST_IPL_MODEL=1`: the handler's end on the original's colour clock in 21 frames of 26 (1 before), its entry
    in 20 (18), the main loop's next pass in 18 (1); without the switch the end is within -20 .. 0 (-48 .. -4)
  - `decoder.JumpTable(..., slots=True)` for the class's users; the command line sets it for `bra` tables

## 1.0.70 (2026-11-13)

- renderers (C and Python): a Copper write to a sprite's registers behind the line's sprite slots counts from its
  pixel on, as Denise takes it - SPRxDATA / SPRxDATB from lowres pixel 2c + 2 (c = the write's cycle), SPRxPOS /
  SPRxCTL from 2c + 3. A sprite that starts before that pixel keeps the line's picture, one that starts at or behind
  it shows the new words (or nothing), a start moved right behind a loaded picture draws the sprite twice. The
  line's sprites were taken once, in cycle $34: a Copper that zeroes SPRxDATA in mid-line left the sprite on that line
  - Turrican II level 1-2, the first line of the status bar (the rest of KIT-GAP 36): 12 frames had 10-54 pixels of
    a sprite there; now 561 of 563 pictures equal the original's (549 before; the other 2 are the run's first frames)
- renderers: inside the bitplane fetch the Copper gets every even slot no plane takes - slot 4 of a fetch group too.
  It counted as taken below 6 planes, so a MOVE behind a WAIT inside the fetch came 2 cycles late at 18 of 24
  positions with 1-4 planes and 2-6 cycles late at all 24 with 5
  - measured on the emulator's register log: WAIT at $41-$6F, 1-6 planes, 144 positions - all equal now
- host with `-DHOST_IPL_MODEL=1`: a running CIA timer's counter reads as the emulator's - two higher than the model's
  count (the model counts from the write that starts a timer, the 8520 two E cycles later), never 0 (the latch is
  there for two cycles: 2 1 20 20 19), the latch while a timer just started or loaded does not count yet. The
  interrupt's time was right, a read was two low
  - measured against the emulator with a boot program: 176 reads of CIA-A timer A (continuous with and without FORCE
    LOAD, one-shot, stopped, beside ICR reads) - 57 equal before, 176 now
  - Turrican II (KIT-GAP 37; it reads the timer's low byte in its Copper handler as the random number of the
    screen's shake), level 4-1, 26 frames: without the switch the handler is entered 2-10 colour clocks early (an
    interrupt is taken at the first instruction end; the original's wait loop had sampled the level before a bus
    cycle that stood 89 slots behind the Copper and the bitplanes) and 10 of 26 shake values are the original's; with
    the switch and this release 18 entries of 26 fall on the original's colour clock (the rest within -2 .. +6), the
    instruction after the read on 19 of 20, and 25 of 26 values are equal
- host with the switch: the Copper's INTREQ write is Paula's request a colour clock after its slot, as a CPU write
  is (the emulator runs the same code for both; not measured separately) - the request had the time of the
  instruction end that noticed it. `HOST_COP_LAT` in the environment tries other values
- `arek selftest display`: sprite 5's registers written in mid-line on three lines (SPR5DATA at the sprite's first
  pixel and 4 pixels behind it, SPR5CTL one pixel behind it): 32 of 204 060 pixels differed, now 0 in both renderers

## 1.0.69 (2026-11-13)

- host: a Copper interrupt requested while the CPU stands behind a blit across the frame's end is served. The
  requests of the Copper's INTREQ writes were raised at instruction boundaries; with no boundary between the write
  and the frame's end the roll forgot them
  - Turrican II, the restart of a level after the player's death (three blits of 512 x 48 words, the CPU waiting
    with btst / bne from line 235 into the next frame): the handler ran 4 times where the original's ran 6 and the
    music was 2 frames late from then on. Now 6 entries on the original's frames and lines (10858/42, 10859/47,
    10860/248 among them), and the 253 audio register writes of the 22 frames after it equal the original's
- renderers (C and Python): a write to SPRxDATA arms the sprite with that word, SPRxDATB sets the other word - the
  two registers were not known. A Copper list that switches sprite DMA off at the edge of a status bar and zeroes
  them left the sprite's last line in the bar as a stripe
  - `arek selftest display` has the case now (a sprite's data zeroed by the Copper, a sprite armed by a write
    without DMA, disarmed by SPRxCTL): 200 of 204 060 pixels differed from the emulator, now 0 in both renderers
  - Turrican II level 1-2: the bar is plain in the 12 frames that had the stripe, no other pixel of 225 frames changed
- host: PORTS and EXTER in INTREQ follow the CIAs' interrupt lines as Paula has them - a bit cleared while its CIA
  still asks (the ICR not read) is set again at once. A handler that clears INTREQ before it reads the ICR is
  entered again, as in the original
  - Turrican II: the handler's INTREQ write has the original's values ($2070, $21f0); frames of level 1-1 whose
    every CPU register write equals the original's in register, value and pc: 955 of 1 282 (1 before)

## 1.0.68 (2026-11-12)

- wb-scene 2.13, `passTime` and `rec.next`: the objects' passes on the time the game COMPUTED them, and the pass it
  has computed but not shown yet as one more pass (the last pass's pictures at next's positions). A game that
  computes a pass every 2 frames and swaps its buffers after 3, 1, 3, 1 frames had its even steps drawn as a double
  step and a stand; off unless the page sets it, the camera, the window and the sprites stay on `rec.t`
  - SWIV (60 Hz, latency 40 ms; all objects / the player / one helicopter): frames 4100-4400 0.218 / 0.072 / 0.324
    -> 0.176 / 0.087 / 0.215, frames 4200-5200 0.284 / 0.499 / 0.361 -> 0.270 / 0.484 / 0.323 with the pass times
    30 ms after the loop's start (with 0 the scene guesses past the newest pass and the player is twice as shaky);
    ground targets 0.000 px against the background throughout. `next` must be read where the logic is done: at the
    end of the frame 1.9 % of the positions were the pass before
- wb-nastaveni 1.3, `spec.omit = { sound: [...], display: [...] }`: rows a page leaves out (the Amiga's filters on a
  machine that has none - the Atari 8-bit page's request). Such a row is not built, cannot be set, and its value is
  fixed: the filters off whatever is stored, any other item the mode's default. `arek web test` section 6 asks for
  the rows the menu says it has and fails on a row left out that is in the document
- `arek web check`: `.xex .atr .atx .xfd .car .cas` are game data in a bundle too

## 1.0.67 (2026-11-12)

- `arek recomp --live ADDR` (Flow.live): an instruction whose IMMEDIATE operand the program rewrites (a trainer
  writes the number of missiles into `move.w #n,(100,a4)`) reads the operand from RAM when it runs - byte, word or
  long, the extension word raw as a prefetch; clocks and bus row are the instruction's own. An instruction without
  an immediate in an extension word (moveq, addq) is refused
  - SWIV: the crack's hook at $0008 had become an extern that read the operands itself. An extern's TICKs have no
    rows in the bus table and no way in for a resume: with 1.0.66 the host stopped in landscape 1 (`unknown routine
    00001a`, an interrupt inside the hook) and left the original in landscapes 3 and 4 (frames 8375 and 14151; the
    first register write 4 colour clocks early inside the hook). The hook translated with `--live e 14 1a`:
    landscapes 3, 4 and 1 with the trainer's options, 9 202 / 14 207 / 14 210 records equal in both memory hashes
    and every CPU register write, to the runs' ends (frames 9989 and 14989)

## 1.0.66 (2026-11-12)

- bus model, sprite DMA: the switch as Agnus has it (vAmiga `updateSpriteDMA`) - on in the line that EQUALS VSTART,
  off in the line that equals VSTOP. The map asked for VSTART <= line < VSTOP: control words with VSTOP above VSTART
  (data words read as control words behind a sprite of the list whose VSTART had passed) got no slot, in the original
  the DMA ran from VSTART to the frame's last line and the CPU waited for its slots. A Copper write to SPRxPOS / CTL
  compares at once too
  - SWIV, sci-fi landscape with the trainer's spread and five missiles (sprite 7 on lines 224-311 from frame 6200):
    the first differing register write was in frame 6201 (the VBL's 126 colour clocks early); now 5 960 records of
    5 960 equal in both memory hashes and every CPU register write up to frame 6748, where the run ended
- `arek recomp --smc ADDR=WORDS[,WORDS]` (Flow.smc): an instruction the program REWRITES (a crack's trainer turns an
  `add` into a `tst`, a `divu` into a `bra.s`). The translation holds every content - the words given are decoded with
  the image's bytes behind them, several instructions if they hold several - and takes the one whose words are in RAM
  when the place runs, each with its own clocks and bus-table row (bit 7 of the image row's flags sends `bus_tab_row`
  to `bus_smc_row`); words nobody named are `unknown_call`. A call or a jump as the other content is refused. Without
  the option the output is byte for byte as before
  - SWIV (three places, the options F1 F2 F3): 9 000 frames of random play - with the options on the trace equals the
    translation of the patched image byte for byte, with them off the unpatched one's; the two differ from each other
- the page engine, colours: `engine_dac(1)` gives `engine_rgb` the Amiga's converter (a component * 17, half-bright
  on the 4 bits; `ard_pal_dac`) instead of vAmiga's monitor, which stays the default for comparisons with screenshots
  ($FFF 236, $888 106: darker by 25 of 255 on average). Node: `open(dir, { dac: true })`, `eng.dac()`
  - SWIV, 13 frames up to 3000: byte for byte the picture its own rewrite of the table gave, the same hashes
- the page engine, raw keys: `engine_keyboard(1)` (natively `--keyboard`, Node `{ keyboard: true }`) sends
  `engine_key`'s events through the host's keyboard of 1.0.65 (the serial port, the handshake), all that wait at the
  frame's start; the default stays one event a frame straight into SDR
- wb-takt 1.6: a modifier key the map names is the game's (`ControlLeft` = fire) - its own keydown carries its flag
  and was dropped as the browser's since 1.0.41, so fire by Ctrl never went down; the mapped keys pressed while it is
  held are the game's too
- wb.css: no frame around the game canvas (the 1 px box-shadow; SWIV, Xenon 2 and Turrican II each switched it off)

## 1.0.65 (2026-11-12)

- raw keys in the input lines, the same on both sides: `K<hh>` a key pressed, `k<hh>` released (the raw code in two
  lower-case hex digits; an event of that frame, several in a line in their order)
  - the original: `vamiga-keys-899da5d.patch`, the eleventh (**a new emulator build**, `VAHeadless-899da5d-kit-keys`);
    `arek trace run --inputs` accepts the tokens and asks for the patch
  - the rebuild: `host_trace`'s lines take them (and `S`, space held) and send them through a keyboard in
    `arek_host.h` written after vAmiga's - the code in CIA-A's SDR 1610 colour clocks after the event plus the CIA's
    cycles, ICR's SP bit, PORTS with the mask, the next code after the game's handshake (CRA bit 6), the resync after
    143 ms without one; `host_key(code, down, t)` for a host of its own
  - SWIV (the second player joins with left shift and steers with the cursor keys; its VBL routine polls the CIA once
    a frame): the original and the host with the same lines, 5 619 records of 5 619 equal in registers and both
    memory hashes; the host without the keys differs from the frame after the first one

## 1.0.64 (2026-11-12)

- Paula model, audio DMA requests in two stages as the emulator holds them: in Paula from the moment a request is
  raised to the end of that line, then in Agnus until the channel's slot. A request raised after the line's end and
  before that slot is a second one, served a line later; the model had one stage and dropped it. With a period below
  114 (a word shorter than a line) one line in about 32 had no slot for the channel, a blit beside it took the slot and
  ended early, and the channel played a word twice. SWIV, landscape 3 (AUD0PER $6E, AUD1PER $6C from frame 19642 on:
  the level 6 interrupt 3 colour clocks late in frame 19643, the game's seed another way from 19644)
- captures of a playing channel (**rebuild the emulator with the current `vamiga-audstate-899da5d.patch`**: the build
  `VAHeadless-899da5d-kit-audio` is now sha256 151ee455...): the audio state dump prints Paula's own request latch
  (`audDR`) too; `arek host state` writes a request that is only in Paula yet, and a second request as the `@audio`
  line's 19th field (the host reads lines with 18 fields as before). A capture between a request and its line's end
  lost the request: SWIV at the VBL routine of frame 15003, channel 0 one word late for 1 721 samples
- host with the timing model: before every CPU access Paula fetches the audio words whose slots lie before it
  (`AREK_GLUE_ACCESS_CB`, new in `arek_bus_glue.h`) - a word is read before a store that comes later in the same
  instruction. SWIV rewrites a wave table while a channel loops over it: two samples wrong at some 60 places in 4.4
  million
- measured on SWIV (the trainer translation, frames 790-19706, records at the VBL routine): all six landscapes equal
  in registers and both memory hashes (18 931, 18 931, 18 929, 18 924, 18 924, 18 932 records); landscape 3's output,
  4.45 million samples of the four channels, equal in time and value but for three samples of channel 1 (frames 1200
  and 18597, open); from a state captured in the game (frame 15003) 1 256 records and 196 840 samples equal

## 1.0.63 (2026-11-12)

- host with the timing model and bus model: a CPU write to a DMA or display register that lands behind the frame's end
  (the instruction began before it, or its cycles are carried over beside a blit) is the NEXT frame's write. The host
  stored it before it rolled the frame, so the next frame started from it: a Copper list set with
  `move.l d0,$dff080` in clocks 15 and 17 of a frame ran in that frame, while the original's Copper had taken COP1LC
  in clock 0 and ran the old list once more. Now the bus model keeps such a write with the value the register had
  (`arek_bus_cpu_reg` with a time at or behind the frame's length), starts the next frame's map from that and brings
  the write at its clock through the journal; the host's picture takes the display registers written there after the
  new frame's Copper has started and the field's length is decided. SWIV, landscape 4 (frame 6721: the old sprite
  lists one more frame - other sprite slots from line 47 on, the level 6 interrupt 4 colour clocks late, 70 836 pixels
  of the picture): the VBL routine's time and registers equal in 18 924 records of 18 924 (frames 790-19706),
  pictures 6700-6760 equal; landscapes 1, 5 and 6 unchanged at 18 931, 18 924 and 18 932

## 1.0.62 (2026-11-12)

- `recomp --resume` runtime (**regenerate the translation**): TASK_RUN took a routine it had resumed from the stack for
  an empty one whenever the stack stood where it was afterwards - also when the routine had pushed a continuation
  (pea X(pc)), jumped on through a register and the rts there popped X. The continuation was skipped and the next long
  on the stack called. Now the last plain rts decides (RET_PC at that stack height): the run goes on at X. SWIV,
  landscapes 2-4: "unknown routine 640001" in the frame in which an interrupt had dropped the C frames inside such a
  routine; with the fix all three run on with the original's VBL times to their next unknown root (17 390, 5 953 and
  5 560 frames)
- bus model, sprite DMA after vAmiga's Agnus: a sprite's control words are fetched in the line of its VSTOP whatever
  the sprite did - also when its VSTART had passed before they came - and a VSTART equal to the line of that fetch
  starts the data in the next line. A list whose second sprite starts on (or before) the first one's last line had
  no slots for it; a blit beside them took the slots and ended two early. SWIV, landscape 5 (frames 12621 and 18482,
  first seen as a random seed two off): the VBL routine's time equal in 18 727 frames of 18 727; the desert and the
  final landscape unchanged at 18 734 and 18 735

## 1.0.61 (2026-11-12)

- bus model, accesses carried over a frame's end beside a blit (1.0.56 / 1.0.58), three more things the game's
  landscapes met:
  - the idle clocks between the carried accesses and behind the last one are kept - an interrupt entry that waits for
    a blit across the frame's end has 4 and 1 colour clocks between its seven cycles, they were run back to back
    (5 colour clocks short; SWIV frame 18009), and an instruction's clocks behind its carried access were lost
  - the cycle in which the instruction samples the interrupt level, when it is carried (and not the first carried
    one), samples in the new frame, behind the wait: an interrupt that came during a 400-clock wait was missed at the
    instruction's end and an older, lower one taken first (level 3 before level 6; SWIV frame 6690)
- `host_trace --inputs-v LO:HI`: the next input line at the first pass of the tick's pc in a frame on lines LO..HI -
  the emulator's own rule (`VAHL_INPUTS_V`, 0:99 by default). By frame number (the default, unchanged) the two sides
  agree only while the original's breakpoint is hit in that window in every frame; in a frame whose VBL handler
  starts lower (SWIV frame 16337: line 107, behind a long blit) the original takes no line and is one line behind
  from then on
- measured on SWIV against vAmiga, from the boot's capture through the title into the desert landscape (the trainer
  on, its three code patches translated): the VBL routine's time equal in 18 733 frames of 18 733, frame 790 to
  19508 (1.0.60: 5 904 in a row); the earlier scenario without the trainer still 5 865 of 5 865

## 1.0.60 (2026-11-12)

- a capture in the middle of a game carries Paula's audio channels: `? paula channels` of an emulator build with the
  new `vamiga-audstate-899da5d.patch` (state, counters, latches, data, the pending request, the next period event),
  `arek bpstate` / `arek trace run --capture-at` put it into cpu.json ("audio"), `arek host state` writes `@audio`
  lines and both hosts start their Paula from them (`host_audio_state`). Without the patch nothing changes, and
  `arek host state` warns when a channel is playing at the capture. SWIV, a capture in the desert at frame 15000:
  channel 1 was in the middle of a sample - 34 audio slots a frame in the original, none in the host, the first
  instruction 2 colour clocks early 33 lines after the capture
- with the timing model Paula takes a CPU write to DMACON two colour clocks after the write's slot and one to INTREQ
  one after (vAmiga recordRegisterChange; the AUDx registers at once): a channel switched on in slot 225 of a line
  started a line early and the blit beside it ended two slots late (SWIV, frame 15193). The Paula check
  (`arek selftest audio`) feeds the original's writes the same way - its numbers are unchanged
- measured on SWIV against vAmiga from that capture (made in the scratchpad with the new build; registers and RAM
  equal to the old build's capture): 93 978 instruction times in a row at 20 addresses, frames 15000-15335 (before:
  68). The next difference is not the kit's: the game's trainer patches code the translation was made from

## 1.0.59 (2026-11-12)

- display (arek.display and arek_display.h): with BPLCON2's PF2P above 4 - not a priority - OCS Denise ignores planes
  1-4 wherever plane 5 is set: the pixel is colour 16 (16 half-bright with plane 6), except in HAM (vAmiga
  translateSPF). SWIV's score line (BPLCON2 $003F, five planes for seven lines, the text in plane 5): 880-920 pixels
  a frame in lines 26-32 had the colours of what lies under the text; 21 pictures of 21 equal to the original's now
- the first release uploaded by the tag itself (`.github/workflows/release.yml`, PyPI Trusted Publishing)

## 1.0.58 (2026-11-12)

- bus model, an instruction beside a blit across the frame's end, again (1.0.56 had it for a lea): the blitter is
  not moved to the cap behind the frame's end or past it, and from there on it and ALL the instruction's remaining
  accesses compete in the new frame's map, slot by slot as anywhere else. 1.0.56 let the blit run on behind the
  premapped rows and guessed where the first carried access may stand - a movem that waited with 15 registers to go
  was 10 colour clocks late (SWIV, frame 5179)
- host: the next frame's first lines are premapped from the bus model's hook too - an instruction that began before
  the last two lines and waited through them (a lea beside a blit from line 310 on) found no Copper and no refresh
  behind the frame's end (frame 5300, 8 colour clocks early). The hook is installed for every host, not only with
  the floppy model
- measured on SWIV against vAmiga: from the boot's capture at frame 790 through the title into random play, the VBL
  routine's time equal in 5 865 frames of 5 865 (to frame 6652; 1.0.57: 4 390 in a row); in the game 260 762
  instruction times of 260 762 at 17 addresses over frames 5176-6308

## 1.0.57 (2026-11-12)

- blitter (the translation's runtime; **regenerate the translation**): the barrel shifters keep the previous word
  across rows - the bits shifted out of a row's last word come in at the next row's first word; only a blit's start
  clears them. The model cleared them at every row. Found by SWIV in the game (frame 4236: A = $FFFF shifted by 8 with
  ALWM $FFFF wrote $00FF at the start of every row, the original only in the first; times and registers of all blits
  equal, the state different one frame later)
- `arek parity`, sound: a rebuild started from a state in the middle of a frame, and a log that ends in the middle of
  its last frame - in the frame of a log's first record the other side's writes before that record are left out, in
  the frame of its last record those after it (when the log has beam positions; the result's `edge` counts them).
  Whole frames only one side has stay unequal
- `arek trace run --from-frame F` holds for the register log too (the build logs from power-on: the Kickstart's
  writes were frames only the original has). SWIV's boot: sound 832 / 845 was these edges and 11 Kickstart frames,
  no write differs - 833 / 833 with both

## 1.0.56 (2026-11-11)

- with the timing model, host_trace `--reglog` stamps a CPU register write with the write's own slot, as the
  emulator's VAHL_REGLOG does, and the Paula model gets an audio register write at that slot - the model's time is
  already behind the bus cycle. SWIV's boot: instruction times equal, every write in the host's log one colour clock
  later than the original's
- a captured state with a running CIA timer (with the timing model): the emulator's counter is two E cycles ahead
  of the model's own - the first interrupt after the capture came two E cycles late
- bus model, an instruction that crosses the frame's end:
  - an access that finds no slot up to one line past the end (a blit with BLTPRI holds the bus) was counted as served
    there and forgotten; it now waits on in the new frame (`arek_bus_frame_carry`, `arek_glue_frame_carry()` - the
    host calls it after it has planned its own DMA in the new map)
  - the audio slots are planned one line past the frame's end too (the next frame's line 0)
  - a CPU write that re-maps the frame (DMACON ... in its last two lines) cleared the premapped first lines of the
    next frame: the host premaps them again
- while a CPU access waits, the bus model asks the host for its DMA slots (`ArekBus.ahead`): the disk's slots were
  marked 160 colour clocks ahead of an instruction's start, and a blit the CPU waited for longer took them
- measured on SWIV against vAmiga with random play (a capture at frame 4000 made with `--capture-at`; loading, blits
  and music at once): 172 440 instruction times of 172 440 equal at 16 addresses over 1 100 frames (1.0.55: the
  first level 6 entry already 2 colour clocks late). From the boot's capture at frame 790 through the title into the
  game: the VBL routine's time equal in 4 390 frames in a row, to frame 5178 (1.0.55: 2 142, to frame 2930). Open:
  the next difference at frame 5179; the interrupts of the blitter, the audio channels and the Copper are not measured

## 1.0.55 (2026-11-11)

- floppy model: the byte clock needs no measured phase - vAmiga starts it at power-on and serves a byte in every
  56th colour clock, so in absolute colour clocks (frame x 313 x 227 + line x 227 + slot) a byte is served at 1 modulo
  56 in every run. The host takes it from its absolute time, i.e. from state.txt's frame number, which must be the
  frame of the run it is compared with (SWIV's capture was made at frame 789 of its own run and carried the trace's
  790: 71 051 mod 56 = 43, the "15 colour clocks between runs" of 1.0.54). `@drive`'s due field is ignored;
  HOST_FLOPPY_PHASE stays as an offset for a state without the original's frame number. In one colour clock the
  disk's DMA slot is served before the byte (vAmiga's order). SWIV: the same 110 451 instruction times in a row and
  an empty `arek bus diff`, now without any setting

- the bus pattern of every instruction, measured on Moira (`arek.m68k.buspat`, `buspat.json`: 1314 shapes + 28 of
  movem): its clocks without the bus and its bus cycles in the order the processor makes them (program reads, data
  accesses, the clocks that depend on the data), and the place where it samples the interrupt level. Until now a host's
  model made the prefetches first, then the data accesses, then the idle clocks, with the rules of 1.0.53 for the last
  prefetch and the sample - the right length on a free bus, but beside DMA every access waits for ITS slot, so the
  order decides where the instruction ends. `arek recomp --bus-table` writes rows of six bytes (the pattern's index;
  `BUS_PAT`, `BUS_VAR`, one variant per clock count for a branch taken or not, dbcc, scc) and the bus model plays the
  pattern (`arek_bus_pat_begin`); used with `-DHOST_IPL_MODEL=1` only, **translations must be regenerated**, a row
  without a pattern and an older translation go the old way. `HOST_BUS_PAT=0` in the environment of host_trace / the
  native engine switches the patterns off for a comparison. The clocks that depend on the data are the whole gap (the
  instruction's count minus everything else), not the smallest gap Moira's random operands showed plus a rest: mulu by
  a word with one 1 bit was a colour clock too long
- the timing model's request times are vAmiga's own now, nothing fitted: Paula's level reaches the 68000 three colour
  clocks after INTREQ / INTENA change, VERTB is requested at colour clock 0 of the frame, a CIA's interrupt in the E
  cycle in which its counter reaches 0 (1.0.50-1.0.54 had 2 + 2 and 6 + 2: VERTB one clock late - an instruction that
  starts on clock 2 of a frame meets it). A CIA timer started by a write that also loads it (the high byte in one-shot
  mode, the control register with FORCE LOAD) counts one E cycle later than one started by its control register alone;
  a forced load of a running timer skips a count
- with the timing model VHPOSR / VPOSR are read as Agnus reports them: the position of the access's own slot plus five
  colour clocks, in the first two clocks of a line still with the old line number (a game that seeds its random
  numbers from VHPOSR in an interrupt handler: SWIV)
- floppy model: a CPU read of INTREQR / DSKBYTR and a write to the disk registers see the disk up to the access's own
  slot - the DMA word in the next slot (7, 9, 11) that raises DSKBLK is not there yet (a poll loop left a read one
  pass early, once in 31 reads)
- measured on SWIV's whole boot against vAmiga, from the capture at frame 790 to the title at frame 2613 (45 disk
  reads, the decompressor beside five bitplanes, 5 200 level 6 entries of the music routine, the VBL handler, the
  random numbers): 22 780 instruction times of 22 780 equal at 14 addresses, and 1 687 863 of 1 687 863 at 28
  addresses over the first 600 frames (1.0.54: 111 441 in a row)
- `arek difftest --moira DIR --bus-patterns FILE` measures the table again (30 s); the harness logs every bus cycle
  and sync of an instruction and the position of the interrupt sample. `tests/data/buspat_corpus.json` keeps Moira's
  events for every shape: the table and the C executor are tested without Moira

- `arek trace run --capture-at FRAME --capture-dir DIR [--capture-addr A] [--capture-region BASE:LEN]`: a traced run
  (with its `--inputs` file) stops at the first breakpoint hit in that frame or later and dumps the machine as
  `arek bpstate` does - a state and a trace of one run. Needs the emulator built with the new
  `vamiga-stop-899da5d.patch` (`VAHL_STOP_FRAME`, `VAHL_STOP_ADDR`); the stop script and the capture writer are shared
  with bpstate (`bpstate.stop_script`, `parse_stop`, `write_capture`)

## 1.0.54 (2026-11-11)

- floppy model, measured on SWIV's first read against vAmiga (per-instruction times and the bus log): a byte passes
  every 56 colour clocks (vAmiga schedules the next byte relative to the colour clock that served this one: 442
  master cycles later is the 56th), not every 55.26 - the first sync came 305 bytes late; the disk's slots are marked
  across a frame's end too. With the byte clock's phase of the trace run (`HOST_FLOPPY_PHASE`: a capture and a trace
  of the same disk are different emulator runs - 15 colour clocks apart here; the period is 56 in both): 110 451
  instruction times in a row equal to the original's - the motor's /RDY, the seek, the whole first read (55 000
  passes of the loader's poll loop beside the disk's DMA), its decoder and the return; `arek bus diff` empty
- host_trace inputs: `M` / `m` in a line press / release port 0's button (the left mouse button; CIA-A PRA bit 6) -
  SWIV's original releases it at frame 815 and its VBL handler then takes another branch

## 1.0.53 (2026-11-11)

With `-DHOST_IPL_MODEL=1` only; translations must be regenerated (`arek recomp --bus-table`: the table's rows have a fourth byte):

- the bus table's fourth byte (`timing.bus_order`, `timing.bus_poll`): where an instruction's last prefetch falls among
  its data accesses (after the operand reads; between the reads and the writes of an instruction that does both) and in
  which bus cycle it samples the interrupt level (a long move from a register to memory: between its two write words;
  addq / add Dn / bclr / neg / memory shifts / andi: at the prefetch before the write). The model made every prefetch
  first and sampled in the last access. SWIV's boot against vAmiga: 102 VBL entries in a row on the original's slot
  and instruction (25 before) - up to its first disk read, which is an extern
- host: drive DF0 and the disk controller, `-DHOST_FLOPPY=1` (`arek_host_floppy.h`, after vAmiga's DiskController /
  FloppyDrive / AmigaEncoder) for a game that reads the disk with its OWN loader - the read routine is translated, no
  extern and no table of read times: the MFM track from the ADF (11 AmigaDOS sectors + gap, 12 668 bytes) passes the
  head at the disk's speed, DSKSYNC / WORDSYNC, DSKLEN (two writes), a word per disk slot ($07 $09 $0B) to (DSKPT)+
  with the slot taken from the CPU, DSKBLK and DSKSYN, DSKBYTR; motor (380 ms to /RDY), select, side, step, /TK0,
  /CHNG on CIA-B PRB / CIA-A PRA. Reading only, DF0 only; the image is `AHD_IMG[0]` (`HOST_ADF0` natively). A capture
  now carries the drive (`? df0`, `? paula dc`, `? agnus events` -> cpu.json "drive"; `arek host state` writes
  `@drive CYL BYTE DUE MOTOR PRB`): the head starts where the original's stood. Synthetic test: a loader of forty
  instructions reads a track of a random disk. NOT yet measured against the original's read times
- host: interrupts are taken inside `host_spend` again with the model (the sample point of the last instruction was
  used for the whole spend: none was taken); `host_spend` ends on a whole colour clock

## 1.0.52 (2026-11-11)

With `-DHOST_IPL_MODEL=1` only (the timing model measured on SWIV against vAmiga; without the define a host behaves as 1.0.49):

- bus model (SWIV KIT-GAPS 9): CPU writes to DMACON, DIWSTRT/STOP, DDFSTRT/STOP, BPLCON0 and COPJMP take effect in the
  SAME frame from their slot on (`arek_bus_cpu_reg`: the rest of the frame's map is worked out again); a COP1LC written
  while the Copper has not run in the frame is where it starts (vAmiga pokeCOP1LC). SWIV's loader switches the Copper
  and the bitplanes on in line 215: per-instruction times of frames 790-792 against the original 1262 of 1263 equal
  (before: 13, the rest 12 to 26 colour clocks early)
- host: a CIA write lands AFTER its wait for the E clock (a timer it starts, starts then); the CIA's interrupt reaches
  the pins one E cycle after the underflow. SWIV, a one-shot timer restarted by its handler: level-6 entries within
  10 colour clocks of the original over two frames, no drift (before: 10 to 60 early and growing)
- host: the interrupt entry spends its 44 clocks in the 68000's order (6 idle, a write, 8 idle, two writes, the
  vector, a prefetch, 2 idle, a prefetch) - beside the Copper's slots at a frame's start the accesses wait where the
  original's do. SWIV's boot: 25 VBL entries in a row on the original's slot and instruction (before: 2)

## 1.0.51 (2026-11-11)

- host, with `-DHOST_IPL_MODEL=1` (SWIV KIT-GAPS 7): CIA accesses wait for the E clock as vAmiga does
  (Agnus::syncWithEClock: position 2, the next cycle's when less than 6 clocks away - 6 to 15 clocks, worked out 2
  clocks into the bus cycle), at the place the 68000 makes them (before the instruction's last prefetch; the write of
  a read-modify-write after it: `arek_bus_undo_last`), and no longer counted a second time as a chip-bus access.
  SWIV's VBL handler against vAmiga: 56 of 56 times equal over two frames (before -3 / -2 colour clocks per CIA
  instruction, -5 to -10 a frame); the second VBL entry is now on the original's slot AND instruction. Without the
  define nothing changes (the rule fitted on three instructions stays)

- host (Turrican II KIT-GAPS 34): a faster CPU - `engine_cpu_speed(n)` (from the next frame's start; the page calls it
  between frames, as a key) and `HOST_CPU_SPEED=n` for host_trace: n sixteenths of the 68000's time per instruction
  (16 = the original, to the byte; 8 = twice the instructions a frame). The frame, Copper, blitter, CIAs and Paula
  keep their times; `host_spend` is not scaled. For a game mode that asks more of the CPU than the original did
- note: the native engine without `--thread` leaves a frame only in a wait loop the translation knows (WAIT_LOOP); a
  game spinning in a plain loop needs the threaded engine (a test with `nop; bra` timed out for this reason)

## 1.0.50 (2026-11-11)

- captures (SWIV KIT-GAPS 5): a CIA nobody touches sleeps in vAmiga and `r ciab` prints its counters as they were when
  it fell asleep. `arek bpstate` now also asks `? ciaa` / `? ciab` (sleeping, since which master cycle) and
  `bpstate.cia_regs(chip, clock)` / `arek host state` take the slept E clocks off a running timer. SWIV: printed $D7F,
  at the stop $646 - level-6 interrupts 9270 colour clocks late. Old captures have no sleep data: capture again
- host, OPT-IN `-DHOST_IPL_MODEL=1` (SWIV KIT-GAPS 7): which instruction an interrupt is taken after - the 68000
  samples its IPL pins in the last bus cycle of an instruction and Paula's level reaches them 2 colour clocks after
  the request (VERTB then at colour clock 2 of the frame instead of the fitted 10). Measured on SWIV's boot against
  vAmiga: the instruction after an INTENA write runs before the pending interrupt (was: taken at once), the next
  frame's VBL entry is on the original's slot. Not measured: other sources, instructions that sample earlier. Off by
  default: nothing changes for a host built without the define

## 1.0.49 (2026-11-11)

- a captured state keeps its CIAs (SWIV): `arek host state` writes the timers (latch, counter, control register), the
  interrupt masks and the ICRs of both CIAs as a last line of state.txt when the capture has them (`r ciaa` / `r ciab`
  of the emulator; `bpstate.cia_regs` names what `parse_chips` stores as A, B, A#2 ...), `host_trace` and the engine
  load it (`host_cia_state`). Before, a state from the middle of a game started with the CIAs at reset: no level-6
  interrupts until the game set the timer up again. The emulator's start delay of a few E ticks is not modelled
- bus model (SWIV KIT-GAPS 6): a register the Copper wrote keeps its value until the CPU writes it - also in frames
  whose list no longer writes it. The model kept it for one frame and fell back to the CPU's value: after a list with
  BPLCON0 was replaced by an empty one the bitplane slots left the map (SWIV: 5120 a frame in the original, 0 in the
  host, the CPU ~4 % faster)
- docs: with `host_jmp_lN` a tick at the handler's entry needs `-DHOST_L3_PC` (TICK_PC inside an interrupt is skipped)

## 1.0.48 (2026-11-11)

- wasm (SWIV KIT-GAPS 3): a `switch` whose values span more than a WebAssembly br_table holds (65 520 targets) comes
  out of emcc 6.0.12 wrong - a value that has a case reaches the default, or the module does not load, or the build
  fails; natively it is right. The dispatchers of a translation (`call_addr`, an overlay module's, the `--resume` way
  into a routine) are emitted by 4 KB blocks when their values span $4000 or more (`Gen.emit_switch`). SWIV, 11 684
  cases: wasm stopped at "unknown routine" for an address that has a case; by blocks 3000 frames, native = wasm

- host, `--resume` (SWIV KIT-GAPS 4): `HOST_VECTOR_JUMP` / `host_jmp_l1..l6` enter the game's handler by a jump, as the
  68000 does - no C frame waits for its rte. For handlers that leave on another stack by other means than their own
  rte (a scheduler ending in rts, a7 moved from channel to channel): called from C (`host_vec_lN`) such an rts reads as
  a plain return and the interrupted routine goes on with a foreign stack. `H_IN_IRQ` (the trace's tick records)
  follows such handlers by their level

## 1.0.47 (2026-11-11)

- Copper (SWIV KIT-GAP 1): a MOVE to a register below $40 stops the Copper until the next frame, one to $40-$7E does
  unless the CPU set CDANG (COPCON not written in the run: let through) - bus model, `arek.display` and
  `arek_display.h`; a list of zeros took every other free slot of the frame (18 407 slots against the original's 3)

- CPU bus slots (SWIV KIT-GAP 2; Moira's order): move to SR / CCR reads two words AFTER its 4 internal clocks (and
  one read more than was counted), andi/ori/eori to SR / CCR after 8, lea d8(An,Xn) its last word after 2 - the bus
  table carries the count in bits 5-6, the model makes those reads at the instruction's end. Clock counts unchanged;
  beside bitplane DMA the CPU's slots now equal the original's (SWIV: 35 slots of three lines elsewhere, 0 after).
  Translations must be regenerated (`arek recomp --bus-table`) to get the new table

## 1.0.46 (2026-11-11)

- inputs per frame on both sides in the same frames (Turrican II): `host_trace --inputs-first FRAME`, `arek trace
  inputs-frame ORIG.vtr` (`trace.inputs_first_frame`) - a state captured below the input window ran every line a
  frame early; host_trace says so when it sees that case

## 1.0.45 (2026-11-10)

- web: `wb-bytekiller.js` - the Bytekiller TAIL decruncher for a page (both code tables, a port of `unpack_tail` /
  `unpack_tail_any`; asked by Xenon 2 for the BS1 disk)
- `bytekiller.pack_tail_c` looks for matches through an index of byte pairs (the tests of 1.0.44 took four minutes)

## 1.0.44 (2026-11-10)

- Bytekiller TAIL, the second code table (Xenon 2 KIT-GAP 17: 1.0.43's table did not decode that block): counted
  literal runs followed by one match - `unpack_tail(..., code='c')`, `unpack_tail_any` (the one table that uses the
  stream up exactly), `pack_tail_c` for round trips, `arek bytekiller --format tail --code auto|b|c`, MCP
  `bytekiller_tail` (finds the table), `bytekiller_tail_b`, `bytekiller_tail_c`
- wb-scene 2.12 (Turrican II KIT-GAP 33): camMean's window carried past the newest frame (2.9) stops at that frame's
  value - a camera that stopped or turned ran on and came back by 0.2-0.8 px
- parity sound (Alien Breed II G61): the original's Paula frames after the end of the rebuild's register log are counted
  (`short`) and are a PROBLEM of the suite, as a short trace is
- parity / trace compare (Turrican II KIT-GAPS 31, 32): a range the original hashed is checked against the bytes the
  rebuild captured wherever its range starts (a full capture against hashed ranges compared nothing before 1.0.39 and
  read "missing hash" since); records that differ in a few bytes are diffed by 4 KB blocks (minutes per trace, not hours)

## 1.0.43 (2026-11-10)

- Bytekiller format TAIL (Xenon 2 KIT-GAP 17): the unpacked length and the first bit word at the END of the block, as a
  crunched executable has them - `bytekiller.unpack_tail`, `arek bytekiller --format tail --offset --end`, MCP
  `bytekiller_tail`; a run or a match that leaves the output is an error (it wrote over the end of the output)
- recomp: an unknown jump ends the routine also when the hook returns - a jump-table offset outside the table no longer
  runs slot off / stride, a jmp no longer goes on behind itself, an unresolved jsr takes its return address off again
- host: a start is a clean start (`host_reset`, `ard_reset`): a restart in the same process is the first run again; raw
  keys wait in a ring of 32, one per frame (two events inside a frame lost the first); Paula runs up to an INTREQ write
  before the write clears the bit; the native engine takes `--key HEX:DOWN` and `--twice`
- bus: a blit crossing the frame end is still busy in the frame's first colour clock (slot -1 as an unsigned number)
- headless: a script time with a fraction is refused (it was cut to the whole second); inputs without a breakpoint are
  refused (no line of the file was applied)
- packers: RNC `max_output` (16 MB), the Turrican II lengths capped and its stream errors as ValueError

## 1.0.42 (2026-11-10)

- the first CI run on Linux: the Paula check program links libm (`arek selftest audio` did not build there), two trace
  tests no longer take /bin/true for an emulator, setuptools in the CI environment; CHANGELOG.md in the sdist.
  1.0.41 was tagged but never uploaded: 1.0.42 is that release.

## 1.0.41 (2026-11-10)

- wb-obraz 1.9: a lost WebGL context is asked back and everything rebuilt (`onLost` / `onRestore`, `.lost`); the 2D path
  takes pixels in shared memory; `Screen.info().box` and the check of it in `arek web test`
- wb-scene 2.11: attaches again after a restored context; a sprite paired with an older frame keeps that frame's camera
- wb-takt 1.5: `keyboard()` leaves keys with Cmd / Ctrl / Alt to the browser and releases every key on Meta up, window
  blur and a hidden page; `lifecycle({ onHide, onShow })`
- wb-zvuk-out 1.1: `push()` copies a view that is not the whole of a plain buffer (the engine's memory, a part of a buffer)
- wb.css: no border on the game canvas (it resized the picture by 2 px); the frame is a box-shadow
- `arek web copy` writes `wb-kit.json`, keeps a kit file edited since it was copied, `--check` says what a folder holds
- tests: markers `browser` and `timing` (`pytest -m "not browser"`), `AREK_REQUIRE_TOOLS=1` fails instead of skipping
  without a C compiler or node; a CI workflow; git tags for 0.9.6-1.0.38; this file

## 1.0.40 (2026-11-10)

- silent errors of the translation and the host found by the audit of 2026-11-10

## 1.0.39 (2026-11-10)

- equal means covered - the comparisons no longer pass on what they did not compare

## 1.0.38 (2026-11-10)

- a restart starts the sound count again (Xenon 2 KIT-GAP 16)

## 1.0.37 (2026-11-09)

- wb-scene 2.10, objects[].scale and anchor (Xenon 2 KIT-GAP 15)

## 1.0.36 (2026-11-09)

- headless - the input line window and a list of shot frames (vamiga-frames-899da5d.patch)

## 1.0.35 (2026-11-09)

- wb-scene 2.9 - camMean past the newest frame, a new history when time goes back

## 1.0.34 (2026-11-09)

- wb-scene 2.8 - objects[].alpha

## 1.0.33 (2026-11-08)

- wb-scene 2.7 - an object on the screen stands still

## 1.0.32 (2026-11-08)

- wb-obraz 1.8 - the Original CRT in Enhanced for a game whose Enhanced only smooths the motion

## 1.0.31 (2026-11-08)

- arek web smooth - a camera jump ends a moving stretch

## 1.0.30 (2026-11-08)

- wb-scene 2.6 - camMean never averages across a camera jump; camMean.step passed on

## 1.0.29 (2026-11-08)

- arek web smooth judges what the page adds to the game's own key delay

## 1.0.28 (2026-11-08)

- wb-scene 2.5 - a back layer with a camera of its own (parallax), window.or

## 1.0.27 (2026-11-07)

- run-time jump targets on 24 bits, arek web smooth for vertical scrollers

## 1.0.26 (2026-11-07)

- TRAP, rte through the stacked PC, recomp --resume for tasks with their own stacks, arek difftest against Moira

## 1.0.25 (2026-11-07)

- arek kb - the knowledge base of the rebuilds

## 1.0.24 (2026-11-07)

- rts is a jump through the stack when the routine changed it (Xenon 2 KIT-GAP 4)

## 1.0.23 (2026-11-07)

- recomp reads the source before the destination moves the same register (Xenon 2 KIT-GAP 3)

## 1.0.22 (2026-11-07)

- the mouse in the headless emulator (Xenon 2 KIT-GAP 2)

## 1.0.21 (2026-11-07)

- arek rnc - Rob Northen Compression method 1 (Xenon 2 KIT-GAP 1)

## 1.0.20 (2026-11-07)

- REBUILD-PLAYBOOK and the Node harness of the engine

## 1.0.19 (2026-11-06)

- wb-scene 2.4 - the anchor per pair for sprites and objects (KIT-GAP 29)

## 1.0.18 (2026-11-06)

- dev server backlog 128, wb-scene 2.3 palAnchor and objects with the ground (KIT-GAPS 26-28)

## 1.0.17 (2026-11-06)

- wb-scene 2.2 window.palTop, the Workbench bar in the kit (KIT-GAPS 24, 25)

## 1.0.16 (2026-11-05)

- ENGINE_FRAME_RECORD - a scene record of each frame from the kit's engine (Turrican II M9)

## 1.0.15 (2026-11-04)

- overlay_call finds a loaded module by its extent (Turrican II KIT-GAPS 23)

## 1.0.14 (2026-11-04)

- a branch nowhere is a frontier; the pointer scan tries every start position (Turrican II KIT-GAPS 21, 22)

## 1.0.13 (2026-11-04)

- only a fall-through off the image end is a frontier (Turrican II KIT-GAPS 20, a 1.0.12 regression)

## 1.0.12 (2026-11-04)

- roots that decode, a flow leaving the image is a frontier, level 1/2/6 vector handlers and the key's PORTS (Turrican II KIT-GAPS 17, 18, 19)

## 1.0.11 (2026-11-04)

- a module's own direct calls are translated; --auto-soft drops a root whose call tree reaches data (Turrican II KIT-GAPS 15, 16)

## 1.0.10 (2026-11-04)

- ORI/ANDI/EORI #imm,CCR|SR decoded as 4 bytes and translated (Turrican II KIT-GAPS 14)

## 1.0.9 (2026-11-04)

- the runtime's area blitter ignores bit 0 of a modulo and subtracts it in descending mode (Turrican II KIT-GAPS 13)

## 1.0.8 (2026-11-04)

- host_spend() - an --extern spends the original's elapsed time with interrupts served; host_trace --reglog-regs (Turrican II KIT-GAPS 11, 12)

## 1.0.7 (2026-11-04)

- COPJMP2 in the frame map, the overlay fingerprint as a raw read, a CPU slot wait stops at the frame end (Turrican II KIT-GAPS 8, 9, 10)

## 1.0.6 (2026-11-04)

- the Copper's INTREQ writes of any bit raised at their times, HOST_VECTOR_HANDLER, --adf number or path (Turrican II KIT-GAPS 6, 7)

## 1.0.5 (2026-11-03)

- host - no second COPER after a mid-frame start, INTREQ BLIT when a CPU-started blit ends (Turrican II KIT-GAPS 2, 3)

## 1.0.4 (2026-11-03)

- Bytekiller format BK (the classic 12-byte header) - Turrican II's cracktro layer (Turrican-recomp KIT-GAPS 1)

## 1.0.3 (2026-11-02)

- wb-obraz 1.7 present({source | pixels + size, rect, smooth}) (Alien Breed SE92 G3), wb-scene 2.1.1 view.hudY

## 1.0.2 (2026-11-02)

- wb-scene 2.1 - the 0.9.15 transition and the 0.9.16 freshSprites removed (G60: counterproductive in every game)

## 1.0.1 (2026-11-02)

- whole-number sampling on both paths (Alien Breed II G59, WebKit), the HUD narrowed at its splits (Superfrog KIT-GAPS 52), player() with the sprite's image (53), the recipe revised by Alien Breed SE92's notes

## 1.0.0 (2026-11-02)

- the display layer's contract frozen - WB-RECIPE.md (one page a game writes from), wb-scene 2.0 without softClamp / smoothY

## 0.9.16 (2026-11-02)

- wb-scene 1.9 freshSprites (a tracked player answers a key one display delay sooner), arek web smooth key -> player

## 0.9.15 (2026-11-02)

- wb-scene 1.8 - the mode transition from the kit, any scale (GPU = reference at a fractional S), the one-canvas rule

## 0.9.14 (2026-11-01)

- wb-obraz 1.5.2 - the CRT layer kept above the game canvas (Superfrog), arek web test §5.5, the canon's measurements

## 0.9.13 (2026-11-01)

- wb-takt 1.4 - the grant horizon (Alien Breed II G57), takt.timeOf (Superfrog KIT-GAPS 51), replay reads done + state in one call

## 0.9.12 (2026-11-01)

- the inventory's clean-up - wb-scene 1.7 extrapolateObjects + HUD cache, wb-takt 1.3 fixed latencies, INVENTURA.md

## 0.9.10 (2026-11-01)

- wb-scene 1.6 - the objects move with the ground under subpixel (objects[].steady for a tracked player), unexplained() for window.over

## 0.9.9 (2026-11-01)

- arek host copy takes every source of the host (Alien Breed II G55), AHDD_INSERTED, the subpixel texture on its own unit (Superfrog KIT-GAPS 50)

## 0.9.8 (2026-11-01)

- wb-scene 1.5 - subpixel: the playfield moved by fractions of a device pixel (even motion on a 60 / 144 Hz display)

## 0.9.7 (2026-11-01)

- a data disk the game writes (arek_host_datadisk.h + wb-datadisk.js) - the Team17 "custom datadisk" in the browser

## 0.9.6 (2026-11-01)

- arek web replay (module H) + a fall-through or branch into an --extern routine is the host call (Alien Breed II G54)

## 0.9.5 (2026-10-31)

- a write to CIA-A SDR is stored (Alien Breed II G53 - a held key repeated)

## 0.9.4 (2026-10-31)

- wb-scene 1.4 - the sprites above the HUD rows (hud.under), the sprites' anchor in the contract

## 0.9.3 (2026-10-31)

- wb-scene 1.3 - objects[].ox/oy, the drawing's offset from the object's logical position

## 0.9.2 (2026-10-31)

- wb-scene 1.2 after Superfrog's measurements on 1.1 (its KIT-GAPS 44-46)

## 0.9.1 (2026-10-31)

- wb-scene 1.1 after Superfrog's switch (its KIT-GAPS 40-43)

## 0.9.0 (2026-10-30)

- the scene - the wider, smoother view composed on the GPU for every rebuild (wb-scene.js 1.0, module G)

## 0.8.6 (2026-10-30)

- a stereo gain matrix with ramps in arek_audio.h, strip with HTML markers (Alien Breed II G51, G52)

## 0.8.5 (2026-10-30)

- the kit's documents in the wheel, smooth 1.4 for a mode without interpolation (Superfrog KIT-GAPS 37, 38)

## 0.8.4 (2026-10-29)

- fixes from Alien Breed II's full-game runs (G47, G48, G50)

## 0.8.3 (2026-10-29)

- wb-obraz 1.5.1 (no blank canvas after a resize), smooth 1.3 (G44, G45, ready() gating), wb-takt 1.2

## 0.8.2 (2026-10-28)

- smooth 1.1 after Alien Breed II's baseline (G41-G43), wb-takt 1.1

## 0.8.1 (2026-10-28)

- the canon of a smooth picture and sound (modules C, D, E, F, docs/WB-PLYNULOST.md)

## 0.8.0 (2026-10-28)

- display contract 1.5 - the presenter (WebGL2 or 2D, one canvas, one API)

## 0.7.2 (2026-10-28)

- the host and the renderers after Alien Breed II's switch (G35-G40, G37)

## 0.7.1 (2026-10-27)

- whole-game translation, display gaps, the web engine, Paula's state machine with interrupts

## 0.7.0 (2026-10-26)

- the Alien Breed II tool pass - host of a translation, Paula DMA model, bus and display fixes, trace tools, content key

## 0.6.4 (2026-10-26)

- menu 1.2 (Superfrog KIT-GAPS 32-36), recomp -DCIA_HOOK, METHOD.md on CIA seeds

## 0.6.3 (2026-10-26)

- an exact snapped zoom survives a reload (Alien Breed K2 KIT-GAP)

## 0.6.2 (2026-10-26)

- ship wb-nastaveni.js in the wheel (0.6.1's package-data still named wb-menu.js); test pins the list

## 0.6.1 (2026-10-26)

- sound contract 1.1 and menu 1.1 (wb-nastaveni.js), web copy keeps foreign files

## 0.6.0 (2026-10-26)

- the shared Display / Sound menu and the sound contract 1.0 (MENU-ZVUK.md)

## 0.5.19 (2026-10-26)

- the PAL pixel aspect is 1.04 (14.75 / 14.1875 MHz), any par value allowed; where a 312-line frame comes from

## 0.5.18 (2026-10-26)

- movem.w and rte read and write through the hooks again (Superfrog KIT-GAPS 29)

## 0.5.17 (2026-10-26)

- the runtime's blitter moves its words raw, not as CPU bus accesses (Superfrog KIT-GAPS 28)

## 0.5.16 (2026-10-26)

- display contract 1.4 - the pixel aspect inside the backing (Superfrog KIT-GAPS 27)

## 0.5.15 (2026-10-26)

- the Amiga bus per DMA slot (arek.bus), from the Alien Breed project

## 0.5.14 (2026-10-25)

- Superfrog's KIT-GAPS 21-26 on the 0.5.13 tools

## 0.5.13 (2026-10-25)

- coverage, random input, bus cycles, a parity suite, reads outside RAM

## 0.5.12 (2026-10-24)

- payload keys - the game's own content opens the sealed files, whichever disk version it came from

## 0.5.11 (2026-10-24)

- write into the running machine (--poke), jump tables with a run-time base

## 0.5.10 (2026-10-23)

- arek web seal --gzip/--label, arek web check for presentation bundles

## 0.5.9 (2026-10-23)

- recomp --profile - calls, clocks and written pages per routine

## 0.5.8 (2026-10-23)

- version, README and THIRD-PARTY for arek web seal (the previous commit missed them)

## 0.5.7 (2026-10-23)

- wb-obraz.js reachable from ES modules, test hooks documented in the file

## 0.5.6 (2026-10-22)

- display contract - whole CSS pixels, column check, content outside the viewport

## 0.5.5 (2026-10-22)

- consecutive pictures in one run, register log for chosen registers

## 0.5.4 (2026-10-22)

- overlays recognised by fingerprint, run-time targets

## 0.5.3 (2026-10-22)

- chip bus log - who had the bus in every slot, CPU waits, blits

## 0.5.2 (2026-10-22)

- reference wb-obraz.js (display contract 1.3), demo page, arek web test

## 0.5.1 (2026-10-22)

- long parity - arek trace compare, trace pack

## 0.5.0 (2026-10-22)

- arek.display - the frame chip RAM shows, pixel exact against vAmiga

## 0.4.6 (2026-10-22)

- refusals as data - every frontier at once (routine, site, kind, operand)

## 0.4.5 (2026-10-22)

- input frame by frame in the emulator, register/audio logs, selftest

## 0.4.4 (2026-10-22)

- slow RAM in the generated C, PNG without Pillow, chip registers in bpstate

## 0.4.3 (2026-10-22)

- findings of the Superfrog Sonnet run (input spellings, hunk streams, timeouts)

## 0.4.2 (2026-10-22)

- wait-loop hook, rte ends a path, --lib --timing helpers, address spellings

## 0.4.1 (2026-10-22)

- data stored after a call (Flow.inline, --inline)

## 0.4.0 (2026-10-22)

- recomp flow options and correctness fixes, 68000 clock counts, strict decoder

## 0.3.0 (2026-10-21)

- decoder LINK/UNLK/PEA/EXG/CMPM/ABCD/SBCD + memory shifts, continuous trace, kit identity

## 0.2.1 (2026-10-20)

- version single-sourced, python -m arek, hwscan chip size, xref --callees

## 0.2.0 (2026-10-20)

- Atomik (ATN!) unpacker, AmigaDOS OFS/FFS reader, audit graph tests
