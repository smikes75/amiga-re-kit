# The structure of a game's picture from one run: `arek scene analyse` (1.22.0)

A page that draws a game wider or smoother than the original needs to know what the picture is made of: which rows
are one layer, how fast each layer goes against the camera, what is a panel, where objects are drawn, which colours
the Copper changes on the way down, and where in memory the camera is. Until 1.22.0 every game's session found this
by hand - reading the Copper list, disassembling the scroll routine, comparing screenshots. `arek scene analyse`
measures it from **one run of the game's trace host**, with no hint from the game:

    host_trace STATE OUT.vtr 1500 INPUTS.txt --range 0:80000 --displog build/scene/run
    arek scene analyse build/scene/run --trace OUT.vtr --adapter build/scene/adapter.js

It needs numpy (`pip install "amiga-re-kit[scene]"`). The same analysis is the MCP tool `scene_analyse`.

Every line of the report is a measurement of that run. It tells what the picture did, not what the code can do: a
layer the run never moved cannot be told from a fixed one, and a cell is "the camera" only as far as the run told it
from a clock. Check the numbers against the game's code before they are used.

## The run to record

- **`--displog PREFIX`** (the trace driver, `arek_host_trace.c`): the display model writes what it did in every
  frame - `PREFIX.dl`, every register write with its line and cycle and whether the Copper made it, and every line's
  bitplane fetch (planes, words, pointers, BPLCON0-2, the modulos, DDF, DIW); `PREFIX.px`, for every pixel of the
  frame the playfield's colour index **before** sprites and priorities and the two bits of each of the eight sprite
  channels. 3 bytes a pixel: 428 KB a frame, 640 MB for 1 500 frames. Lowres only (a hires line is logged as fetched,
  its pixels are not).
- **The trace `OUT.vtr` with the whole RAM**, raw: `--range 0:80000` and `c00000:80000` when the game has slow RAM
  (`h` after a range hashes it: no memory search then). 524 KB per 512 K and frame. Without it the report has no
  MEMORY section.
- **A run that tells the layers apart**: 500 frames or more in which the camera goes **both ways and stops** on every
  axis the game scrolls, at changing speed. A run at one pace the whole time cannot tell the camera from a frame
  counter, and the report says so. A recorded play, or random inputs that keep the player alive, serve; a run in
  which the game pauses for a while is better still (everything a clock drives goes on, the camera does not).
- The files hold the game's pictures and memory: they are game data, keep them out of the repository and the kit.

## The report

    RUN     frames 11500-12349 (850)
    WINDOW  288 x 192: beam rows 44-235, columns 144-431; 6 bitplanes, dual playfield
    MAIN    PF1 rows 44-235: moved 2804 px across and 0 px down in the run
    LAYERS  (rows that move as one piece; the speed is against the main band)
      PF1  rows  44-235  across 1      [MAIN] BPL1/3/5, 38 bytes a row, the next row +120 bytes, planes at +40 +80, ...
                         scrolled by the display: pointers + BPLCON1 give the measured shift in 100 % of the moving frames
      PF2  rows  74-235  across 1/2    BPL2/4/6, ...
      SPR  rows 162-190  across 1/4    sprites 4,5,6,7 (up to 2 times a line)
    COLOURS written more than once a frame, or changing over the run
    MEMORY  cells that go with a layer, best first (ahead: frames the cell is ahead of the picture)

**Sources.** The picture is taken apart before anything is compared: `PF` (the playfield; `PF1` / `PF2` of a dual
playfield), `PF+` (planes only some lines fetch above the usual count - a panel with a plane of its own), and every
sprite channel by itself (`SPR`; channels that move alike are reported together).

**Layers.** For every source, frame and row the analysis finds the shift (±16 px, ±8 rows) against the frame before
that explains the row best. Rows that take the same step in the same frames are one band. A band is

- the **main** band: the playfield band with the most rows and motion; every speed is given against it
  (`across 1/2` = half the main band's speed, `across -` = the main band never moved on that axis);
- **fixed on the screen** (a panel, a status line);
- a layer that **follows** the main band at a ratio, or one that moves **by itself** (px a frame);
- **objects**: rows whose content does not move as one piece (sprites that animate, bobs).

A playfield band whose bitplane pointers and BPLCON1 scroll it is taken from the display itself: the display's step
is the band's step wherever the rows' pictures bear it out (a waterfall that fills most of the screen cannot out-vote
the camera), and every band the Copper gives pointers of its own is looked at by itself. Its lines tell what it is
made of (planes, bytes a row, the step to the next row, where the planes lie, the memory the run showed), whether
two buffers are shown in turn and how far apart, whether the pointers are set again inside the band at a row that
moves with the scroll (a ring), how much of it is drawn over (objects in the bitmap), and what moves **inside it**
otherwise than the band - `a part moves +0, +3 px a frame against it` (a waterfall) or `a part goes at about 1/2 of
its speed across` (a second layer drawn into the same bitmap).

**Colours.** Every colour register written more than once a frame or changing over the run: on how many rows, how
many values, and whether the rows stand, move with the main band, or the values move through the rows at a ratio of
the main band's speed (a sky gradient that scrolls slower than the ground). A speed is printed as a fraction when
the band keeps to it over the run and as `~0.83` when it does not.

**Memory.** For every layer and axis the cells of the trace's RAM that go with it, best first: the share of frames
in which cell and picture step together, the cell's units per pixel with the error over the run in pixels, counters
that wrap (`wraps at 32`: a fine scroll) and counters of tiles (`1/32 per px ... a coarse counter`), how many frames
the cell is ahead of the picture (a game computes the camera, the display shows it a frame or two later), and breaks
(a respawn). `one pace the whole run: a frame counter fits as well` is the warning named above.

`--json` gives the same as data (`layers[]`: `kind`, `rows`, `across`, `down`, `made_of`, `display`, `inside`;
`colours[]`; `memory[]`), `--out FILE` writes it.

## The adapter's draft

`--adapter FILE.js` writes a JavaScript module with what a page's scene adapter starts from: `WINDOW`, `CAMERA`
(the best cell of the main band on each axis: address, size, units per px, the length it wraps at), `LAYERS` (id,
source, planes or sprite channels, `band` in window rows, kind, speed, the cells found) and three functions - `read`,
`camera(peek)`, `layers(peek, cam)` - that give `wb-scene`'s `rec.layers` entries (`id`, `band`, `cam`). It is a
draft: a layer's position is known up to a constant (add the origin of your picture of the layer), a camera made of
a fine counter that wraps and a counter of tiles has to be put together by hand from the two cells the report names,
and none of it is checked against the original's pixels - that is the page's 0-mismatch check.

## What was measured (kit 1.22.0, scratch builds of four games, their own notes as the truth)

| game, run | found without a hint |
|---|---|
| Shadow of the Beast III, five worlds, 850 - 1 500 frames | the tile map (PF2) as the main band and the floor strips of world 3 at 3/2, 2, 5/2 and 7/2 of it - each a band with pointers of its own; the sprite bands at their ratios (1/4, 1/6, 1/10) and the ones that stand; the sky gradient fixed on the screen; the camera words the game's notes name (`$2C2` across, `$25C` / `$2C4` down, error 0.00 px); the screen buffer of blitted objects (PF1) is not taken for a scrolled layer although BPLCON1 moves it |
| SWIV, 1 200 frames of play, with and without a pause | one playfield scrolled down by the display, a ring of 320 rows, two buffers shown in turn, the panel's fifth plane as a fixed band, bullets as sprite objects, the scroll counters (four words at 1 per px); without the pause the report warns that a frame counter fits as well |
| Turrican II, levels 1-1, 3-1, 3-3, 1 250 - 1 500 frames | the scrolled playfield with its two buffers and the panel; its motion over the run within 1 % of the camera's (10 232 px against 10 234 in 3-3); the camera's fine counters (`wraps at 32`, error 0.00 px) and its counter of tiles; the waterfall as a part that moves 3 px a frame inside the main band; the sky's colours moving at 1/2 of the camera |
| Alien Breed: Tower Assault, level 5, 1 500 frames | the playfield with its ring of 304 rows and two buffers, both panels, the sprite objects, the camera words at 1 per px (the low words of the longs the game's notes name among them) |

## Limits

- A layer that shares its rows with the main picture (drawn into the same bitmap: Turrican II's parallax strips, its
  waterfall) is not a band of its own; the report names it only as a part that moves inside the band.
- Shifts are searched up to 16 px and 8 rows a frame. A faster scroll is seen only where the display itself makes it
  (pointers); a picture drawn anew that jumps further has no known step in that frame.
- Lowres playfields, OCS / ECS registers. Hires lines are not compared.
- A sprite channel reused several times a line or a frame is one source: its bands are told apart by rows only.
- The memory search follows words and bytes that change like counters (small steps). A position kept as a long's low
  word is found as that word; a fixed-point position with a fraction below the word, a pointer into a map, or a
  camera that exists only in registers is not.
- One run, one level: a layer that appears later in the game is not in the report.
