"""wb-kresba.js 1.0 (kit 1.0.87), 1.1 (kit 1.0.100: the view at compose()'s cam with margins, hardware sprites, the window layer), 1.2 (kit 1.0.101: palAnchor 'screen'): wb-scene's composition drawn from the game's state (decision 2026-11-17, docs/WB-KRESBA.md).
At a whole camera, alpha 1 and whole device pixels it is wb-scene's reference picture pixel for pixel; the shadow / flash
colours, the foreground cover, the extras after an object and a fractional camera are checked on their own pixels."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from arek import web

WEB = Path(web.__file__).parent

PAGE = r"""
(() => {
  const W = 48, H = 32, CY = 100, S = 2;
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
  const idx = new Uint8Array(W * H); for (let i = 0; i < idx.length; i++) idx[i] = Math.floor(rnd() * 16);
  const pal = new Uint8Array(H * 32 * 4);
  for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = (c * 8 + r) & 255; pal[q + 1] = (r * 7) & 255; pal[q + 2] = (c * 3 + 50) & 255; pal[q + 3] = 255; }
  const pic = (w, h, f) => { const a = new Uint8Array(w * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) a[y * w + x] = f(x, y); return a; };
  const ob1 = { id: 8, w: 6, h: 5, idx: pic(6, 5, (x, y) => (x + y) % 4 === 0 ? 255 : 16 + ((x * 3 + y) % 15)), x: 10, y: CY + 5, pass: 0 };
  const ob2 = { id: 16, w: 8, h: 3, idx: pic(8, 3, (x, y) => 17 + ((x + y) % 7)), x: 2, y: CY + 1, pass: 0, screen: true };
  const frame = (cam) => ({ n: 1, t: 0, cam, limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx, pal }, objects: [ob1, ob2], sprites: [] });
  const terrain = (cy) => (wy, x0, w, out) => { const y = wy - cy; if (y < 0 || y >= H) return false; for (let i = 0; i < w; i++) { const x = x0 + i; out[i] = x >= 0 && x < W ? idx[y * W + x] : 0; } return true; };
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const draw = (c, game, opt) => { cv.width = Math.round(c.W * S); cv.height = Math.round(c.H * S); const g = cv.getContext('2d'); const r = K.paint(g, c, S, game, opt);
    return { px: g.getImageData(0, 0, cv.width, cv.height).data, r }; };
  const out = {};
  // 1. the reference: whole camera, alpha 1, whole device pixels
  const c = WBSCENE.compose([frame([0, CY])], 0, { S, extX: 0, extY: 0 }, {}, null), ref = WBSCENE.reference(c);
  const a = draw(c, { terrain: terrain(CY) }, { subpixel: false });
  let bad = 0; for (let i = 0; i < ref.length; i++) if (ref[i] !== a.px[i]) bad++;
  out.ref = { bad, n: ref.length, objs: c.objs.length, pos: a.r.pos };
  const at = (px, x, y) => Array.from(px.slice((y * c.W * S + x) * 4, (y * c.W * S + x) * 4 + 3));
  const palAt = (row, col) => Array.from(pal.slice((row * 32 + col) * 4, (row * 32 + col) * 4 + 3));
  // 2. a shadow (colour 0 of the row) and a flash (colour 9): object 8's pixel (1, 0) at world (11, 105) = window row 5
  const sh = draw(c, { terrain: terrain(CY), op: (ob) => ob.id === 8 ? 1 : ob.id === 16 ? 2 : 0 }, { subpixel: false });
  out.shadow = [at(sh.px, 11 * S, 5 * S), palAt(5, 0)];
  out.flash = [at(sh.px, 2 * S, 1 * S), palAt(1, 9)];
  // 3. behind the foreground: columns 11-12 covered - object 8's pixels there show the terrain
  const cov = draw(c, { terrain: terrain(CY), behind: (ob) => ob.id === 8, cover: (wy, x0, w, o) => { for (let i = 0; i < w; i++) o[i] = x0 + i === 11 || x0 + i === 12 ? 1 : 0; return true; } }, { subpixel: false });
  out.cover = [at(cov.px, 11 * S, 5 * S), palAt(5, idx[5 * W + 11]), at(cov.px, 13 * S, 5 * S), at(a.px, 13 * S, 5 * S)];
  // 4. after(): a 1 x 1 picture of colour 5 at the object's anchor + (2, 1), the object's palette rows
  const af = draw(c, { terrain: terrain(CY), after: (ob, put) => { if (ob.id === 8) put({ pix: new Uint8Array([5]), w: 1, h: 1, ox: 0, oy: 0 }, 'dot', 1, 2, 1); } }, { subpixel: false });
  out.after = [at(af.px, 12 * S, 6 * S), palAt(6, 5)];
  // 5. a fractional camera, a quarter of a game row: S = 2 -> half a device row, the two rows blended half and half
  const cf = WBSCENE.compose([frame([0, CY])], 0, { S, extX: 0, extY: 0 }, {}, null); cf.cam = [0, CY + 0.25];
  const fr = draw(cf, { terrain: terrain(CY) }, { subpixel: false });
  const col = 30, y0 = 20;   // device row 20 of the view at camera +0.5 device px: game row 10 (rows 20, 21 of row 10), blended with row 11 below
  out.blend = [at(fr.px, col * S, y0 + 1), palAt(10, idx[10 * W + col]), palAt(11, idx[11 * W + col])];
  // 6. a fractional camera on x (Turrican scrolls both ways): a quarter of a game column - device column 2 col + 1 blends col and col + 1
  const cx = WBSCENE.compose([frame([0, CY])], 0, { S, extX: 0, extY: 0 }, {}, null); cx.cam = [0.25, CY];
  const fx = draw(cx, { terrain: terrain(CY) }, { subpixel: false });
  out.blendX = [at(fx.px, col * S + 1, 8 * S), palAt(8, idx[8 * W + col]), palAt(8, idx[8 * W + col + 1]), at(fx.px, col * S, 8 * S)];
  // 7. a thing composed with the camera (wb-scene 2.25, objects[].withCamera): drawn where the reference draws it - the same picture
  // as without the flag here, one frame and a whole camera - and still behind the foreground, which a thing on the screen is not asked
  const fw = frame([0, CY]); fw.objects = [Object.assign({}, ob1, { withCamera: true }), ob2];
  const cw = WBSCENE.compose([fw], 0, { S, extX: 0, extY: 0 }, {}, null), refw = WBSCENE.reference(cw), aw = draw(cw, { terrain: terrain(CY) }, { subpixel: false });
  let badw = 0, other = 0; for (let i = 0; i < refw.length; i++) { if (refw[i] !== aw.px[i]) badw++; if (aw.px[i] !== a.px[i]) other++; }
  const game = { terrain: terrain(CY), behind: (ob) => ob.id === 8, cover: (wy, x0, w, o) => { for (let i = 0; i < w; i++) o[i] = x0 + i === 11 || x0 + i === 12 ? 1 : 0; return true; } };
  const covw = draw(cw, game, { subpixel: false }), e8 = cw.objs.find((e) => e.o.id === 8);
  const scr = Object.assign({}, cw, { objs: cw.objs.map((e) => (e === e8 ? Object.assign({}, e, { wcam: false }) : e)) }), covs = draw(scr, game, { subpixel: false });   // anchored on the screen by its pair: as before 1.5
  out.withCam = { bad: badw, other, flags: [e8.sx, e8.sy, !!e8.wcam], cover: [at(covw.px, 11 * S, 5 * S), palAt(5, idx[5 * W + 11]), at(covw.px, 13 * S, 5 * S), at(a.px, 13 * S, 5 * S)],
                  screen: [at(covs.px, 11 * S, 5 * S), at(a.px, 11 * S, 5 * S)] };
  return out;
})()
"""


def test_version_and_files():
    node = shutil.which('node')
    if not node:
        pytest.skip('no node')
    r = subprocess.run([node, '-e', "const K = require(%s); console.log(JSON.stringify([K.VERSION, typeof K.create, K.usedOf(new Uint8Array([1, 255, 3]))]))"
                        % json.dumps(str(WEB / 'wb-kresba.js'))], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == ['1.8', 'function', 10] and 'wb-kresba.js' in web.FILES


def test_kresba_is_the_reference_and_its_colours_cover_and_blend():
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    ref = out['ref']
    assert ref['bad'] == 0 and ref['n'] == 48 * 2 * 32 * 2 * 4 and ref['objs'] == 2, ref
    assert sorted(p[0] for p in ref['pos']) == [8, 16] and [p for p in ref['pos'] if p[0] == 8][0][1:] == [10, 105]   # where each object was drawn: its logical anchor
    assert out['shadow'][0] == out['shadow'][1] and out['flash'][0] == out['flash'][1], out
    assert out['cover'][0] == out['cover'][1] and out['cover'][2] == out['cover'][3], out['cover']   # covered: the terrain; next to it the object as before
    assert out['after'][0] == out['after'][1], out['after']
    wc = out['withCam']                                                                # wb-kresba 1.5: a thing composed with the camera
    assert wc['bad'] == 0 and wc['other'] == 0 and wc['flags'] == [True, True, True], wc
    assert wc['cover'][0] == wc['cover'][1] and wc['cover'][2] == wc['cover'][3], wc   # the foreground covers it as any thing of the world
    assert wc['screen'][0] == wc['screen'][1], wc                                      # a thing on the screen by its pair: not covered, as before
    got, a, b2 = out['blend']
    assert all(abs(g - (x + y) / 2) <= 1 for g, x, y in zip(got, a, b2)) and a != b2, out['blend']
    got, a, b2, left = out['blendX']
    assert all(abs(g - (x + y) / 2) <= 1 for g, x, y in zip(got, a, b2)) and a != b2 and left == a, out['blendX']


PAGE11 = r"""
(() => {
  // 1.1 (Turrican II KIT-GAP): margins (ext), hardware sprites, the window layer - each the reference pixel for pixel
  const W = 48, H = 32, CX = 20, CY = 100, S = 2;
  let seed = 11; const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
  const idx = new Uint8Array(W * H); for (let i = 0; i < idx.length; i++) idx[i] = 1 + Math.floor(rnd() * 15);
  const pal = new Uint8Array(H * 32 * 4);   // colour 0 black: the reference shows black where nothing is, the terrain's false is colour 0
  for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = c ? (c * 8 + r) & 255 : 0; pal[q + 1] = c ? (r * 7 + 1) & 255 : 0; pal[q + 2] = c ? (c * 3 + 50) & 255 : 0; pal[q + 3] = 255; }
  const pic = (w, h, f) => { const a = new Uint8Array(w * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) a[y * w + x] = f(x, y); return a; };
  const ob = { id: 8, w: 6, h: 5, idx: pic(6, 5, (x, y) => (x + y) % 4 === 0 ? 255 : 16 + ((x * 3 + y) % 15)), x: CX + 10, y: CY + 5, pass: 0 };
  const sprW = { k: 1, h: 6, idx: pic(16, 6, (x, y) => x < 5 && y > 0 ? 17 + ((x + y) % 3) : 255), x: 30, y: 7 };            // with the ground
  const sprS = { k: 0, h: 3, idx: pic(16, 3, (x, y) => x > 9 ? 25 + y : 255), x: 2, y: 2, screen: true };                    // fixed on the screen
  const over = new Uint8Array(W * H).fill(255); for (let x = 3; x < 9; x++) over[4 * W + x] = 30;
  const frame = (sprites, ov) => ({ n: 1, t: 0, cam: [CX, CY], limits: { x0: -100, x1: 100, y0: 0, y1: 1000 }, window: Object.assign({ w: W, h: H, idx, pal }, ov ? { over: ov } : {}), objects: [ob], sprites });
  const terrain = (wy, x0, w, out) => { const y = wy - CY; if (y < 0 || y >= H) return false; for (let i = 0; i < w; i++) { const x = x0 + i - CX; out[i] = x >= 0 && x < W ? idx[y * W + x] : 0; } return true; };
  const junk = (wy, x0, w, out) => { const y = wy - CY; if (y < 0 || y >= H) return false; for (let i = 0; i < w; i++) { const x = x0 + i - CX; out[i] = x >= 0 && x < W ? 7 : 0; } return true; };
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const cmp = (c, game, opt) => { const ref = WBSCENE.reference(c); cv.width = Math.round(c.W * S); cv.height = Math.round(c.H * S); const g = cv.getContext('2d'); K.paint(g, c, S, game, Object.assign({ subpixel: false }, opt));
    const px = g.getImageData(0, 0, cv.width, cv.height).data; let bad = 0; for (let i = 0; i < ref.length; i++) if (ref[i] !== px[i]) bad++; return { bad, n: ref.length, px, W: c.W }; };
  const out = {};
  const c1 = WBSCENE.compose([frame([])], 0, { S, extX: 8, extY: 4 }, {}, null);
  out.margins = (({ bad, n }) => ({ bad, n, cam: c1.cam }))(cmp(c1, { terrain }));
  const c2 = WBSCENE.compose([frame([sprW, sprS])], 0, { S, extX: 8, extY: 4 }, {}, null);
  const s2 = cmp(c2, { terrain }), s2off = cmp(c2, { terrain }, { sprites: false });
  out.sprites = { bad: s2.bad, sprs: c2.sprs.length, off: s2off.bad, drawn: K.st.sprs };
  const c3 = WBSCENE.compose([frame([], over)], 0, { S, extX: 8, extY: 4 }, {}, null);
  out.over = { on: cmp(c3, { terrain }, { window: 'over' }).bad, off: cmp(c3, { terrain }).bad, all: cmp(c3, { terrain: junk }, { window: 'all' }).bad, junkOver: cmp(c3, { terrain: junk }, { window: 'over' }).bad };
  return out;
})()
"""


def test_kresba_1_1_margins_sprites_and_the_window_are_the_reference():
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE11)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    m = out['margins']
    assert m['bad'] == 0 and m['n'] == 64 * 2 * 40 * 2 * 4 and m['cam'] == [12, 96], m   # 1.0 drew the view ext px off (23 204 bytes in this probe)
    sp = out['sprites']
    assert sp['bad'] == 0 and sp['sprs'] == 2 and sp['off'] > 0 and sp['drawn'] >= 2, sp   # both sprites as the reference; without them it differs
    ov = out['over']
    assert ov['on'] == 0 and ov['off'] > 0 and ov['all'] == 0 and ov['junkOver'] > 0, ov   # 'over' / 'all' = the reference's playfield; default off


PAGE12 = r"""
(() => {
  // 1.2 (Turrican II KIT-GAP): palAnchor 'screen' - the camera between two frames, 1.5 game rows from frame B's; S = 2 puts it on a
  // whole device row, so one game row spans two screen rows; the terrain, an object with the ground and a sprite - the reference pixel for pixel
  const W = 48, H = 32, S = 2, CA = 100, CB = 103;
  const f = (wx, wy) => 1 + ((wx * 3 + wy * 7) % 15);
  const pal = new Uint8Array(H * 32 * 4);
  for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = c ? (c * 8 + r * 5) & 255 : 0; pal[q + 1] = c ? (r * 7 + 1) & 255 : 0; pal[q + 2] = c ? (c * 3 + 50) & 255 : 0; pal[q + 3] = 255; }
  const win = (cy) => { const a = new Uint8Array(W * H); for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) a[y * W + x] = f(x, cy + y); return a; };
  const pic = (w, h, g) => { const a = new Uint8Array(w * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) a[y * w + x] = g(x, y); return a; };
  const obi = pic(6, 5, (x, y) => 16 + ((x * 3 + y) % 15));
  const spi = pic(16, 4, (x, y) => x < 5 ? 20 + y : 255);
  // object 8 on the game-row grid (device row 20), object 9 off it (device row 21: each of its rows on two screen rows), the sprite off it too (15)
  const frame = (cy, t, oy, sy, bare) => ({ n: t, t, cam: [0, cy], limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx: win(cy), pal },
    objects: bare ? [] : [{ id: 8, w: 6, h: 5, idx: obi, x: 10, y: oy, pass: t }, { id: 9, w: 6, h: 5, idx: obi, x: 20, y: oy + 1 + (t ? 1 : 0), pass: t }],
    sprites: bare ? [] : [{ k: 0, h: 4, idx: spi, x: 30, y: sy }] });
  const fr = [frame(CA, 0, 110, 7), frame(CB, 10, 113, 8)], bare = [frame(CA, 0, 0, 0, true), frame(CB, 10, 0, 0, true)];
  const terrain = (wy, x0, w, out) => { if (wy < CB || wy >= CB + H) return false; for (let i = 0; i < w; i++) { const x = x0 + i; out[i] = x >= 0 && x < W ? f(x, wy) : 0; } return true; };
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const cmp = (c, opt) => { const ref = WBSCENE.reference(c); cv.width = Math.round(c.W * S); cv.height = Math.round(c.H * S); const g = cv.getContext('2d'); K.paint(g, c, S, { terrain }, Object.assign({ subpixel: false }, opt));
    const px = g.getImageData(0, 0, cv.width, cv.height).data; let bad = 0; for (let i = 0; i < ref.length; i++) if (ref[i] !== px[i]) bad++; return bad; };
  const out = {};
  const cs = WBSCENE.compose(fr, 5, { S, extX: 0, extY: 0 }, { palAnchor: 'screen' }, null);
  out.screen = { blend: cmp(cs, {}), plain: cmp(cs, { blend: false }), cam: cs.cam, palScreen: cs.palScreen, objs: cs.objs.length, sprs: cs.sprs.length,
                 ys: cs.objs.map((e) => e.y).concat(cs.sprs.map((e) => e.y)) };
  const cw = WBSCENE.compose(bare, 5, { S, extX: 0, extY: 0 }, {}, null);
  out.world = { bad: cmp(cw, {}), palScreen: cw.palScreen };
  out.differ = (() => { const a = WBSCENE.reference(cs), b = WBSCENE.reference(cw); let n = 0; for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) n++; return n; })();
  return out;
})()
"""


def test_kresba_1_2_pal_anchor_screen_is_the_reference():
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE12)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    s = out['screen']
    assert s['cam'] == [0, 101.5] and s['palScreen'] == 0 and s['objs'] == 2 and s['sprs'] == 1 and s['ys'] == [111.5, 113, 109], s
    assert s['blend'] == 0 and s['plain'] == 0, s                # screen rows: the terrain by device row, the objects and the sprite by the rows they are on
    assert out['world']['bad'] == 0 and out['world']['palScreen'] is None, out['world']   # world rows (1.1): the terrain unchanged
    assert out['differ'] > 0, out                                  # the two anchors really colour differently here


PAGE13 = r"""
(() => {
  // 1.3 (Shadow of the Beast III): layers with a camera of their own under and over a ground with holes - against a composition
  // worked out here pixel by pixel from the rules (not by the module): colour 0 of the row, the layers that are not `over` bottom
  // up, the ground (not on a `cut` band), the layers that are `over`, each with the palette of its screen row
  const W = 48, H = 32, CX = 20, CY = 100, S = 2, EX = 8, EY = 4;
  let seed = 13; const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
  const pal = new Uint8Array(H * 32 * 4);   // every row its own colours, colour 0 a gradient
  for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = (c * 8 + r * 3) & 255; pal[q + 1] = (r * 7 + c) & 255; pal[q + 2] = (c * 5 + 40 + r) & 255; pal[q + 3] = 255; }
  const ground = (wx, wy) => { const x = wx - CX, y = wy - CY; if (x < 0 || x >= W || y < 0 || y >= H) return 255; return ((x >> 2) + (y >> 2)) % 3 === 0 ? 255 : 1 + ((x * 7 + y * 3) % 7); };   // holes in blocks of 4
  const terrain = (wy, x0, w, out) => { let any = false; for (let i = 0; i < w; i++) { out[i] = ground(x0 + i, wy); if (out[i] !== 255) any = true; } return any; };
  const clouds = new Uint8Array(16 * 6); for (let i = 0; i < clouds.length; i++) clouds[i] = rnd() < 0.4 ? 255 : 16 + Math.floor(rnd() * 8);
  const hills = (x, y) => { const p = ((x % 8) + 8) % 8; return y < 12 || y >= 20 ? 255 : p < (y - 11) ? 24 + (p & 3) : 255; };   // a period of 8, rows 12-19 of the layer
  const floor = (x, y) => ((x + y) % 5 === 0 ? 255 : 8 + (((x >> 1) + y) % 6));
  const layerPix = (L, ly, x0, w, out) => { const f = L.id === 'hills' ? hills : L.id === 'floor' ? floor : null; if (!f) return false; for (let i = 0; i < w; i++) out[i] = f(x0 + i, ly); return true; };
  const frame = (t, cam, lc) => ({ n: t + 1, t, cam, limits: { x0: -1000, x1: 1000, y0: 0, y1: 1000 }, window: { w: W, h: H, idx: new Uint8Array(W * H).fill(255), pal }, objects: [], sprites: [],
    layers: [{ id: 'clouds', cam: [lc[0], -5], w: 16, h: 6, idx: clouds, origin: [0, 0], wrap: 'x' },           // its row 0 on window row 5
             { id: 'hills', cam: [lc[1], 0], band: [12, 20] },
             { id: 'floor', cam: [lc[2], 3], band: [26, 32], over: true, cut: true }] });
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const draw = (c, opt) => { cv.width = Math.round(c.W * S); cv.height = Math.round(c.H * S); const g = cv.getContext('2d'); K.paint(g, c, S, { terrain, layer: layerPix }, Object.assign({ subpixel: false }, opt)); return g.getImageData(0, 0, cv.width, cv.height).data; };
  // the rules, for cameras on whole DEVICE pixels: a view's device pixel (dx, dy) -> [r, g, b]; a camera's game px at it = floor((d + cam * S) / S)
  const want = (c, dx, dy) => { const wr = (dy >> 1) - EY, row = Math.min(Math.max(wr, 0), H - 1), col = (ix) => Array.from(pal.slice((row * 32 + ix) * 4, (row * 32 + ix) * 4 + 3));
    const gp = (cam, d) => Math.floor((d + Math.round(cam * S)) / S);
    const lay = (L) => { if (L.band && (wr < L.band[0] || wr >= L.band[1])) return 255; const x = gp(L.cam[0], dx), y = gp(L.cam[1], dy);
      if (L.id === 'clouds') return y < 0 || y >= 6 ? 255 : clouds[y * 16 + (((x % 16) + 16) % 16)]; return L.id === 'hills' ? hills(x, y) : floor(x, y); };
    let out = col(0);
    for (const L of c.layers) if (!L.over) { const ix = lay(L); if (ix !== 255) out = col(ix); }
    const cut = c.layers.some((L) => L.cut && wr >= L.band[0] && wr < L.band[1]);
    if (!cut) { const ix = ground(gp(c.cam[0], dx), gp(c.cam[1], dy)); if (ix !== 255) out = col(ix); }
    for (const L of c.layers) if (L.over) { const ix = lay(L); if (ix !== 255) out = col(ix); }
    return out; };
  const cmp = (c, px) => { let bad = 0, first = null; for (let dy = 0; dy < c.H * S; dy++) for (let dx = 0; dx < c.W * S; dx++) { const w = want(c, dx, dy), o = (dy * c.W * S + dx) * 4;
      if (px[o] !== w[0] || px[o + 1] !== w[1] || px[o + 2] !== w[2] || px[o + 3] !== 255) { bad++; if (!first) first = [dx, dy, Array.from(px.slice(o, o + 4)), w]; } } return { bad, first, n: c.W * S * c.H * S }; };
  const at = (px, c, dx, dy) => Array.from(px.slice((dy * c.W * S + dx) * 4, (dy * c.W * S + dx) * 4 + 3));
  const out = {};
  // 1. whole cameras, margins: every pixel by the rules
  const c1 = WBSCENE.compose([frame(0, [CX, CY], [3, 5, 40])], 0, { S, extX: EX, extY: EY }, {}, null);
  const p1 = draw(c1); out.whole = cmp(c1, p1); out.cams = c1.layers.map((L) => L.cam);
  // what each part adds (the counts of view pixels that show it by the rules): all of them are there
  const count = (f) => { let n = 0; for (let gy = 0; gy < c1.H; gy++) for (let gx = 0; gx < c1.W; gx++) if (f(gx, gy)) n++; return n; };
  out.parts = { clouds: count((gx, gy) => gy - EY >= 5 && gy - EY < 11 && clouds[(gy - EY - 5) * 16 + ((((3 - EX + gx) % 16) + 16) % 16)] !== 255 && ground(c1.cam[0] + gx, c1.cam[1] + gy) === 255),
                hills: count((gx, gy) => gy - EY >= 12 && gy - EY < 20 && hills(c1.layers[1].cam[0] + gx, c1.layers[1].cam[1] + gy) !== 255 && ground(c1.cam[0] + gx, c1.cam[1] + gy) === 255),
                floor: count((gx, gy) => gy - EY >= 26 && floor(c1.layers[2].cam[0] + gx, c1.layers[2].cam[1] + gy) !== 255) };
  // 2. the same without blend, and with the screen's palette rows (palAnchor 'screen')
  out.noblend = cmp(c1, draw(c1, { blend: false })).bad;
  const c2 = WBSCENE.compose([frame(0, [CX, CY], [3, 5, 40])], 0, { S, extX: EX, extY: EY }, { palAnchor: 'screen' }, null);
  out.screen = cmp(c2, draw(c2)).bad; out.palScreen = c2.palScreen;
  // 3. between two frames: the camera 4 px on, the clouds 2, the hills 1, the floor 6 - at half time each is half way: the hills
  //    half a game px = one device px (S = 2), every camera on whole device pixels
  const fa = frame(0, [CX, CY], [3, 5, 40]), fb = frame(20, [CX + 4, CY], [5, 6, 46]);
  const c3 = WBSCENE.compose([fa, fb], 10, { S, extX: EX, extY: EY }, { palAnchor: 'screen' }, null);
  out.half = { cam: c3.cam, cams: c3.layers.map((L) => L.cam), bad: cmp(c3, draw(c3)).bad };
  // 4. a layer at a fraction: the hills a quarter of a game px on (half a device px) - a device pixel is half its own colour and
  //    half its right neighbour's, each over what is under THEM (a hole in one copy lets the clouds / the row's colour 0 through)
  const c4 = WBSCENE.compose([frame(0, [CX, CY], [3, 5.25, 40])], 0, { S, extX: EX, extY: EY }, {}, null);
  const p4 = draw(c4), c4a = WBSCENE.compose([frame(0, [CX, CY], [3, 5, 40])], 0, { S, extX: EX, extY: EY }, {}, null);
  let worst = 0, mixed = 0;
  // the hills' camera 5.25 game px = 10.5 device px: a device pixel is the mean of the pictures with the hills at 10 and at 11
  // device px (cameras 5 and 5.5), each whole picture by the rules
  const c4h = WBSCENE.compose([frame(0, [CX, CY], [3, 5.5, 40])], 0, { S, extX: EX, extY: EY }, {}, null);
  for (let dy = (EY + 12) * 2; dy < (EY + 20) * 2; dy++) for (let dx = 0; dx < c4.W * S; dx++) { const a0 = want(c4a, dx, dy), b0 = want(c4h, dx, dy), g0 = at(p4, c4, dx, dy);
      for (let i = 0; i < 3; i++) worst = Math.max(worst, Math.abs(g0[i] - (a0[i] + b0[i]) / 2));
      if (a0[0] !== b0[0] || a0[1] !== b0[1]) mixed++; }
  out.frac = { worst, mixed, cam: c4.layers[1].cam };
  // 6. the VIEW at a fraction on both axes (a quarter of a game px = half a device px each way) with the screen's palette rows: the
  //    ground with its holes is the mean of its four whole-device-pixel copies, the layers stand (their cameras are whole)
  const c6 = WBSCENE.compose([frame(0, [CX, CY], [3, 5, 40])], 0, { S, extX: EX, extY: EY }, { palAnchor: 'screen' }, null), base = c6.cam.slice();
  const at6 = (ox, oy) => Object.assign({}, c6, { cam: [base[0] + ox, base[1] + oy] }), q6 = [at6(0, 0), at6(0.5, 0), at6(0, 0.5), at6(0.5, 0.5)];
  c6.cam = [base[0] + 0.25, base[1] + 0.25]; const p6 = draw(c6); let worst6 = 0, mixed6 = 0;
  for (let dy = 0; dy < c6.H * S; dy++) for (let dx = 0; dx < c6.W * S; dx++) { const ws = q6.map((q) => want(q, dx, dy)), g = at(p6, c6, dx, dy);
      for (let i = 0; i < 3; i++) worst6 = Math.max(worst6, Math.abs(g[i] - (ws[0][i] + ws[1][i] + ws[2][i] + ws[3][i]) / 4));
      if (ws.some((w) => w[0] !== ws[0][0] || w[1] !== ws[0][1])) mixed6++; }
  out.view = { worst: worst6, mixed: mixed6 };
  // 5. a ground with holes and no layers (opt.holes): colour 0 of the row in the holes; without the option the old picture (index 255 & 31)
  const plain = { n: 1, t: 0, cam: [CX, CY], limits: { x0: -1000, x1: 1000, y0: 0, y1: 1000 }, window: { w: W, h: H, idx: new Uint8Array(W * H).fill(255), pal }, objects: [], sprites: [] };
  const c5 = WBSCENE.compose([plain], 0, { S, extX: 0, extY: 0 }, {}, null);
  cv.width = W * S; cv.height = H * S; const g5 = cv.getContext('2d');
  K.paint(g5, c5, S, { terrain }, { subpixel: false, holes: true }); const h1 = at(g5.getImageData(0, 0, W * S, H * S).data, c5, 0, 0);
  K.paint(g5, c5, S, { terrain }, { subpixel: false }); const h0 = at(g5.getImageData(0, 0, W * S, H * S).data, c5, 0, 0);
  out.holes = [h1, Array.from(pal.slice(0, 3)), h0, Array.from(pal.slice(31 * 4, 31 * 4 + 3)), c5.layers];
  return out;
})()
"""


def test_layers_with_a_camera_of_their_own():
    """1.3 (kit 1.15.0, Shadow of the Beast III): the layers of wb-scene 2.20 drawn from the game's state - under the ground's
    holes and over it, on their bands of screen rows, a floor band that takes the ground off its rows, the Copper's colour 0
    under everything; every pixel against the rules at whole cameras (also with margins, without blend, with the screen's
    palette rows, half way between two frames), a layer at a fraction as the mean of its two whole-pixel copies, the view at a
    fraction on both axes as the mean of the ground's four."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE13)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    assert out['whole']['bad'] == 0 and out['whole']['n'] == (48 + 16) * 2 * (32 + 8) * 2, out['whole']
    assert out['cams'] == [[3 - 8, -5 - 4], [5 - 8, 0 - 4], [40 - 8, 3 - 4]]                 # the layers' pixel at the view's top-left
    assert min(out['parts'].values()) > 40, out['parts']                                     # every layer shows somewhere
    assert out['noblend'] == 0 and out['screen'] == 0 and out['palScreen'] == 4, out
    assert out['half']['cam'] == [20 + 2 - 8, 100 - 4] and out['half']['cams'] == [[4 - 8, -9], [5.5 - 8, -4], [43 - 8, -1]] and out['half']['bad'] == 0, out['half']
    assert out['frac']['worst'] <= 1.5 and out['frac']['mixed'] > 100 and out['frac']['cam'] == [5.25 - 8, -4], out['frac']
    assert out['view']['worst'] <= 2 and out['view']['mixed'] > 1000, out['view']
    h1, c0, h0, c31, none = out['holes']
    assert h1 == c0 and h0 == c31 and none is None, out['holes']


PAGE16 = r"""
(() => {
  // 1.6 (Shadow of the Beast III, KIT-GAP G27): colours 5-11 are the world's (palWorld), the others the screen's. The ground (1-7, holes), a sky layer
  // (16-23) and a floor that is part of the map (`ground`: 6-13, over, cut); between two frames, S = 2, every pixel by the rules
  const W = 48, H = 32, CY = 100, S = 2, LO = 5, HI = 11;
  const WC = (wy, i) => [(wy * 6) & 255, i * 9, wy < CY + 17 ? 20 : 220], SC = (sr, i) => [(sr * 7) & 255, i * 7, 120];
  const inW = (i) => i >= LO && i <= HI;
  const ground = (wx, wy) => (wx < 0 || wx >= W ? 255 : ((wx >> 2) + (wy >> 2)) % 3 === 0 ? 255 : 1 + ((wx * 7 + wy * 3) % 7));
  const terrain = (wy, x0, w, out) => { for (let i = 0; i < w; i++) out[i] = ground(x0 + i, wy); return true; };
  const sky = (x, y) => ((x + 2 * y) % 4 === 0 ? 255 : 16 + (((x >> 1) + y) & 7)), floor = (x, y) => ((x + y) % 5 === 0 ? 255 : 6 + (((x >> 1) + y) % 8));
  const layer = (L, ly, x0, w, out) => { const f = L.id === 'sky' ? sky : floor; for (let i = 0; i < w; i++) out[i] = f(x0 + i, ly); return true; };
  const obj = { id: 3, x: 9, w: 9, h: 9, idx: Uint8Array.from({ length: 81 }, (_, i) => (i % 7 === 0 ? 255 : 3 + (i % 11))) }, spr = Uint8Array.from({ length: 160 }, (_, i) => (i & 3 ? 4 + (i % 9) : 255));
  const frame = (n, cy, layers) => { const pal = new Uint8Array(H * 128); for (let r = 0; r < H; r++) for (let i = 0; i < 32; i++) pal.set((inW(i) ? WC(cy + r, i) : SC(r, i)).concat(255), (r * 32 + i) * 4);
    const idx = new Uint8Array(W * H); for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const v = ground(x, cy + y); idx[y * W + x] = v === 255 ? 0 : v; }
    return { n, t: n * 20, cam: [0, cy], limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx, pal }, objects: layers ? [] : [Object.assign({ y: CY + 12 }, obj), Object.assign({}, obj, { id: 4, x: 25, y: CY + 6, w: 9, screen: false, ground: true })],
      sprites: layers ? [] : [{ k: 0, h: 10, idx: spr, x: 34, y: 11 }],
      layers: layers ? [{ id: 'sky', cam: [n, 0], band: [0, 24] }, { id: 'floor', cam: [2 * n, cy - 60], band: [24, 32], over: true, cut: true, ground: true }] : undefined }; };
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const draw = (c, game, opt) => { cv.width = c.W * S; cv.height = c.H * S; const g = cv.getContext('2d'); K.paint(g, c, S, game, Object.assign({ subpixel: false }, opt)); return g.getImageData(0, 0, cv.width, cv.height).data; };
  const O = { palAnchor: 'screen', palWorld: [LO, HI] }, out = {};
  const want = (c, camY, dx, dy, floorY) => { const wr = dy >> 1, wy = Math.floor((dy + camY * S) / S), col = (i) => (inW(i) ? WC(wy, i) : SC(wr, i));
    let o = col(0); const a = c.layers[0], b = c.layers[1], gx = dx >> 1;
    if (wr < 24) { const i = sky(Math.floor((dx + Math.round(a.cam[0] * S)) / S), wr); if (i !== 255) o = col(i); const v = ground(gx, wy); if (v !== 255) o = col(v); }
    else { const i = floor(Math.floor((dx + Math.round(b.cam[0] * S)) / S), Math.floor((dy + Math.round(floorY * S)) / S)); if (i !== 255) o = col(i); }
    return o; };
  // 1. the layers, half way between two frames (the camera 3 px up: 1.5 px = 3 device px), the ground with its holes
  const c1 = WBSCENE.compose([frame(0, CY + 6, 1), frame(1, CY + 3, 1), frame(2, CY, 1)], 30, { S, extX: 0, extY: 0 }, O, null), p1 = draw(c1, { terrain, layer });
  let bad = 0, first = null, world = 0; for (let dy = 0; dy < H * S; dy++) for (let dx = 0; dx < W * S; dx++) { const w = want(c1, c1.cam[1], dx, dy, c1.layers[1].cam[1]), p = (dy * W * S + dx) * 4; if (w[2] !== 120) world++;
    if (p1[p] !== w[0] || p1[p + 1] !== w[1] || p1[p + 2] !== w[2]) { bad++; if (!first) first = [dx, dy, Array.from(p1.slice(p, p + 3)), w]; } }
  out.layers = { bad, first, world, cam: c1.cam[1], floor: c1.layers[1].cam[1], palScreen: c1.palScreen };
  out.old = (() => { const c = WBSCENE.compose([frame(0, CY + 6, 1), frame(1, CY + 3, 1), frame(2, CY, 1)], 30, { S, extX: 0, extY: 0 }, { palAnchor: 'screen' }, null), px = draw(c, { terrain, layer }); let n = 0; for (let i = 0; i < px.length; i += 4) if (px[i] !== p1[i] || px[i + 1] !== p1[i + 1] || px[i + 2] !== p1[i + 2]) n++; return n; })();
  // 2. a quarter of a game row further: the ground's and the floor's rows are the mean of their two whole-device-row copies, each copy with its own world rows
  const c2 = Object.assign({}, c1, { cam: [0, c1.cam[1] + 0.25], layers: [c1.layers[0], Object.assign({}, c1.layers[1], { cam: [c1.layers[1].cam[0], c1.layers[1].cam[1] + 0.25] })] });
  const p2 = draw(c2, { terrain, layer }); let worst = 0, mixed = 0;
  const only = (c, camY, dx, dy, fy) => want(c, camY, dx, dy, fy), y0 = c1.cam[1], f0 = c1.layers[1].cam[1];
  for (let dy = 0; dy < H * S; dy++) for (let dx = 0; dx < W * S; dx++) { const a = only(c1, y0, dx, dy, f0), b = only(c1, y0 + 0.5, dx, dy, f0 + 0.5), p = (dy * W * S + dx) * 4;
    const hole = (dy >> 1) >= 24 && (a[1] === 0 || b[1] === 0); if (hole) continue; for (let i = 0; i < 3; i++) worst = Math.max(worst, Math.abs(p2[p + i] - (a[i] + b[i]) / 2)); if (a[0] !== b[0]) mixed++; }
  out.frac = { worst, mixed };
  // 3. objects and a sprite over a ground without layers: the reference, pixel for pixel - by the screen's rows and by the window's
  const solid = { terrain: (wy, x0, w, o) => { for (let i = 0; i < w; i++) { const v = ground(x0 + i, wy); o[i] = v === 255 ? 0 : v; } return true; } };
  const cmp = (o, t, win) => { const c = WBSCENE.compose([frame(0, CY + 6), frame(1, CY + 3), frame(2, CY)], t, { S, extX: 0, extY: 0 }, o, null), ref = WBSCENE.reference(c), px = draw(c, solid); let n = 0, m = 0;
    for (let dy = 0; dy < H * S; dy++) { const wy = Math.floor((dy + c.cam[1] * S) / S); if (wy >= c.B.cam[1] + H) continue; for (let dx = 0; dx < W * S; dx++) { const p = (dy * W * S + dx) * 4; m++; if (px[p] !== ref[p] || px[p + 1] !== ref[p + 1] || px[p + 2] !== ref[p + 2]) n++; } } return [n, m, c.objs.length, c.sprs.length]; };
  out.things = [cmp(O, 30), cmp(O, 40), cmp({ palWorld: [LO, HI] }, 30), cmp({ palAnchor: 'screen' }, 30)];
  return out;
})()
"""


def test_colours_that_go_with_the_world():
    """1.6 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G27): wb-scene 2.26's palWorld drawn from the game's state - the ground, the
    layers (also one that is part of the map), the objects and the sprites: a colour of the range by the world row under the
    device pixel, any other by its screen row; at a fraction of a device row each copy with its own world rows."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE16)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    a = out['layers']
    assert a['bad'] == 0 and a['world'] > 1500 and a['cam'] == 101.5 and a['palScreen'] == 0 and a['floor'] == 41.5, a
    assert out['old'] > 500                                                              # with the whole palette on the screen's rows the ground near its switch differs
    assert out['frac']['worst'] <= 2 and out['frac']['mixed'] > 1000, out['frac']
    assert [t[0] for t in out['things']] == [0, 0, 0, 0] and all(t[1] > 5000 and t[2:] == [2, 1] for t in out['things']), out['things']


PAGE_BAND = r"""
(() => {
  // wb-scene 2.27 (Shadow of the Beast III, KIT-GAP G28): a sky of two bands that fills its rows, the view at the map's lower and upper limit
  const W = 48, H = 32, EY = 6, S = 2, pal = new Uint8Array(H * 128); for (let r = 0; r < H; r++) for (let i = 0; i < 32; i++) pal.set([r * 8, i * 8, i ? 120 : 0, 255], (r * 32 + i) * 4);
  const frame = (n, y) => ({ n, t: n * 20, cam: [0, y], limits: { x0: 0, x1: 0, y0: 0, y1: 100 }, window: { w: W, h: H, idx: new Uint8Array(W * H).fill(255), pal }, objects: [], sprites: [],
    layers: [{ id: 'a', cam: [0, -4], band: [4, 14] }, { id: 'b', cam: [0, -14], band: [14, 24] }] });
  const layer = (L, ly, x0, w, out) => { out.fill(ly < 0 || ly >= 10 ? 255 : (L.id === 'a' ? 1 : 12) + ly, 0, w); return true; };
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  return [50, 100, 0].map((y) => { const c = WBSCENE.compose([0, 1, 2, 3].map((n) => frame(n, y)), 50, { S, extX: 0, extY: EY }, { palAnchor: 'screen' }, null);
    cv.width = c.W * S; cv.height = c.H * S; const g = cv.getContext('2d'); K.paint(g, c, S, { terrain: (wy, x0, w, o) => { o.fill(255, 0, w); return true; }, layer }, { subpixel: false });
    const px = g.getImageData(0, 0, cv.width, cv.height).data; let bad = 0, seen = 0;
    for (let dy = 0; dy < cv.height; dy++) { const sr = (dy >> 1) - c.palScreen, i = sr >= 4 && sr < 24 ? (sr < 14 ? 1 + sr - 4 : 12 + sr - 14) : 0, q = (dy * cv.width + 20) * 4, r = Math.min(Math.max(sr, 0), H - 1);
      if (i) seen++; if (px[q] !== r * 8 || px[q + 1] !== i * 8 || px[q + 2] !== (i ? 120 : 0)) bad++; }
    return { scr: c.palScreen, bad, seen }; });
})()
"""


def test_a_band_shows_its_whole_picture_where_the_view_stops():
    """wb-scene 2.27 (Shadow of the Beast III's KIT-GAP G28): at a limit of the camera a band of the sky cut rows off its layer's picture and
    left the background under it. Every device row of the view against the rules, inside the map and at both limits."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE_BAND)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    assert [o['scr'] for o in out] == [6, 12, 0], out
    assert all(o['bad'] == 0 and o['seen'] == 40 for o in out), out


FAKE_DOC = r"""
const made = { cv: 0, bytes: 0, w32: 0 };
const ctx = () => ({ createImageData: (w, h) => { made.bytes += 4 * w * h; return { width: w, height: h, data: new Uint8ClampedArray(4 * w * h) }; }, putImageData() {}, drawImage() {}, clearRect() {}, fillRect() {}, save() {}, restore() {}, setTransform() {} });
const doc = { createElement: () => { made.cv++; const c = { width: 0, height: 0 }, g = ctx(); c.getContext = () => g; return c; } };
const pal = new Uint8Array(216 * 128).fill(200), page = ctx(), G = { terrain: (wy, x0, w, out) => { out.fill(255); return true; } };
const layer = (id, y0, y1, x) => ({ id, cam: [x, 0], band: [y0, y1], wrap: [1, 0], rec: { id, idx: new Uint8Array(400 * 216).fill(3), w: 400, h: 216, cam: [0, 0] } });
const comp = (n, bands, more) => Object.assign({ W: 384, H: 216, cam: [100 + n * 1.67, 50], B: { cam: [100, 50] }, ext: { x: 0, y: 0 }, palScreen: 0, objs: [], sprs: [], win: { pal, palTop: 0, w: 288, h: 192 },
  layers: bands.map((b, i) => Object.assign(layer('v' + i, b[0], b[1], n * 0.2 * (i + 1) + 0.3), i & 1 ? { cam: [n * 0.3, n * 0.13] } : {})) }, more || {});
"""


def fake(body):
    r = subprocess.run([shutil.which('node') or pytest.skip('no node'), '-e', 'const K0 = require(%s);' % json.dumps(str(WEB / 'wb-kresba.js')) + FAKE_DOC + 'console.log(JSON.stringify((() => {' + body + '})()))'],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def test_the_strips_of_layers_are_made_once():
    """1.7 (kit 1.27.0, Shadow of the Beast III's KIT-GAP G30): layers in bands of different heights made a canvas and image data for every
    strip of every paint (5 bands at 7x: 134 MB/s). Now each layer has its two canvases, which only grow, and all share one image data:
    nothing is made once every band has been drawn, also when a band's height, the fraction of the camera or the number of layers
    changes; another scale starts anew. The palettes per device row (palWorld) are used again too."""
    r = fake("""const K = K0.create(doc), A = [[0, 20], [20, 52], [52, 90], [90, 150], [150, 216]], B = [[0, 30], [30, 40], [40, 90], [90, 160]];
        const w32 = globalThis.Uint32Array; let big = 0; globalThis.Uint32Array = class extends w32 { constructor(a, ...r) { super(a, ...r); if (typeof a === 'number' && a >= 1000) big++; } };
        const palW = { lo: 5, hi: 11, top: 49, rows: 219, pal: new Uint8Array(219 * 128) }, run = (n0, n1, S, bands, more) => { const c0 = made.cv, b0 = made.bytes, w0 = big; for (let n = n0; n < n1; n++) K.paint(page, comp(n, bands(n), more), S, G, {}); return [made.cv - c0, made.bytes - b0, big - w0]; };
        const first = run(0, 20, 7, () => A), same = run(20, 80, 7, () => A), warm = run(80, 100, 7, (n) => (n & 1 ? A : B)), both = run(100, 160, 7, (n) => (n & 1 ? A : B));
        const w = run(160, 170, 7, () => A, { palW }), wsame = run(170, 200, 7, () => A, { palW }), scale = run(200, 210, 3, () => A), back = run(210, 240, 3, () => A);
        return { first, same, warm, both, w, wsame, scale, back }; """)
    assert r['first'][0] > 5 and r['same'] == [0, 0, 0] and r['both'] == [0, 0, 0], r
    assert r['w'][2] > 0 and r['wsame'] == [0, 0, 0] and r['scale'][0] > 5 and r['back'] == [0, 0, 0], r


def test_equal_rows_of_a_strip_are_copied_and_a_row_is_taken_in_pieces():
    """1.7 (KIT-GAP G31): at S device px a game px a strip has S equal rows one after another, each was filled pixel by pixel, and so was a row
    of the layer's picture. The image data of every strip against the rules, pixel by pixel: a picture narrower and wider than the view
    that repeats or not, off the view, at a fraction of a column, as a plain array, pixels from game.layer with rows of nothing,
    another palette on every row, whole and fractional scales, one copy and two."""
    r = fake("""const VW = 20, VH = 12, cols = VW + 2, P = 5, pals = new Uint8Array(VH * 128); for (let i = 0; i < pals.length; i++) pals[i] = i % 4 === 3 ? 255 : (i * 37 + (i >> 7) * 11) & 255;
        const p32 = new Uint32Array(pals.buffer), puts = []; let copies = 0; const cw = Uint32Array.prototype.copyWithin; Uint32Array.prototype.copyWithin = function (...a) { copies++; return cw.apply(this, a); };
        const D = { createElement: () => { const c = { width: 0, height: 0 }, g = Object.assign(ctx(), { putImageData(im, x, y, dx, dy, dw, dh) { if (dh) puts.push(new Uint32Array(im.data.buffer.slice(0, 4 * dw * dh))); } }); c.getContext = () => g; return c; } };
        const K = K0.create(D), mod = (a, b) => ((a % b) + b) % b, own = (ly, x) => (mod(ly, 4) === 1 ? 255 : mod(x + ly, 3) ? mod(x * 5 + ly, 32) : 255), game = { terrain: G.terrain, layer: (L, ly, x0, w, out) => { for (let i = 0; i < w; i++) out[i] = own(ly, x0 + i); return mod(ly, 4) !== 1; } };
        let bad = 0, strips = 0, cases = 0, seen = 0; const saved = {};
        for (const S of [1, 3, 7, 2.5]) for (const w of [1, P, 50]) for (const wrap of [null, [1, 0], [1, 1]]) for (const ox of [0, 7, -4, 0.25]) for (const kind of ['typed', 'array', 'layer']) for (const cam of [[0, 0], [-13, 3], [30.5, -2.3]]) {
            const h = 9, Hd = Math.round(VH * S), idx = Uint8Array.from({ length: w * h }, (_, i) => ((i * 7) % 5 ? (i * 13 + 3) & 31 : 255)), rec = { id: 'v', w, h, cam: [ox, 1], idx: kind === 'layer' ? undefined : kind === 'array' ? Array.from(idx) : idx };
            const at = (ly, x) => { if (kind === 'layer') return own(ly, x); let px = x - ox, py = ly - 1; if (wrap && wrap[0]) px = mod(px, w); if (wrap && wrap[1]) py = mod(py, h); if (px < 0 || px >= w || py < 0 || py >= h) return 255; const v = idx[py * w + px]; return v === undefined ? 0 : v; };
            const paint = (layers) => { puts.length = copies = 0; K.paint(page, { W: VW, H: VH, cam: [0, 0], B: { cam: [0, 0] }, ext: { x: 0, y: 0 }, palScreen: 0, objs: [], sprs: [], win: { pal: pals, palTop: 0, w: VW, h: VH }, layers }, S, game, { holes: true }); return copies; };
            const ground = paint([]), copied = paint([{ id: 'v', cam, band: null, wrap, rec }]) - ground;      // the ground copies its equal rows since 1.2
            const cy = Math.floor(cam[1] * S), left = Math.floor(cam[0]), want = []; for (const cd of cam[1] * S - cy > 0.002 ? [cy, cy + 1] : [cy]) { const a = new Uint32Array(cols * Hd); let any = false;
                for (let q = 0; q < Hd; q++) for (let x = 0; x < cols; x++) { const v = at(Math.floor((q + cd) * VH / Hd), left + x); if (v !== 255) { any = true; seen++; a[q * cols + x] = p32[Math.min(Math.floor(q * VH / Hd), VH - 1) * 32 + (v & 31)]; } } if (any) want.push(a); }
            cases++; strips += want.length; if (want.length !== puts.length || want.some((a, i) => a.length !== puts[i].length || a.some((v, j) => v !== puts[i][j]))) bad++; if (cam[1] === 0) (saved[S] = saved[S] || new Set()).add(copied); }
        return { bad, cases, strips, seen, saved: Object.fromEntries(Object.entries(saved).map(([k, v]) => [k, [...v]])) }; """)
    assert r['bad'] == 0 and r['cases'] == 1296 and r['strips'] > 1296 and r['seen'] > 800000, r
    assert r['saved'] == {'1': [0], '3': [24], '7': [72], '2.5': [18]}, r                          # rows of the view less the rows of the layer it shows


def test_the_images_have_a_limit_in_megabytes():
    """1.7 (KIT-GAP G30): the cache held 800 images whatever their size - 323 MB at 7x after some minutes. opt.cacheMB (default 2 MB x S x S, at
    least 16) beside the count: the least recently used go at the end of a paint, their memory at once (width = height = 0), an
    image of this paint never, whatever the paint takes; an image taken out by the page is not counted."""
    r = fake("""const K = K0.create(doc), ob = (i) => ({ id: i, key: 'k' + i, w: 32, h: 32, idx: new Uint8Array(1024).fill(1 + (i % 20)), x: 100, y: 60 }), objs = (is) => is.map((i) => ({ o: ob(i), x: 100, y: 60, scr: [0, 10], a: 256 }));
        const paint = (is, S, opt) => { K.paint(page, comp(0, [], { objs: objs(is) }), S, G, opt || {}); return [K.info().cache, Math.round(K.info().mb * 100) / 100, K.info().dropped]; };
        const one = 4 * 130 * 130 / 1048576, has = (i) => [...K.st.cache.keys()].some((k) => k.includes(':k' + i + ':'));   // an image of 32 x 32 at 4x with its border
        const o = { cacheMB: 10.5 * one }, r = {}; for (let i = 0; i < 10; i++) paint([i], 4, o);
        r.ten = paint([0], 4, o); const cv1 = [...K.st.cache.entries()].find(([k]) => k.includes(':k1:'))[1]; r.eleven = paint([10], 4, o); r.lru = [has(0), has(1), has(2), cv1.width, cv1.height];
        const many = Array.from({ length: 15 }, (_, i) => 20 + i); r.many = paint(many, 4, o); r.all = many.every(has); r.again = paint(many, 4, o); r.less = paint([20], 4, o); paint([99], 4, o); r.after = [K.info().cache, has(20), has(99)];
        for (const k of [...K.st.cache.keys()].slice(0, 5)) K.st.cache.delete(k); r.page = paint([50], 4, o);
        const K2 = K0.create(doc); for (let i = 0; i < 900; i++) K2.paint(page, comp(0, [], { objs: objs([i]) }), 1, G, {}); r.count = [K2.info().cache, K2.info().dropped];
        const K3 = K0.create(doc); for (let i = 0; i < 700; i++) K3.paint(page, comp(0, [], { objs: objs([i]) }), 4, G, {}); r.byDefault = [K3.info().mb <= 32 && K3.info().mb > 31.9, K3.info().dropped > 0]; K3.clear(); r.clear = [K3.info().cache, K3.info().mb];
        r.one = one; return r; """)
    assert r['ten'][0] == 10 and r['ten'][2] == 0 and r['eleven'][0] == 10 and r['eleven'][2] == 1
    assert r['lru'] == [True, False, True, 0, 0]                                           # 0 was used again, so 1 went, and its memory with it
    assert r['many'][0] == 15 and r['all'] and r['again'] == r['many'], r                  # more than the limit in one paint: all stay, none is made twice
    assert r['less'][0] == 15 and r['after'] == [10, True, True], r                          # nothing new was made: nothing goes; 20 was used last but one
    assert r['page'][1] <= 10.5 * r['one'] and r['page'][0] == 6, r
    assert r['count'] == [800, 100] and r['byDefault'] == [True, True] and r['clear'] == [0, 0], r


PAGE_COVER = r"""
(() => {
  // 1.8 (KIT-GAP G32): the same picture as with every object's covered pixels taken out of its own picture beforehand and no cover at all.
  // A is covered on the rows y % 3 = 0 only, B wherever the terrain is, C (not behind) nowhere; the big one is drawn first, so a small mask
  // follows a big one in the shared data
  const W = 64, H = 48, CY = 100, pal = new Uint8Array(H * 128); for (let i = 0; i < pal.length; i++) pal[i] = i % 4 === 3 ? 255 : (i * 37 + (i >> 7) * 5) & 255;
  const hill = (x, y) => (x * 3 + y * 5) % 11 < 5, rule = { A: (x, y) => y % 3 === 0 && hill(x, y), B: hill, C: () => false };
  const terrain = (wy, x0, w, out) => { for (let i = 0; i < w; i++) out[i] = hill(x0 + i, wy) ? 7 : 1; return true; };
  const pix = (w, h, k) => Uint8Array.from({ length: w * h }, (_, i) => ((i * 7 + k) % 6 ? 10 + (i + k) % 15 : 255)), th = [['B', 4, 5, 40, 30], ['A', 10, 8, 9, 7], ['B', 30, 8, 9, 7], ['C', 20, 20, 12, 9], ['A', 22, 24, 30, 12]];
  const out = {}; for (const S of [1, 2, 3, 7]) {
    const K = WBKRESBA.create(document), asked = new Set(), draw = (pre) => { const cv = document.createElement('canvas'); cv.width = W * S; cv.height = H * S; const g = cv.getContext('2d');
      const objects = th.map(([r, x, y, w, h], i) => { const idx = pix(w, h, i); if (pre) for (let q = 0; q < idx.length; q++) if (rule[r](x + q % w, CY + y + Math.floor(q / w))) idx[q] = 255; return { id: r + i, x, y: CY + y, w, h, idx, ground: true }; });
      const fr = (n) => ({ n, t: n * 20, cam: [0, CY], limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx: new Uint8Array(W * H), pal }, sprites: [], objects });
      const game = pre ? { terrain } : { terrain, behind: (ob) => ob.id[0] !== 'C', cover: (wy, x0, w, o, ob) => { asked.add(ob && ob.id); let any = false; for (let i = 0; i < w; i++) if (rule[ob.id[0]](x0 + i, wy)) { o[i] = 1; any = true; } return any; } };
      for (let k = 0; k < 2; k++) K.paint(g, WBSCENE.compose([fr(0), fr(1)], 20, { S, extX: 0, extY: 0 }, {}, null), S, game, {}); return new Uint32Array(g.getImageData(0, 0, cv.width, cv.height).data.buffer); };
    const a = draw(false), b = draw(true); let bad = 0; for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) bad++; out[S] = [bad, [...asked].sort().join()]; }
  return out;
})()
"""


def test_the_cover_is_told_its_object():
    """1.8 (kit 1.28.0, Shadow of the Beast III's KIT-GAP G32): game.cover(wy, x0, w, out, ob) - one game has things behind the foreground on some
    rows only (the playfield's priority) and things behind it everywhere (a sprite's), on the same rows at once."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE_COVER)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert out == {s: [0, 'A1,A4,B0,B2'] for s in ('1', '2', '3', '7')}, out


def test_the_masks_share_one_image_data():
    """1.8: every covered object made new image data for its mask in every paint (Shadow of the Beast III: 4-5 MB/s)."""
    r = fake("""const K = K0.create(doc), ob = (i, w, h) => ({ o: { id: i, key: 'k' + i, w, h, idx: new Uint8Array(w * h).fill(3) }, x: 110 + i, y: 60, scr: null, a: 256 }), objs = [ob(1, 90, 70), ob(2, 16, 9), ob(3, 32, 32)];
        const game = { terrain: G.terrain, behind: () => true, cover: (wy, x0, w, o) => { o.fill(1, 0, w >> 1); return true; } }, run = (n) => { const c = made.cv, b = made.bytes; for (let i = 0; i < n; i++) K.paint(page, comp(0, [], { objs }), 4, game, {}); return [made.cv - c, made.bytes - b]; };
        return [run(1), run(20)]; """)
    assert r[0][1] > 0 and r[1] == [0, 0], r


def test_no_canvas_is_changed_after_it_was_drawn_from():
    """1.8 (kit 1.28.0, Shadow of the Beast III's KIT-GAP G33: Safari): WebKit waits for its graphics process and copies the canvas whenever
    one that was drawn from is changed in the same paint - ten layers summed in one canvas took 13 ms a paint, every covered object
    0.4 ms. Every kind of paint: layers in bands with fractions of both axes, over and cut, holes, palettes by the screen and by the
    world, covered objects, extras, sprites, and paints after a change of the scale, of the number of things and of their size."""
    r = fake("""let from = new Set(), late = [], paints = 0; const D = { createElement: () => { const c = { _w: 0, _h: 0, n: made.cv++ }, touch = (what) => { if (from.has(c) && !(what === 'size' && c._w + c._h === 0)) late.push(what + ' ' + c.n); };
            Object.defineProperty(c, 'width', { get: () => c._w, set: (v) => { if (v) touch('size'); c._w = v; } }); Object.defineProperty(c, 'height', { get: () => c._h, set: (v) => { if (v) touch('size'); c._h = v; } });
            const g = Object.assign(ctx(), { putImageData: () => touch('put'), clearRect: () => touch('clear'), fillRect: () => touch('fill'), drawImage: (s) => { touch('draw'); from.add(s); } }); c.getContext = () => g; return c; } };
        const K = K0.create(D), page = Object.assign(ctx(), { drawImage: (s) => from.add(s) }), pic = (w, h, k) => Uint8Array.from({ length: w * h }, (_, i) => ((i + k) % 5 ? 3 + (i + k) % 20 : 255));
        const palW = { lo: 5, hi: 11, top: 40, rows: 260, pal: new Uint8Array(260 * 128) }, bands = [[0, 20], [20, 52], [52, 90], [90, 150], [150, 216]], used = [];
        const game = (b) => ({ terrain: (wy, x0, w, out) => { for (let i = 0; i < w; i++) out[i] = (x0 + i + wy) % 7 ? 255 : 3; return true; }, behind: (ob) => ob.id % 3 !== 0, cover: (wy, x0, w, o) => { for (let i = 0; i < w; i++) o[i] = (x0 + i) & 1; return true; },
            op: (ob) => (ob.id === 4 ? 1 : 0), after: (ob, put) => { if (ob.id === 5) put({ pix: new Uint8Array([5, 6]), w: 2, h: 1, ox: 0, oy: 0 }, 'dot', 1, 2, 1); } });
        for (const S of [3, 7, 2.5, 4]) for (const n of [0, 1, 2, 3]) for (const more of [{}, { palScreen: undefined }, { palW }]) for (const opt of [{}, { blend: false }, { soft: 1 }]) for (const nl of [5, 0, 3]) {
            const c = comp(n, bands.slice(0, nl), more); c.layers.forEach((L, i) => { L.over = i === 1; L.cut = i === 2; }); c.objs = Array.from({ length: 3 + n * 3 }, (_, i) => ({ o: { id: i, key: 'k' + i + n, w: 8 + 5 * ((i + n) % 4), h: 9 + 4 * (i % 3), idx: pic(8 + 5 * ((i + n) % 4), 9 + 4 * (i % 3), i) }, x: 105 + 17.3 * i, y: 60 + 7.7 * i, scr: null, a: 256 }));
            c.sprs = [0, 1].map((k) => ({ s: { k, h: 7, idx: pic(16, 7, k) }, x: 130 + 40 * k, y: 80.4, sx: false, sy: false })); from = new Set(); K.paint(page, c, S, game(), opt); paints++; used.push(from.size); }
        return { paints, late: late.slice(0, 5), n: late.length, most: Math.max(...used) }; """)
    assert r['paints'] == 432 and r['n'] == 0 and r['most'] > 30, r


def test_the_canvases_of_sums_and_covered_objects_only_grow():
    """1.8 (G33): one canvas for the sum of each layer and of the ground and two for each covered object, by their place in the paint - as many as
    the paint with the most things needs, each as large as the largest thing that was at its place. A smaller view that holds for two
    paints gives their memory back; while its size changes with every paint (a mode transition) nothing is made."""
    r = fake("""const all = [], D = { createElement: () => { const c = { width: 0, height: 0 }, g = ctx(); c.getContext = () => g; all.push(c); return c; } }, K = K0.create(D), px = () => all.reduce((n, c) => n + c.width * c.height, 0);
        const ob = (i, w, h) => ({ o: { id: i, key: 'k' + w + 'x' + h, w, h, idx: new Uint8Array(w * h).fill(3) }, x: 110 + 9 * i, y: 60, scr: null, a: 256 }), game = { terrain: G.terrain, behind: () => true, cover: (wy, x0, w, o) => { o.fill(1, 0, w >> 1); return true; } };
        const A = [[0, 60], [60, 216]], B = [[0, 100], [100, 140], [140, 216]], P = (n, bands, sizes, S) => { const c = all.length; K.paint(page, comp(n, bands, { objs: sizes.map((s, i) => ob(i, s[0], s[1])) }), S, game, {}); return all.length - c; };
        const big = [40, 30], small = [9, 7], first = P(1, A, [big, small], 4) + P(2, A, [big, small], 4), again = P(3, A, [big, small], 4), more = P(4, B, [small, big, small], 4) + P(6, B, [small, big, small], 4), swap = P(7, A, [big, big], 4), any = [8, 9, 11, 12, 13].map((n) => P(n, n & 1 ? A : B, n & 1 ? [big] : [small, small, big], 4));
        const four = px(), sum = () => all.filter((c) => c.width === 384 * 4).map((c) => c.height); const view = (n, H) => { const c = all.length; K.paint(page, comp(n, A, { H, objs: [ob(0, 40, 30)] }), 4, game, {}); return all.slice(c).filter((x) => x.width === 384 * 4).length; };
        const full = sum(), trans = Array.from({ length: 12 }, (_, i) => view(20 + i, 215 - i * 3)), kept = sum(), same = view(32, 182), held = sum();
        P(40, A, [big], 1); P(41, A, [big], 1); const one = px(); return { first, again, more, swap, any, four, one, full, trans, kept, same, held }; """)
    # once every place has seen its largest thing nothing is made; 'more': a third layer and a third object, a larger second one; 'any': a larger third
    assert r['again'] == 0 and r['more'] > 0 and r['swap'] == 0 and r['any'] == [1, 0, 0, 0, 0], r
    # the sums (the canvases as wide as the view), in device rows: the ground's 216 x 4, the layers' by the largest band at their place; a view of 182 rows that holds: anew
    assert sorted(r['full']) == [304, 400, 624, 864] and r['trans'] == [0] * 12 and r['kept'] == r['full'], r
    assert r['same'] > 0 and max(r['held']) == 182 * 4 and r['one'] < r['four'] / 6, r


PAGE_OWN = r"""
(() => {
  // 1.7 (KIT-GAP G29): objects[].pal - an object in its own colours. The expected picture is the same composition drawn with those colours in EVERY
  // row of the window's palette (no other thing uses them: LO .. HI are the object's alone)
  const W = 48, H = 32, CY = 100, S = 2, LO = 17, N = 7, own = Uint8Array.from({ length: N * 3 }, (_, i) => (i * 37 + 11) & 255);
  const base = new Uint8Array(H * 128), all = new Uint8Array(H * 128); for (let r = 0; r < H; r++) for (let i = 0; i < 32; i++) { const v = [(r * 7) & 255, i * 8, (r * 3 + i * 5) & 255, 255]; base.set(v, (r * 32 + i) * 4); all.set(i >= LO && i < LO + N ? [...own.slice((i - LO) * 3, (i - LO) * 3 + 3), 255] : v, (r * 32 + i) * 4); }
  const ground = (wx, wy) => 1 + ((wx * 7 + wy * 3) % 9), terrain = (wy, x0, w, out) => { for (let i = 0; i < w; i++) out[i] = ground(x0 + i, wy); return true; };
  const pix = Uint8Array.from({ length: 99 }, (_, i) => (i % 7 === 0 ? 255 : i % 5 === 0 ? 3 + (i % 4) : LO + (i % N))), only = pix.map((v) => (v === 255 || v >= LO ? v : LO)), rest = pix.map((v) => (v === 255 ? v : 10 + (v % 6)));
  const frame = (n, dy, o, pal) => ({ n, t: n * 20, cam: [0, CY + dy], limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx: new Uint8Array(W * H), pal }, sprites: [],
    objects: [{ id: 1, x: 5, y: CY + 6, w: 9, h: 11, idx: rest, ground: true }, Object.assign({ id: 2, x: 9 + n * 1.3, y: CY + 9, w: 9, h: 11, idx: pix, ground: true }, o), { id: 3, x: 22, y: CY + 12, w: 9, h: 11, idx: rest, ground: true }] });
  const K = WBKRESBA.create(document), cv = document.createElement('canvas');
  const draw = (o, pal, t, opts, game, opt) => { const c = WBSCENE.compose([0, 1, 2].map((n) => frame(n, 3 - n, o, pal)), t, { S, extX: 0, extY: 0 }, opts, null); cv.width = c.W * S; cv.height = c.H * S; const g = cv.getContext('2d');
    K.paint(g, c, S, Object.assign({ terrain }, game), opt); return g.getImageData(0, 0, cv.width, cv.height).data; };
  const PAL = { lo: LO, rgb: own }, cmp = (name, o, t, opts, game, opt) => { const a = draw(Object.assign({ pal: PAL }, o), base, t, opts, game, opt), b = draw(o, all, t, opts, game, opt), z = draw(o, base, t, opts, game, opt); let bad = 0, changed = 0;
    for (let i = 0; i < a.length; i++) { if (a[i] !== b[i]) bad++; if (a[i] !== z[i]) changed++; } return [name, bad, changed]; };
  const SC = { palAnchor: 'screen' }, PW = { palAnchor: 'screen', palWorld: [2, 6] }, behind = { behind: (ob) => ob.id === 2, cover: (wy, x0, w, o) => { for (let i = 0; i < w; i++) o[i] = (x0 + i + wy) % 3 === 0 ? 1 : 0; return true; } };
  const extra = { after: (ob, put) => { if (ob.id === 2) put({ pix: Uint8Array.from([LO, LO + 1, 4, LO + 2]), w: 2, h: 2, ox: 0, oy: 0 }, 'dot', 1, -3, 2); } };
  const res = [cmp('whole', {}, 40, {}, {}, { subpixel: false }), cmp('between', {}, 30, SC, {}, {}), cmp('world rows', {}, 30, {}, {}, {}), cmp('palWorld', {}, 30, PW, {}, {}), cmp('own only', { idx: only }, 30, PW, {}, {}),
    cmp('alpha', { alpha: 0.5 }, 30, SC, {}, {}), cmp('behind', {}, 40, SC, behind, {}), cmp('behind between', {}, 30, SC, behind, {}), cmp('extra', {}, 30, SC, extra, {}), cmp('screen', { screen: true, ground: undefined, x: 12, y: CY + 9 }, 30, SC, {}, {}),
    cmp('flash', {}, 30, SC, { op: (ob) => (ob.id === 2 ? 2 : 0), flashColour: LO + 2 }, {}), cmp('frame()', {}, 30, SC, { frame: (ob) => (ob.id === 2 ? { pix, w: 9, h: 11, ox: 1, oy: 2, key: 'q' } : null) }, {})];
  // the key of the image: two objects with one picture and two sets of colours, then a set changed in place
  const n0 = K.info().cache; const two = { lo: LO, rgb: own.slice().reverse() }, a = draw({ pal: PAL }, base, 40, {}, {}, { subpixel: false }), b = draw({ pal: two }, base, 40, {}, {}, { subpixel: false }); two.rgb[4] ^= 255; const d = draw({ pal: two }, base, 40, {}, {}, { subpixel: false });
  const ne = (p, q) => { let n = 0; for (let i = 0; i < p.length; i++) if (p[i] !== q[i]) n++; return n; };
  // an object with nothing but its own colours is one image wherever it stands; a record without rgb or with a wrong lo is drawn from the rows
  const K1 = WBKRESBA.create(document), g1 = cv.getContext('2d'); for (let t = 20; t <= 40; t += 2.5) K1.paint(g1, WBSCENE.compose([0, 1, 2].map((n) => Object.assign(frame(n, 3 - n, { idx: only, pal: PAL }, base), { objects: [frame(n, 3 - n, { idx: only, pal: PAL }, base).objects[1]] })), t, { S, extX: 0, extY: 0 }, SC, null), S, { terrain }, {});
  const plain = draw({}, base, 30, SC, {}, {}), odd = [{ lo: 3 }, { lo: -2, rgb: own }, { lo: 32, rgb: own }, { lo: LO, rgb: [] }, {}].map((p) => ne(plain, draw({ pal: p }, base, 30, SC, {}, {})));
  return { res, sets: [ne(a, b) > 0, ne(b, d) > 0], one: K1.info().cache, odd };
})()
"""


def test_an_object_in_colours_of_its_own():
    """1.7 (kit 1.27.0, Shadow of the Beast III's KIT-GAP G29): objects[].pal = { lo, rgb } - the game has one set of seven colours for its
    foreground and rewrites it at a zone's border; a wider view shows things of both zones, and the one at the edge took the other's
    colours. The object is drawn as any other - its place, fraction, alpha, the foreground over it, a flash, its extras, a picture
    from frame() - with those colours on every row, its other colours from the rows."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page()
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)))
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-scene.js'))
            p.add_script_tag(path=str(WEB / 'wb-kresba.js'))
            out = p.evaluate(PAGE_OWN)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    assert all(bad == 0 for _, bad, _ in out['res']), out['res']
    assert all(changed > 50 for _, _, changed in out['res']), out['res']                    # without pal the picture is another one
    assert out['sets'] == [True, True] and out['one'] == 1 and out['odd'] == [0] * 5, out
