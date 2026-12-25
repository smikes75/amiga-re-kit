# WB-KRESBA: drawing Enhanced from the game's state

Decision of 2026-11-17: **Original** stays the translated logic with the emulated chips (100 % parity, the measuring
base); **Enhanced** is the same exact translated logic with a renderer of its own that draws from the game's state - the
object list, the pictures' identities, the camera, the map, the graphics from the disk - the way a JavaScript rewrite
draws, instead of taking the chips' picture apart into objects again. Guessing from pixels (a rotor from black pixels,
a bullet's colours below the window, a HUD row's palette, a shadow's hole) is what went wrong in Enhanced; the state
does not need it. Gameplay that Enhanced has to change (a wider field, a band below the window) is a readable
replacement of the routines concerned, keyed by address, with an Original / Enhanced switch and a measurement.

SWIV did the first game (its `docs/RENDERER.md`, `docs/JS-OBRAZ.md`): at alpha 1 and the original window its picture
from the state is the original's pixel for pixel (objects, HUD, bullets 0 px in all 7 landscapes; the terrain differs
only where the game draws a crater one pass before it shows it), and its smoothness is better than the chips' picture
taken apart (object jitter 0.004-0.006 px against 0.05-0.09 px). `wb-kresba.js` is the general part of it.

## The layers

| layer | who | kit |
|---|---|---|
| the logic | the translation (`arek recomp`) | as for Original |
| the record of the state | the game's hooks into its own routines (draw routine, buffer swap, camera) | `arek_scene.h` / `wb-scenerec.js`, or the game's own record |
| the scene on the display's clock | interpolation by identity, the view's camera, the pair of passes | `wb-scene.js` (`compose`) |
| **the drawing** | **the terrain, the objects by their picture, the foreground cover, shadows, flashes, the palette per row, extras** | **`wb-kresba.js`** |
| the monitor | CRT, the knobs | `wb-obraz.js` (`present({ source })`) |
| the chips' picture | not needed in Enhanced | `engine_picture(0)` (1.0.86) |

## The adapter (what a game gives)

```js
const K = WBKRESBA.create(document);
const game = {
  terrain(wy, x0, w, out) {...},   // palette indices of world row wy from world column x0 (the game's buffer where it drew into
                                   // the ground, its map elsewhere); false = nothing there
  cover(wy, x0, w, out, ob) {...}, // 1 where the foreground covers (the game's foreground plane, its map's attribute); 1.8: ob = the
                                   // object it is asked for
  frame(ob) {...},                 // the object's picture by its identity: { pix, w, h, ox, oy, key } (the disk's graphics, a frame
                                   // the game builds at run time read from RAM); null = the composition's own pixels
  skip(ob), behind(ob), op(ob),    // not drawn / behind the foreground / 1 shadow, 2 flash (shadowColour, flashColour)
  after(ob, put),                  // extras after the object at its anchor (SWIV's rotor disc)
  layer(L, ly, x0, w, out) {...},  // 1.3: the pixels of a layer with a camera of its own (see below)
  indices(tidx, v), ground(ctx, v), top(ctx, v),   // stage hooks: stamps into the terrain, water over it, overlays
};
const { pos, ms } = K.paint(ctx, scene.compose(ts, view), S, game, { blend: true, subpixel: true, soft: 1 });
presenter.present({ source: ctx.canvas, rect: [0, 0, W, H] });   // presenter = new WBOBRAZ.Presenter(screen, { gl: 'auto', source: '2d' }): see 1.8
```

- The view is `c.W x c.H` game px from `c.cam` (compose() gives the view's top-left, the window at `ext` inside it; 1.0 took
  `ext` off once more - with margins the picture was `ext` px off, 1.1 fixed it); the camera may be fractional on both axes (SWIV scrolls vertically,
  Turrican II both ways). With `blend` a fraction is two whole-pixel layers per axis mixed by the fraction - sharp
  pixels, even motion; without it the nearest device pixel.
- The palette: `c.win.pal` rows from `c.win.palTop`. An object with the ground takes the rows of the world rows it
  covers, an object fixed on the screen those of its screen rows (wb-scene 2.19); an image is recoloured only when one of
  ITS colours changes on its rows (SWIV: a pulsing colour elsewhere refilled the cache every 4 frames).
- Behind the foreground: the object is drawn at its fractional position into a layer and the cover is cut out of it in
  the terrain's grid (SWIV: on the device grid the objects behind stood still 31-34 per mille, websmooth 1.11).
- `pos` is where each object was really drawn (world px of its logical anchor) for `arek web smooth`'s objs, `ms` the
  paint's time for `WBLONGRUN.drawMs`.

## 1.1 (kit 1.0.100): margins, sprites, the game's window

- `c.cam` from `compose()` is the view's top-left (the window sits at `ext` inside it). 1.0 subtracted `ext` again; a page
  with margins (Turrican II: 72 / 48 px) got the whole picture `ext` px off. SWIV has no margins and was not affected.
- The hardware sprites `c.sprs` are drawn after the objects exactly as `WBSCENE.reference` draws them: lower `k` on top, on
  the screen or with the ground per axis (wb-scene 2.4), a sprite fixed on the screen (`screen: true`, a HUD badge in a
  corner) with the palette of its screen rows. `opt.sprites: false` leaves them out (a game that draws them as objects).
- `opt.window`: `'over'` puts `c.win.over` (what the game drew that the state does not explain) into the terrain's indices,
  `'all'` first `c.win.idx` (at `window.origin`, its rows) and then `c.win.over` - frame B's raster in the world grid, as the
  reference's playfield; after `game.indices`, below the objects, not interpolated. A page drawing from the state keeps it
  as its safety net and counts what it shows. Not drawn: `c.back`, `c.win.or`, `c.hud`.

## 1.2 (kit 1.0.101): the palette on the screen's rows

- With `c.palScreen` (wb-scene `palAnchor: 'screen'`: the Copper's colours belong to the screen's rows) every device row
  takes the palette of its screen row, `floor(dy * H / Hd) - palScreen + palTop`, as the reference. The terrain is coloured
  at device rows (at a fractional camera one game row spans two screen rows), objects and sprites by the screen rows they
  are drawn on - one off the game-row grid by device row. Without `palScreen`, frame B's world rows as before.
- Still approximate without `palScreen`: an object drawn off the game-row grid takes one palette row per image row (the
  reference splits it by device row) - SWIV draws so, no change.

## 1.3 (kit 1.15.0): layers with a camera of their own

Shadow of the Beast III (its `docs/VRSTVY.md`, measured by the game's agent) is the first game that is not one ground
with objects: a dual playfield (the tile map in playfield 2 with the camera, the objects blitted into playfield 1), six
bands of sprites the Copper multiplexes across the line at 1/2, 1/4, 1/6 and 1/10 of the camera's speed and fixed
vertically, a COLOR00 gradient of 179 lines fixed on the screen, and in one world a floor of five bands of playfield 2
that move 1 to 3.5 times the camera. `wb-scene` 2.20 takes `rec.layers` and gives each layer's camera at display time
(`c.layers`); `wb-kresba` 1.3 draws them:

```js
rec.layers = [                                       // bottom up
  { id: 'clouds', cam: [x, -0],  w: 176, h: 23, wrap: 'x', idx, origin: [0, 0] },   // a picture of its own that repeats; its row 0 on window row 0
  { id: 'hills',  cam: [x, 0],   band: [82, 111] },                                  // pixels from game.layer on window rows 82-110
  { id: 'floor3', cam: [x, y],   band: [159, 164], over: true, cut: true },          // above the ground, and instead of it on its rows
  { id: 'water',  cam: rec.cam,  ground: true },                                      // part of the map: with the view's camera (2.23)
];
game.layer = (L, ly, x0, w, out) => {...};           // palette indices of layer L's row ly, columns x0 .. x0 + w - 1; 255 = nothing
game.terrain = (wy, x0, w, out) => {...};            // the ground; with layers an index 255 is a HOLE
```

- **`cam`** is the layer's own pixel shown at the window's top-left in that frame. Give the fraction: a band at a quarter of
  the camera's speed moves half a pixel a frame - whole positions (0, 0, 1, 1, 2 ...) interpolate as a hold and a jump, the
  game's own counter with its remainder, or the camera times the ratio, as an even motion. `wrap` (+ `w`, `h`, the
  period) makes the interpolation take the short way round; a jump (wb-scene's `jumpMax`) is not interpolated across.
- **`ground: true`** (wb-scene 2.23) for a layer that is part of the map - `cam` = the game's camera (plus the layer's
  own offset), one pixel of it one of the map's: it is composed at the view's camera, so it stays on its tiles where
  the view stops at the map's edge (without it such a layer stands off them there by as much as the view stopped).
  Its own motion over the map - water that flows a few rows a pass - is the offset `cam - rec.cam`, interpolated
  between the frames as any layer's camera is.
- **The order**, bottom up: colour 0 of every row (the Copper's background), the layers that are not `over` in the record's
  order, the ground with its holes, `game.ground`, the layers that are `over`, the objects, the sprites, `game.top`.
- **`band`** = window rows `[y0, y1)` the layer shows on, fixed on the screen. Without it the layer shows wherever it has
  pixels (a picture that does not wrap vertically is its own band). With `palAnchor: 'screen'` the layer's picture goes with
  its band where the view stops at a limit (wb-scene 2.27). The band and `cut` are taken from the newer frame
  of the pair, the layer's camera from the mean: for a layer that is anchored in the WORLD and moves vertically
  (Shadow of the Beast III's floor at a jump) the two part and black stripes show. Leave such a layer's band free -
  wider than its rows by the camera's reach, no `cut` - give the layer in every record, and let the adapter cut the
  terrain in world rows.
- **`cut`**: the ground is not drawn on the layer's band - a floor band shows other columns of the map there, and through
  ITS holes the layers under the ground, not the ground.
- **The palette**: a layer's pixels take the palette row of the screen row they land on (with or without `palAnchor:
  'screen'`); the ground and the objects as before.
- **A fraction**: with `blend` a layer (and a ground with holes) at a fraction is the sum of its whole-pixel copies weighted
  by the fraction, made in a canvas of its own before it goes over what is under - drawn one over the other, the first
  copy would win wherever the second has a hole.
- `opt.holes` makes the ground's 255 a hole without any layer (colour 0 of the row shows). Without layers and without
  the option the drawing is 1.2's, call for call.
- Not in 1.3: `WBSCENE.reference` and the GPU path do not draw `layers` (they are the chips' picture taken apart; `back`
  stays theirs); a per-row priority between a layer and the objects (the game's BPLCON2 by line) is the record's order -
  split a layer by rows if a game needs both.

## The Copper's words of the frame (kit 1.16.3)

A page that draws frame n from a copy of memory made at the END of frame n (the palette of every row, the sprite
bands' positions - whatever it reads off the Copper list) runs the list as it stands then. A word the CPU changed
AFTER the Copper had read it in that frame belongs to frame n + 1: Shadow of the Beast III rewrites three colour
words of its list on line 145 that the Copper took on line 38, and its picture from the state showed a creature's
new colours one frame before the engine's (389 pixels, 2 frames in 320; KIT-GAP G18). The display model keeps every
word the Copper fetched in the frame with the value it read:

```c
int n = ard_cop_restore(copy, len);      // in ENGINE_FRAME_RECORD, after the copy of chip RAM was made: the list as the Copper saw it
int k = ard_cop_seen(addr, val, max);    // or the list of (address, value read) of the words memory no longer holds
```

`engine_cop_seen(copy, len)` is the same from the page's side - only while the engine is parked or in a coroutine
build (the record is the running frame's, the engine's thread resets it at the next frame's first fetch).
`engine_cop_words()` says how many words the frame's Copper fetched (the record holds `ARD_COPSEEN` = 32 768). A word
fetched more than once in a frame and changed between two fetches comes with its last value. The engine's own picture
and the parity are not touched: the model only remembers what it read.

## 1.4 (kit 1.23.0): the stages of a paint, for `arek web fidelity`

`opt.stage(name)` is called after every stage of `paint()`: `back` (colour 0 of the rows, under the layers; only with
layers or `holes`), `layer ID` after each layer (under the ground and over it), `ground` (the terrain, the window layer
and `game.ground`), `objects`, `sprites`, `top` (`game.top`). `WBKRESBA.stages(ctx, w, h)` is a recorder for it: it
reads the canvas at every stage and keeps, for every pixel, the stage that last changed it; `result()` gives `{ pixels,
owner, layers }`. With `WBSCENE.still(rec)` - one record alone, the window's size, scale 1 - that is a page's
`WBLONGRUN.picture()`: its own drawing of a game frame at the Original's view and the layer of every pixel, which
`arek web fidelity` compares with the Original's picture and counts by layer (docs/WB-PLYNULOST.md, J):

    const st = WBSCENE.still(rec, { palAnchor: 'screen' }), sr = WBKRESBA.stages(g, W, H);
    K.paint(g, st.composition, 1, game, { subpixel: false, blend: false, stage: sr.stage });
    const e = sr.result();        // { n, w: W, h: H, original, enhanced: e.pixels, owner: e.owner, layers: e.layers }

A stage that leaves a pixel as it was does not own it (black drawn over black stays with what was under it). Without
`opt.stage` nothing is read and nothing changes.

## 1.5 (kit 1.25.0): a thing composed with the camera

wb-scene 2.25 composes the thing the camera follows (`objects[].withCamera`) on the view: `sx`, `sy` and `scr` as for a
thing its pair anchors on the screen, and `wcam`. `paint()` draws it there as before. One rule asked the anchor: a thing
on the screen is not cut by the foreground (`behind` / `cover`) - a thing with the camera is of the world and still is.

## 1.6 (kit 1.26.0): colours that go with the world

wb-scene 2.26's `palWorld` (`c.palW`): a colour of the range takes the palette of the world row under the device row, any other
that of its screen (or window) row - for the ground, the layers, the objects, their extras and the sprites. The drawer makes
one palette per device row of the view (rows with the same pair share one) and hands it to the same code; at a fraction of
a device row the ground and a layer with `ground` are two copies, each with its own world rows. A thing that uses no colour of
the range is drawn as before, from the same cached images. A page needs no palette of its own between the stages.

## 1.7 (kit 1.27.0): an object in its own colours, the memory of the drawing

- **`objects[].pal = { lo, rgb }`** (Shadow of the Beast III, KIT-GAP G29): `rgb` = r, g, b of the colours `lo`, `lo + 1` ... one
  after another. The game has one set of seven colours for its foreground and rewrites it at a zone's border. In its own window
  nobody sees a thing of the other zone then; a wider view shows both, and the one at the edge took the wrong colours. With `pal`
  the object and its extras (`game.after`) take those indices from `rgb` on every row, the others from the rows as before; its
  place, fraction, alpha, the foreground over it, `game.frame` and `game.op` as for any object (a flash whose colour is in the
  range takes the object's). An object that uses only its own colours is one image wherever it stands. `compose()` does nothing with
  it, and `WBSCENE.reference` and the GPU path do not know it.
- **The layers' strips** (KIT-GAP G30) keep their canvases: two for each layer by its place in the paint, which only grow, and one image
  data for all. Up to 1.6 there were two for all layers, so bands of different heights made a new canvas and new image data for
  every strip of every paint. The palettes per device row of `palWorld` are used again too.
- **Equal rows of a strip** (KIT-GAP G31): at S device px a game px a strip shows every row of the layer S times one after another.
  Rows with the same row of the layer and the same palette are copied, as the ground's are since 1.2; a row of the layer's
  picture is taken in pieces when the layer stands on whole columns of it (its origin; the camera's fraction does not matter).
- **The images kept between paints** have a limit in MB beside the count of 800: `opt.cacheMB`, default 2 x S x S, at least
  16. The least recently used go at the end of a paint, never one that this paint drew, and give their memory back at once.
  `info()` tells `mb` and `dropped`. A page that needs more than the limit in a few paints makes images again: raise it when
  `dropped` grows all the time.

Measured on the games' pages in headless Chromium, both versions painting the same compositions in turn (every 2nd - 6th view
compared, 25-30 s of random play a run): Shadow of the Beast III, worlds 1-4, 0 pixels differ in 1 143 views, Turrican II's first level
0 in 710. `pal` against the page's own drawing of such objects: 0 pixels in 3 080 views of worlds 1-4 (the foreground's objects given
other colours; a real thing of another zone was drawn 2 000 times, about half of them in compared views; in world 3 with the terrain's cover off, as the page's own drawing cuts it
out of the picture beforehand). World 2 at 8x: 178 -> 6.5 canvases and 50 -> 0.2 MB of image data a second at 21 paints a
second. The paint's median in worlds 1-4: 3.0-4.7 -> 2.6-4.0 ms; Turrican II (no layers there) unchanged. The limit's default: 50 s of Turrican
II took 15 MB at 3x where it allows 18, SWIV 2 MB at 4x; Shadow of the Beast III's own measurement at 7x 17-81 MB of 98.
With the equal rows copied (G31, measured after the rest): 0 pixels in 1 759 views of worlds 1-4 against 1.6, the paint's median 2.5-4.0 ->
1.7-2.8 ms at 2x; five layers in bands at 7x in Node 1.6 -> 0.9 ms; 15 000 random compositions with the same image data as before.
The game's own check of the candidate (Shadow of the Beast III): `arek web fidelity` 0 of 33 177 600 pixels, `arek web test` 175 / 0 in three
modes, replays equal at 50 / 60 / 144 Hz; in Chrome in a window, world 2 at 7x, 35.9 -> 6.9 MB/s of image data against its own patched copy of
1.6. A thing with `pal` under the terrain (world 3, 324 views at 1x, 3x and 7x): with `pal` equal to the rows' colours the same pixels as without
it; against the page's own drawing up to 56 device pixels in 84 views, in the one column where the thing goes behind the
terrain - the kit cuts by a mask on device pixels, as for every object, the page had cut the picture beforehand.
Not measured: a computer that is really hot, Safari, a 120 Hz display, the later levels of Turrican II and SWIV.

## 1.8 (kit 1.28.0): the cover knows its object, the drawing in Safari

- **`game.cover(wy, x0, w, out, ob)`** (Shadow of the Beast III, KIT-GAP G32): the fifth parameter is the object that `behind(ob)` was asked for.
  A game can have things behind the foreground for two reasons at once: a playfield's object only on the rows where the other
  playfield has priority, a sprite wherever there is terrain. An adapter that does not read it is not changed.
- The masks of covered objects share one image data, which only grows. Up to 1.7 each made its own in every paint.
- **Within one paint no canvas is changed after it was drawn from** (KIT-GAP G33, Safari). WebKit draws canvases in its graphics process.
  When a canvas that was drawn into another one is changed again right after, the page waits for that process and the canvas is
  copied. Up to 1.7 one canvas held the sum of every layer and of the ground in turn, and two held the picture and the mask of
  every covered object. Now each layer (by its place in the paint), the ground and each covered object have canvases of their
  own. They only grow, also while the view's size changes with every paint (a mode transition); a smaller view that holds for
  two paints gives their memory back. The sum of a layer is as large as its band: 4 bytes a device pixel, 12 MB for a layer
  over a whole view of 2396 x 1296.
- **The page in Safari**: `new WBOBRAZ.Presenter(canvas, { gl: 'auto', source: '2d' })` (wb-obraz 1.13). This drawer's picture is a 2D canvas, and
  WebKit reads a 2D canvas back through the processor to make a texture of it. With `source: '2d'` the picture stays on 2D canvases
  there, other browsers keep WebGL; the picture is the same (`tests/test_wb_obraz.py`). A page that also uses
  `present({ draw })` leaves the option out: that needs WebGL everywhere (`presenter.gl` tells which path it is).

Measured on the game's page (worlds 1-3, Chromium on the graphics processor, 25 s of random play a world): 0 pixels differ from 1.7 in
1 105 views; in 1.36 million calls `ob` was always the object `behind` had been asked for; the terrain covered something in
150 000 of them. The same page in the system's WebKit (Safari's engine, in a window of a test program, 60 Hz, world 2, two runs of 4 s),
frames a second and `present()` on the main thread:

| the canvas | kit 1.27.0 | 1.28.0, the page unchanged | 1.28.0, `source: '2d'` |
|---|---|---|---|
| 2396 x 1296 | 39.5-42.0, 19 ms | 58.3-59.3, 10 ms | 60.0, 0.1 ms |
| 3196 x 1728 | 24.7-26.5, 31 ms | 38.1-38.8, 20 ms | 60.0, 0.1 ms |

There 1.7 also drew 129 of 12 000 random scenes wrongly when they followed each other at once (one canvas in several roles within a
paint); 1.8 drew none wrongly. Not measured: Safari itself on a 120 Hz display, a computer that is really hot, what a 2D source costs in
Firefox (it keeps WebGL).

## Checks

- `tests/test_wb_kresba.py`: at a whole camera, alpha 1 and whole device pixels the drawing is wb-scene's reference
  picture pixel for pixel (Chromium), also with margins, two sprites (one on the screen) and the window layer (1.1), with `palAnchor: 'screen'` between two frames (1.2); the shadow and flash colours of the row, the cover, the extras with the object's
  rows, a fractional camera on y and on x (each device pixel the mean of its two rows / columns).
- 1.3: `test_layers_with_a_camera_of_their_own` - three layers (a picture that repeats, pixels from `game.layer` on a band,
  a floor band over the ground with `cut`) and a ground with holes against a composition worked out in the test from the
  rules, every pixel: whole cameras with margins, without `blend`, with the screen's palette rows, half way between two
  frames (a layer on half a game pixel); a layer at a quarter of a pixel and the view at a quarter on both axes as the
  mean of the whole-pixel pictures (within 2 of 255). `tests/test_wb_scene.py`: the layers' cameras (the short way round,
  a jump, a layer the older frame lacks, the margins).
- 1.5: a thing composed with the camera is the reference's picture and is cut by the foreground; one on the screen by its pair is not.
- 1.6: `test_colours_that_go_with_the_world` - a ground with holes, a sky layer and a floor that is part of the map between two frames, every
  pixel by the rules, a quarter of a game row further as the mean of the two copies; objects and a sprite against the reference.
- wb-scene 2.27: `test_a_band_shows_its_whole_picture_where_the_view_stops` - two bands of a sky, every row of the view by the rules,
  inside the map and at both limits.
- 1.7: `test_an_object_in_colours_of_its_own` - against the same view drawn with those colours in every row of the palette, 12 cases;
  `test_the_strips_of_layers_are_made_once`, `test_the_images_have_a_limit_in_megabytes` - what a paint makes and keeps, counted in Node;
  `test_equal_rows_of_a_strip_are_copied_and_a_row_is_taken_in_pieces` - the image data of the strips by the rules, 1 296 cases, and how many rows were copied.
- 1.8: `test_the_cover_is_told_its_object` - things covered on some rows, everywhere and nowhere on the same rows at 1x, 2x, 3x and 7x against the same
  things with the covered pixels cut out of their pictures beforehand; `test_the_masks_share_one_image_data`;
  `test_no_canvas_is_changed_after_it_was_drawn_from` - 432 paints of every kind, counted in Node (7 728 such changes before);
  `test_the_canvases_of_sums_and_covered_objects_only_grow`.
- `tests/test_web_fidelity.py` (1.4): the stages in order, the stage of an object's, a sprite's, the ground's and
  `game.top`'s pixel, the count of every stage's pixels, the recorder's picture = the canvas = wb-scene's still picture.
- SWIV (kit session, its page read-only): every 10th paint of its `sw_draw.js` painted again by `wb-kresba.js` with an
  adapter made of `sw_draw`'s own rules - the numbers are in the CHANGELOG of 1.0.87.

## Next

Turrican II: its adapter (the 14-byte BOB descriptor as the identity, frames from the disk 83 %, built at run time and read
from RAM 16 %, the terrain from the tile map in live RAM, parallax), and the wider field's spawner / removal / collisions
as routine replacements instead of `patch_ext.py`.
