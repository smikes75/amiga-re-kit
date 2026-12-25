// wb-kresba.js 1.8 (kit 1.28.0) - wb-scene's composition drawn from the GAME'S STATE on a 2D canvas, not from the chips' picture
// (amiga-re-kit, docs/WB-KRESBA.md; decision 2026-11-17: Enhanced = the exact translated logic + a renderer of its own; SWIV's web/sw_draw.js made general).
// 1.1 (Turrican II KIT-GAP, kit 1.0.100): the view starts at c.cam (compose() gives the view's top-left; 1.0 took ext off it again,
// so with margins the whole picture was ext px off - SWIV has none); the hardware sprites c.sprs are drawn as WBSCENE.reference
// draws them (after the objects, lower k on top, on the screen or with the ground per axis, a sprite fixed on the screen with its
// screen rows' palette); opt.window puts the game's own window picture into the terrain's indices in the world raster of frame B.
// 1.2 (Turrican II KIT-GAP, kit 1.0.101): a composition with c.palScreen (wb-scene palAnchor: 'screen' - the Copper's colours belong
// to the screen's rows, the sky's gradient stands while the camera moves between two frames) is coloured as WBSCENE.reference
// colours it: every device row by the palette of its SCREEN row (floor(dy * H / Hd) - palScreen + palTop) - the terrain row by
// device row (one game row can span two screen rows at a fractional camera), the objects and sprites by the screen rows they are
// drawn on. Without palScreen nothing changes (world rows of frame B, as 1.1).
// 1.3 (Shadow of the Beast III, kit 1.15.0): layers with a camera of their own (wb-scene 2.20, c.layers) - sky bands at a fraction
// of the camera's speed, a floor in bands faster than it. With layers (or opt.holes) the ground's index 255 is a HOLE: under it the
// layers that are not `over`, bottom up in the record's order, and under those colour 0 of the row (the Copper's background
// gradient); a layer with `over` lies above the ground and under the objects; `cut` takes the ground off the layer's band (a floor
// band shows other columns of the map there, not the ground with something over it). A layer's pixels come from its record's
// picture (idx, w, h, origin, wrap - as wb-scene's back) or from game.layer; they take the palette of the SCREEN rows they land
// on; its camera may be a fraction on both axes (blend: the whole-pixel copies weighted, summed before they go over what is under).
// 1.5 (kit 1.25.0, wb-scene 2.25): a thing composed with the camera (objects[].withCamera) is drawn on the view at the place
// compose() gives it, as a thing anchored on the screen is - and stays a thing of the world: the foreground still covers it
// (game.behind), which a thing fixed on the screen is never asked.
// 1.6 (kit 1.26.0, wb-scene 2.26's palWorld, Shadow of the Beast III's KIT-GAP G27): with c.palW the colours lo .. hi take the palette of
// the WORLD row under the device row - in the ground, the layers, the objects, their extras and the sprites - and the others
// their screen (or window) row as before; without it nothing changes.
// 1.7 (kit 1.27.0, Shadow of the Beast III's KIT-GAPs G29 and G30): objects[].pal = { lo, rgb } - an object in colours of its own (a game
// that rewrites a set of colours at a zone's border: a wider view shows things of both zones at once); the layers' strips keep
// their canvases from paint to paint (each layer its own two, they only grow - bands of different heights made a new canvas and new
// image data for every strip of every paint: 198 MB/s at 7x); the cache of images has a limit in MB beside the count of
// 800 (opt.cacheMB) and gives the memory of a dropped image back at once. KIT-GAP G31: a strip's device rows that show the same row of
// the layer in the same palette are copied, a row of the layer's picture is taken in pieces. Without pal the picture is 1.6's.
// 1.8 (kit 1.28.0, Shadow of the Beast III's KIT-GAPs G32 and G33): game.cover is told the object it is asked for; the masks of covered
// objects share one image data (each made a new one in every paint: 4-5 MB/s). G33 (Safari): within one paint no canvas is changed
// after it was drawn from - the sum of every layer, that of the ground and the layer and mask of every covered object have canvases
// of their own; one shared by all made WebKit wait for its graphics process at every change (ten layers: 13 ms a paint). The picture is 1.7's.
// 1.4 (kit 1.23.0, arek web fidelity): opt.stage(name) is called after every stage of the drawing - 'back' (colour 0 of the rows under
// the layers), 'layer ID' after each layer, 'ground' (the terrain, the window layer and game.ground), 'objects', 'sprites', 'top'
// (game.top) - and WBKRESBA.stages(ctx, w, h) is a recorder for it: it reads the canvas at every stage and keeps, for every pixel,
// the stage that last changed it. result() -> { pixels, owner, layers }: what WBLONGRUN.picture() hands over as enhanced / owner /
// layers, so that `arek web fidelity` counts the pixels that differ from the Original by the layer that drew them. A stage that
// leaves a pixel as it was does not own it (a black pixel drawn over black stays with what was under it).
//   const K = WBKRESBA.create(document);                 // or any object with createElement('canvas') (an OffscreenCanvas shim)
//   const r = K.paint(ctx, c, S, game, opt);             // c = scene.compose(...) of wb-scene, S = device px per game px
// game (the game's adapter; everything optional but terrain):
//   terrain(wy, x0, w, out) -> bool   palette indices (0..31) of world row wy, world columns x0 .. x0 + w - 1, into out (Uint8Array w);
//                                     false = nothing there (drawn black). The game's own buffer where it drew into the ground
//                                     (craters), its map elsewhere - the adapter decides. 1.3: with layers or opt.holes an index
//                                     255 is a hole (a dual playfield's colour 0), and false = a row of holes
//   layer(L, ly, x0, w, out) -> bool  1.3: the pixels of layer L (the record's layer object: its id tells which) on ITS row ly,
//                                     its columns x0 .. x0 + w - 1: palette indices, 255 = nothing; false = nothing on that row.
//                                     Any coordinates may be asked for: a layer that repeats wraps them itself. Not called for a
//                                     layer whose record holds a picture (idx)
//   cover(wy, x0, w, out, ob) -> bool 1 where the foreground covers world row wy (objects that are behind it are hidden there);
//                                     1.8: ob = the object it is asked for (one that is behind only on some rows, another everywhere)
//   (an object's record may carry pal = { lo, rgb }, 1.7: rgb = r, g, b of the colours lo, lo + 1 ... one after another; the object and
//                                     its extras take those colours from it on every row, any other colour from the rows as before)
//   frame(ob) -> { pix, w, h, ox, oy, key, used? } | null    the object's picture by its identity (graphics from the disk, a frame
//                                     built at run time from RAM ...): indices, 255 transparent; null = the composition's own ob.idx
//   skip(ob) -> bool                  not drawn at all (SWIV: a band object whose node the window object draws whole)
//   behind(ob) -> bool                drawn behind the foreground (needs cover and a whole S)
//   op(ob) -> 0 | 1 | 2               1 = a shadow (every pixel shadowColour), 2 = a flash (every pixel flashColour)
//   shadowColour (0), flashColour (9)
//   after(ob, put) -> void            extras drawn right after the object (SWIV: the rotor disc): put(im, key, alpha, ax, ay) draws
//                                     the picture im at the object's anchor + (ax, ay) game px with the object's palette rows
//   indices(tidx, v), ground(ctx, v), top(ctx, v)    stage hooks: the terrain's indices before the palette (stamps), after the
//                                     terrain is drawn (water), after everything (overlays); v = { S, k, top, left, rows, cols, vx, vy,
//                                     ext, VW, VH, palRow, pal, p32, tidx, timg, tx0, ty0, c }: the terrain's rows top.. / columns left..,
//                                     tidx / timg its indices / RGBA (cols x rows), tx0 / ty0 where its column / row 0 lands (device px)
// opt: blend (true) - a fractional camera as two whole-pixel layers blended by the fraction (sharp pixels, even motion), else the
//      nearest device pixel; subpixel (true) - objects and sprites at their fractional position (smoothed), else on whole device
//      pixels; soft (0) - a shadow's blur in game px (0 = hard);
//      window (false) - 1.1: 'over' = c.win.over (what the game drew that the state does not explain: a safety net, a transition
//      grid, a boss without a hook) over the terrain where it is not 255; 'all' = c.win.idx (at window.origin, its rows) and then
//      c.win.over, as WBSCENE.reference's playfield; both after game.indices and below the objects, not interpolated (frame B);
//      sprites (true) - 1.1: draw c.sprs; holes (false) - 1.3: the ground's index 255 is a hole also without layers;
//      stage (none) - 1.4: a function called with the stage's name after each stage (see stages());
//      cacheMB (CACHE_MB) - 1.7: the images kept between paints, in MB (4 bytes a device pixel); the least recently used go first, at the end
//      of a paint, never one that this paint drew.
//      Not drawn: c.back, c.win.or, c.hud.
// Returns { pos, ms }: pos = [id, x, y] where each object was really drawn (world px, its logical anchor - websmooth's objs),
// ms = the paint's time (WBLONGRUN.drawMs). Palette: c.win.pal rows (RGBA) from c.win.palTop; an object with the ground takes the
// rows of the world rows it covers, an object fixed on the screen the rows of its screen rows (wb-scene 2.19). The view is
// c.W x c.H game px from c.cam (compose() gives the view's top-left, the window at ext inside it); a camera fraction on x and y.
'use strict';
(function (root) {
    const VERSION = '1.8', CACHE_MB = 2, CACHE_MIN = 16;                       // 1.7: the images' limit = CACHE_MB x S x S, at least CACHE_MIN
    const fnv = (a) => { let h = 0x811c9dc5; for (let i = 0; i < a.length; i++) h = Math.imul(h ^ a[i], 16777619); return h >>> 0; };
    const usedOf = (pix) => { let u = 0; for (let i = 0; i < pix.length; i++) if (pix[i] !== 255) u |= 1 << (pix[i] & 31); return u >>> 0; };
    function create(doc) {
        const st = { cache: new Map(), used: new Map(), pos: [], ms: undefined, msMax: 0, sprs: 0, mb: 0, dropped: 0 };
        let turn = 0, fresh = false, lastMax = 0;                               // 1.7: the paint's number (on every image it draws), an image was made
        const canvas = (w, h) => { const c = doc.createElement('canvas'); c.width = Math.max(1, w); c.height = Math.max(1, h); return c; };
        const keep = (key, cv) => { cv._n = turn; cv._b = 4 * cv.width * cv.height; fresh = true; st.cache.set(key, cv); return cv; };
        const kept = (key) => { const cv = st.cache.get(key); if (cv) { cv._n = turn; st.cache.delete(key); st.cache.set(key, cv); } return cv; };   // the Map's order = the order of use
        // 1.7: at the end of a paint the least recently used images over 800 or over the limit in bytes go, those of this paint stay whatever
        // they take. The sum is made anew (a page may take images out itself); a dropped canvas gives its memory back at once
        function trim(max) {
            if (!fresh && max === lastMax) return; fresh = false; lastMax = max;
            let b = 0; for (const cv of st.cache.values()) b += cv._b;
            for (const [key, cv] of st.cache) { if ((b <= max && st.cache.size <= 800) || cv._n === turn) break; b -= cv._b; st.cache.delete(key); cv.width = cv.height = 0; st.dropped++; }
            st.mb = b / 1048576;
        }
        // 1.7: an object's own colours: { lo, hi, rgb, mask (the bits lo .. hi), sig (into the image's key) }
        function ownOf(p) {
            const lo = p && p.rgb ? p.lo | 0 : -1, n = lo < 0 ? 0 : Math.min(32 - lo, (p.rgb.length / 3) | 0); if (n <= 0) return null;
            return { lo, hi: lo + n - 1, rgb: p.rgb, mask: n >= 32 ? 0xffffffff : (((1 << n) - 1) << lo) >>> 0, sig: '|p' + lo + '.' + n + '.' + fnv(p.rgb) };
        }
        // the colours an image uses, per its rows: the key changes only when one of ITS colours changes (a pulsing colour elsewhere
        // does not recolour every image - SWIV: colour 7 every 4 frames filled the cache, 38-51 fps)
        function sigOf(p32, used, h, rp) {
            let out = '', last = -1;
            for (let yy = 0; yy < h; yy++) { const q = rp(yy) * 32; let hh = 0x811c9dc5; for (let c = 0, u = used; u; c++, u >>>= 1) if (u & 1) hh = Math.imul(hh ^ p32[q + c], 16777619);
                hh >>>= 0; if (hh !== last) { out += yy + ':' + hh.toString(36) + ','; last = hh; } }
            return out;
        }
        // indices coloured by their rows' palettes, enlarged k x by the nearest neighbour, with a transparent border of 1 device px
        // 1.2: rpd (optional) = the palette row per DEVICE row j of the k-times taller image - an image whose device rows straddle two
        // screen rows (palScreen, its top off the game-row grid) takes each device row's own row, as the reference
        function image(key, pix, w, h, k, rp, pal, op, sc, fc, rpd, own) {   // 1.7: own = colours that do not come from the rows (ownOf)
            let cv = kept(key); if (cv) return cv;
            const hh = rpd ? h * k : h, small = canvas(w, hh), g0 = small.getContext('2d'), img = g0.createImageData(w, hh), d = img.data;
            for (let y = 0; y < hh; y++) { const q0 = (rpd ? rpd(y) : rp(y)) * 128, yr = rpd ? Math.floor(y / k) : y;
                for (let x = 0; x < w; x++) { let c = pix[yr * w + x]; if (c === 255) continue; if (op === 1) c = sc; else if (op === 2) c = fc;
                    const o = (y * w + x) * 4; if (own && (c & 31) >= own.lo && (c & 31) <= own.hi) { const j = ((c & 31) - own.lo) * 3; d[o] = own.rgb[j]; d[o + 1] = own.rgb[j + 1]; d[o + 2] = own.rgb[j + 2]; d[o + 3] = 255; continue; }
                    const q = q0 + (c & 31) * 4; d[o] = pal[q]; d[o + 1] = pal[q + 1]; d[o + 2] = pal[q + 2]; d[o + 3] = 255; } }
            g0.putImageData(img, 0, 0);
            cv = canvas(w * k + 2, h * k + 2); const g = cv.getContext('2d'); g.imageSmoothingEnabled = false; g.drawImage(small, 1, 1, w * k, h * k);
            return keep(key, cv);
        }
        function softOf(key, cv, k, w, h, dw, dh, blur) {
            const bk = key + '|soft' + blur; let b = kept(bk); if (b) return b;
            const p = Math.ceil(3 * blur); b = canvas(dw + 2 * p, dh + 2 * p); const g = b.getContext('2d'); g.filter = 'blur(' + blur.toFixed(2) + 'px)';
            g.drawImage(cv, 1, 1, w * k, h * k, p, p, dw, dh); b._p = p; return keep(bk, b);
        }
        // 1.8 (G33): within one paint no canvas is changed after it was drawn from. WebKit waits for the graphics process and copies the
        // canvas at every such change (Safari: 13 ms a paint for ten layers over one canvas, 0.4 ms for every covered object); so the
        // sum of every layer and of the ground, and the layer and the mask of every covered object, have canvases of their own, by their
        // place in the paint. They only grow; a canvas that is replaced gives its memory back at once, and after a change to a smaller
        // view all start anew - once its size holds (in a mode transition it changes with every paint)
        const free = (c) => { if (c) c.width = c.height = 0; }, anew = (c, w, h) => { free(c); return canvas(w, h); }, release = (list) => { list.forEach(free); list.length = 0; };
        const grown = (list, n, w, h) => { const c = list[n]; return c && c.width >= w && c.height >= h ? c : (list[n] = anew(c, Math.max(w, c ? c.width : 0), Math.max(h, c ? c.height : 0))); };
        const sums = [], lays = [], masks = []; let mn = 0, last = 0, most = 0; // sums[0] = the ground's; mn = the covered objects of this paint; the last view's device pixels, the most since the canvases were made
        let tcv = null, timg = null, tidx = null, trow = null, mimg = null, mb = null, crow = null, w2 = null;
        const dcv = [null, null], dimg = [null, null];
        // 1.2: the terrain at device rows for palScreen: row r shows the world row floor((r + cd) * VH / Hd) (cd = the camera in device rows,
        // as the reference's camd) coloured by the palette row of its screen row pr(r); rows with the same pair are copied
        function devLayer(i, cd, cols, rows, Hd, VH, top, p32, pr, holes) {
            if (!dcv[i] || dcv[i].width !== cols || dcv[i].height !== Hd) { dcv[i] = anew(dcv[i], cols, Hd); dimg[i] = dcv[i].getContext('2d').createImageData(cols, Hd); }
            const d32 = new Uint32Array(dimg[i].data.buffer); let lt = -1, lp = -1;
            for (let r = 0; r < Hd; r++) {
                const tr = Math.min(Math.max(Math.floor((r + cd) * VH / Hd) - top, 0), rows - 1), q = pr(r), o0 = r * cols;
                if (tr === lt && q === lp) { d32.copyWithin(o0, o0 - cols, o0); continue; }
                lt = tr; lp = q; const q32 = q * 32, t0 = tr * cols;
                if (holes) for (let x = 0; x < cols; x++) { const ix = tidx[t0 + x]; d32[o0 + x] = ix === 255 ? 0 : p32[q32 + (ix & 31)]; }   // 1.3
                else for (let x = 0; x < cols; x++) d32[o0 + x] = p32[q32 + (tidx[t0 + x] & 31)];
            }
            dcv[i].getContext('2d').putImageData(dimg[i], 0, 0); return dcv[i];
        }
        // 1.3: weighted copies of a picture with transparent pixels. Drawn one over the other the first copy would win wherever the
        // second is transparent; they are summed ('lighter', premultiplied) in a canvas of their own and that goes over what is
        // under. draws = [canvas, sx, sy, sw, sh, dx, dy, dw, dh, weight] in the band's own rows (hh of them, put at device row y0),
        // the weights as they are (a copy that is all holes is left out and takes its share with it); cuts = [[r0, r1]] rows of
        // the band cleared before it is put
        let bgcv = null, bgimg = null, lrow = null;
        const lcv = []; let limg = null, ln = 0;                                 // 1.7: two canvases a layer (its place in the paint: ln), one image data for all
        const wpool = []; let wn = 0;                                          // 1.7: worldPal's arrays, used again by the next paint
        function mix(ctx, n, Wd, y0, hh, draws, cuts) {
            draws = draws.filter((d) => d[0] && d[9] > 0.002); if (!draws.length || hh <= 0) return;
            ctx.globalAlpha = 1;
            if (draws.length === 1 && draws[0][9] > 0.998 && !(cuts && cuts.length)) { const d = draws[0]; ctx.drawImage(d[0], d[1], d[2], d[3], d[4], d[5], d[6] + y0, d[7], d[8]); return; }
            const acc = grown(sums, n, Wd, hh), g = acc.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1; g.clearRect(0, 0, Wd, hh);
            g.imageSmoothingEnabled = false; g.globalCompositeOperation = 'lighter';
            for (const d of draws) { g.globalAlpha = Math.min(d[9], 1); g.drawImage(d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7], d[8]); }
            g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1;
            if (cuts) for (const cu of cuts) g.clearRect(0, cu[0], Wd, cu[1] - cu[0]);
            ctx.drawImage(acc, 0, 0, Wd, hh, 0, y0, Wd, hh);
        }
        // 1.3: one layer on the view's device rows r0 .. r1 - 1. Device row r shows the layer's row floor((r + cd) * VH / Hd) (cd = its
        // camera in device rows) with the palette of its screen row pr(r); a fraction of a device row / column = the next copy weighted
        function layerOn(ctx, L, G, o, S, VW, VH, Wd, Hd, r0, r1, p32, pr, wp) {   // 1.6: wp(i) = copy i's own palettes per device row
            const slot = ln; ln += 2; const hh = r1 - r0; if (hh <= 0) return;
            const rec = L.rec, cols = VW + 2, lcx = L.cam[0], lcy = L.cam[1], left = Math.floor(lcx), fx = (lcx - left) * S;
            const lx = o.blend ? Math.floor(fx) : Math.round(fx), ax = o.blend ? fx - lx : 0, cy = o.blend ? Math.floor(lcy * S) : Math.round(lcy * S), ay = o.blend ? lcy * S - cy : 0;
            const org = L.origin || rec.origin || rec.cam;
            const pic = rec.idx ? { w: rec.w, h: rec.h, ox: org[0], oy: org[1], wx: !!(L.wrap && L.wrap[0]), wy: !!(L.wrap && L.wrap[1]) } : null;
            if (!pic && !G.layer) return;
            if (!lrow || lrow.length < cols) lrow = new Uint8Array(cols);
            const got = new Map();                                             // the layer's rows, asked for once each
            const rowOf = (ly) => { let a = got.get(ly); if (a !== undefined) return a;
                const out = lrow.subarray(0, cols); let ok = true;
                if (pic) { let y = ly - pic.oy; if (pic.wy) y = ((y % pic.h) + pic.h) % pic.h;
                    if (y < 0 || y >= pic.h) ok = false;
                    else if (pic.w > 0 && Number.isInteger(left - pic.ox) && rec.idx.subarray) {   // 1.7 (G31): whole columns: in pieces, not pixel by pixel
                        const a0 = y * pic.w, x0 = left - pic.ox;
                        if (pic.wx) for (let i = 0, x = ((x0 % pic.w) + pic.w) % pic.w; i < cols; x = 0) { const n = Math.min(cols - i, pic.w - x); out.set(rec.idx.subarray(a0 + x, a0 + x + n), i); i += n; }
                        else { const b = Math.max(0, -x0), e = Math.min(cols, pic.w - x0); out.fill(255); if (e > b) out.set(rec.idx.subarray(a0 + x0 + b, a0 + x0 + e), b); } }
                    else for (let i = 0; i < cols; i++) { let x = left + i - pic.ox; if (pic.wx) x = ((x % pic.w) + pic.w) % pic.w; out[i] = x >= 0 && x < pic.w ? rec.idx[y * pic.w + x] : 255; } }
                else { out.fill(255); ok = !!G.layer(rec, ly, left, cols, out); }
                a = ok ? out.slice() : null; got.set(ly, a); return a; };
            const strip = (i, cd) => {
                const n = slot + i; if (!lcv[n] || lcv[n].width !== cols || lcv[n].height < hh) lcv[n] = anew(lcv[n], cols, hh);
                if (!limg || limg.width !== cols || limg.height < hh) limg = lcv[n].getContext('2d').createImageData(cols, hh);
                const d32 = new Uint32Array(limg.data.buffer), m = wp ? wp(i) : null, c32 = m ? m.p32 : p32, cr = m ? m.row : pr; let any = false;
                let la, lq = -1;                                               // 1.7 (G31): S device rows in a row show one row of the layer in one palette: copied, as devLayer does
                for (let r = r0; r < r1; r++) { const a = rowOf(Math.floor((r + cd) * VH / Hd)), o0 = (r - r0) * cols, q32 = cr(r) * 32;
                    if (a === la && q32 === lq) { d32.copyWithin(o0, o0 - cols, o0); continue; } la = a; lq = q32;
                    if (!a) { d32.fill(0, o0, o0 + cols); continue; }
                    for (let x = 0; x < cols; x++) { const ix = a[x]; if (ix === 255) d32[o0 + x] = 0; else { d32[o0 + x] = c32[q32 + (ix & 31)]; any = true; } } }
                if (!any) return null;
                lcv[n].getContext('2d').putImageData(limg, 0, 0, 0, 0, cols, hh); return lcv[n]; };
            const S0 = strip(0, cy), S1 = ay > 0.002 ? strip(1, cy + 1) : null;
            const at = (cv, dx, wgt) => [cv, 0, 0, cols, hh, dx, 0, cols * S, hh, wgt];
            const draws = [at(S0, -lx, (1 - ax) * (1 - ay)), at(S1, -lx, (1 - ax) * ay)];
            if (ax > 0.002) draws.push(at(S0, -lx - 1, ax * (1 - ay)), at(S1, -lx - 1, ax * ay));
            mix(ctx, 1 + slot / 2, Wd, r0, hh, draws);
        }
        // 1.1: the game's window picture into the terrain's indices (top / left = the terrain's world row / column 0): idx at
        // window.origin (default frame B's cam) with its rows, then over at frame B's cam - the world raster of frame B, as the reference
        function windowInto(c, win, top, left, rows, cols, all) {
            const put = (src, x0, y0, h) => { for (let y = 0; y < h; y++) { const ty = y0 + y - top; if (ty < 0 || ty >= rows) continue;
                for (let x = 0; x < win.w; x++) { const tx = x0 + x - left; if (tx < 0 || tx >= cols) continue; const val = src[y * win.w + x]; if (val !== 255) tidx[ty * cols + tx] = val; } } };
            const bx = Math.round(c.B.cam[0]), by = Math.round(c.B.cam[1]);
            if (all && win.idx) { const org = c.winAt || [bx, by]; put(win.idx, Math.round(org[0]), Math.round(org[1]), c.winRows || Math.floor(win.idx.length / win.w)); }
            if (win.over) put(win.over, bx, by, win.h);
        }
        function paint(ctx, c, S, game, opt) {
            const t0 = typeof performance !== 'undefined' ? performance.now() : 0;
            const o = Object.assign({ blend: true, subpixel: true, soft: 0, window: false, sprites: true, holes: false }, opt || {}), G = game || {};
            const sg = typeof o.stage === 'function' ? o.stage : null;      // 1.4: told after every stage (stages())
            const Ls = c.layers || [], holes = Ls.length > 0 || !!o.holes;     // 1.3: layers with a camera of their own; the ground's 255 = a hole
            const ext = c.ext || { x: 0, y: 0 }, VW = c.W, VH = c.H, Wd = Math.round(VW * S), Hd = Math.round(VH * S), k = Math.max(1, Math.floor(S));
            turn++; ln = wn = mn = 0; if (last !== Wd * Hd) most = Math.max(most, last = Wd * Hd); else if (most > last) { most = last; for (const list of [lcv, sums, lays, masks]) release(list); wpool.length = 0; limg = null; }   // 1.8: a smaller view that holds
            const win = c.win, pal = win.pal, prow = pal.length / 128, palTop = win.palTop | 0, winY = c.B.cam[1];
            const p32 = new Uint32Array(pal.buffer, pal.byteOffset, pal.length / 4);
            const palRow = (wy) => Math.min(Math.max(wy - winY + palTop, 0), prow - 1);
            const scr0 = c.palScreen != null ? c.palScreen : ext.y;          // the band row of the screen's row 0 (wb-scene 2.19)
            const scrP = c.palScreen != null ? c.palScreen : null;            // 1.2: palAnchor 'screen' - every device row by its screen row
            const devRow = (dy) => Math.min(Math.max(Math.floor(dy * VH / Hd) - scrP + palTop, 0), prow - 1);
            const devRows = (gy) => { if (scrP === null || k !== S) return null; const d0 = Math.round(gy * S); if (((d0 % k) + k) % k === 0) return null;   // 1.2: off the game-row grid
                return (j) => Math.min(Math.max(Math.floor((d0 + j) * VH / Hd) - scrP + palTop, 0), prow - 1); };
            const bandRows = (gy) => { const b0 = Math.floor(Math.round(gy * S) * VH / Hd) - scrP + palTop; return (yy) => Math.min(Math.max(b0 + yy, 0), prow - 1); };
            // 1.6 (wb-scene 2.26, c.palW): colours that go with the world. A palette per DEVICE row: the row's own (by the screen or the
            // window) with the colours lo .. hi of the world row under it; rows with the same pair share the first one's number, so the
            // copies of equal rows go on. base(r, cd) = the row's own palette row; cd = the raster's first row in device rows of the world
            const PW = c.palW || null, wmask = PW ? PW.hi - PW.lo >= 31 ? 0xffffffff : ((1 << (PW.hi - PW.lo + 1)) - 1) << PW.lo >>> 0 : 0;
            const w32 = PW ? new Uint32Array(PW.pal.buffer, PW.pal.byteOffset, PW.pal.length / 4) : null, made = new Map();
            const worldPal = (name, base, cd) => { const id = name + cd; let m = made.get(id); if (m) return m;
                const wp = wpool[wn] && wpool[wn].at.length >= Hd ? wpool[wn] : (wpool[wn] = { q32: new Uint32Array(Hd * 32), at: new Int32Array(Hd) }), q32 = wp.q32, at = wp.at; wn++; let lb = -1, lw = -1;   // rows left from before are never asked for (at)
                for (let r = 0; r < Hd; r++) { const b = base(r, cd), w = Math.min(Math.max(Math.floor((r + cd) * VH / Hd) - PW.top, 0), PW.rows - 1);
                    if (b === lb && w === lw) { at[r] = at[r - 1]; continue; }
                    lb = b; lw = w; at[r] = r; q32.set(p32.subarray(b * 32, b * 32 + 32), r * 32); q32.set(w32.subarray(w * 32 + PW.lo, w * 32 + PW.hi + 1), r * 32 + PW.lo); }
                m = { p32: q32, pal: new Uint8Array(q32.buffer), row: (r) => at[Math.min(Math.max(r, 0), Hd - 1)] }; made.set(id, m); return m; };
            const ownRow = (r, cd) => (scrP !== null ? devRow(r) : palRow(Math.floor((r + cd) * VH / Hd)));   // the ground's, a thing's on the ground
            const vx = c.cam[0], vy = c.cam[1];                               // the view's top-left in the world (fractional): compose()'s cam (1.1)
            const left = Math.floor(vx), top = Math.floor(vy), cols = VW + 2, rows = VH + 2;
            // the terrain: whole world rows / columns, coloured by the palette of their world row
            if (!tcv || tcv.width !== cols || tcv.height !== rows) { tcv = anew(tcv, cols, rows); timg = tcv.getContext('2d').createImageData(cols, rows); tidx = new Uint8Array(cols * rows); trow = new Uint8Array(cols); }
            for (let y = 0; y < rows; y++) { if (G.terrain && G.terrain(top + y, left, cols, trow)) tidx.set(trow, y * cols); else tidx.fill(holes ? 255 : 0, y * cols, (y + 1) * cols); }
            const v = { S, k, top, left, rows, cols, vx, vy, ext, VW, VH, palRow, pal, p32, tidx, timg, c, layers: Ls };
            if (G.indices) G.indices(tidx, v);
            if (o.window) windowInto(c, win, top, left, rows, cols, o.window === 'all');
            { const d32 = new Uint32Array(timg.data.buffer);
                if (holes) for (let y = 0; y < rows; y++) { const q = palRow(top + y) * 32; for (let x = y * cols, e = x + cols; x < e; x++) d32[x] = tidx[x] === 255 ? 0 : p32[q + (tidx[x] & 31)]; }   // 1.3
                else for (let y = 0; y < rows; y++) { const q = palRow(top + y) * 32; for (let x = y * cols, e = x + cols; x < e; x++) d32[x] = p32[q + (tidx[x] & 31)]; } }
            tcv.getContext('2d').putImageData(timg, 0, 0);
            ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.imageSmoothingEnabled = false; ctx.globalAlpha = 1; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, Wd, Hd);
            const fx = (vx - left) * S, fy = (vy - top) * S;
            const tx0 = -Math.round(fx), ty0 = -Math.round(fy);              // where the terrain's column / row 0 lands (device px) for the masks
            // 1.3: the screen's rows for the layers - the palette row of a device row by its screen row, a band of window rows in device rows
            const scrRow = (r) => Math.min(Math.max(Math.floor(r * VH / Hd) - scr0 + palTop, 0), prow - 1);
            const vyd = Math.round(vy * S);                                    // 1.6: the world under the view's device row 0
            // the palettes of a layer's two copies: with the ground they start where the layer's own copies do (its offset from the view taken off)
            const layerPal = (L) => { if (!PW) return null; const lcy = L.cam[1], cyL = o.blend ? Math.floor(lcy * S) : Math.round(lcy * S), at = L.ground ? Math.round(cyL - (lcy - vy) * S) : vyd;
                return (i) => worldPal('s', scrRow, at + (L.ground ? i : 0)); };
            // a thing's rows: its image's device rows on the view, each with that row's palette - only when it uses a colour of the world
            const thingRows = (used, gy, onScreen) => { if (!PW || !(used & wmask)) return null; const m = onScreen ? worldPal('s', scrRow, vyd) : worldPal('o', ownRow, vyd), d0 = Math.round(gy * S);
                return { p32: m.p32, pal: m.pal, rpd: (j) => m.row(d0 + (k === S ? j : Math.floor((j + 0.5) * S / k))) }; };
            const bandOf = (L) => L.band ? [Math.min(Math.max(Math.round((scr0 + L.band[0]) * S), 0), Hd), Math.min(Math.max(Math.round((scr0 + L.band[1]) * S), 0), Hd)] : [0, Hd];
            const groundLayer = (i, cd, hol) => { const m = PW ? worldPal('o', ownRow, cd) : null; return m ? devLayer(i, cd, cols, rows, Hd, VH, top, m.p32, m.row, hol) : devLayer(i, cd, cols, rows, Hd, VH, top, p32, devRow, hol); };
            if (holes) {                                                       // under the ground: colour 0 of every row, then the layers bottom up
                if (!bgcv || bgcv.height !== Hd) { bgcv = anew(bgcv, 1, Hd); bgimg = bgcv.getContext('2d').createImageData(1, Hd); }
                const b32 = new Uint32Array(bgimg.data.buffer), vd = Math.round(vy * S);
                const bm = wmask & 1 ? worldPal('o', ownRow, vyd) : null;            // 1.6
                for (let r = 0; r < Hd; r++) b32[r] = bm ? bm.p32[bm.row(r) * 32] : p32[(scrP !== null ? devRow(r) : palRow(Math.floor((vd + r) / S))) * 32];
                bgcv.getContext('2d').putImageData(bgimg, 0, 0); ctx.drawImage(bgcv, 0, 0, 1, Hd, 0, 0, Wd, Hd);
                if (sg) sg('back');
                for (const L of Ls) if (!L.over) { const b = bandOf(L); layerOn(ctx, L, G, o, S, VW, VH, Wd, Hd, b[0], b[1], p32, scrRow, layerPal(L)); if (sg) sg('layer ' + L.id); }
                const cuts = []; for (const L of Ls) if (L.cut) { const b = bandOf(L); if (b[1] > b[0]) cuts.push(b); }
                const T = (cv, sw, sh, dx, dy, dw, dh, wgt) => [cv, 0, 0, sw, sh, dx, dy, dw, dh, wgt], draws = [];
                if (scrP !== null || PW) {                                     // the ground at device rows, each with its screen row's palette (1.6: and the world's colours)
                    const lx = o.blend ? Math.floor(fx) : Math.round(fx), ax = o.blend ? fx - lx : 0, cy = o.blend ? Math.floor(vy * S) : Math.round(vy * S), ay = o.blend ? vy * S - cy : 0;
                    const L0 = groundLayer(0, cy, true), L1 = ay > 0.002 ? groundLayer(1, cy + 1, true) : null;
                    draws.push(T(L0, cols, Hd, -lx, 0, cols * S, Hd, (1 - ax) * (1 - ay)), T(L1, cols, Hd, -lx, 0, cols * S, Hd, (1 - ax) * ay));
                    if (ax > 0.002) draws.push(T(L0, cols, Hd, -lx - 1, 0, cols * S, Hd, ax * (1 - ay)), T(L1, cols, Hd, -lx - 1, 0, cols * S, Hd, ax * ay));
                } else if (o.blend) {
                    const lx = Math.floor(fx), ly = Math.floor(fy), ax = fx - lx, ay = fy - ly;
                    for (const q of [[0, 0, (1 - ax) * (1 - ay)], [0, 1, (1 - ax) * ay], [1, 0, ax * (1 - ay)], [1, 1, ax * ay]]) draws.push(T(tcv, cols, rows, -lx - q[0], -ly - q[1], cols * S, rows * S, q[2]));
                } else draws.push(T(tcv, cols, rows, tx0, ty0, cols * S, rows * S, 1));
                mix(ctx, 0, Wd, 0, Hd, draws, cuts);
            } else if (scrP !== null || PW) {                                  // 1.2: the terrain at device rows, each with its screen row's palette
                const lx = o.blend ? Math.floor(fx) : Math.round(fx), ax = o.blend ? fx - lx : 0, cy = o.blend ? Math.floor(vy * S) : Math.round(vy * S), ay = o.blend ? vy * S - cy : 0;
                const L0 = groundLayer(0, cy, false), L1 = ay > 0.002 ? groundLayer(1, cy + 1, false) : null;
                ctx.globalAlpha = 1; ctx.drawImage(L0, 0, 0, cols, Hd, -lx, 0, cols * S, Hd);
                if (L1) { ctx.globalAlpha = ay; ctx.drawImage(L1, 0, 0, cols, Hd, -lx, 0, cols * S, Hd); }
                if (ax > 0.002) { if (!w2 || w2.width !== Wd || w2.height !== Hd) w2 = anew(w2, Wd, Hd); const g2 = w2.getContext('2d'); g2.globalAlpha = 1; g2.clearRect(0, 0, Wd, Hd); g2.imageSmoothingEnabled = false; g2.drawImage(L0, 0, 0, cols, Hd, -lx - 1, 0, cols * S, Hd);
                    if (L1) { g2.globalAlpha = ay; g2.drawImage(L1, 0, 0, cols, Hd, -lx - 1, 0, cols * S, Hd); }
                    ctx.globalAlpha = ax; ctx.drawImage(w2, 0, 0); }
                ctx.globalAlpha = 1;
            } else if (o.blend) {                                              // two whole-pixel layers per axis, blended by the fraction
                const lx = Math.floor(fx), ly = Math.floor(fy), ax = fx - lx, ay = fy - ly, put = (dx, dy, a) => { if (a <= 0.002) return; ctx.globalAlpha = a; ctx.drawImage(tcv, 0, 0, cols, rows, -lx - dx, -ly - dy, cols * S, rows * S); };
                ctx.globalAlpha = 1; ctx.drawImage(tcv, 0, 0, cols, rows, -lx, -ly, cols * S, rows * S);
                if (ay > 0.002) put(0, 1, ay);
                if (ax > 0.002) { if (!w2 || w2.width !== Wd || w2.height !== Hd) w2 = anew(w2, Wd, Hd); const g2 = w2.getContext('2d'); g2.globalAlpha = 1; g2.clearRect(0, 0, Wd, Hd); g2.imageSmoothingEnabled = false; g2.drawImage(tcv, 0, 0, cols, rows, -lx - 1, -ly, cols * S, rows * S);
                    if (ay > 0.002) { g2.globalAlpha = ay; g2.drawImage(tcv, 0, 0, cols, rows, -lx - 1, -ly - 1, cols * S, rows * S); }
                    ctx.globalAlpha = ax; ctx.drawImage(w2, 0, 0); }
                ctx.globalAlpha = 1;
            } else ctx.drawImage(tcv, 0, 0, cols, rows, tx0, ty0, cols * S, rows * S);
            v.tx0 = tx0; v.ty0 = ty0;
            if (G.ground) G.ground(ctx, v);
            if (sg) sg('ground');
            for (const L of Ls) if (L.over) { const b = bandOf(L); layerOn(ctx, L, G, o, S, VW, VH, Wd, Hd, b[0], b[1], p32, scrRow, layerPal(L)); if (sg) sg('layer ' + L.id); }   // 1.3: above the ground, under the objects
            ctx.globalAlpha = 1; ctx.imageSmoothingEnabled = false;
            const pos = st.pos = [], sc = G.shadowColour === undefined ? 0 : G.shadowColour, flc = G.flashColour === undefined ? 9 : G.flashColour;
            for (const e of c.objs) {
                const a = e.a === undefined ? 256 : e.a; if (a <= 0) continue; const ob = e.o;
                if (G.skip && G.skip(ob)) continue;
                const fr = G.frame ? G.frame(ob) : null, op = G.op ? G.op(ob) | 0 : 0;
                let pix, w, h, ox, oy, key, used;
                if (fr && fr.w > 0) { pix = fr.pix; w = fr.w; h = fr.h; ox = fr.ox; oy = fr.oy; key = 'f' + fr.key + ':' + op;
                    used = op === 1 ? (1 << sc) >>> 0 : op === 2 ? (1 << flc) >>> 0 : fr.used !== undefined ? fr.used : (fr.used = usedOf(fr.pix)); }
                else { if (!ob.idx) continue; pix = ob.idx; w = ob.w; h = ob.h; ox = ob.ox || 0; oy = ob.oy || 0; key = 'i' + w + 'x' + h + ':' + (ob.key || fnv(ob.idx)) + ':' + op;
                    used = st.used.get(key); if (used === undefined) { if (st.used.size > 2000) st.used.clear(); st.used.set(key, used = op === 1 ? (1 << sc) >>> 0 : op === 2 ? (1 << flc) >>> 0 : usedOf(pix)); } }
                const sx = !!e.sx || !!e.screen, sy = !!e.sy || !!e.screen;
                const gx = sx ? ext.x + e.scr[0] + ox : e.x + ox - vx, gy = sy ? ext.y + e.scr[1] + oy : e.y + oy - vy;   // in the view (game px, fractions)
                const wy0 = Math.floor(vy + gy), sr0 = Math.floor(gy) - scr0 + palTop;
                const rp = scrP !== null ? bandRows(gy) : sy ? (yy) => Math.min(Math.max(sr0 + yy, 0), prow - 1) : (yy) => palRow(wy0 + yy);   // 1.2: palScreen - the screen rows it is drawn on
                const own = ob.pal ? ownOf(ob.pal) : null, ur = own ? (used & ~own.mask) >>> 0 : used;   // 1.7: ur = the colours it takes from the rows; none = one image wherever it is
                const tw = thingRows(ur, gy, scrP === null && sy), t32 = tw ? tw.p32 : p32, rpd = tw ? tw.rpd : own && !ur ? null : devRows(gy), sig = rpd ? 'd' + sigOf(t32, ur, h * k, rpd) : sigOf(p32, ur, h, own && !ur ? () => 0 : rp);
                const ck = key + (own ? own.sig : '') + '|' + sig + '|' + k, cv = image(ck, pix, w, h, k, rp, tw ? tw.pal : pal, op, sc, flc, rpd, own);
                const px = gx * S, py = gy * S, dw = w * S, dh = h * S;
                ctx.globalAlpha = a / 256;
                const anchor = [gx - ox + vx, gy - oy + vy];
                const masked = G.cover && G.behind && G.behind(ob) && (!sy || e.wcam) && Number.isInteger(S);   // 1.5: with the camera = still of the world
                let done = false;
                if (masked) {                                                  // behind the foreground: the object on its own layer, the cover cut out in the terrain's grid
                    const mx0 = Math.floor((px - tx0) / S + left), mx1 = Math.floor((px + dw - 1e-6 - tx0) / S + left), my0 = Math.floor((py - ty0) / S + top), my1 = Math.floor((py + dh - 1e-6 - ty0) / S + top);
                    const mw = Math.max(0, mx1 - mx0 + 1), mh = Math.max(0, my1 - my0 + 1); let any = false;
                    if (!mb || mb.length < mw * mh) mb = new Uint8Array(mw * mh * 2); mb.fill(0, 0, mw * mh);
                    if (!crow || crow.length < mw) crow = new Uint8Array(mw * 2);
                    for (let my = my0; my <= my1; my++) { const cr = crow.subarray(0, mw); cr.fill(0); if (!G.cover(my, mx0, mw, cr, ob)) continue;   // 1.8: ob
                        for (let i = 0; i < mw; i++) if (cr[i]) { mb[(my - my0) * mw + i] = 1; any = true; } }
                    if (any) {
                        const Lx = Math.floor(px), Ly = Math.floor(py), Lw = Math.ceil(dw) + 2, Lh = Math.ceil(dh) + 2;
                        const layer = grown(lays, mn, Lw, Lh), mcv = grown(masks, mn, Math.max(mw, 64), Math.max(mh, 64)); mn++;
                        const g = layer.getContext('2d'); g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1; g.clearRect(0, 0, Lw, Lh);
                        g.imageSmoothingEnabled = !!o.subpixel; g.drawImage(cv, 1, 1, w * k, h * k, o.subpixel ? px - Lx : Math.round(px) - Lx, o.subpixel ? py - Ly : Math.round(py) - Ly, dw, dh);
                        const mg = mcv.getContext('2d'); if (!mimg || mimg.width < mw || mimg.height < mh) mimg = mg.createImageData(Math.max(mcv.width, mimg ? mimg.width : 0), Math.max(mcv.height, mimg ? mimg.height : 0));   // 1.8: one image data for all masks, it only grows
                        { const m32 = new Uint32Array(mimg.data.buffer), mW = mimg.width; for (let y = 0; y < mh; y++) for (let x = 0; x < mw; x++) m32[y * mW + x] = mb[y * mw + x] ? 0xff000000 : 0; } mg.putImageData(mimg, 0, 0, 0, 0, mw, mh);
                        g.globalCompositeOperation = 'destination-out'; g.imageSmoothingEnabled = false; g.drawImage(mcv, 0, 0, mw, mh, (mx0 - left) * S + tx0 - Lx, (my0 - top) * S + ty0 - Ly, mw * S, mh * S); g.globalCompositeOperation = 'source-over';
                        if (o.soft > 0 && op === 1) { ctx.filter = 'blur(' + (o.soft * S).toFixed(2) + 'px)'; ctx.imageSmoothingEnabled = true; ctx.drawImage(layer, 0, 0, Lw, Lh, Lx, Ly, Lw, Lh); ctx.filter = 'none'; }
                        else { ctx.imageSmoothingEnabled = false; ctx.drawImage(layer, 0, 0, Lw, Lh, Lx, Ly, Lw, Lh); }
                        pos.push([ob.id, anchor[0], anchor[1]]); done = true;
                    }
                }
                if (!done) {
                    if (o.soft > 0 && op === 1) { const b = softOf(ck, cv, k, w, h, Math.round(dw), Math.round(dh), o.soft * S); ctx.imageSmoothingEnabled = true; ctx.drawImage(b, px - b._p, py - b._p); pos.push([ob.id, anchor[0], anchor[1]]); }
                    else if (!o.subpixel || (Math.abs(px - Math.round(px)) < 0.01 && Math.abs(py - Math.round(py)) < 0.01 && k === S)) {
                        ctx.imageSmoothingEnabled = false; ctx.drawImage(cv, 1, 1, w * k, h * k, Math.round(px), Math.round(py), dw, dh); pos.push([ob.id, Math.round(px) / S - ox + vx, Math.round(py) / S - oy + vy]); }
                    else { ctx.imageSmoothingEnabled = true; ctx.drawImage(cv, 1, 1, w * k, h * k, px, py, dw, dh); pos.push([ob.id, anchor[0], anchor[1]]); }
                }
                if (G.after) {                                                 // extras at the object's anchor with its palette rows
                    const ax0 = gx - ox, ay0 = gy - oy, a0 = a / 256;
                    G.after(ob, (im, ikey, alpha, ax, ay) => {
                        const rq = (yy) => rp(yy + ay + (im.oy || 0) - oy), iu0 = im.used !== undefined ? im.used : (im.used = usedOf(im.pix)), iu = own ? (iu0 & ~own.mask) >>> 0 : iu0, iw = thingRows(iu, ay0 + ay + (im.oy || 0), scrP === null && sy);
                        const isig = iw ? 'd' + sigOf(iw.p32, iu, im.h * k, iw.rpd) : sigOf(p32, iu, im.h, rq);
                        const icv = image(ikey + (own ? own.sig : '') + '|' + isig + '|' + k, im.pix, im.w, im.h, k, rq, iw ? iw.pal : pal, 0, sc, flc, iw ? iw.rpd : undefined, own);
                        const qx = (ax0 + ax + (im.ox || 0)) * S, qy = (ay0 + ay + (im.oy || 0)) * S; ctx.globalAlpha = a0 * alpha; ctx.imageSmoothingEnabled = !!o.subpixel;
                        if (o.subpixel) ctx.drawImage(icv, 1, 1, im.w * k, im.h * k, qx, qy, im.w * S, im.h * S); else ctx.drawImage(icv, 1, 1, im.w * k, im.h * k, Math.round(qx), Math.round(qy), im.w * S, im.h * S);
                        ctx.globalAlpha = a0; });
                }
            }
            ctx.globalAlpha = 1;
            if (sg) sg('objects');
            if (o.sprites && c.sprs && c.sprs.length) {                         // 1.1: the hardware sprites as WBSCENE.reference: lower k on top
                const sprs = c.sprs.slice().sort((p, q) => q.s.k - p.s.k), scam = c.spriteCam || c.cam;
                for (const sp of sprs) {
                    const s = sp.s, h = s.h | 0; if (!s.idx || h <= 0) continue;
                    const X = sp.sx && !sp.screen ? sp.x + c.cam[0] - scam[0] : sp.x, Y = sp.sy && !sp.screen ? sp.y + c.cam[1] - scam[1] : sp.y;
                    const gx = X - vx, gy = Y - vy;                              // in the view (game px)
                    const sr0 = Math.floor(gy) - scr0 + palTop, wy0 = Math.floor(vy + gy);
                    const rp = scrP !== null ? bandRows(gy) : sp.screen ? (yy) => Math.min(Math.max(sr0 + yy, 0), prow - 1) : (yy) => palRow(wy0 + yy);
                    const key = 's' + h + ':' + (s.key || fnv(s.idx)); let used = st.used.get(key);
                    if (used === undefined) { if (st.used.size > 2000) st.used.clear(); st.used.set(key, used = usedOf(s.idx)); }
                    const tw = thingRows(used, gy, scrP === null && sp.screen), rpd = tw ? tw.rpd : devRows(gy);
                    const cv = image(key + '|' + (rpd ? 'd' + sigOf(tw ? tw.p32 : p32, used, h * k, rpd) : sigOf(p32, used, h, rp)) + '|' + k, s.idx, 16, h, k, rp, tw ? tw.pal : pal, 0, 0, 0, rpd);
                    const px = gx * S, py = gy * S, dw = 16 * S, dh = h * S;
                    if (!o.subpixel || (Math.abs(px - Math.round(px)) < 0.01 && Math.abs(py - Math.round(py)) < 0.01 && k === S)) {
                        ctx.imageSmoothingEnabled = false; ctx.drawImage(cv, 1, 1, 16 * k, h * k, Math.round(px), Math.round(py), dw, dh); }
                    else { ctx.imageSmoothingEnabled = true; ctx.drawImage(cv, 1, 1, 16 * k, h * k, px, py, dw, dh); }
                    st.sprs++;
                }
            }
            if (sg) sg('sprites');
            if (G.top) { G.top(ctx, v); if (sg) sg('top'); }
            ctx.restore();
            trim((o.cacheMB > 0 ? o.cacheMB : Math.max(CACHE_MIN, CACHE_MB * S * S)) * 1048576);   // 1.7
            let ms;
            if (t0) { ms = performance.now() - t0; st.ms = st.ms === undefined ? ms : st.ms * 0.95 + ms * 0.05; if (ms > st.msMax) st.msMax = ms; }
            return { pos, ms };
        }
        return { VERSION, st, paint, clear() { for (const cv of st.cache.values()) cv.width = cv.height = 0; st.cache.clear(); st.used.clear(); st.mb = 0; }, info: () => ({ cache: st.cache.size, mb: st.mb, dropped: st.dropped, ms: st.ms, msMax: st.msMax }) };
    }
    /** 1.4 (kit 1.23.0, arek web fidelity): the recorder of paint()'s stages on a canvas of w x h device pixels: pass its
     *  stage as opt.stage; result() -> { pixels (RGBA as drawn), owner (a byte a pixel: the index into layers of the stage
     *  that last changed it, 0 = none: still the black the paint starts from), layers (the stages' names in the order met) }. */
    function stages(ctx, w, h) {
        const names = ['none'], owner = new Uint8Array(w * h); let prev = null;
        const stage = (name) => {
            const d = ctx.getImageData(0, 0, w, h).data; let ix = names.indexOf(name); if (ix < 0) { ix = names.length; names.push(name); }
            for (let i = 0, q = 0; i < w * h; i++, q += 4)
                if (prev ? d[q] !== prev[q] || d[q + 1] !== prev[q + 1] || d[q + 2] !== prev[q + 2] : (d[q] | d[q + 1] | d[q + 2]) !== 0) owner[i] = ix;
            prev = d;
        };
        return { stage, result: () => ({ pixels: prev ? new Uint8Array(prev.buffer.slice(0)) : null, owner, layers: names.slice() }) };
    }
    const api = { VERSION, create, usedOf, stages };
    if (typeof module !== 'undefined') module.exports = api; else root.WBKRESBA = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
