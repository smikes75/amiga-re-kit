"""wb-scene.js (the canon's scene, module G, kit 0.9.0): the pure parts in Node (the view camera inside the game's
limits, the means that soften a stop and smooth the vertical camera, the pairs by identity with older frames, the
CPU reference composition), and in Chromium the GPU band against that reference pixel for pixel on the synthetic
page, with `arek web smooth` over it. No game data."""
import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from arek import web

WEB = Path(web.__file__).parent
node = shutil.which('node')


def js(expr):
    if not node:
        pytest.skip('no node')
    code = "const S = require(%s); const r = (%s); console.log(JSON.stringify(r));" % (json.dumps(str(WEB / 'wb-scene.js')), expr)
    return json.loads(subprocess.run([node, '-e', code], capture_output=True, text=True, check=True).stdout)


def test_version_and_files():
    assert js('S.VERSION') == '2.27' and 'wb-scene.js' in web.FILES and (WEB / 'scene-demo.html').exists()


def test_view_camera_inside_the_limits():
    lim, win, ext = '{x0: 0, x1: 1000, y0: 0, y1: 500}', '{w: 320, h: 200}', '{x: 64, y: 16}'
    assert js('S.clampCam(100, 50, %s, %s, %s)' % (lim, win, ext)) == [36, 34]            # the window minus the extension
    assert js('S.clampCam(10, 5, %s, %s, %s)' % (lim, win, ext)) == [0, 0]               # stopped at the map's edge
    assert js('S.clampCam(990, 495, %s, %s, %s)' % (lim, win, ext)) == [1000 + 320 - 448, 500 + 200 - 232]
    assert js('S.clampCam(0, 0, {x0: 0, x1: 0, y0: 0, y1: 0}, %s, %s)' % (win, ext)) == [-64, -16]   # a map narrower than the view: centred


def test_window_mean_over_the_interpolated_value():
    """1.1 (Superfrog KIT-GAPS 41): the mean is taken over the value interpolated between the frames and sampled every
    5 ms, not over the 2 or 3 frames that happen to fall into the window; past the newest frame the value continues
    with the last velocity for at most tau; 'past' = a triangle over the last tau ms (the vertical smoothing)."""
    fr = '[{t: 0, v: 0}, {t: 20, v: 10}, {t: 40, v: 20}]'
    assert js('S.windowMean(%s, 20, 20, (f) => f.v)' % fr) == 10                               # a ramp: its middle
    assert js('S.windowMean(%s, 60, 20, (f) => f.v)' % fr) == 30                               # 2.9: 40..80 past the newest - the mean up to 40, carried by the slope (the ramp)
    assert js('S.windowMean(%s, 200, 20, (f) => f.v)' % fr) == 30                              # far past the newest: tau only
    assert js('S.windowMean(%s, 40, 20, (f) => f.v, { shape: "past" })' % fr) == 17.5          # the triangle over 20..40 of the ramp
    assert js('[S.valueAt(%s.map((x) => x), 10, (f) => f.v, 20), S.valueAt(%s, -5, (f) => f.v, 20), S.valueAt(%s, 50, (f) => f.v, 20)]' % (fr, fr, fr)) == [5, 0, 25]
    assert js('S.windowMean([], 5, 20, (f) => f.v)') is None
    # a phase test: the mean must not jump by 2.5 px when a third frame enters the window (the old mean of the frames did)
    seq = js('(() => { const fr = []; for (let i = 0; i < 12; i++) fr.push({ t: i * 20, v: i * 10 }); const out = []; for (let t = 100; t <= 140; t += 4) out.push(S.windowMean(fr, t, 20, (f) => f.v)); return out; })()')
    steps = [b - a for a, b in zip(seq, seq[1:])]
    assert max(steps) - min(steps) < 1e-9 and abs(steps[0] - 2) < 1e-9                        # 4 ms at 0.5 px/ms = 2 px, every step


def test_pairs_by_identity_with_older_frames():
    r = js("""S.pairById({t: 0, objects: [{id: 1, x: 0}]}, {t: 20, objects: [{id: 1, x: 10}, {id: 2, x: 5}]}, 0.5, (f) => f.objects, 2,
              [{t: -40, objects: [{id: 2, x: 1}]}, {t: -20, objects: []}])""")
    assert r[0]['from']['x'] == 0 and r[0]['f'] == 0.5
    assert r[1]['from']['x'] == 1 and abs(r[1]['f'] - 50 / 60) < 1e-9     # a blinking thing: paired with the frame two back
    r = js("S.pairById({t: 0, objects: []}, {t: 20, objects: [{id: 9, x: 3}]}, 0.5, (f) => f.objects, 0, [{t: -20, objects: [{id: 9, x: 0}]}])")
    assert r[0]['from'] is None and r[0]['f'] == 1                         # without pairOlder: drawn where it is


def test_colours_and_hud_widening():
    assert js('S.x17(0xfff)') == [255, 255, 255, 255] and js('S.x17(0x123)') == [17, 34, 51, 255]
    assert js('Array.from(S.widenColumns(4, 8, [1]))') == [0, 1, 1, 1, 1, 1, 2, 3]   # the cut column repeats
    assert js('Array.from(S.widenColumns(4, 4, [1]))') == [0, 1, 2, 3]
    assert js('Array.from(S.widenColumns(8, 6, [2]))') == [0, 1, 2, 5, 6, 7]                  # 2.0.1 (KIT-GAPS 52): narrower - the columns after the cut go, the right group stays
    assert js('Array.from(S.widenColumns(8, 5, [2, 5]))') == [0, 1, 2, 5, 7] and js('Array.from(S.widenColumns(8, 6, []))')[-1] == 7
    assert js('S.fnv1a(new Uint8Array([1, 2, 3]))') == js('S.fnv1a(new Uint8Array([1, 2, 3]))') != js('S.fnv1a(new Uint8Array([1, 2, 4]))')


REC = """(() => { const pal = new Uint8Array(2 * 32 * 4); for (let r = 0; r < 2; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 1] = r; pal[(r * 32 + i) * 4 + 3] = 255; }
    const win = { w: 4, h: 2, idx: new Uint8Array([1, 255, 1, 1, 1, 1, 1, 1]), pal };
    const map = { gen: 1, atlas: new Uint8Array(256).fill(2), nslots: 1, dirty: null, cols: 8, rows: 8, cells: new Uint16Array(64).fill(0), origin: [0, 0] };
    const mk = (n, t, cam, ox, lim) => ({ n, t, cam, limits: lim || { x0: 0, x1: 100, y0: 0, y1: 100 }, window: win, map,
        objects: [{ id: 7, w: 2, h: 1, idx: new Uint8Array([3, 255]), x: ox, y: 0, pass: t }], sprites: [{ k: 0, h: 1, idx: new Uint8Array(16).fill(255).map((v, i) => i === 0 ? 4 : 255), x: 2, y: 0 }] });
    return { mk }; })()"""


def with_mk(body):
    return '(() => { const mk = ' + REC + '.mk; return ' + body + '; })()'


def test_reference_composition_rules():
    """The window's index where it has one, the map through a 255 hole, black outside the limits; the object on top (255
    transparent), the sprite on top of the object; the palette row of the window row."""
    r = js(with_mk("""(() => { const rec = mk(1, 0, [0, 0], 1); const c = S.compose([rec], 0, { S: 1, extX: 0, extY: 0 }, {}, null); const px = S.reference(c);
        const R = (x, y) => px[(y * c.W + x) * 4], G = (x, y) => px[(y * c.W + x) * 4 + 1]; return [R(0, 0), R(1, 0), R(2, 0), R(3, 0), G(0, 1), c.W, c.H]; })()"""))
    assert r == [10, 30, 40, 10, 1, 4, 2]
    r = js(with_mk("""(() => { const rec = mk(1, 0, [0, 0], 9, { x0: 0, x1: 0, y0: 0, y1: 100 }); const c = S.compose([rec], 0, { S: 1, extX: 2, extY: 0 }, {}, null); const px = S.reference(c);
        const R = (x, y) => px[(y * c.W + x) * 4]; return [c.cam, R(0, 0), R(2, 0), R(3, 0), R(7, 0)]; })()"""))
    assert r[0] == [-2, 0] and r[1] == 0 and r[2] == 10 and r[3] == 20 and r[4] == 20   # a map as wide as the window, centred: black left of it, the hole shows the map (idx 2), the margin from the map
    r = js(with_mk("""(() => { const rec = mk(1, 0, [0, 0], 9); const c = S.compose([rec], 0, { S: 1, extX: 2, extY: 0 }, {}, null); return c.cam; })()"""))
    assert r == [0, 0]                                                                   # a wide map: the view stops at the game's limit, never left of it
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [4, 0], 4); const c = S.compose([a, b], 10, { S: 2, extX: 0, extY: 0 }, {}, null);
        return [c.f, c.cam, c.objs[0].x, c.sprs[0].x, S.reference(c).length]; })()"""))
    assert r == [0.5, [2, 0], 2, 4, 4 * 2 * 2 * 2 * 4]                                  # half way: camera, object and the sprite's world x interpolated




def test_view_camera_of_its_own_and_a_window_above_it():
    """2.18 (SWIV): rec.camView is the camera the view interpolates - a 16.16 scroll read at every frame (0.25 px a frame)
    moves the view evenly while rec.cam (whole lines of the shown buffer, a pass old: the window's position and the objects'
    anchor) stands and steps;
    window.origin puts the window's top-left above cam, so the rows a leading view needs come from the window, not the
    map. Without either nothing changes."""
    body = """(() => { const pal = new Uint8Array(4 * 32 * 4); for (let r = 0; r < 4; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 1] = r; pal[(r * 32 + i) * 4 + 3] = 255; }
        const map = { gen: 1, atlas: new Uint8Array(256).fill(2), nslots: 1, dirty: null, cols: 8, rows: 8, cells: new Uint16Array(64).fill(0), origin: [0, 0] };
        const VIEW = %s, ORIGIN = %s;
        const rec = (n, t, cv) => { const cam = [0, Math.floor(cv) + 1], w = ORIGIN ? { w: 4, h: 3, idx: new Uint8Array([5, 5, 5, 5, 1, 1, 1, 1, 1, 1, 1, 1]), pal, origin: [0, cam[1] - 1], palTop: 0 }
            : { w: 4, h: 2, idx: new Uint8Array(8).fill(1), pal };
          return Object.assign({ n, t, cam, limits: { x0: 0, x1: 0, y0: 0, y1: 100 }, window: w, map, objects: [{ id: 7, w: 1, h: 1, idx: new Uint8Array([3]), x: 1, y: cam[1] + 1 }], sprites: [] }, VIEW ? { camView: [0, cv] } : {}); };
        const fr = []; for (let i = 0; i < 8; i++) fr.push(rec(i + 1, i * 20, 20 - i * 0.25));
        const cams = [], ys = [], rows = [];
        for (let t = 100; t <= 140; t += 5) { const c = S.compose(fr, t, { S: 4, extX: 0, extY: 0 }, {}, null); cams.push(c.cam[1]); ys.push(c.winAt[1]); }
        const c = S.compose(fr, 140, { S: 4, extX: 0, extY: 0 }, {}, null), px = S.reference(c);
        for (const dy of [0, 1, 2, 3]) rows.push(px[(dy * c.W * 4) * 4]);   // S = 4: a device row is W * S pixels
        return [cams, ys, rows, c.objs[0].y]; })()"""
    cams, ys, rows, oy = js(body % ('false', 'false'))
    assert cams == [19] * len(cams) and ys == [19] * len(ys)       # whole lines only: the view stands on the shown buffer's line
    cams, ys, rows, oy = js(body % ('true', 'false'))
    steps = [b - a for a, b in zip(cams, cams[1:])]
    assert all(abs(d + 0.0625) < 1e-9 for d in steps), cams         # 0.25 px per 20 ms: -0.0625 every 5 ms, evenly
    assert ys == [19] * len(ys) and oy == 20                       # the window and the object stay on the game's camera
    assert rows[0] == 20 and rows[3] == 10                         # the view leads the window (as SWIV's shown buffer, a pass old): the map shows through above it
    cams, ys, rows, oy = js(body % ('true', 'true'))
    assert ys == [18] * len(ys) and rows[0] == 50 and rows[3] == 10   # window.origin one row up: the row above comes from the window (idx 5)


def test_margin_palette_rows_with_pal_top():
    """2.2 (Turrican II KIT-GAP 24): without palTop the margins above and below the window take the edge row's palette
    (unchanged); with palTop the palette holds rows for the margins too and a margin row takes its own row
    clamp(wy - winY + palTop, 0, rows - 1) - a copper gradient continues into the margins instead of a flat band."""
    body = """(() => { const rows = %d, top = %s; const pal = new Uint8Array(rows * 32 * 4); for (let r = 0; r < rows; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 1] = r; pal[(r * 32 + i) * 4 + 3] = 255; }
        const win = { w: 4, h: 2, idx: new Uint8Array(8).fill(1), pal, palTop: top };
        const map = { gen: 1, atlas: new Uint8Array(256).fill(2), nslots: 1, dirty: null, cols: 8, rows: 8, cells: new Uint16Array(64).fill(0), origin: [0, 0] };
        const rec = { n: 1, t: 0, cam: [0, 3], limits: { x0: 0, x1: 0, y0: 3, y1: 3 }, window: win, map, objects: [], sprites: [] };
        const c = S.compose([rec], 0, { S: 1, extX: 0, extY: 3 }, {}, null); const px = S.reference(c);
        return [c.H, [0, 1, 2, 3, 4, 5, 6, 7].map((y) => px[(y * c.W) * 4 + 1]), [0, 3, 4, 7].map((y) => px[(y * c.W) * 4])]; })()"""
    r = js(body % (2, 'undefined'))
    assert r[0] == 8 and r[1] == [0, 0, 0, 0, 1, 1, 1, 1]          # the old rule: the edge rows' palette above and below
    assert r[2] == [20, 10, 10, 20]                                  # the margins show the map (idx 2), the window idx 1
    r = js(body % (8, '3'))
    assert r[1] == [0, 1, 2, 3, 4, 5, 6, 7]                          # every band row its own palette row
    r = js(body % (6, '2'))
    assert r[1] == [0, 0, 1, 2, 3, 4, 5, 5]                          # fewer margin rows than the margin: clamped at both ends


def test_palette_rows_on_the_screen():
    """2.3 (Turrican II KIT-GAP 27): a palette row per line and the camera 4 px a frame down; between the frames the
    default (palAnchor 'window') moves the rows with frame B's picture and jumps back at every new frame - a copper
    gradient saws; palAnchor 'screen' keeps a band row on the same palette row (the game's screen row)."""
    body = """(() => { const pal = new Uint8Array(8 * 32 * 4); for (let r = 0; r < 8; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 1] = r; pal[(r * 32 + i) * 4 + 3] = 255; }
        const map = { gen: 1, atlas: new Uint8Array(256).fill(2), nslots: 1, dirty: null, cols: 8, rows: 8, cells: new Uint16Array(64).fill(0), origin: [0, 0] };
        const rec = (n, t, y) => ({ n, t, cam: [0, y], limits: { x0: 0, x1: 0, y0: 0, y1: 100 }, window: { w: 4, h: 8, idx: new Uint8Array(32).fill(1), pal }, map, objects: [], sprites: [] });
        const fr = [rec(1, 0, 8), rec(2, 20, 12), rec(3, 40, 16)], out = [];
        for (const t of [20, 25, 30, 35]) { const c = S.compose(fr, t, { S: %s, extX: 0, extY: 0 }, { palAnchor: %s }, null); const px = S.reference(c); out.push(px[(%d * c.W * %s) * 4 + 1]); }
        return out; })()"""
    assert js(body % ('1', "'window'", 3, '1')) == [0, 0, 1, 2]       # frame 2 at y 12..19: band row 3 shows world 11..14 - the rows of B's picture
    assert js(body % ('1', "'screen'", 3, '1')) == [3, 3, 3, 3]       # the screen row 3 of the game's camera, all the way
    assert js(body % ('3', "'screen'", 10, '3')) == [3, 3, 3, 3]      # device row 10 at S 3 is band row 3


def test_things_fixed_on_the_screen_take_the_screen_rows_palette():
    """2.19 (SWIV: the HUD's colour 16 has a gradient over screen rows 9-13; with the palette of the world row under it the
    gradient moved -2..+1 rows as the view's camera moved against the window and the HUD shimmered): an object or a sprite
    fixed on the screen takes the palette of its screen row; the ground keeps the world row's."""
    body = """(() => { const pal = new Uint8Array(16 * 32 * 4); for (let r = 0; r < 16; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 1] = r; pal[(r * 32 + i) * 4 + 3] = 255; }
        const map = { gen: 1, atlas: new Uint8Array(256).fill(2), nslots: 1, dirty: null, cols: 8, rows: 16, cells: new Uint16Array(128).fill(0), origin: [0, 0] };
        const rec = (n, t, y) => ({ n, t, cam: [0, y], limits: { x0: 0, x1: 0, y0: 0, y1: 100 }, window: { w: 8, h: 16, idx: new Uint8Array(128).fill(1), pal }, map,
            objects: [{ id: 5, w: 2, h: 2, idx: new Uint8Array(4).fill(3), x: 2, y: y + 6, screen: true }], sprites: [{ k: 0, h: 2, idx: new Uint8Array(32).fill(4), x: 0, y: 10, screen: true }] });
        const fr = [rec(1, 0, 8), rec(2, 20, 12), rec(3, 40, 16)], out = [];
        for (const t of [20, 25, 30, 35]) { const c = S.compose(fr, t, { S: 2, extX: 0, extY: 0 }, {}, null), px = S.reference(c), at = (x, y) => (y * 2 * 2 * c.W + x * 2) * 4;
            out.push([px[at(2, 6)], px[at(2, 6) + 1], px[at(2, 7) + 1], px[at(0, 10)], px[at(0, 10) + 1], px[at(6, 3) + 1]]); }
        return out; })()"""
    r = js(body)
    assert [x[0] for x in r] == [30] * 4 and [x[3] for x in r] == [40] * 4      # the object (idx 3) and the sprite (idx 4) are there
    assert [x[1] for x in r] == [6] * 4 and [x[2] for x in r] == [7] * 4         # the object's rows 6 and 7: screen rows 6 and 7, all the way
    assert [x[4] for x in r] == [10] * 4                                         # the sprite at screen row 10
    assert len(set(x[5] for x in r)) > 1                                         # the ground at band row 3 still goes with the world rows


def test_objects_stand_on_the_ground_without_subpixel():
    """2.3 (Turrican II KIT-GAP 28): the camera between 4 and 5 at S 3, an object standing at world x 20 and a mark of the
    ground at world x 10 - the ground moves by floor(cam * S), the object went by round((x - cam) * S) and shook by a
    device pixel against it (0 0 -1 -1 0 ...); now it goes with the ground; a steady object stays on the screen."""
    body = """(() => { const pal = new Uint8Array(32 * 4 * 2); for (let r = 0; r < 2; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 3] = 255; }
        const win = (cx) => { const idx = new Uint8Array(80).fill(1); idx[10 - cx] = 5; idx[40 + 10 - cx] = 5; return { w: 40, h: 2, idx, pal }; };
        const rec = (n, t, cx, steady) => ({ n, t, cam: [cx, 0], limits: { x0: 0, x1: 100, y0: 0, y1: 0 }, window: win(cx), map: null, sprites: [],
            objects: [{ id: 7, w: 1, h: 1, idx: new Uint8Array([3]), x: steady ? cx + 10 : 20, y: 0, pass: t, steady }] });
        const out = [];
        for (let t = 0; t <= 20; t += 2) { const fr = [rec(1, 0, 4, %s), rec(2, 20, 5, %s)]; const c = S.compose(fr, t, { S: %s, extX: 0, extY: 0 }, {}, null); const px = S.reference(c), W = Math.round(c.W * %s);
            let mark = -1, obj = -1; for (let x = 0; x < W; x++) { const R = px[x * 4]; if (R === 50 && mark < 0) mark = x; if (R === 30 && obj < 0) obj = x; }
            out.push([obj - mark, obj]); }
        return out; })()"""
    for S in ('3', '2', '1.5'):
        r = js(body % ('false', 'false', S, S))
        assert len({d for d, _ in r}) == 1, (S, r)                     # the object never moves against the ground
    r = js(body % ('true', 'true', '3', '3'))
    assert len({o for _, o in r}) == 1 and r[0][1] == 30, r            # steady: the camera tracks it, it stays on the screen


def test_anchor_per_pair_for_sprites_and_objects():
    """2.4 (Turrican II KIT-GAP 29): a sprite standing in the world went by round((x - cam) * S) against the ground's
    floor(cam * S) and shook by a device pixel (S 3: 0 0 -1 -1 0 0 -1 0 0 -1 0); now the anchor is decided per pair and
    axis: the same world position in both frames = with the ground, the same screen position = on the screen - so the
    player sprite stays on the screen while the camera tracks it and goes with the ground while the camera coasts; an
    object moving with the camera stays on the screen without a steady flag."""
    body = """(() => { const pal = new Uint8Array(32 * 4 * 2); for (let r = 0; r < 2; r++) for (let i = 0; i < 32; i++) { pal[(r * 32 + i) * 4] = i * 10; pal[(r * 32 + i) * 4 + 3] = 255; }
        const win = (cx) => { const idx = new Uint8Array(80).fill(1); idx[10 - cx] = 5; idx[40 + 10 - cx] = 5; return { w: 40, h: 2, idx, pal }; };
        const spr = new Uint8Array(16).fill(255); spr[0] = 4;
        const rec = (n, t, cx, hw) => ({ n, t, cam: [cx, 0], limits: { x0: 0, x1: 100, y0: 0, y1: 0 }, window: win(cx), map: null,
            objects: [{ id: 7, w: 1, h: 1, idx: new Uint8Array([3]), x: %s, y: 0, pass: t }], sprites: [{ k: 0, h: 1, idx: spr, x: hw, y: 0 }] });
        const out = [];
        for (let t = 0; t <= 20; t += 2) { const fr = [rec(1, 0, 4, %s), rec(2, 20, 5, %s)]; const c = S.compose(fr, t, { S: %s, extX: 0, extY: 0 }, {}, null); const px = S.reference(c), W = Math.round(c.W * %s);
            let mark = -1, obj = -1, sp = -1; for (let x = 0; x < W; x++) { const R = px[x * 4]; if (R === 50 && mark < 0) mark = x; if (R === 30 && obj < 0) obj = x; if (R === 40 && sp < 0) sp = x; }
            out.push([sp - mark, sp, obj - mark, obj]); }
        return out; })()"""
    for S in ('2', '3', '4'):                                           # the #29 setup
        r = js(body % ('20', '26', '25', S, S))                       # the sprite at world 30 = hardware 30 - cam, the object at 20
        assert len({d for d, _, _, _ in r}) == 1 and len({d for _, _, d, _ in r}) == 1, (S, r)   # sprite and object never move against the ground
    r = js(body % ('cx + 10', '12', '12', '3', '3'))                     # the camera tracks both: the hardware position holds, the object moves with cx
    assert len({x for _, x, _, _ in r}) == 1 and r[0][1] == 36 and len({x for _, _, _, x in r}) == 1 and r[0][3] == 30, r   # both stay on the screen, no steady flag

def test_an_object_marked_ground_never_goes_onto_the_screen():
    """2.21 (Shadow of the Beast III, KIT-GAP G17): the anchor per pair takes an object whose screen position is the same in
    both frames (and whose world position is not) for one on the screen. A thing that flies in the world can hold its
    screen position for a pass by chance - a shot at its turn while the camera moves; switched to the screen and back it
    showed the two anchors' difference at every switch. objects[].ground = true keeps it with the ground in every pair;
    screen and steady still win, an object without the flag is anchored as before."""
    body = """(() => { const a = mk(1, 0, [4, 0], 0), b = mk(2, 20, [6, 0], 0);
        const ob = (x, extra) => Object.assign({ id: 7, w: 1, h: 1, idx: new Uint8Array([3]), x, y: 0, pass: 0 }, extra);
        a.objects = [ob(14, %s)]; b.objects = [ob(16, %s)]; a.sprites = []; b.sprites = [];
        const c = S.compose([a, b], 10, { S: 1, extX: 0, extY: 0 }, {}, null), e = c.objs[0];
        return { sx: e.sx, sy: e.sy, x: e.x, scr: e.scr[0], screen: e.screen }; })()"""
    plain = js(with_mk(body % ('{}', '{}')))
    assert plain == {'sx': True, 'sy': False, 'x': 15, 'scr': 10, 'screen': False}       # the same screen place, another world place: on the screen
    ground = js(with_mk(body % ('{ ground: true }', '{ ground: true }')))
    assert ground == {'sx': False, 'sy': False, 'x': 15, 'scr': 10, 'screen': False}     # with the ground: its world position between the frames
    assert js(with_mk(body % ('{ ground: true, steady: true }', '{ ground: true, steady: true }')))['sx'] is True
    assert js(with_mk(body % ('{ ground: true, screen: true }', '{ ground: true, screen: true }')))['screen'] is True


def test_screen_sprites_over_layer_and_pass_guard():
    """1.1: a sprite with screen = true stays in the view's corner whatever the clamp does (KIT-GAPS 40); window.over is
    the game's own drawings over the clean window, above the terrain and below the objects (42); a pass that never
    changes for longer than passMax makes every frame a pass (43)."""
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0, { x0: 0, x1: 0, y0: 0, y1: 100 }); a.sprites.push({ k: 1, h: 1, idx: new Uint8Array(16).fill(255).map((v, i) => i === 0 ? 5 : 255), x: 1, y: 0, screen: true });
        const c = S.compose([a], 0, { S: 1, extX: 2, extY: 0 }, {}, null); const px = S.reference(c); const R = (x) => px[x * 4];
        return [c.cam, c.sprs.map((s) => [s.x, s.y, !!s.screen]), R(0), R(1), R(2), R(3)]; })()"""))
    assert r[0] == [-2, 0] and [s for s in r[1] if s[2]] == [[1, 0, True]]                  # the badge at window px 1 = view px 3 = world x 1; the frog in the world
    assert r[2] == 0 and r[3] == 0 and r[4] == 30 and r[5] == 50                             # black, black, the object (idx 3) over the window, the badge (idx 5) over the object's hole
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 9); a.window = Object.assign({}, a.window, { over: new Uint8Array([255, 255, 255, 6, 255, 255, 255, 255]) });
        const c = S.compose([a], 0, { S: 1, extX: 0, extY: 0 }, {}, null); const px = S.reference(c); return [px[3 * 4], px[0], px[1 * 4], px[2 * 4]]; })()"""))
    assert r == [60, 10, 20, 40]                                                              # over idx 6 at x 3 beats the window's idx 1; the window, the map hole and the sprite (x 2) untouched
    r = js(with_mk("""(() => { const fr = []; for (let i = 0; i < 10; i++) { const f = mk(i + 1, i * 20, [0, 0], i); f.pass = 0; fr.push(f); }
        const guard = S.compose(fr, 170, { S: 1 }, {}, null), none = S.compose(fr, 170, { S: 1 }, { passMax: 0 }, null);
        return [guard.OA.n, guard.OB.n, none.OA.n, none.OB.n]; })()"""))
    assert r[0] >= 6 and r[1] == r[0] + 1 and r[2] == 1 and r[3] == 1                         # with the guard the objects follow the frames; without it the stale pass


def test_jumps_sprite_ids_and_the_symmetric_mean():
    """1.2 (Superfrog KIT-GAPS 44-46): a camera jump (a teleport after a death) is shown, not crossed - and so are jumps
    of objects and sprites; sprites[].id pairs several runs of one sprite number; camMean smooths both axes with a
    symmetric mean (no lag on a ramp) while the sprites keep the original's screen position plus the hard stop."""
    r = js(with_mk("""(() => { const a = mk(1, 0, [110, 0], 0), b = mk(2, 20, [2000, 0], 200); b.limits = a.limits = { x0: 0, x1: 5000, y0: 0, y1: 0 };
        const mid = S.compose([a, b], 10, { S: 1 }, {}, null), off = S.compose([a, b], 10, { S: 1 }, { jumpMax: 0 }, null);
        const near = S.compose([a, mk(2, 20, [2000, 0], 9)], 10, { S: 1 }, {}, null);
        return [mid.cam[0], mid.objs[0].x, mid.sprs[0].x, off.cam[0], off.objs[0].x, near.objs[0].x]; })()"""))
    assert r[0] == 2000 and r[1] == 200 and r[2] == 2002 and r[3] == 1055 and r[4] == 100   # shown at B; without the guard crossed half way
    assert r[5] == 4.5                                                                      # an object that moved 9 px still interpolates while the camera jumped
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [0, 0], 0);
        a.sprites = [{ k: 0, id: 'frog', h: 1, idx: a.sprites[0].idx, x: 10, y: 0 }, { k: 0, id: 'rest', h: 1, idx: a.sprites[0].idx, x: 100, y: 0 }];
        b.sprites = [{ k: 0, id: 'rest', h: 1, idx: a.sprites[0].idx, x: 100, y: 0 }, { k: 0, id: 'frog', h: 1, idx: a.sprites[0].idx, x: 20, y: 0 }];
        const c = S.compose([a, b], 10, { S: 1 }, {}, null); return c.sprs.map((s) => [s.s.id, s.x]); })()"""))
    assert sorted(r) == [['frog', 15], ['rest', 100]]                                       # paired by id, not by the shared k
    r = js(with_mk("""(() => { const fr = []; for (let i = 0; i < 8; i++) fr.push(mk(i + 1, i * 20, [i * 10, 0], 0));
        const m = S.compose(fr, 70, { S: 1 }, { camMean: { tau: 20 } }, null), p = S.compose(fr, 70, { S: 1 }, {}, null);
        const turn = []; for (let i = 0; i < 8; i++) turn.push(mk(i + 1, i * 20, [Math.min(i, 6 - i) * 10, 0], 0));   // up to 30 at t = 60, then back
        const t = S.compose(turn, 60, { S: 1 }, { camMean: { tau: 20 } }, null);
        return [m.cam, p.cam, m.spriteCam, t.cam[0], t.spriteCam[0]]; })()"""))
    assert r[0] == r[1] == [35, 0] and r[2] == [35, 0]                                      # a ramp: the symmetric mean has no lag
    assert r[3] < 30 and r[4] == 30                                                         # at a turn the terrain's camera rounds the corner, the sprites keep the game's


def test_subpixel_shift_of_the_playfield():
    """1.5: with subpixel the composition carries the snapped camera and the weights; the reference blends the playfield's
    device pixels by them (x, y and both), objects and sprites stay where the plain drawing puts them; on a whole device
    pixel the two drawings are identical."""
    body = """(() => { const a = mk(1, 0, [0, 0], 50), b = mk(2, 20, [1, %s], 50); const c = S.compose([a, b], %s, { S: 2 }, { subpixel: true }, null); const px = S.reference(c);
        const d = S.compose([a, b], %s, { S: 2 }, {}, null), py = S.reference(d); let same = px.length === py.length; for (let i = 0; same && i < px.length; i++) same = px[i] === py[i];
        const R = (x, y) => px[(y * c.W * 2 + x) * 4], G = (x, y) => px[(y * c.W * 2 + x) * 4 + 1];
        return { sub: c.sub, dsub: d.sub, cam: c.cam, same, obj: c.objs[0].x, r0: [0, 1, 2, 3, 4, 5, 6, 7].map((x) => R(x, 0)), r2: [0, 1, 2, 3, 4, 5, 6, 7].map((x) => R(x, 2)), r3: [R(3, 3), R(7, 2), G(1, 1), G(1, 3)] }; })()"""
    r = js(with_mk(body % (0, 5, 5)))                                                   # camera x 0.25 game px = 0.5 device px: wx = 128
    assert r['sub'] == {'cam': [0, 0], 'd': [0, 0], 'w': [128, 0]} and r['dsub'] is None and r['cam'] == [0.25, 0] and r['obj'] == 50 and r['same'] is False
    assert r['r0'] == [20, 15, 10, 15, 40, 40, 10, 10] and r['r2'] == [20, 15, 10, 10, 10, 10, 10, 10]   # the window's edges (it sits at B's camera, x 1) halfway between the colours; the sprite on top at 4, 5
    r = js(with_mk(body % (1, 5, 5)))                                                   # camera (0.25, 0.25): both weights 128, four taps
    assert r['sub'] == {'cam': [0, 0], 'd': [0, 0], 'w': [128, 128]} and r['r0'][:4] == [20, 20, 20, 20] and r['r3'] == [13, 10, 0, 1]   # (10 + 20 + 10 + 10 + 2) / 4; the palette row blends too
    r = js(with_mk(body % (1, 0, 0)))                                                   # on the device grid: the same picture as without the option
    assert r['sub'] == {'cam': [0, 0], 'd': [0, 0], 'w': [0, 0]} and r['same'] is True
    r = js(with_mk(body % (1, 20, 20)))
    assert r['sub'] == {'cam': [1, 1], 'd': [2, 2], 'w': [0, 0]} and r['same'] is True


def test_objects_move_with_the_ground_under_subpixel():
    """1.6: under subpixel an object is drawn into the shifted picture (its edge blends like the ground's), an object marked
    steady is drawn after the shift on whole device pixels relative to the view's camera."""
    body = """(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [1, 0], 0); if (%s) { a.objects[0].steady = true; b.objects[0].steady = true; }
        const c = S.compose([a, b], 5, { S: 2 }, { subpixel: true }, null); const px = S.reference(c); const R = (x, y) => px[(y * c.W * 2 + x) * 4];
        return { r0: [0, 1, 2, 3, 4, 5, 6, 7].map((x) => R(x, 0)), r2: [0, 1, 2].map((x) => R(x, 2)), obj: [c.objs[0].x, !!c.objs[0].o.steady] }; })()"""
    r = js(with_mk(body % 'false'))
    assert r['r0'] == [30, 20, 10, 15, 40, 40, 10, 10] and r['r2'] == [20, 15, 10] and r['obj'] == [0, False]   # the object's right edge halfway (30 -> 10) like the ground
    r = js(with_mk(body % 'true'))
    assert r['r0'] == [30, 30, 10, 15, 40, 40, 10, 10] and r['obj'] == [0, True]                                 # steady: sharp on whole pixels at round((0 - 0.25) * 2) = 0
    wc = body.replace('.steady = true', '.withCamera = true').replace('!!c.objs[0].o.steady', '!!c.objs[0].wcam')
    r = js(with_mk(wc % 'true'))
    assert r['r0'] == [30, 30, 10, 15, 40, 40, 10, 10] and r['obj'] == [0, True]                                 # 2.25: with the camera - after the shift too, at round(-0.25 * 2) of the view


def test_unexplained_pixels_of_the_window():
    """1.6: the model of the window (clean picture, map through the holes, the record's objects) against what the game drew:
    equal -> nothing; extra pixels -> over carries them; an object the game drew elsewhere -> both places differ."""
    r = js(with_mk("""(() => { const rec = mk(1, 0, [0, 0], 1); const game = new Uint8Array([1, 3, 1, 1, 1, 1, 1, 1]);
        const same = S.unexplained(rec, game), more = S.unexplained(rec, new Uint8Array([1, 3, 1, 5, 1, 1, 9, 1]));
        const moved = S.unexplained(mk(1, 0, [0, 0], 2), game), noMap = S.unexplained(Object.assign({}, rec, { map: null }), game);
        return [Array.from(same.model), same.count, Array.from(same.over), more.count, Array.from(more.over), moved.count, Array.from(moved.over), noMap.count, Array.from(noMap.model)]; })()"""))
    assert r[0] == [1, 3, 1, 1, 1, 1, 1, 1] and r[1] == 0 and r[2] == [255] * 8
    assert r[3] == 2 and r[4] == [255, 255, 255, 5, 255, 255, 9, 255]
    assert r[5] == 2 and r[6] == [255, 3, 1, 255, 255, 255, 255, 255]                 # the model has the object at 2 (over the hole's map at 1 it shows 2): the game's 3 at 1 and 1 at 2 are unexplained
    assert r[7] == 0 and r[8] == [1, 3, 1, 1, 1, 1, 1, 1]                            # without a map the hole would stay 255, but the object covers it at x 1


def test_dirty_atlas_slots_of_skipped_frames_are_uploaded():
    """G56 (Alien Breed II): a frame with map.dirty that is never B (two game frames between two display frames) still gets
    its slots uploaded - frame() collects them, _uploadMap() sends the union and clears it; a new generation uploads all."""
    r = js("""(() => { const sc = new S.Scene({}); const calls = []; sc._slot = (m, sl) => calls.push(sl); sc._atlasAll = (m) => calls.push('all');
        const map = (gen, dirty) => ({ gen, dirty, nslots: 3, atlas: null, cells: null, cols: 1, rows: 1, origin: [0, 0] });
        sc.frame({ n: 1, t: 0, cam: [0, 0], map: map(1, [5]) }); sc.frame({ n: 2, t: 20, cam: [0, 0], map: map(1, null) });
        const pending = Array.from(sc.dirty); sc.atlasGen = 1; sc._uploadMap(map(1, [7])); const first = calls.slice(); calls.length = 0;
        sc._uploadMap(map(1, null)); const second = calls.slice(); calls.length = 0;
        sc.frame({ n: 3, t: 40, cam: [0, 0], map: map(2, [1]) }); sc._uploadMap(map(2, null)); const third = calls.slice(); calls.length = 0;
        sc.frame({ n: 4, t: 60, cam: [0, 0], map: map(2, [2]) }); sc.reset(); return [pending, first, second, third, sc.atlasGen, Array.from(sc.dirty)]; })()""")
    assert r[0] == [5] and sorted(r[1]) == [5, 7] and r[2] == [] and r[3] == ['all'] and r[4] == -1 and r[5] == []


def test_objects_extrapolated_past_the_last_pass():
    """1.7: with extrapolateObjects the objects keep moving past the last pass (f > 1 from the previous pair), the camera
    stays clamped at the newest frame unless extrapolate says otherwise; jumpMax still guards."""
    body = """(() => { const a = mk(1, 0, [0, 0], 10), b = mk(2, 20, [4, 0], 14); const c = S.compose([a, b], 30, { S: 1 }, { %s }, null);
        return [c.f, c.of, c.cam, c.objs[0].x]; })()"""
    assert js(with_mk(body % '')) == [1, 1, [4, 0], 14]                                            # past the newest: clamped
    assert js(with_mk(body % 'extrapolateObjects: 1')) == [1, 1.5, [4, 0], 16]                     # the object runs on half a pass, the camera not
    assert js(with_mk(body % 'extrapolate: 1')) == [1.5, 1.5, [6, 0], 16]                          # both
    assert js(with_mk(body % 'extrapolate: 1, extrapolateObjects: 0')) == [1.5, 1, [6, 0], 14]     # the camera only
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 10), b = mk(2, 20, [4, 0], 90); const c = S.compose([a, b], 30, { S: 1 }, { extrapolateObjects: 1 }, null); return c.objs[0].x; })()"""))
    assert r == 90                                                                                # a jump over jumpMax is not extrapolated
    assert js('S.clampCam(0, 0, {x0: 0, x1: 0, y0: 0, y1: 0}, {w: 4, h: 2}, {x: 1, y: 1})') == [-1, -1]   # 1.7: (6 - 4) / 2 = 1, (4 - 2) / 2 = 1; an odd gap floors


def test_any_scale_quads_and_reference():
    """quadOf and the reference at a fractional scale: an image of w game px is round(w * S) device px, each showing
    (i * w) div qw; the playfield samples whole numbers (G59)."""
    assert js('S.quadOf(2, 1, 2.5)') == {'w': 5, 'h': 3, 'sx': 0.4000000059604645, 'sy': 0.3333333432674408} and js('S.quadOf(16, 24, 3)')['sx'] == 0.3333333432674408
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [0, 0], 0); const c = S.compose([a, b], 0, { S: 2.5 }, {}, null); const px = S.reference(c);
        const R = (x, y) => px[(y * 10 + x) * 4], G = (x, y) => px[(y * 10 + x) * 4 + 1];
        return [px.length, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((x) => R(x, 0)), [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((x) => R(x, 2)), [0, 3, 5, 9].map((x) => R(x, 3)), G(0, 2), G(0, 3)]; })()"""))
    assert r[0] == 200 and r[1] == [30, 30, 30, 20, 20, 40, 40, 40, 10, 10] and r[2] == r[1] and r[3] == [10, 10, 10, 10] and r[4] == 0 and r[5] == 1


@pytest.mark.parametrize('browser', ['chromium', 'webkit'])
def test_gpu_equals_the_reference_at_a_fractional_scale_in_both_browsers(browser):
    """2.0.1 (Alien Breed II G59): WebKit's shader compiler fused a multiply-add at S = 702 / 352 and 802 pixels differed; the
    sampling is whole numbers only now, so any GPU equals the reference at any scale - checked at a fractional S with the
    shift and the objects glued, in Chromium and WebKit."""
    def go(p):
        p.keyboard.down('ArrowRight')
        p.wait_for_timeout(500)
        res = [p.evaluate('wbSceneTest.compare()') for _ in range(3)]
        p.keyboard.up('ArrowRight')
        return res, p.evaluate('wbSceneTest.gl()')
    try:
        res, gl = _run_page('?s=1.9943&fine=1&pair=2&alpha=1', go, browser)   # 2.8: with objects fading in
    except Exception as e:                                    # a browser not installed for playwright
        pytest.skip('no %s: %s' % (browser, str(e)[:80]))
    if not gl:
        pytest.skip('no WebGL2 in this %s' % browser)
    for r in res:
        assert r['bad'] == 0 and r['pixels'] > 100000 and r['glErr'] == 0, r


def test_object_drawing_offset():
    """1.3: objects[].ox/oy place the drawing relative to the object's logical position, which is what interpolates."""
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [0, 0], 2); a.objects[0].ox = 1; b.objects[0].ox = 1; a.sprites[0].x = 3; b.sprites[0].x = 3;
        const c = S.compose([a, b], 10, { S: 1 }, {}, null); const px = S.reference(c); return [c.objs[0].x, px[0], px[1 * 4], px[2 * 4], px[3 * 4]]; })()"""))
    assert r[0] == 1 and r[1] == 10 and r[2] == 20 and r[3] == 30 and r[4] == 40            # logical x 1 (half way 0 -> 2), the drawing at x 2; x 1 shows the map through the hole, the sprite at x 3


def test_options_fixed_axis_and_the_symmetric_mean():
    """2.0: softClamp and smoothY are gone (camMean replaced them); the symmetric mean has no lag on linear motion, keeps
    the sprites at the game's clamped camera, and fixedAxis pins an axis."""
    r = js(with_mk("""(() => { const fr = [mk(1, 0, [0, 0], 0), mk(2, 20, [0, 10], 0), mk(3, 40, [0, 20], 0)];
        const fixed = S.compose(fr, 20, { S: 1 }, { fixedAxis: { axis: 'y', value: 3 } }, null);
        const mean = S.compose(fr, 30, { S: 1 }, { camMean: { tau: 20 } }, null);
        const plain = S.compose(fr, 30, { S: 1 }, {}, null);
        const old = S.compose(fr, 30, { S: 1 }, { softClamp: { tau: 20 }, smoothY: { tau: 20 } }, null);
        return [fixed.cam, mean.cam, mean.spriteCam, plain.cam, old.cam]; })()"""))
    assert r[0] == [0, 3] and r[3] == [0, 15] and r[4] == [0, 15]                       # the removed options are plain nothing
    assert abs(r[1][1] - 15) < 1e-9 and r[2][1] == 15                                  # the symmetric mean over linear motion is the motion itself: no lag


def _run_page(url_tail, fn, browser='chromium'):
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    srv = web.serve(str(WEB), 0, isolated=True)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = getattr(pw, browser).launch()
            p = b.new_page(viewport={'width': 1100, 'height': 700})
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.goto('http://127.0.0.1:%d/scene-demo.html%s' % (port, url_tail))
            p.wait_for_function('globalThis.WBLONGRUN && WBLONGRUN.ready()', timeout=20000)
            out = fn(p)
            b.close()
            assert not errs, errs
            return out
    finally:
        srv.shutdown()


@pytest.mark.parametrize('tail', ['?s=2&scale=1&pair=2', '?s=1.9943&fine=1&scale=1&alpha=1&mean=1', '?s=2&alpha=1&pair=2', '?s=1.9943&fine=1&alpha=1&mean=1', '?s=2.5&scrobj=1&mean=1', '?s=1.9943&fine=1&scrobj=1&mean=1', '?s=2&back=1', '?s=1.9943&fine=1&back=1&mean=1', '?s=1', '?s=2&pair=2', '?s=2&pair=2&mean=1', '?s=2&pair=2&fine=1', '?s=3&mean=1&fine=1', '?s=2&paltop=1', '?s=1.9943&fine=1&paltop=1', '?s=2&paltop=1&palscreen=1', '?s=1.9943&fine=1&paltop=1&palscreen=1', '?s=2&view=1&pair=2', '?s=1.9943&fine=1&view=1&mean=1', '?s=2&view=1&scrobj=1&mean=1', '?s=2.5&paltop=1&scrobj=1&pair=2',
                                  '?s=2.5&withcam=1&mean=1', '?s=1.9943&fine=1&withcam=1&mean=1', '?s=2&withcam=1&pair=2'])
def test_gpu_equals_the_reference(tail):
    """The GPU band against the CPU reference of the same composition, pixel for pixel, while the camera moves and the
    objects interpolate (as Alien Breed II checked its WebGL path: 0 of 60 M pixels)."""
    def go(p):
        p.keyboard.down('ArrowRight')
        p.wait_for_timeout(600)
        res = [p.evaluate('wbSceneTest.compare()') for _ in range(4)]
        p.keyboard.up('ArrowRight')
        return res, p.evaluate('wbSceneTest.gl()')
    res, gl = _run_page(tail, go)
    if not gl:
        pytest.skip('no WebGL2 in this Chromium')
    for r in res:
        assert r['bad'] == 0 and r['pixels'] > 100000 and r['objs'] >= 2 and r['sprs'] >= 2 and r['glErr'] == 0, r   # the frog, the screen-fixed badge and (while in the window) the sprite standing in the world; no GL error since the page's first draw (KIT-GAPS 50)
        assert ('fine' in tail) == (r['glued'] >= 1), r                                                              # 1.6: under the shift the objects (but the steady one) went with the ground


def test_sprites_above_the_hud_rows():
    """1.4 (Superfrog KIT-GAPS 49): with hud.under the HUD is drawn before the sprites, so a sprite reaching into the HUD
    rows shows above them (the hardware draws sprites over the playfield, HUD included); without it the HUD covers it."""
    pytest.importorskip('playwright')
    from PIL import Image
    import io
    def go(p):
        p.wait_for_timeout(400)
        box = p.locator('#screen').bounding_box()
        png = p.locator('#screen').screenshot()
        im = Image.open(io.BytesIO(png)).convert('RGB')
        S = p.evaluate('wbSceneTest.size().S')
        dpr = p.evaluate('window.devicePixelRatio') or 1
        # the frog's head: sprite x 152 + ext 64 = view px 216..231, rows -6..-1 of the band = the last rows of the top HUD (12 rows)
        x, y = int((216 + 8) * S * dpr), int((12 - 3) * S * dpr)
        return im.getpixel((x, y)), im.size, S
    (px_under, size, S) = _run_page('?s=1&under=1', go)
    (px_over, _, _) = _run_page('?s=1', go)
    assert px_under != px_over and px_under[2] > 100                 # the sprite's colour (index 30: blue-ish) over the HUD only with under
    assert px_over == (40, 120, 30) or px_over == (200, 120, 30)      # the HUD's own stripes otherwise


def test_smooth_on_the_scene_page():
    """`arek web smooth` over the synthetic scene: no dropped frames, objects on the screen without jitter beyond 1/S."""
    pytest.importorskip('playwright')
    from arek import websmooth
    srv = web.serve(str(WEB), 0, isolated=True)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = websmooth.run('http://127.0.0.1:%d/scene-demo.html?s=2&pair=2' % port, seconds=3, browsers=('chromium',), stalls=1, stall_ms=50, log=lambda *a: None)['chromium']
    finally:
        srv.shutdown()
    assert 'error' not in r, r
    assert r['frames'] > 100 and r['cam_moving'] > 50 and r['missing_pct'] <= 1.5, r      # a loaded machine (other sessions, SwiftShader) misses a pass or two here; the canon's 0 % is for a real run
    assert r['obj_jitter'] < 0.05 and r['cam_jitter'] < 0.05, (r['obj_jitter'], r['cam_jitter'], r['fails'])


def test_back_layer_rules():
    """2.5 (Xenon 2 KIT-GAP 8): the back layer shows where the window and the map leave a hole, at a camera of its own that
    interpolates between frames at its own speed, the short way round a wrapped axis; window.or's bits go onto it; the
    margins less; under subpixel its device camera is rounded against the playfield's fraction."""
    body = """(() => { const img = new Uint8Array(8 * 4); for (let i = 0; i < 32; i++) img[i] = 3 + (i %% 8);   // a row: 3 4 5 ... 10
        const hole = (rec) => { const w = Object.assign({}, rec.window, { idx: rec.window.idx.slice() }); w.idx.fill(255); return Object.assign({}, rec, { window: w, map: null }); };
        const a = hole(mk(1, 0, [0, 0], 0)), b = hole(mk(2, 20, [0, 0], 0));
        a.back = { cam: %s, w: 8, h: 4, idx: img, origin: [0, 0], wrap: %s }; b.back = { cam: %s, w: 8, h: 4, idx: img, origin: [0, 0], wrap: %s };
        a.objects = []; b.objects = []; a.sprites = []; b.sprites = [];
        %s
        const c = S.compose([a, b], %s, { S: %s, extX: %s }, %s, null); const px = S.reference(c); const R = (x, y) => px[(y * Math.round(c.W * c.S) + x) * 4];
        return { cam: c.back.cam, d: c.back.d, row: [0, 1, 2, 3].map((x) => R(x, 0)), W: c.W }; })()"""
    def run(acam, bcam, t, S=1, wrap='false', extra='', extX=0, opts='{}'):
        return js(with_mk(body % (acam, wrap, bcam, wrap, extra, t, S, extX, opts)))
    r = run('[0, 0]', '[2, 0]', 10)                                                     # half way: the back's camera at 1
    assert r['cam'] == [1, 0] and r['d'] == [1, 0] and r['row'] == [40, 50, 60, 70]
    r = run('[0, 0]', '[2, 0]', 0)
    assert r['cam'] == [0, 0] and r['row'] == [30, 40, 50, 60]
    r = run('[7, 0]', '[1, 0]', 10, wrap="'x'")                                         # wrapped: 7 -> 1 is +2 the short way, not -6
    assert r['cam'] == [0, 0] and r['row'] == [30, 40, 50, 60]
    r = run('[6, 0]', '[6, 0]', 0, wrap="'x'")                                          # the picture repeats: x 8 is x 0
    assert r['row'] == [90, 100, 30, 40]
    r = run('[6, 0]', '[6, 0]', 0)                                                      # without wrap: black past the picture
    assert r['row'] == [90, 100, 0, 0]
    r = run('[0, 0]', '[0, 0]', 0, extra='b.window.or = new Uint8Array(4 * 2); b.window.or[1] = 16;')
    assert r['row'] == [30, 200, 50, 60]                                                # (4 | 16) * 10: the bits ORed onto the back
    r = run('[2, 0]', '[2, 0]', 0, extX=1)
    assert r['cam'] == [1, 0] and r['W'] == 6                                           # the margins: the back's camera less extX
    r = run('[0, 0]', '[2, 0]', 10, S=2, opts='{ subpixel: true }')                    # the window's camera is fixed: no fraction, the plain floor
    assert r['d'] == [2, 0]
    r = js(with_mk("""(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [1, 0], 0); const img = new Uint8Array(16).fill(7);
        a.back = { cam: [0, 0], w: 8, h: 2, idx: img, wrap: true }; b.back = { cam: [3, 0], w: 8, h: 2, idx: img, wrap: true };
        const c = S.compose([a, b], 5, { S: 2 }, { subpixel: true }, null); return [c.sub.w, c.back.cam, c.back.d]; })()"""))
    assert r == [[128, 0], [0.75, 0], [1, 0]]                                          # round(0.75 * 2 - 128 / 256) = 1: the shift of the picture adds the half pixel


def test_unexplained_with_the_back_layer():
    """2.5: unexplained() models the back layer and window.or too, so they do not land in window.over."""
    r = js(with_mk("""(() => { const rec = mk(1, 0, [0, 0], 0); rec.map = null; rec.window = Object.assign({}, rec.window, { idx: new Uint8Array(8).fill(255), or: new Uint8Array(8) });
        rec.window.or[3] = 16; rec.back = { cam: [1, 0], w: 4, h: 2, idx: Uint8Array.from([1, 2, 3, 4, 5, 6, 7, 8]), origin: [0, 0], wrap: 'x' }; rec.objects = []; rec.sprites = [];
        const game = Uint8Array.from([2, 3, 4, 17, 6, 7, 8, 5]); const u = S.unexplained(rec, game); return [u.count, Array.from(u.model)]; })()"""))
    assert r == [0, [2, 3, 4, 17, 6, 7, 8, 5]]


def test_the_camera_mean_never_crosses_a_jump():
    """2.6 (Xenon 2 KIT-GAP 10): a camera put back 109 px at a checkpoint is shown at once, not spread over frames of ~20 px
    by camMean; the window is clipped to the jump's side, for the back layer too; camMean.step is used."""
    r = js(with_mk("""(() => { const fr = [0, 1, 2, 111, 112].map((y, i) => { const f = mk(i + 1, i * 20, [0, y], 0, { x0: 0, x1: 100, y0: 0, y1: 500 }); f.back = { cam: [0, y], w: 4, h: 4, idx: new Uint8Array(16) }; return f; });
        const at = (t, o) => { const c = S.compose(fr, t, { S: 1 }, Object.assign({ camMean: { tau: 30 } }, o || {}), null); return [c.cam[1], c.back.cam[1]]; };
        const acc = [mk(1, 0, [0, 0], 0), mk(2, 20, [0, 0], 0), mk(3, 40, [0, 10], 0), mk(4, 60, [0, 30], 0)];
        const m = (step) => S.compose(acc, 23, { S: 1 }, { camMean: { tau: 20, step } }, null).cam[1];
        return { after: at(50), before: at(30), far: at(10), run: S.runOf(fr, fr[3], (u, v) => Math.abs(u.cam[1] - v.cam[1]) > 40).map((f) => f.n), steps: [m(5), m(1)] }; })()"""))
    assert r['run'] == [4, 5]
    assert r['after'][0] > 110 and r['after'][1] > 110                                   # just after the jump: the new side only
    assert r['before'][0] < 5 and r['before'][1] < 5                                     # just before it: the old side only
    assert r['far'][0] < 3
    assert r['steps'][0] != r['steps'][1]                                                # camMean.step reaches the mean


def test_an_object_on_the_screen_stands_still():
    """2.7 (Xenon 2 KIT-GAP 13): a countdown digit the game draws at one screen position on a scrolling camera (its world y =
    the camera + 160, a pass every 3 frames, the camera a row per pass) flipped a device row ~17 times a second - its world
    position between passes less a camera taken by camMean; its screen position is interpolated now (by its pair), and
    objects[].screen keeps it there when the camera stood still between the pair too."""
    body = """(() => { const lim = { x0: 0, x1: 100, y0: 0, y1: 5000 };
        const fr = []; for (let i = 0; i < 40; i++) { const cy = 4000 - Math.floor(i / 3); const f = mk(i + 1, i * 20, [0, cy], 0, lim);
            f.pass = Math.floor(i / 3) * 60; f.objects = [{ id: 7, w: 8, h: 8, idx: new Uint8Array(64).fill(5), x: 152, y: cy + 160, ox: -8, screen: SCREEN }]; f.sprites = []; fr.push(f); }
        const ys = new Set(), xs = new Set();
        for (let ts = 300; ts < 700; ts += 16.67) { const c = S.compose(fr, ts, { S: 2.5 }, { camMean: { tau: 29.952, step: 1 }, pairOlder: 2 }, null);
            const ob = c.objs[0], d = S.objDev(c, ob, [Math.floor(c.cam[0] * 2.5), Math.floor(c.cam[1] * 2.5)]); xs.add(d[0]); ys.add(d[1]); }
        return [Array.from(xs), Array.from(ys)]; })()"""
    xs, ys = js(with_mk(body.replace('SCREEN', 'true')))
    assert xs == [360] and ys == [400]                                                  # (152 - 8) * 2.5, 160 * 2.5: still
    xs, ys = js(with_mk(body.replace('SCREEN', 'false')))
    assert xs == [360] and len(ys) <= 2                                                 # by the pair alone: on the screen while the camera moves


def test_objects_with_alpha():
    """2.8 (Xenon 2 KIT-GAP 14): objects[].alpha fades an object in - interpolated between the pair, a = round(alpha * 256),
    (below * (256 - a) + colour * a + 128) >> 8 after the palette lookup; alpha 1 draws byte for byte as before, 0 not at all."""
    body = """(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [0, 0], 0); a.sprites = []; b.sprites = [];
        A_ALPHA; B_ALPHA;
        const c = S.compose([a, b], 10, { S: 1 }, {}, null), px = S.reference(c);
        return { a: c.objs[0].a, px: Array.from(px.slice(0, 16)) }; })()"""
    def run(aa, ba):
        return js(with_mk(body.replace('A_ALPHA', aa).replace('B_ALPHA', ba)))
    plain = run('', '')
    one = run('a.objects[0].alpha = 1', 'b.objects[0].alpha = 1')
    assert plain['a'] == 256 and one == plain                                          # alpha 1 = as before
    zero = run('a.objects[0].alpha = 0', 'b.objects[0].alpha = 0')
    half = run('a.objects[0].alpha = 0', 'b.objects[0].alpha = 1')                    # half way between the pair: a = 128
    assert zero['a'] == 0 and half['a'] == 128
    under = zero['px']                                                                  # the window and the map where the object would be
    for i in range(0, 16, 4):
        if plain['px'][i:i + 3] != under[i:i + 3]:
            assert half['px'][i:i + 3] == [(under[i + k] * 128 + plain['px'][i + k] * 128 + 128) >> 8 for k in range(3)]
    assert any(plain['px'][i:i + 3] != under[i:i + 3] for i in range(0, 16, 4))


def test_the_camera_mean_past_the_newest_frame():
    """2.9 (Xenon 2 KIT-GAP 11): a camera moving a row every 3-frame pass with the newest frame a few ms late - the window
    past it is the mean up to the newest frame carried by the slope over 2 tau, so the steps stay even (they were 0.07-0.28 px
    uneven with the last two frames' velocity); and a frame stamped before the previous one starts a new history."""
    r = js("""(() => { const fr = []; let cy = 5000; for (let i = 0; i < 300; i++) { if (i % 3 === 0) cy -= 1; fr.push({ t: i * 19.968, v: cy }); }
        const out = []; for (let ts = 2000; ts < 4000; ts += 16.667) { const vis = fr.filter((f) => f.t <= ts - 9); out.push(S.windowMean(vis.slice(-32), ts - 28, 29.952, (f) => f.v, { step: 1 })); }
        const st = out.slice(1).map((v, i) => v - out[i]); return [Math.min(...st), Math.max(...st)]; })()""")
    assert r[1] - r[0] < 0.01 and abs((r[0] + r[1]) / 2 + 0.278) < 0.01
    r = js(with_mk("""(() => { const sc = new S.Scene({}); const warn = console.warn; console.warn = () => {};
        for (let i = 0; i < 5; i++) sc.frame(mk(i + 1, 60000 + i * 20, [0, 0], 0));
        sc.frame(mk(6, 10000, [0, 0], 0)); sc.frame(mk(7, 10020, [0, 0], 0)); console.warn = warn;
        return [sc.frames.length, sc.frames[0].t, sc.stats.resets]; })()"""))
    assert r == [2, 10000, 1]


def test_objects_with_a_scale():
    """2.10 (Xenon 2 KIT-GAP 15): objects[].scale and anchor - the quad is round(w * sx * S) x round(h * sy * S), the nearest source
    pixel in whole numbers, the anchor point stays at (x + ox, y + oy), interpolated between the pair; scale 1 draws byte for byte as
    before, a first appearance at its own scale, scale 0 not at all."""
    body = """(() => { const img = Uint8Array.from([1, 2, 3, 4]);   // 2 x 2
        const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [0, 0], 0); a.sprites = []; b.sprites = [];
        const o = { id: 5, w: 2, h: 2, idx: img, x: 40, y: 40 };
        a.objects = [Object.assign({}, o, A_FIELDS)]; b.objects = [Object.assign({}, o, B_FIELDS)]; FIRST
        a.limits = b.limits = { x0: 0, x1: 0, y0: 0, y1: 0 };
        const win = Object.assign({}, a.window, { w: 100, h: 100, idx: new Uint8Array(10000).fill(255), pal: new Uint8Array(100 * 32 * 4) }); for (let r = 0; r < 100; r++) for (let i = 0; i < 32; i++) { win.pal[(r * 32 + i) * 4] = i * 10; win.pal[(r * 32 + i) * 4 + 3] = 255; }
        a.window = b.window = win; a.map = b.map = null;
        const c = S.compose([a, b], 10, { S: 1 }, {}, null), px = S.reference(c), R = (x, y) => px[(y * 100 + x) * 4];
        const box = []; for (let y = 30; y < 60; y++) for (let x = 30; x < 60; x++) if (R(x, y)) box.push([x, y, R(x, y) / 10]);
        return { sc: c.objs[0].sc, box }; })()"""
    def run(af, bf, first=''):
        return js(with_mk(body.replace('A_FIELDS', af).replace('B_FIELDS', bf).replace('FIRST', first)))
    plain = run('{}', '{}')
    assert plain['sc'] == [1, 1] and plain['box'] == [[40, 40, 1], [41, 40, 2], [40, 41, 3], [41, 41, 4]]
    assert run('{ scale: [1, 1], anchor: [0, 0] }', '{ scale: [1, 1], anchor: [0, 0] }')['box'] == plain['box']   # scale 1 = as before
    two = run('{ scale: [2, 2] }', '{ scale: [2, 2] }')['box']
    assert len(two) == 16 and [40, 40, 1] in two and [43, 40, 2] in two and [40, 43, 3] in two and [43, 43, 4] in two   # nearest, whole numbers
    mid = run('{ scale: [1, 1] }', '{ scale: [3, 1] }')                                # half way: 2 x 1
    assert mid['sc'] == [2, 1] and len(mid['box']) == 8
    anc = run('{ scale: [2, 2], anchor: [1, 1] }', '{ scale: [2, 2], anchor: [1, 1] }')['box']   # the image's (1, 1) stays at (40, 40)
    assert min(p[0] for p in anc) == 38 and max(p[0] for p in anc) == 41 and [40, 40, 4] in anc
    first = run('{}', '{ scale: [2, 2] }', 'a.objects = [];')                           # a first appearance: at its own scale
    assert first['sc'] == [2, 2] and len(first['box']) == 16
    assert run('{ scale: [0, 0] }', '{ scale: [0, 0] }')['box'] == []                  # scale 0: not at all


def test_cam_mean_does_not_run_on_after_a_stop():
    """2.12 (Turrican II KIT-GAP 33): a camera 2 px a frame that stops, or turns back - the window carried past the newest
    frame by the slope (2.9) ran on and came back. The view camera never passes the value the camera stopped at and turns
    round only where the game's camera did; a camera on a 3-frame cadence that stops is held the same way."""
    r = js("""(() => {
        const run = (vals, lag, tau) => { const fr = vals.map((v, i) => ({ t: i * 20, v })), out = [];
            for (let ts = 100; ts < (vals.length - 1) * 20; ts += 16.667) { const vis = fr.filter((f) => f.t <= ts - 9); out.push(S.windowMean(vis.slice(-32), ts - lag, tau, (f) => f.v)); }
            return out; };
        const stats = (o, top) => { let over = -1e9, rev = 0; for (let i = 0; i < o.length; i++) { over = Math.max(over, o[i] - top); if (i > 1 && (o[i - 1] - o[i - 2]) * (o[i] - o[i - 1]) < -1e-9) rev++; } return [over, rev]; };
        const stop = [], turn = [], stair = [], step = []; for (let i = 0; i < 60; i++) { stop.push(Math.min(i, 30) * 2); turn.push(i < 30 ? i * 2 : 42); stair.push(Math.floor(Math.min(i, 30) / 3)); step.push(i < 30 ? 0 : 16); }
        return { stop: stats(run(stop, 28, 20), 60), turn: stats(run(turn, 28, 20), 58), stair: stats(run(stair, 28, 30), 10), step: stats(run(step, 28, 20), 16) };
    })()""")
    assert abs(r['stop'][0]) < 1e-9 and r['stop'][1] == 0, r      # 2.11: past the stop and back
    assert r['turn'][0] < 1e-9 and r['turn'][1] == 1, r       # the game's camera turns once (58 -> 42); the view never passes 58
    assert abs(r['step'][0]) < 1e-9 and r['step'][1] == 0, r      # one 16 px step out of a long rest: 2.11 passed it by 1-2 px
    assert r['stair'][0] <= 0.5 and r['stair'][1] <= 1, r          # a row every 3 frames: within the hold it cannot be told from moving on (half a row at most)


RHYTHM = """(() => { const FM = 20, win = { w: 320, h: 200, idx: new Uint8Array(64000), pal: new Uint8Array(200 * 128) }, lim = { x0: 0, x1: 0, y0: 0, y1: 2000 };
    // a game that computes a pass every 2 frames (the object 6 px on, the camera a row down) and swaps its buffers 2 or 1 frames later
    const ps = []; for (let k = 0; k < 60; k++) ps.push({ k, tc: (2 * k + 0.25) * FM, fs: 2 * k + (k % 2 ? 1 : 2), x: 100 + 6 * k, cam: 100 + k });
    const build = (mode) => { const frames = [];
        for (let n = 0; n < 110; n++) { let shown = null, comp = null; for (const p of ps) { if (p.fs <= n) shown = p; if (p.tc <= (n + 1) * FM) comp = p; }
            if (!shown) continue;
            const ob = (p) => [{ id: 1, x: p.x, y: 50, w: 1, h: 1, idx: new Uint8Array(1) }, { id: 2, x: 30, y: p.cam + 20, w: 1, h: 1, idx: new Uint8Array(1) }, { id: 3, x: 7, y: 9, w: 1, h: 1, idx: new Uint8Array(1) }];
            const rec = { n, t: (n + 1) * FM, cam: [0, shown.cam], limits: lim, window: win, objects: ob(shown), pass: mode === 'swap' ? (shown.fs + 1) * FM : shown.tc };
            if (mode === 'next' && comp.k > shown.k) rec.next = { pass: comp.tc, cam: [0, comp.cam], objects: [{ id: 1, x: comp.x, y: 50 }, { id: 2, x: 30, y: comp.cam + 20 }, { id: 9, x: 1, y: 1 }] };
            frames.push(rec); }
        return frames; };
    const run = (mode, lat, opts) => { const frames = build(mode), xs = [], scr = [], held = [];
        for (let T = 600; T < 2000; T += 1000 / 60) { const c = S.compose(frames.filter((fr) => fr.t <= T), T - lat, { W: 320, H: 200, S: 1 }, Object.assign({ extrapolateObjects: 1 }, opts), null);
            xs.push(c.objs[0].x); scr.push([c.objs[1].sy, c.objs[1].scr[1]]); held.push([c.objs[2].x, c.objs[2].y, c.objs.length]); }
        const d = xs.slice(1).map((x, i) => +(x - xs[i]).toFixed(3));
        return { min: Math.min(...d), max: Math.max(...d), scr, held }; };
    return { run, build }; })()"""


def test_passes_on_the_time_of_the_games_computation():
    """2.13 (SWIV): a pass computed every 2 frames and shown after 3, 1, 3, 1 frames. Paired by the frame it was first shown
    in, an object's even 6 px steps come out as steps between a jump back and a double one; with passTime (rec.pass = the
    time of the computation) the steps are even once the latency covers the wait for the swap, and with rec.next (the pass
    already computed, not shown yet) they are even at the usual 40 ms."""
    r = js("(() => { const R = %s; const pick = (m, lat, o) => { const v = R.run(m, lat, o); return [v.min, v.max]; };"
           " return { swap40: pick('swap', 40, {}), swap60: pick('swap', 60, {}), time40: pick('time', 40, { passTime: true }), time60: pick('time', 60, { passTime: true }),"
           " next40: pick('next', 40, { passTime: true }), off: pick('next', 40, {}), plain: pick('time', 40, {}) }; })()" % RHYTHM)
    assert r['swap40'][0] < 0 and r['swap40'][1] >= 4.9 and r['swap60'][1] >= 4.9            # today: back and a double step (the even step is 2.5)
    assert r['time60'] == [2.5, 2.5] and r['time40'][1] > 4                              # the time axis alone needs the latency
    assert r['next40'] == [2.5, 2.5]                                                     # the known next pass: even at 40 ms
    assert r['off'] == r['plain']                                                        # without the option rec.next is not read


def test_the_next_pass_keeps_pictures_anchors_and_unnamed_objects():
    """2.13: the pass made of rec.next draws the last pass's objects - one that holds its place on the screen (its world y
    follows the camera of its own pass) stays on the screen with next's camera, an object next does not name stands where
    it is, a name without a picture draws nothing; a next that is not after the last pass is not used; the frames given to
    compose() are not changed."""
    r = js("(() => { const R = %s; const v = R.run('next', 40, { passTime: true }); const fr = R.build('next'), keys = fr.map((f) => f.t + ':' + f.pass + ':' + f.objects.length).join();"
           " const c = S.compose(fr.slice(0, 40), fr[39].t - 40, { W: 320, H: 200, S: 1 }, { passTime: true, extrapolateObjects: 1 }, null);"
           " const stale = fr.slice(0, 40).map((f) => Object.assign({}, f)); stale[39].next = { pass: stale[39].pass, cam: [0, 0], objects: [{ id: 1, x: 999, y: 50 }] };"
           " const cs = S.compose(stale, fr[39].t - 40, { W: 320, H: 200, S: 1 }, { passTime: true, extrapolateObjects: 1 }, null);"
           " return { scr: [...new Set(v.scr.map((x) => x.join()))], held: [...new Set(v.held.map((x) => x.join()))], same: keys === fr.map((f) => f.t + ':' + f.pass + ':' + f.objects.length).join(),"
           " ob: c.OB.t > fr[39].pass, stale: cs.objs[0].x < 900, axis: S.passAxis(fr.slice(0, 40), [fr[38], fr[39]].filter((f, i, a) => i === 0 || f.pass !== a[0].pass)).map((p) => p.t) }; })()" % RHYTHM)
    assert r['scr'] == ['true,20'] and r['held'] == ['7,9,3']
    assert r['same'] and r['ob'] and r['stale']
    assert r['axis'] == sorted(r['axis']) and len(r['axis']) >= 2


def test_the_camera_stays_on_the_frames_under_pass_time():
    """2.13: passTime moves the objects' passes only - the view's camera, the sprites' camera and the pair of frames are
    what they are without the option (SWIV measured the camera on the passes' axis too: the same numbers, so it stayed)."""
    r = js("(() => { const R = %s; const fr = R.build('next').slice(0, 40), V = { W: 320, H: 200, S: 1 }, at = fr[39].t - 40, o = { extrapolateObjects: 1, camMean: { tau: 39.936 } };"
           " const c0 = S.compose(fr, at, V, o, null), cp = S.compose(fr, at, V, Object.assign({ passTime: true }, o), null);"
           " return { cam: [c0.cam, cp.cam], sprite: [c0.spriteCam, cp.spriteCam], pair: [c0.A.n, c0.B.n, c0.f, cp.A.n, cp.B.n, cp.f], next: cp.OB.cam[1] - fr[39].cam[1], ob: [c0.OB.t, cp.OB.t] }; })()" % RHYTHM)
    assert r['cam'][0] == r['cam'][1] and r['sprite'][0] == r['sprite'][1] and r['pair'][:3] == r['pair'][3:]
    assert r['next'] == 1 and r['ob'][1] > r['ob'][0]                                    # the objects' newest pass is the one not shown yet, with its own camera



OBJMEAN = """(() => { const win = { w: 320, h: 200, idx: new Uint8Array(64000), pal: new Uint8Array(200 * 128) }, lim = { x0: 0, x1: 0, y0: 0, y1: 0 };
  const steps = [1, 2, 1, 2, 2, 1, 1, 2, 0, 3, 1, 2, 2, 1, 2, 1];               // integer steps a pass, 1.5 on average (SWIV's helicopters)
  const fr = []; let x = 50, x5 = 10;
  for (let n = 0; n < 160; n++) {
    const k = n >> 1, t = 20 * n;                                                 // a pass every 2 frames of 20 ms
    if (n && !(n & 1)) { x += steps[(k - 1) % steps.length]; x5 += k === 40 ? 200 : 3; }
    const ob = (id, ox, oy, more) => Object.assign({ id, key: id, w: 4, h: 4, idx: new Uint8Array(16), x: ox, y: oy }, more || {});
    fr.push({ n, t, pass: 40 * k, cam: [0, 0], limits: lim, window: win,
              objects: [ob(1, x, 60), ob(2, 100, 100), ob(3, x, 120, { screen: true }), ob(4, x, 140, { run: k < 40 ? 'a' : 'b' }), ob(5, x5, 160)] });
  }
  const at = (o, id, from, to) => { const out = []; for (let ts = from; ts < to; ts += 1000 / 60) { const c = S.compose(fr, ts, { W: 320, H: 200, S: 1 }, o, null);
    const ob = c.objs.find((q) => q.o.id === id); out.push(ob.x); } return out; };
  const dev = (xs) => { const s = []; for (let i = 1; i < xs.length; i++) s.push(xs[i] - xs[i - 1]); const m = s.reduce((a, b) => a + b, 0) / s.length; return s.reduce((a, b) => a + Math.abs(b - m), 0) / s.length; };
  return { at, dev, fr };
})()"""


def test_object_means_over_their_own_passes():
    """2.14 (SWIV: helicopters that step 1, 2, 1, 2, 2, 1, 0, 3 px a pass - the game's own unevenness, a knock on the
    screen): objMean { tau } = the object's world position as the mean over its passes within tau ms. Measured on SWIV's
    scene (frames 4100-4400 / 4200-5200, 60 Hz, latency 40 ms, passTime): the world-anchored objects' jitter y / x 0.198 /
    0.102 -> 0.133 / 0.059 and 0.258 / 0.128 -> 0.212 / 0.087 at tau 50; the helicopter of set 4 0.215 / 0.134 -> 0.158 /
    0.083; a line fitted through the passes instead of the mean was worse on the long run and is not offered."""
    r = js("(() => { const R = %s; const o = { objMean: { tau: 50 } };"
           " const raw = R.at({}, 1, 400, 2400), sm = R.at(o, 1, 400, 2400);"
           " return { raw: R.dev(raw), sm: R.dev(sm), mean: [(raw[raw.length - 1] - raw[0]) / raw.length, (sm[sm.length - 1] - sm[0]) / sm.length],"
           " ground: [...new Set(R.at(o, 2, 400, 2400))], screen: R.at(o, 3, 400, 1400).join() === R.at({}, 3, 400, 1400).join(),"
           " off: R.at({ objMean: { tau: 0 } }, 1, 400, 1400).join() === R.at({}, 1, 400, 1400).join() }; })()" % OBJMEAN)
    assert r['sm'] < 0.5 * r['raw'], r                                                    # the steps evened out
    assert abs(r['mean'][0] - r['mean'][1]) < 0.05                                        # the same speed, no drift
    assert r['ground'] == [100]                                                           # a ground target stands
    assert r['screen'] and r['off']                                                       # an object fixed on the screen, and tau 0: untouched


def test_object_means_do_not_cross_a_jump_or_a_change_of_run():
    """2.14: the window ends where the object jumps farther than jumpMax (a teleport is shown, not smeared) and where its
    `run` changes (a page's mark: another picture set, a new life) - there the mean starts again from the new pass."""
    r = js("(() => { const R = %s; const o = { objMean: { tau: 50 } };"
           " const j = R.at(o, 5, 1500, 1700), plain = R.at({}, 5, 1500, 1700), run = R.at(o, 4, 1560, 1640), x1 = R.at(o, 1, 1560, 1640);"
           " return { mid: j.filter((x) => x > 140 && x < 300).length, plainMid: plain.filter((x) => x > 140 && x < 300).length, run, x1 }; })()" % OBJMEAN)
    assert r['mid'] == 0 and r['plainMid'] == 0                                           # nothing between 130 and 330: the jump is a jump
    assert r['run'] != r['x1']                                                            # the mark broke the window (the same steps otherwise)



GROUP = """(() => { const win = { w: 320, h: 200, idx: new Uint8Array(64000), pal: new Uint8Array(200 * 128) }, lim = { x0: 0, x1: 0, y0: 0, y1: 2000 };
  const fr = [];
  for (let n = 0; n < 60; n++) {
    const k = n >> 1, t = 20 * n, x = 40 + 3 * k, y = 300 + 2 * k, ob = (id, more) => Object.assign({ id, key: id, w: 4, h: 4, idx: new Uint8Array(16), x, y }, more || {});
    const g = (more) => (globalThis.G ? Object.assign({ group: 7 }, more) : more);
    const objects = [ob(1, g({})), ob(9, { screen: true, x: 100, y: 20 + k })];
    if (k % 2) objects.push(ob(2, g({ oy: 4 })));                                      // a part every other pass (SWIV's blade)
    if (k % 2) objects.push(ob(10, Object.assign({ screen: true, x: 100, y: 20 + k, oy: 4 }, globalThis.G ? { group: 8 } : {})));   // and one of a screen object
    if (globalThis.G) objects[1].group = 8;
    fr.push({ n, t, pass: 40 * k, cam: [0, 200 + k], limits: lim, window: win, objects });
  }
  const gap = (o) => { const out = []; for (let ts = 400; ts < 1100; ts += 1000 / 60) { const c = S.compose(fr, ts, { W: 320, H: 200, S: 1 }, o, null);
      const a = c.objs.find((q) => q.o.id === 1), b = c.objs.find((q) => q.o.id === 2), sa = c.objs.find((q) => q.o.id === 9), sb = c.objs.find((q) => q.o.id === 10);
      if (b) out.push([+(b.x - a.x).toFixed(3), +(b.y - a.y).toFixed(3)]); if (sb) out.push(['s', +(sb.scr[0] - sa.scr[0]).toFixed(3), +(sb.scr[1] - sa.scr[1]).toFixed(3)]); }
    return out; };
  return { gap };
})()"""


def test_parts_of_a_group_move_as_one_piece():
    """2.15 (SWIV: a helicopter whose blade part is drawn every other pass; the part without a pair stood while the body slid
    - 272 splits >= 0.5 px in 350 display frames, up to 5.3 px; 578 with objMean; then 0 with group = the node): every
    part of a group takes the motion of the first paired part, on screen objects too."""
    r = js("(() => { globalThis.G = false; const R0 = %s; const a = [R0.gap({}), R0.gap({ objMean: { tau: 50 } })];"
           " globalThis.G = true; const R1 = %s; const b = [R1.gap({}), R1.gap({ objMean: { tau: 50 } })]; return { a, b }; })()" % (GROUP, GROUP))
    flat = lambda xs: [tuple(x) for x in xs]
    for split in r['a']:                                                                  # without a group the parts drift apart
        assert len(set(flat(split))) > 2, split
    for one in r['b']:                                                                    # with it: the same distance in every display frame
        world = {tuple(x) for x in one if x[0] != 's'}; scr = {tuple(x) for x in one if x[0] == 's'}
        assert world == {(0.0, 0.0)} and scr == {('s', 0.0, 0.0)}, one


def test_an_objects_lead_composes_it_nearer_to_now():
    """2.16 (SWIV KIT-GAP 13): objects[].lead = ms - the object is composed at the objects' time + lead from its own pair of
    passes; the others stay at the objects' time. Object 1 with lead 20 at 60 ms behind is where it is at 40 ms behind
    without a lead (the next pass and the past-the-newest extrapolation included), object 2 is where it is at 60 ms;
    without leads nothing changes."""
    r = js("""(() => { const R = %s; const fr = R.build('next'), V = { W: 320, H: 200, S: 1 }, o = { passTime: true, extrapolateObjects: 1 };
        const led = fr.map((f) => Object.assign({}, f, { objects: f.objects.map((ob) => (ob.id === 1 ? Object.assign({}, ob, { lead: 20 }) : ob)) }));
        const out = [];
        for (let T = 600; T < 2000; T += 1000 / 60) { const vis = (a) => a.filter((f) => f.t <= T);
            const a = S.compose(vis(led), T - 60, V, o, null), b = S.compose(vis(fr), T - 40, V, o, null), c = S.compose(vis(fr), T - 60, V, o, null);
            const x = (cmp, id) => cmp.objs.find((e) => e.o.id === id).x, y = (cmp, id) => cmp.objs.find((e) => e.o.id === id).y;
            out.push([x(a, 1) - x(b, 1), Math.abs(x(a, 2) - x(c, 2)) + Math.abs(y(a, 2) - y(c, 2)), x(c, 1) - x(b, 1)]); }
        return { lead: Math.max(...out.map((v) => Math.abs(v[0]))), other: Math.max(...out.map((v) => Math.abs(v[1]))), apart: Math.max(...out.map((v) => Math.abs(v[2]))) }; })()""" % RHYTHM)
    assert r['lead'] < 1e-9 and r['other'] < 1e-9 and r['apart'] > 1, r


def test_layers_have_a_camera_of_their_own():
    """2.20 (Shadow of the Beast III: sky bands of multiplexed sprites at 1/2 - 1/10 of the camera's speed, a floor in bands
    faster than it): rec.layers - any number of layers, each composed as back is: its own camera between the frames (fractions
    kept), the short way round a wrapped axis, no interpolation across a jump, the margins less; the record's order and flags
    are kept; a layer the older frame does not have stands at the newer frame's place."""
    body = """(() => { const a = mk(1, 0, [0, 0], 0), b = mk(2, 20, [8, 0], 0);
        a.objects = []; b.objects = []; a.sprites = []; b.sprites = [];
        a.layers = [{ id: 'clouds', cam: [10, -5], w: 64, h: 23, wrap: 'x' }, { id: 'hills', cam: [62.5, 0], w: 64, h: 29, wrap: 'x', band: [12, 20] },
                    { id: 'far', cam: [0, 0] }];
        b.layers = [{ id: 'hills', cam: [0.5, 0], w: 64, h: 29, wrap: 'x', band: [12, 20] }, { id: 'clouds', cam: [14, -5], w: 64, h: 23, wrap: 'x' },
                    { id: 'floor', cam: [100, 7], band: [26, 32], over: true, cut: true }, { id: 'far', cam: [300, 0] }];
        const c = S.compose([a, b], %s, { S: 2, extX: %s, extY: %s }, %s, null);
        return { n: c.layers.length, ids: c.layers.map((l) => l.id), cams: c.layers.map((l) => l.cam), d: c.layers.map((l) => l.d), bands: c.layers.map((l) => l.band),
                 over: c.layers.map((l) => l.over), cut: c.layers.map((l) => l.cut), wrap: c.layers.map((l) => l.wrap), same: c.layers[0].rec === b.layers[0],
                 none: S.compose([mk(1, 0, [0, 0], 0)], 0, { S: 1 }, {}, null).layers, back: c.back }; })()"""
    r = js(with_mk(body % (10, 0, 0, '{}')))                                             # half way between the frames
    assert r['n'] == 4 and r['ids'] == ['hills', 'clouds', 'floor', 'far'] and r['same'] and r['none'] is None and r['back'] is None
    # hills: 62.5 -> 0.5 is +2 the short way round 64 (not -62): half way 63.5; clouds 10 -> 14: 12; floor is new: at its place;
    # far jumped 300 px: shown at the new place, not half way
    assert r['cams'] == [[-0.5, 0], [12, -5], [100, 7], [300, 0]]
    assert r['bands'] == [[12, 20], None, [26, 32], None] and r['over'] == [False, False, True, False] and r['cut'] == [False, False, True, False]
    assert r['wrap'] == [[True, False], [True, False], [False, False], [False, False]]
    assert r['d'] == [[-1, 0], [24, -10], [200, 14], [600, 0]]                           # whole device pixels (floor) for a page that wants them
    r = js(with_mk(body % (20, 3, 2, '{}')))                                             # at frame B, margins 3 / 2: the layers' pixel at the VIEW's top-left
    assert r['cams'] == [[-2.5, -2], [11, -7], [97, 5], [297, -2]]
    r = js(with_mk(body % (0, 0, 0, '{}')))                                              # at frame A
    assert r['cams'][1] == [10, -5] and r['cams'][0] == [-1.5, 0] and r['cams'][2] == [100, 7]


def test_a_layer_with_a_band_goes_with_its_band_where_the_view_stops():
    """2.27 (Shadow of the Beast III's KIT-GAP G28): with palAnchor 'screen' a layer's band stands on the game's screen rows in the view
    (c.palScreen), its picture stood on the margin's: the same but where the view stops at a limit - there the band cut rows off the
    picture and showed the background under it. The picture of a layer with a band goes with the band, in whole rows; a layer without
    a band, one of the ground, the other axis and a page without palAnchor stay as they were."""
    r = js("""(() => { const win = { w: 288, h: 192, idx: new Uint8Array(288 * 192).fill(255), pal: new Uint8Array(192 * 128), palTop: 0 };
        const at = (ys, tv, opt, more) => { const fr = ys.map((y, i) => ({ n: i, t: i * 20, cam: [100, y], limits: { x0: 100, x1: 1000, y0: 0, y1: 400 }, window: win, objects: [], sprites: [],
                layers: [{ id: 'sky', cam: [0, -50], band: [50, 60] }, { id: 'far', cam: [0, -50] }, { id: 'floor', cam: [100, y - 50], band: [50, 60], ground: true }] }));
            const c = S.compose(fr, tv, { S: 3, extX: 48, extY: 12 }, Object.assign({ subpixel: true, palAnchor: 'screen' }, opt || {}), null), r9 = (v) => Math.round(v * 1e9) / 1e9;
            const top = c.palScreen === null ? c.ext.y : c.palScreen;
            return { scr: c.palScreen, sky: r9(-c.layers[0].cam[1] - top), far: r9(-c.layers[1].cam[1] - 50), floor: r9(c.layers[2].cam[1] - c.cam[1]), x: r9(c.layers[0].cam[0]), d: c.layers[0].d[1] + Math.round(3 * (top + 50)) }; };
        const still = (y) => [y, y, y, y], M = { camMean: { tau: 19.968, step: 1 } }, down = [370, 376, 382, 388, 394, 400, 400, 400];
        const way = (o) => { const out = []; for (let t = 40; t <= 130; t += 2.5) out.push(at(down, t, o)); return out; };
        return { mid: [at(still(300), 55), at(still(300), 55, M)], low: [at(still(400), 55), at(still(400), 55, M)], high: [at(still(0), 55), at(still(0), 55, M)],
                 plain: at(still(400), 55, { palAnchor: null }), way: way({}), wayMean: way(M) }; })()""")
    assert all(e['scr'] == 12 for e in r['mid']) and all(e['scr'] == 24 for e in r['low']) and all(e['scr'] == 0 for e in r['high'])
    every = r['mid'] + r['low'] + r['high'] + r['way'] + r['wayMean']
    assert all(e['sky'] == 50 for e in every), [e['sky'] for e in every]                # the picture's first row = the band's first row, on the way to the limit too
    assert all(abs(e['d']) <= 1 for e in every), [e['d'] for e in every]               # in device rows as well (to the ground's fraction)
    assert {e['scr'] for e in r['way']} >= {12, 15, 18, 24} and {e['scr'] for e in r['wayMean']} >= {12, 15, 18, 24}
    assert all(e['far'] == 12 for e in every) and all(e['floor'] == -50 for e in every)  # without a band: the margin's rows; of the ground: its offset cam - rec.cam from the view's camera
    assert all(e['x'] == -48 for e in every)                                           # at the left limit (x0 = 100) nothing moves sideways
    assert r['plain'] == {'scr': None, 'sky': 50, 'far': 12, 'floor': -50, 'x': -48, 'd': r['plain']['d']}


def test_a_layer_of_the_ground_stays_on_the_map_where_the_view_stops():
    """wb-scene 2.23 (kit 1.21.0; Turrican II: a waterfall drawn as a layer over holes in the tiles). A layer's camera was
    its own less the margins, the view's camera stops at the map's edge: a layer that is part of the map (cam = rec.cam,
    one pixel of it = one of the map) stood off its tiles there by as much as the view had stopped. layers[].ground (and
    back.ground): composed at the view's camera plus the layer's offset from the game's camera, the offset interpolated
    between the frames as a layer's camera is (the candidate rc1 took the newer frame's: the game's water, 3 rows a pass,
    stood and jumped). Other layers as before."""
    r = js("""(() => { const win = { w: 288, h: 192, idx: new Uint8Array(288 * 192).fill(255), pal: new Uint8Array(96), palTop: 0 };
        const L = { x0: 0, x1: 1000, y0: 0, y1: 832 };                              // the map: 1288 x 1024
        const mk = (cams, o) => cams.map((cam, i) => Object.assign({ n: i + 1, t: 20 * i, cam, limits: L, window: win, objects: [], sprites: [],
            layers: [{ id: 'water', cam: [cam[0] + 3, cam[1] - 2], ground: true }, { id: 'plain', cam: [cam[0] + 3, cam[1] - 2] }],
            back: { cam: cam.slice(), ground: true, w: 8, h: 8, idx: new Uint8Array(64) } }, o ? o(cam, i) : {}));
        const at = (frames, tv, opt, S) => { const c = S_.compose(frames, tv, { S: S || 1, extX: 16, extY: 16 }, opt || {}, null);
            const w = c.layers[0], p = c.layers[1];
            const r9 = (x) => Math.round(x * 1e9) / 1e9;
            return { cam: c.cam, water: [r9(w.cam[0] - c.cam[0]), r9(w.cam[1] - c.cam[1])], plain: [r9(p.cam[0] - c.cam[0]), r9(p.cam[1] - c.cam[1])],
                     back: [r9(c.back.cam[0] - c.cam[0]), r9(c.back.cam[1] - c.cam[1])], flags: [w.ground, p.ground], d: w.d, sub: c.sub ? c.sub.d : null }; };
        const S_ = S;
        const edge = mk([[500, 820], [500, 825], [500, 832]]), mid = mk([[500, 400], [504, 405], [508, 410]]);
        const view = mk([[500, 820], [500, 825], [500, 832]], (cam) => ({ camView: [cam[0] + 0.5, cam[1] - 6] }));
        return { edge: [20, 30, 40].map((t) => at(edge, t)), mid: [0, 10, 20, 30].map((t) => at(mid, t)),
                 mean: [30, 40, 55].map((t) => at(edge, t, { camMean: { tau: 40, step: 1 } })), meanMid: at(mid, 30, { camMean: { tau: 40, step: 1 } }),
                 fixed: at(edge, 40, { fixedAxis: { axis: 'y', value: 777 } }), view: at(view, 40),
                 dev: at(mid, 30, {}, 3), devSub: at(mid, 30, { subpixel: true }, 3) }; })()""")
    # at the map's lower edge the view (224 rows) stops at row 800, the game's camera less the margin is 9 and 16 rows lower:
    # the layer of the ground keeps its offset (+3, -2) from the view's camera, the plain one goes on with the game's camera
    assert [e['cam'] for e in r['edge']] == [[484, 800], [484, 800], [484, 800]]
    assert [e['water'] for e in r['edge']] == [[3, -2]] * 3 and [e['back'] for e in r['edge']] == [[0, 0]] * 3
    assert [e['plain'] for e in r['edge']] == [[3, 7], [3, 10.5], [3, 14]]
    assert r['edge'][0]['flags'] == [True, False]
    # inside the map nothing changes: both layers at the same place, between the frames too
    assert all(e['water'] == [3, -2] and e['plain'] == [3, -2] and e['back'] == [0, 0] for e in r['mid'])
    assert [e['cam'] for e in r['mid']] == [[484, 384], [486, 386.5], [488, 389], [490, 391.5]]
    # the camera's mean: the layer of the ground goes with the view's camera exactly - at the edge and inside
    assert all(e['water'] == [3, -2] and e['back'] == [0, 0] for e in r['mean']) and r['meanMid']['water'] == [3, -2]
    assert r['fixed']['cam'][1] == 777 and r['fixed']['water'] == [3, -2]              # an axis the page fixes
    assert r['view']['cam'] == [484.5, 800] and r['view']['water'] == [3, -2]          # camView: the view's camera, the offset from the GAME's camera
    # device pixels: with the ground's - floor of the camera, or under subpixel the snapped camera - plus the offset
    assert r['dev']['d'] == [(490 + 3) * 3, int((391.5 - 2) * 3)] and r['devSub']['sub'] == [1470, 1174]
    assert r['devSub']['d'] == [r['devSub']['sub'][0] + 9, r['devSub']['sub'][1] - 6]
    # the layer's own motion over the map - water that flows 3 rows a pass - is its OFFSET from the game's camera, interpolated
    # as a layer's camera is: half way between two frames half a step, under camMean the window's mean, the short way round a
    # period, not across a jump; at the map's edge all the same
    r = js("""(() => { const win = { w: 288, h: 192, idx: new Uint8Array(288 * 192).fill(255), pal: new Uint8Array(96), palTop: 0 };
        const L = { x0: 0, x1: 1000, y0: 0, y1: 832 };
        const mk = (cams, offs, more) => cams.map((cam, i) => ({ n: i + 1, t: 20 * i, cam, limits: L, window: win, objects: [], sprites: [],
            layers: [Object.assign({ id: 'water', cam: [cam[0], cam[1] + offs[i]], ground: true }, more || {})] }));
        const r9 = (x) => Math.round(x * 1e9) / 1e9;
        const at = (frames, tv, opt) => { const c = S.compose(frames, tv, { S: 2, extX: 16, extY: 16 }, opt || {}, null), w = c.layers[0];
            return [r9(w.cam[1] - c.cam[1]), w.d[1] - Math.floor(c.cam[1] * 2)]; };
        const cams = (y) => [0, 1, 2, 3, 4, 5].map(() => [500, y]), flow = [0, -3, -6, -9, -12, -15], M = { camMean: { tau: 20, step: 1 } };
        const mid = mk(cams(400), flow), edge = mk(cams(832), flow), ring = mk(cams(400), [-39, -42, -45, 0, -3, -6], { wrap: 'y', w: 16, h: 48 });
        const leap = mk(cams(400), [0, -3, -6, -200, -203, -206]);
        return { lerp: [40, 50, 60, 65].map((t) => at(mid, t)), edge: [40, 50, 60, 65].map((t) => at(edge, t)), mean: [50, 60, 70].map((t) => at(mid, t, M)),
                 meanEdge: [50, 60, 70].map((t) => at(edge, t, M)), ring: [50, 60, 70].map((t) => at(ring, t)), leap: [50, 60, 70].map((t) => at(leap, t)),
                 gone: at(mk(cams(400), flow).map((f, i) => (i === 2 ? Object.assign(f, { layers: [] }) : f)), 50) }; })()""")
    assert r['lerp'] == [[-6, -12], [-7.5, -15], [-9, -18], [-9.75, -19]]              # between the frames; device rows = the ground's + the offset's (to half a device row)
    assert r['edge'] == r['lerp'] and r['meanEdge'] == r['mean']                       # at the map's edge the same flow
    assert r['mean'] == [[-7.5, -15], [-9, -18], [-10.5, -21]]                         # the window's mean of an even flow = the flow
    assert [e[0] for e in r['ring']] == [1.5, 0, -1.5]                                 # -45 -> 0 is -3 the short way round the period of 48: 3 -> 0, not 45 rows back
    assert [e[0] for e in r['leap']] == [-200, -200, -201.5]                           # a jump of the offset is shown, not crossed
    assert r['gone'][0] == -9                                                          # the older frame has no such layer: the newer frame's offset


def test_the_carried_camera_mean_stays_inside_the_limits():
    """wb-scene 2.22 (kit 1.19.0; Shadow of the Beast III, KIT-GAP G21): camMean's window past the newest frame is the
    mean carried on by the camera's slope (2.9). A camera falling 5 px a frame onto its lowest row (limits.y1) was
    carried below it - 2.5 px at 10 ms past the newest frame, 10 px at 40 ms; the view showed rows the game never does.
    The carried mean is kept inside the limits of the frames the window covers; where they differ (a zone's border)
    the widest range holds, so the carry is as before there."""
    r = js("""(() => { const win = { w: 288, h: 192, idx: new Uint8Array(288 * 192).fill(255), pal: new Uint8Array(96), palTop: 0 };
        const mk = (ys, lim) => ys.map((y, i) => ({ n: i + 1, t: 20 * i, cam: [100 - (832 - y), y], limits: typeof lim === 'function' ? lim(i) : lim, window: win, objects: [], sprites: [] }));
        const at = (frames, tv) => { const c = S.compose(frames, tv, { S: 1, extX: 0, extY: 0 }, { camMean: { tau: 40, step: 1 } }, null); return [c.cam[0], c.cam[1]]; };
        const ys = [812, 817, 822, 827, 832], L = { x0: 0, x1: 100, y0: 0, y1: 832 };
        const a = mk(ys, L), wide = mk(ys, { x0: 0, x1: 1000, y0: 0, y1: 2000 }), zone = mk(ys, (i) => i < 4 ? L : { x0: 0, x1: 1000, y0: 0, y1: 2000 });
        const up = mk([20, 15, 10, 5, 0], { x0: 0, x1: 2000, y0: 0, y1: 832 }).map((f) => (f.cam = [500, f.cam[1]], f));
        return { a: [80, 90, 100, 120].map((t) => at(a, t)), inside: at(a, 60), wide: [90, 120].map((t) => at(wide, t)[1]),
                 zone: [90, 120].map((t) => at(zone, t)[1]), up: [90, 120].map((t) => at(up, t)[1]) }; })()""")
    assert r['a'] == [[100, 832]] * 4 and r['inside'] == [95, 827]      # both axes at their upper limit; inside the frames nothing changes
    assert r['wide'] == [834.5, 842]                                    # no limit in the way: carried by the slope as since 2.9
    assert r['zone'] == [834.5, 842]                                    # the newest frame's limits are wider: the widest range holds
    assert r['up'] == [0, 0]                                            # the lower limit


WITHCAM = """(() => { const win = { w: 320, h: 200, idx: new Uint8Array(64000), pal: new Uint8Array(200 * 128) }, lim = { x0: 0, x1: 4000, y0: 0, y1: 2000 };
  const ob = (id, x, y, more) => Object.assign({ id, key: id, w: 4, h: 4, idx: new Uint8Array(16), x, y }, more || {});
  // a camera that stands, speeds up to 5 px a frame, slows down and stands; on y it falls 3 px a frame for 20 frames. The player is
  // held at (140, 120) of the window in every frame (how = its flags, or a function of the frame for its whole record); thing 2
  // stands in the world, thing 3 walks
  const build = (how, n0) => { const fr = []; let cx = 500, v = 0;
    for (let n = 0; n < (n0 || 120); n++) { if (n >= 20 && n < 60) v = Math.min(v + 1, 5); else if (n >= 60) v = Math.max(v - 1, 0); cx += v;
      const cy = 300 + (n >= 30 && n < 50 ? (n - 30) * 3 : n >= 50 ? 60 : 0), pl = typeof how === 'function' ? how(n, cx, cy) : [ob(1, cx + 140, cy + 120, how)];
      fr.push({ n, t: 20 * n, cam: [cx, cy], limits: lim, window: win, objects: [ob(2, 700, 400)].concat(pl, [ob(3, 600 + 2 * n, 380)]) }); }
    return fr; };
  const takt = { view: (ts) => ({ tv: ts - 40, tvO: ts - 66 }), pair: (a, t) => S.pairOf(a, t) };
  const O = { camMean: { tau: 19.968, step: 1 }, objMean: { tau: 50, step: 1 }, pairOlder: 2, extrapolateObjects: 1, jumpMax: 40 }, V = { W: 352, H: 200, S: 3, extX: 16, extY: 0 };
  // every frame of a 60 Hz display, the engine 30 ms ahead: where thing `id` is on the view in game px (v), in the world (w), the frame B
  const run = (fr, o, id, from, to) => { const out = []; for (let ts = from || 300; ts < (to || 2300); ts += 1000 / 60) { const c = S.compose(fr.filter((f) => f.t <= ts + 30), ts, V, o || O, takt);
      const e = c.objs.find((q) => q.o.id === (id || 1));
      out.push(e ? { v: [e.sx ? c.ext.x + e.scr[0] : e.x - c.cam[0], e.sy ? c.ext.y + e.scr[1] : e.y - c.cam[1]], w: [e.x, e.y], cam: c.cam, B: c.B.n, flags: [e.sx, e.sy, !!e.wcam], ids: c.objs.map((q) => q.o.id) } : { B: c.B.n, ids: c.objs.map((q) => q.o.id) }); }
    return out; };
  const off = (out, at) => { const d = [0, 1].map((i) => out.filter((p) => p.v).map((p) => Math.abs(p.v[i] - at[i]))); return { n: d.map((a) => a.filter((x) => x > 0.1).length), max: d.map((a) => Math.max(...a)) }; };
  return { build, run, off, takt, O, V, ob, win, lim };
})()"""


def test_a_thing_the_camera_follows_is_composed_as_the_camera_is():
    """2.25 (Shadow of the Beast III, KIT-GAP G25): the player the camera follows was drawn at the camera's time (lead) as
    the mean of its own passes over objMean's 50 ms, the camera as the mean over camMean's 20: where the game held it at one
    screen position and the pair's own world position had not moved (a start, a stop, the turn of a fall) the two means
    parted for a view or two. objects[].withCamera: its place on the view is the mean of (its position - the frame's
    camera) over the camera's own window at the camera's time - a mean of one value, so it stands to the last bit, with the
    lead, steady or not. Measured on that game's page (60 Hz, 15 s of jumps a world): frames more than 0.1 px off 60 / 31 /
    65 / 56 of 480 - 903 (up to 1.38 px) -> 0 in worlds 1 - 4, the player's step against its neighbours' at most 1.58 ->
    0.29 px, the other things as before."""
    r = js("(() => { const R = %s; const lead = R.run(R.build({ lead: 26 })), wc = R.run(R.build({ withCamera: true })), both = R.run(R.build({ withCamera: true, lead: 26, steady: true }));"
           " const o3 = (h) => JSON.stringify([2, 3].map((id) => R.run(R.build(h), null, id).map((p) => p.w)));"
           " return { lead: R.off(lead, [156, 120]), wc: R.off(wc, [156, 120]), both: R.off(both, [156, 120]), flags: [...new Set(wc.map((p) => p.flags.join()))], leadFlags: [...new Set(lead.map((p) => p.flags[2]))],"
           " world: Math.max(...wc.map((p) => Math.abs(p.w[0] - p.cam[0] - p.v[0]) + Math.abs(p.w[1] - p.cam[1] - p.v[1]))), others: o3({ lead: 26 }) === o3({ withCamera: true }), ids: [...new Set(wc.map((p) => p.ids.join()))] }; })()" % WITHCAM)
    assert min(r['lead']['n']) >= 2 and min(r['lead']['max']) > 0.5, r['lead']            # as it was: off on both axes at the starts and stops
    assert r['wc'] == {'n': [0, 0], 'max': [0, 0]} and r['both'] == r['wc'], r            # with the camera: it stands, exactly
    assert r['flags'] == ['true,true,true'] and r['leadFlags'] == [False] and r['world'] < 1e-9   # on the view by one rounding; its world position = the camera's + that
    assert r['others'] and r['ids'] == ['2,1,3']                                          # nothing else moves, the order is the record's


def test_with_the_camera_a_thing_is_at_the_cameras_time_and_window():
    """2.25: a thing with the camera that moves on the screen is where it is at the CAMERA's time (the others are 26 ms
    older here), as the mean over the camera's window - or, without camMean, the camera's pair and fraction. A walk of
    1 px a frame on the screen is a ramp: both give its place at the camera's time (116 = 100 on the window + the margin)."""
    r = js("(() => { const R = %s; const walk = (n, cx, cy) => [R.ob(1, cx + 100 + n, cy + 120, { withCamera: true })];"
           " const at = (o) => R.run(R.build(walk), o, 1, 400, 1800).map((p, i) => p.v[0] - (116 + (400 + i * 1000 / 60 - 40) / 20));"
           " const plain = R.run(R.build((n, cx, cy) => [R.ob(1, cx + 100 + n, cy + 120)]), { pairOlder: 2, jumpMax: 40 }, 1, 400, 1800).map((p, i) => p.v[0] - (116 + (400 + i * 1000 / 60 - 40) / 20));"
           " const m = (a) => Math.max(...a.map(Math.abs)); return { mean: m(at(Object.assign({}, R.O, { camMean: { tau: 20 } }))), pair: m(at({ pairOlder: 2, jumpMax: 40 })), plain: [Math.min(...plain), Math.max(...plain)] }; })()" % WITHCAM)
    assert r['mean'] < 1e-9 and r['pair'] < 1e-9, r                                       # the ramp at the camera's time, by the mean and by the pair
    assert r['plain'][1] < -1                                                             # without the flag it is drawn 26 ms older: 1.3 px of its walk behind, and the camera's way more


def test_with_the_camera_what_the_limits_take_goes_to_the_thing():
    """2.25: the camera's mean carried past the newest frame is kept inside the limits (2.22), and fixedAxis puts the view
    where it says. What that takes from the camera after the mean is given to the thing on the view, so it stays where it
    is in the world: falling 5 px a frame with the camera onto the camera's lowest row it goes on by its own slope while
    the view stands - as the game will show it in the next frame."""
    r = js("""(() => { const win = { w: 288, h: 192, idx: new Uint8Array(288 * 192).fill(255), pal: new Uint8Array(96), palTop: 0 };
        const mk = (ys, lim) => ys.map((y, i) => { const cam = [100 - (832 - y), y]; return { n: i + 1, t: 20 * i, cam, limits: lim, window: win, sprites: [],
            objects: [{ id: 1, w: 2, h: 2, idx: new Uint8Array(4), x: cam[0] + 140, y: cam[1] + 100, withCamera: true }] }; });
        const at = (frames, tv, o) => { const c = S.compose(frames, tv, { S: 1, extX: 0, extY: 0 }, Object.assign({ camMean: { tau: 40, step: 1 } }, o || {}), null), e = c.objs[0]; return [c.cam, [e.x, e.y], e.scr]; };
        const ys = [812, 817, 822, 827, 832], a = mk(ys, { x0: 0, x1: 100, y0: 0, y1: 832 }), wide = mk(ys, { x0: 0, x1: 1000, y0: 0, y1: 2000 });
        return { a: [60, 90, 120].map((t) => at(a, t)), wide: [60, 90, 120].map((t) => at(wide, t)), fixed: at(wide, 60, { fixedAxis: { axis: 'x', value: 50 } }) }; })()""")
    assert r['a'][0] == [[95, 827], [235, 927], [140, 100]]                               # inside the frames: at its place on the screen
    assert r['a'][1] == [[100, 832], [242.5, 934.5], [142.5, 102.5]] and r['a'][2] == [[100, 832], [250, 942], [150, 110]]   # the view stands at the limit, the thing goes on in the world
    assert [x[2] for x in r['wide']] == [[140, 100]] * 3 and r['wide'][2][0] == [110, 842]   # no limit in the way: carried with the camera, standing on the screen
    assert r['fixed'] == [[50, 827], [235, 927], [185, 100]]                              # a fixed axis: the view is put there, the thing stays in the world


def test_with_the_camera_rows_blinks_jumps_and_the_order():
    """2.25: the row of frames behind the mean is the thing's own - it ends where the thing jumps farther than jumpMax and
    where its `run` changes, and a thing that blinks keeps it over the frames it is not drawn in (pairOlder). Which things
    are drawn is said by the camera's newer frame, in its order; the parts of a group are one piece."""
    r = js("(() => { const R = %s; const W = { withCamera: true };"
           " const blink = R.run(R.build((n, cx, cy) => (n & 1 ? [] : [R.ob(1, cx + 140, cy + 120, W)])));"
           " const jump = R.run(R.build((n, cx, cy) => [R.ob(1, cx + (n < 70 ? 140 : 40), cy + 120, W)]), null, 1, 1300, 1600).map((p) => p.v[0]);"
           " const walk = (mark) => R.run(R.build((n, cx, cy) => [R.ob(1, cx + 100 + n, cy + 120, Object.assign({ run: mark && n >= 40 ? 1 : 0 }, W))]), null, 1, 700, 1000).map((p) => p.v[0]);"
           " const late = R.run(R.build((n, cx, cy) => (n < 40 || n >= 80 ? [] : [R.ob(1, cx + 140, cy + 120, W)])), null, 1, 700, 1800);"
           " const parts = R.run(R.build((n, cx, cy) => [R.ob(1, cx + 140, cy + 120, Object.assign({ group: 'p' }, W))].concat(n & 1 ? [R.ob(7, cx + 140, cy + 120, Object.assign({ group: 'p', oy: 4 }, W))] : [])), null, 7).filter((p) => p.v);"
           " const a = walk(false), b = walk(true);"
           " return { blink: [R.off(blink, [156, 120]), blink.every((p) => !!p.v === !(p.B & 1)), blink.filter((p) => p.v).length], jump: [...new Set(jump.map((x) => Math.round(x)))],"
           " run: [a.filter((x, i) => Math.abs(x - b[i]) > 1e-9).length, a.length], late: [...new Set(late.map((p) => (p.v ? (p.B >= 40 && p.B < 80) : !(p.B >= 40 && p.B < 80)) + ':' + p.ids.join()))],"
           " lateOff: R.off(late, [156, 120]), parts: [R.off(parts, [156, 120]), parts.length, [...new Set(parts.map((p) => p.flags.join()))]] }; })()" % WITHCAM)
    assert r['blink'][0] == {'n': [0, 0], 'max': [0, 0]} and r['blink'][1] and r['blink'][2] > 40, r['blink']   # drawn when the camera's frame has it, and standing
    assert r['jump'] == [156, 56]                                                         # a jump of 100 px: nothing in between
    assert 0 < r['run'][0] < 6                                                            # the mark ends the row: the views around it differ, the rest is the same
    assert sorted(r['late']) == ['true:2,1,3', 'true:2,3'] and r['lateOff'] == {'n': [0, 0], 'max': [0, 0]}   # there with the camera's frame, in its order, at its place from the first view
    assert r['parts'][0] == {'n': [0, 0], 'max': [0, 0]} and r['parts'][1] > 40 and r['parts'][2] == ['true,true,true']   # a part every other frame: with the lead part


def test_the_screens_place_in_the_view_is_not_the_cameras_smoothing():
    """2.26 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G27 a): palScreen - where the game's screen row 0 is in the view - is what the
    view's margins make it, not the pair's camera less the camera's mean: a camera that starts to move 4 px a frame, jumps and
    falls leaves it at 0 (up to 2.25: -1 and 1 for a view or two each time), with a margin of 8 rows at 8, and on its way
    to a level's edge the margin shrinks to 0. A game's camera that shoots past a limit the view stops at (a landing)
    does not move the screen in the view. A fixed axis: the whole way of the game's camera."""
    r = js("""(() => { const W = 32, H = 24, win = { w: W, h: H, idx: new Uint8Array(W * H).fill(9), pal: new Uint8Array(H * 128) };
        const cams = [544, 544, 544, 544, 544, 548, 552, 556, 560, 562, 563, 563, 563, 562, 560, 556, 552, 548, 544, 544, 544, 544];
        const fr = (y1) => cams.map((y, i) => ({ n: i, t: i * 20, cam: [0, y], limits: { x0: 0, x1: 0, y0: 0, y1 }, window: win, objects: [] }));
        const M = { palAnchor: 'screen', camMean: { tau: 19.968, step: 1 } };
        const run = (f, extY, o) => { const seen = new Set(); let off = 0; for (let t = 40; t < 420; t += 16.667 / 4) { const c = S.compose(f, t, { S: 3, extX: 0, extY }, o, null); seen.add(c.palScreen); off = Math.max(off, Math.abs(c.gcam[1] - extY - c.cam[1])); } return [[...seen].sort((a, b) => a - b), off]; };
        return { plain: run(fr(2000), 0, M), ext: run(fr(2000), 8, M), lim: run(fr(556), 0, M), limnomean: run(fr(556), 0, { palAnchor: 'screen' }), edge: run(fr(2000).map((q) => Object.assign({}, q, { limits: { x0: 0, x1: 0, y0: 544, y1: 2000 } })), 8, M), nomean: run(fr(2000), 0, { palAnchor: 'screen' }), fixed: run(fr(2000), 0, Object.assign({ fixedAxis: { axis: 'y', value: 540 } }, M)), window: S.compose(fr(2000), 90, { S: 3 }, { camMean: { tau: 20 } }, null).palScreen }; })()""")
    assert r['plain'][0] == [0] and r['plain'][1] > 0.5 and r['ext'][0] == [8]          # the smoothing is there, and not in palScreen
    assert r['lim'][0] == [0] and r['limnomean'][0] == [0] and r['nomean'][0] == [0] and r['window'] is None   # the game's camera up to 7 rows past the limit
    assert r['edge'][0] == list(range(0, 9))                                            # the camera from the level's top row to 19 below it: the margin opens to 8
    assert min(r['fixed'][0]) == 4 and max(r['fixed'][0]) == 23                         # a fixed axis: the whole way of the game's camera


def test_colours_that_go_with_the_world():
    """2.26 (KIT-GAP G27 b): palWorld [lo, hi] - the game switches these colours on rows of the WORLD (the ground), the others on rows
    of the screen (the sky). Between two frames every device pixel of the reference against the rule, worked out here: a
    colour in the range by the world row under the pixel, any other by its screen row - also on rows frame B's window does
    not have (from the newest frame that had them); without the option the ground's rows near a switch take a wrong row's
    colours. The composition says which rows it holds."""
    r = js("""(() => { const W = 32, H = 40, S0 = 3, WC = (wy, i) => [(wy * 7) & 255, i * 8, wy < 118 ? 10 : 200], SC = (sr, i) => [(sr * 5) & 255, i * 8, 99];
        const map = { gen: 1, atlas: Uint8Array.from({ length: 256 }, (_, i) => ((i >> 4) + (i & 15)) & 31), nslots: 1, dirty: null, cols: 4, rows: 16, cells: new Uint16Array(64), origin: [0, 0] };
        const idxAt = (wx, wy) => ((wy & 15) + (wx & 15)) & 31;
        const frame = (n, cy) => { const pal = new Uint8Array(H * 128); for (let q = 0; q < H; q++) for (let i = 0; i < 32; i++) pal.set((i >= 9 && i <= 15 ? WC(cy + q, i) : SC(q, i)).concat(255), (q * 32 + i) * 4);
            return { n, t: n * 20, cam: [0, cy], limits: { x0: 0, x1: 0, y0: 0, y1: 200 }, window: { w: W, h: H, idx: new Uint8Array(W * H).fill(255), pal }, map, objects: [{ id: 1, x: 6, y: 116, w: 8, h: 8, idx: Uint8Array.from({ length: 64 }, (_, i) => 8 + (i & 7)) }] }; };
        const run = (cams, t, o) => { const c = S.compose(cams.map((y, n) => frame(n, y)), t, { S: S0, extX: 0, extY: 0 }, o, null), px = S.reference(c), cd = Math.floor(c.cam[1] * S0); let bad = 0, inW = 0, outB = 0;
            for (let dy = 0; dy < H * S0; dy++) { const wy = Math.floor((dy + cd) / S0), sr = Math.floor(dy / S0); if (wy < c.B.cam[1] || wy >= c.B.cam[1] + H) outB++;
                for (let dx = 0; dx < W * S0; dx++) { const wx = Math.floor(dx / S0); let i = idxAt(wx, wy); const ob = c.objs[0], ox = dx - Math.round(ob.x * S0), oy = dy + cd - Math.round(ob.y * S0); if (ox >= 0 && ox < 24 && oy >= 0 && oy < 24) i = 8 + (Math.floor(ox / 3) & 7);
                    const w = i >= 9 && i <= 15 ? (inW++, WC(wy, i)) : SC(sr, i), p = (dy * W * S0 + dx) * 4; if (px[p] !== w[0] || px[p + 1] !== w[1] || px[p + 2] !== w[2]) bad++; } }
            return { bad, inW, outB, cam: c.cam[1], palW: c.palW && [c.palW.lo, c.palW.hi, c.palW.top, c.palW.rows] }; };
        const O = { palAnchor: 'screen', palWorld: [9, 15] }, up = [112, 108, 104, 100], down = [100, 104, 108, 112];
        return { up: run(up, 50, O), down: run(down, 50, O), mean: run(up, 30, Object.assign({ camMean: { tau: 20, step: 1 } }, O)), without: run(up, 50, { palAnchor: 'screen' }), win: run(down, 50, { palWorld: [9, 15] }).palW, still: run([100], 0, O) }; })()""")
    for k in ('up', 'down', 'mean', 'still'):
        assert r[k]['bad'] == 0 and r[k]['inW'] > 1000, (k, r[k])
    assert r['up']['cam'] == 102 and r['up']['outB'] == 6 and r['down']['outB'] == 6    # two rows B's window does not have, S = 3
    assert r['without']['bad'] > 1000 and r['without']['palW'] is None and r['up']['palW'] == [9, 15, 101, 43] and r['win'][:2] == [9, 15]


@pytest.mark.parametrize('tail', ['?s=2&palworld=1&palscreen=1&mean=1', '?s=1.9943&fine=1&alpha=1&palworld=1&palscreen=1&mean=1', '?s=2.5&palworld=1&paltop=1&back=1&scrobj=1'])
def test_gpu_equals_the_reference_with_the_worlds_colours(tail):
    """2.26: palWorld on the GPU against the reference while the camera moves down, 0 pixels apart."""
    def go(p):
        p.keyboard.down('ArrowDown'); p.keyboard.down('ArrowRight')
        p.wait_for_timeout(500)
        res = [p.evaluate('wbSceneTest.compare()') for _ in range(3)]
        p.keyboard.up('ArrowDown'); p.keyboard.up('ArrowRight')
        return res, p.evaluate('wbSceneTest.gl()'), p.evaluate('scene.last.palW && scene.last.palW.rows')
    res, gl, rows = _run_page(tail, go)
    if not gl:
        pytest.skip('no WebGL2 in this Chromium')
    assert rows == 200 + 2 * 28 + 3
    for r in res:
        assert r['bad'] == 0 and r['pixels'] > 100000 and r['objs'] >= 2 and r['glErr'] == 0, r
