// wb-obraz.js - reference implementation of the display contract "wb-shell obraz 1.5"
// (amiga-re-kit, WB-OBRAZ-CRT.md). Whole device pixels per game row (S), zoom = window width in
// multiples of the Original's width W0, the CRT as a second canvas in device pixels, blur 0.8 game
// pixel at 100 %, the content placed on a whole device pixel by layout (left/top) - never transform.
// 1.4: a pixel aspect ratio `par` (PAL lores 1.04 = 14.75/14.1875, NTSC lores 0.857 = 12.2727/14.31818, 1 = square;
// any value a game or its player picks) is applied INSIDE the
// backing - the picture is W*S*par device pixels wide (contentSize, blit resamples horizontally only), the
// rows stay exact, the CRT layer still equals the backing. Never stretch a canvas by CSS: that breaks §1-§2.
// 1.5: a Presenter owns the visible game canvas - WebGL2 when the browser has it (one canvas, no copy between
// contexts: Safari keeps a 2D canvas the CPU writes to in CPU memory and a drawImage from a WebGL canvas waits for
// the GPU every frame - Alien Breed II, G31) or the 2D path with the same API. present({pixels}) shows a W x H RGBA
// frame, present({draw}) lets the game draw its own layers into the presenter's framebuffer in device pixels
// (W*S x H*S, before the aspect; both together: pixels first, draw on top); the geometry of 1.4 holds on both paths
// and §3 (brightness, contrast, saturation, blur) runs in the shader on the WebGL path. 1.5.1: size() that resizes the
// canvas shows the last picture again at once (a page drawing only on a new game frame blinked at a mode change in Safari).
// 1.5.2: the CRT layer is kept above the game canvas (a canvas appended after .crt-layer hid the CRT - Superfrog).
// 1.6: a fractional S (a mode transition, wb-scene 1.8): the framebuffer and the content are round(W * S) x round(H * S).
// 1.7 (kit 1.0.3, Alien Breed SE92 G3): present({ source | pixels + size, rect: [x, y, w, h] game px, smooth }) - a source of
// any size (a hires title, an interlude, a terminal) into a rectangle of the content, nearest by whole numbers or linear.
// No game data. Works as a <script> (global WBOBRAZ, also globalThis.WBOBRAZ - an ES module that imports
// nothing can read it there), as CommonJS (require) and in Node for tests.
// Projects copy this file (`arek web copy DIR`) and keep its sha256 in their docs.
//
// Test hooks a page provides for `arek web test URL` (contract §5):
//   window.wbObrazTest.set(mode, {zoom, crtDetail, crtShape, crt, blur, par}) -> info
//       mode 'original' | 'enhanced'; zoom: window width in multiples of W0, 0 = fit; par: pixel aspect (1.4,
//       default 1); returns {scale: S, W, H, P, D, par, origin: [x, y] device px, backing: [w, h],
//        content: [round(W*S*par), H*S], crtLayer: [w, h], crtOrigin: [x, y], gl: bool (1.5)}   (Screen.info() gives origin/backing/crtLayer/crtOrigin)
//   window.wbObrazTest.fill(kind) -> true      kind 'grey' | 'rows' | 'cols' (testPattern); the pattern must stay
//       on the canvas until the next set() - a running game must not paint over it (pause it, or hold the pattern)
//   window.wbObrazTest.gl() -> bool (1.5)      the WebGL path is on; a page honours ?gl=0 / ?gl=1 so the test runs both
// arek web test needs `pip install amiga-re-kit[web]` and `python -m playwright install chromium`.
// 1.8 (kit 1.0.32, Xenon 2 KIT-GAP 12): new Screen(gameEl, canvas, { crtEnhanced: 'original' }) - a game whose Enhanced only
// smooths the motion (the Original picture, the same scale) draws the Original CRT in both modes; Screen.info().crtLook
// names the pattern drawn and `arek web test` expects it. Default 'screen': Enhanced keeps its own fixed grid of device pixels.
// 1.10 (kit 1.0.88, the user 2026-11-17): Enhanced shows the CRT without the darkened edges (the vignette .game::after,
// --crt-edge): Screen.crt() sets --crt-edge 0 on the game element in Enhanced - inline, so a page's own copy of the
// rule obeys too; Original keeps the edges by the detail. new Screen(gameEl, canvas, { edgeEnhanced: true }) keeps them
// in Enhanced; Screen.info().crtEdge says whether the edges are drawn.
// 1.11 (kit 1.0.91, the user 2026-11-18: zoom buttons, an automatic zoom): zoomSteps(w0, w, dpr, limit, par) - the zooms
// this display shows exactly (S = 1 .. the largest that fits, each as a zoom in multiples of w0), the list the pages built
// each their own way (SWIV k / dpr left the aspect out); watchDpr(fn) calls fn(dpr) when devicePixelRatio changes (the
// window moved to a monitor of another scale, the browser zoom) - a resize event does not always come then; zoom 0 is
// called 'auto' (WORDS.fit): the largest exact zoom that fits, following the window.
// 1.12 (kit 1.0.92, the user 2026-11-18: a stepless zoom): stepless(zoom, w0, w, dpr, limit, par) -> { S, shrink, real } -
// any zoom (auto: the whole window) as real device pixels per game row; the game is drawn at the next whole S as always
// (the framebuffer, wb-scene, the test pattern) and the presenter's last pass shrinks it to real = S * shrink with a linear
// sample: the inside of every game pixel stays one colour, its edge blends over at most one device pixel, no row is
// doubled or lost. Presenter.size(W, H, S, par, dpr, shrink), contentSize(W, H, S, par, shrink), blit(..., shrink) and
// Screen.crt({ ..., shrink }) take it; the canvas stays on whole device pixels (box = backing, §1 holds). The Original CRT
// keeps one line per game row at the fractional period (P * shrink, antialiased edges), the Enhanced grid stays in device
// pixels. shrink 1 (or none) = the whole-pixel picture of 1.11, byte for byte.
// 1.13 (kit 1.28.0, Shadow of the Beast III's KIT-GAP G33: Safari): new Presenter(canvas, { gl: 'auto', source: '2d' }) - a page whose
// picture is made on a 2D canvas (wb-kresba) and handed over as `source` says so. WebKit reads such a canvas back through the
// processor for texImage2D (5 - 12 ms of the main thread in every frame, by its size; Chromium 0.2 ms), so there 'auto' takes the
// 2D path; elsewhere, and with gl: 'on', nothing changes. And the 2D path draws what the WebGL path draws under an aspect and a
// shrink: every game pixel S x S device pixels first, then one linear sample (1.4 - 1.12: the game's columns resampled themselves
// - soft - and a `rect` picture by the nearest column - uneven). Without an aspect and a shrink only `smooth: true` changes there: it
// samples linearly, as WebGL does (it was bicubic). The monitor's knobs stay the browser's CSS filter on the 2D path, the blur too - but in
// WebKit: its blur() has a smallest width, 1.8 device pixels at dpr 2, twice what the Enhanced default asks for at S = 6. There the 2D path
// softens the picture itself (softness, soften) as much as the WebGL path does, up to 2.2 device pixels; CSS above that.
'use strict';
const WBOBRAZ = (() => {
    const VERSION = '1.13';
    const CRT_DETAILS = ['fine', 'standard', 'strong'];
    const CRT_SHAPES = ['lines', 'grid'];
    // 1.3 values (Alien Breed / Turrican II, 2026-10-22: larger steps between the levels)
    const CRT_ROW = { fine: .25, standard: .40, strong: .55 };                    // Original: dark part of a game row
    const CRT_SCREEN = { fine: 2, standard: 3, strong: 4 };                       // Enhanced: fixed grid of device pixels
    const CRT_LINE = { original: { fine: .12, standard: .35, strong: .65 }, enhanced: { fine: .08, standard: .25, strong: .50 } };
    const CRT_RGB = { fine: .01, standard: .03, strong: .06 };
    const MODE_MS = 450;
    const VIEW_DEFAULTS = { original: { zoom: 2, crt: true, crtDetail: 'strong', crtShape: 'lines', blur: 0 },
                            enhanced: { zoom: 3, crt: true, crtDetail: 'fine', crtShape: 'lines', blur: 20 } };
    const WORDS = { fit: 'auto', limited: 'limited to', actual: 'actually' };  // games pass their own (Czech: auto, omezeno na, skutečně); 1.11: 'fit' -> 'auto'
    const dprNow = () => (typeof window !== 'undefined' && window.devicePixelRatio) || 1;

    /** S, whole device pixels per game row (§1). zoom = window width in multiples of w0 (0 = fit), w = logical
     *  canvas width, limit = the largest CSS px per game pixel that fits (the page computes it with the aspect:
     *  min(aw / (W * par), ah / H)). Zoom: round(zoom*w0/w*dpr/par), fit: floor(limit*dpr). par (1.4) default 1. */
    function deviceScale(zoom, w0, w, dpr, limit, par) {
        par = par > 0 ? par : 1;
        const floor = Math.max(1, Math.floor(limit * dpr + 1e-6));
        return zoom > 0 ? Math.min(Math.max(1, Math.round(zoom * w0 / w * dpr / par)), floor) : floor;
    }
    /** 1.11: the zooms this display shows exactly - one per whole device scale S = 1 .. floor(limit * dpr) (at least 1),
     *  each as the zoom deviceScale turns back into S: S * w * par / (w0 * dpr), 4 decimals. For wb-nastaveni's
     *  spec.zoomSteps: `zoomSteps: () => WBOBRAZ.zoomSteps(W0, W, devicePixelRatio, limit(), par())`. */
    function zoomSteps(w0, w, dpr, limit, par) {
        par = par > 0 ? par : 1; dpr = dpr > 0 ? dpr : 1;
        const top = Math.max(1, Math.floor(limit * dpr + 1e-6)), out = [];
        for (let S = 1; S <= top; S++) out.push(+(S * w * par / (w0 * dpr)).toFixed(4));
        return out;
    }
    /** 1.11: fn(dpr) whenever devicePixelRatio changes (a monitor of another scale, the browser zoom); returns stop().
     *  One media query for the current ratio, armed again after each change. No window (Node): stop() only. */
    function watchDpr(fn) {
        let mq = null, stopped = false;
        const arm = () => {
            if (stopped || typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
            mq = window.matchMedia('(resolution: ' + dprNow() + 'dppx)');
            const on = () => { mq.removeEventListener('change', on); arm(); fn(dprNow()); };
            mq.addEventListener('change', on);
            mq._wbOn = on;
        };
        arm();
        return () => { stopped = true; if (mq && mq._wbOn) mq.removeEventListener('change', mq._wbOn); };
    }
    /** The game content in device pixels (1.4): [round(W*S*par), H*S] - the aspect stretches the picture horizontally
     *  inside the backing, rows stay S device pixels each. */
    function contentSize(W, H, S, par, shrink) {
        par = par > 0 ? par : 1; const k = shrink > 0 && shrink < 1 ? shrink : 1;   // 1.12: the stepless shrink
        return [Math.round(W * S * par * k), Math.round(H * S * k)];            // 1.6: S may be fractional during a mode transition
    }
    /** 1.12: a stepless zoom - real device pixels per game row for `zoom` (multiples of w0; 0 = auto: the whole window,
     *  limit * dpr), at least 1, at most the window; S = the whole scale the game is drawn at (ceil), shrink = real / S
     *  (1 when real is whole within 1/1000). */
    function stepless(zoom, w0, w, dpr, limit, par) {
        par = par > 0 ? par : 1; dpr = dpr > 0 ? dpr : 1;
        const top = Math.max(1, limit * dpr);
        const real = Math.min(top, Math.max(1, zoom > 0 ? zoom * w0 / w * dpr / par : top)), whole = Math.round(real);
        if (Math.abs(real - whole) < 1e-3) return { S: whole, shrink: 1, real: whole };
        const S = Math.ceil(real);
        return { S, shrink: real / S, real };
    }
    /** 1.13: WebGL reads a 2D canvas back through the processor here (WebKit: Safari, every browser on iOS). */
    const readsBack = () => typeof navigator !== 'undefined' && /^Apple/.test(navigator.vendor || '');
    let blitTmp = null, blitBig = null;
    const sized = (c, w, h) => { if (!c) c = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : document.createElement('canvas'); if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } return c; };
    const smooth = (g, on) => { g.imageSmoothingEnabled = on; if (on) g.imageSmoothingQuality = 'low'; };   // 1.13: the WebGL path's linear sample ('high' is bicubic, and made of smaller pictures when shrunk)
    /** 1.13: the last pass on the 2D path as the WebGL path samples it: the sw x sh part at (x, y) of the fw x fh content in whole device
     *  pixels, scaled by exactly sx, sy (the aspect, the shrink), into the cw x ch content of a bw wide backing. The content's size is
     *  rounded: the columns count from the left, the rows from the bottom (as GL's do); a last column or a first row that the picture
     *  covers in part gets its edge under it, what reaches beyond the content is black again (bw 0: a layer with a rim, see softness). */
    function lastPass(g, src, x, y, sw, sh, fw, fh, sx, sy, cw, ch, bw) {
        const oy = ch - fh * sy, X = x * sx, Y = oy + y * sy, w = sw * sx, h = sh * sy, col = x + sw === fw && fw * sx < cw, row = y === 0 && oy > 0; smooth(g, true);
        if (!bw) rim(g, src, sw, sh, X, Y, w, h, cw, ch, RIM, x <= 0, y <= 0, x + sw >= fw, y + sh >= fh);
        else if (col || row) rim(g, src, sw, sh, X, Y, w, h, cw, ch, 0, false, row, col, false);
        g.drawImage(src, 0, 0, sw, sh, X, Y, w, h);
        if (bw > cw && fw * sx > cw) { g.fillStyle = '#000'; g.fillRect(cw, 0, bw - cw, ch); }
    }
    /** 1.13: the WebGL path's blur on 2D canvases, for WebKit: two passes, each the mean of the picture shifted by (dx, dy) and by (-dx, -dy), part of a
     *  device pixel - the linear sample between the pixels is what softens - the first over one diagonal, the second over the other. The variances add
     *  up to those of the shader's kernel (whole device pixels, radius ceil(3 sigma)), along the columns scaled by sx, along the rows for
     *  sigma * sy, as the shader's two halves run. `side` = the weight of one shifted copy: 1/2, less with a copy in the middle, which a
     *  wider blur needs. Against the shader: a sharp edge at most 2 % of its step off up to sigma 2. -> null when there is nothing to see.
     *  The picture lies on the layers with a rim of RIM device pixels around the content, its edges carried on, so that no copy ever shows or
     *  samples what is beyond the picture (WebKit samples past a drawImage's source rectangle when nothing is scaled). */
    const SOFT_MAX = 2.2, RIM = 4;
    function softness(sigma, sx, sy) {
        const spread = (s) => { let n = 1, v = 0; for (let k = 1; k <= Math.ceil(3 * s); k++) { const w = 2 * Math.exp(-k * k / (2 * s * s)); n += w; v += w * k * k; } return v / n; };
        const px = spread(sigma) * sx * sx / 2, py = spread(sigma * sy) / 2, p = (px + py) / 2;        // of one pass
        if (!(p > .01)) return null;
        let side = .5; if (p > .5) { let n = 1; for (let k = 1; k < 9; k++) n += 2 * Math.exp(-k * k / (2 * p)); side = (1 - 1 / n) / 2; }
        const reach = (e) => { const n = Math.floor(Math.sqrt(e)); return n + (e - n * n) / (2 * n + 1); };   // the shift whose linear sample has the mean square e
        return { side, dx: reach(px / (2 * side)), dy: reach(py / (2 * side)) };
    }
    /** One of the two passes: the w x h picture `src` (the rim included) into g at (o, o). */
    function soften(g, src, w, h, o, dx, dy, side) {
        smooth(g, true); if (side < .5) g.drawImage(src, 0, 0, w, h, o, o, w, h);
        g.globalAlpha = side / (1 - side); g.drawImage(src, 0, 0, w, h, o + dx, o + dy, w, h);
        g.globalAlpha = side; g.drawImage(src, 0, 0, w, h, o - dx, o - dy, w, h); g.globalAlpha = 1;
    }
    /** The rim of the sw x sh picture `src` that is drawn next into the rectangle X, Y, w, h of the cw x ch content: its outermost column or row carried on from one
     *  device pixel inside to m beyond the content, at the sides (left, top, right, bottom) asked for. The whole picture is drawn, a pixel Z wide across the
     *  edge and its middle where the strip begins, and clipped to the strip: a part of a canvas that is also scaled cost WebKit one frame of 50 - 75 ms, the
     *  83rd of the page that did it. */
    function rim(g, src, sw, sh, X, Y, w, h, cw, ch, m, L, T, R, B) {
        const Z = 3 * RIM, xs = [[X, w, X, w]], ys = [[Y, h, Y, h]];                            // a strip's start and size, the whole picture's start and size
        if (L) xs.push([-m, X + 1 + m, X + 1 - Z / 2, sw * Z]); if (R) xs.push([X + w - 1, cw + m - X - w + 1, X + w - 1 + Z / 2 - sw * Z, sw * Z]);
        if (T) ys.push([-m, Y + 1 + m, Y + 1 - Z / 2, sh * Z]); if (B) ys.push([Y + h - 1, ch + m - Y - h + 1, Y + h - 1 + Z / 2 - sh * Z, sh * Z]);
        xs.forEach(([x, dw, px, pw], i) => ys.forEach(([y, dh, py, ph], j) => {
            if (i || j) { g.save(); g.beginPath(); g.rect(x, y, dw, dh); g.clip(); g.drawImage(src, 0, 0, sw, sh, px, py, pw, ph); g.restore(); } }));
    }
    /** Draw the W x H game picture `src` (a canvas, image or bitmap) into the backing `c` as its content (1.4): every
     *  game row exactly S device rows; with par = 1 every column exactly S device columns (no smoothing), otherwise the
     *  columns are resampled horizontally only (1.13: S times first, then linearly by the aspect, as the WebGL path; then the rows
     *  replicated without smoothing). */
    function blit(c, src, W, H, S, par, shrink) { return put(c.getContext('2d'), c.width, src, W, H, S, par, shrink); }
    function put(g, bw, src, W, H, S, par, shrink) {                             // bw = the backing's width, 0 = a layer with a rim
        par = par > 0 ? par : 1; const k = shrink > 0 && shrink < 1 ? shrink : 1;
        const [w, h] = contentSize(W, H, S, par, k), fw = Math.round(W * S), fh = Math.round(H * S);
        if (k < 1) {                                                              // 1.12: whole S first, then the linear shrink
            blitBig = sized(blitBig, fw, fh); const b = blitBig.getContext('2d'); smooth(b, false); b.drawImage(src, 0, 0, W, H, 0, 0, fw, fh);
            lastPass(g, blitBig, 0, 0, fw, fh, fw, fh, par * k, k, w, h, bw);
        } else if (par === 1) { smooth(g, false); if (!bw) rim(g, src, W, H, 0, 0, w, h, w, h, RIM, 1, 1, 1, 1); g.drawImage(src, 0, 0, W, H, 0, 0, w, h); }
        else {
            blitBig = sized(blitBig, fw, H); const b = blitBig.getContext('2d'); smooth(b, false); b.drawImage(src, 0, 0, W, H, 0, 0, fw, H);   // 1.13: every column S times, 1 row per row
            blitTmp = sized(blitTmp, w, H); const t = blitTmp.getContext('2d'); lastPass(t, blitBig, 0, 0, fw, H, fw, H, par, 1, w, H, w);   // the aspect
            smooth(g, false); if (!bw) rim(g, blitTmp, w, H, 0, 0, w, h, w, h, RIM, 1, 1, 1, 1);
            g.drawImage(blitTmp, 0, 0, w, H, 0, 0, w, h);                              // rows replicated S times, exact
        }
        return [w, h];
    }
    /** Period P and dark band D in device pixels (§2): Original P = max(2, S), D = round(P * row); Enhanced fixed P, D = 1. */
    function crtParams(mode, detail, S) {
        const P = mode === 'original' ? Math.max(2, S) : (CRT_SCREEN[detail] || 3);
        const D = mode === 'original' ? Math.max(1, Math.round(P * (CRT_ROW[detail] || .40))) : 1;
        return { P, D };
    }
    /** Scanlines and R/G/B mask into a canvas whose backing is w x h device pixels (§2). shape 'grid' also darkens
     *  the end of every column period (squares), crossings only once. Returns { P, D, shape }. */
    function drawCrt(c, mode, detail, S, dpr, w, h, shape, shrink) {
        const { P: P0, D: D0 } = crtParams(mode, detail, S);
        const sh = mode === 'original' && shrink > 0 && shrink < 1 ? shrink : 1;  // 1.12: the Original lines follow the game rows
        const P = P0 * sh, D = D0 * sh;
        const line = (CRT_LINE[mode] || CRT_LINE.enhanced)[detail] || .35, rgb = CRT_RGB[detail] || .03;
        c.width = w; c.height = h;
        if (c.style) { c.style.width = w / dpr + 'px'; c.style.height = h / dpr + 'px'; }
        const g = c.getContext('2d'); g.clearRect(0, 0, w, h);
        ['255,0,0', '0,255,0', '0,0,255'].forEach((col, k) => {
            g.fillStyle = 'rgba(' + col + ',' + rgb + ')';
            for (let x = k; x < w; x += 3) g.fillRect(x, 0, 1, h);
        });
        g.fillStyle = 'rgba(0,0,0,' + line + ')';
        if (shape === 'grid')                                                     // 1.12: by index - a fractional period does not drift
            for (let r = 0; r * P < h; r++) {
                const y = r * P, bot = Math.min(h, y + P - D);
                for (let q = 1; q * P - D < w; q++) g.fillRect(q * P - D, y, D, bot - y);
            }
        for (let n = 1; n * P - D < h; n++) g.fillRect(0, n * P - D, w, D);
        return { P, D, shape: shape === 'grid' ? 'grid' : 'lines' };
    }
    /** CSS filter of the game canvas (§3): monitor knobs only when not 100 %, blur = blur/100 * 0.8 * pixel
     *  (pixel = CSS px per game pixel = S/dpr); nothing at all when everything is neutral (no extra layer). */
    function filter(look, pixel) {
        const parts = [], k = (v) => (typeof v === 'number' ? v : 100);
        const b = k(look.brightness), c = k(look.contrast), s = k(look.saturation);
        if (Math.round(b) !== 100) parts.push('brightness(' + (b / 100).toFixed(3) + ')');
        if (Math.round(c) !== 100) parts.push('contrast(' + (c / 100).toFixed(3) + ')');
        if (Math.round(s) !== 100) parts.push('saturate(' + (s / 100).toFixed(3) + ')');
        if (look.blur > .05) parts.push('blur(' + (look.blur / 100 * 0.8 * pixel).toFixed(2) + 'px)');
        return parts.length ? parts.join(' ') : 'none';
    }
    /** CRT opacity during the mode change (§4): both with CRT - the old pattern fades to 40 % and the new one
     *  takes over at half time; otherwise linear. */
    function crtOn(e, from, to) {
        if (from > 0 && to > 0) return e < .5 ? from * (1 - 1.2 * e) : 1 - 1.2 * (1 - e);
        return from + (to - from) * e;
    }
    const smoothstep = (t) => t * t * (3 - 2 * t);
    /** The zoom as the player wished it and as whole device pixels made it ("3x - limited to 2.5x"); par (1.4) default 1. */
    function zoomLabel(wish, S, dpr, w0, w, words, par) {
        par = par > 0 ? par : 1;
        const t = Object.assign({}, WORDS, words || {}), real = S * par / dpr * w / w0;
        const x = (n) => String(+n.toFixed(2)) + '×';
        if (!(wish > 0)) return t.fit + ' (' + x(real) + ')';
        if (Math.abs(real - wish) < .005) return x(wish);
        return x(wish) + ' · ' + (S < Math.round(wish * w0 / w * dpr / par) ? t.limited : t.actual) + ' ' + x(real);
    }
    /** Layout quantum (1.3): a canvas is drawn exactly only when its CSS position and size are whole CSS pixels
     *  (Chromium keeps layout in 1/64 CSS px and paints a half CSS px a device row off - Alien Breed, dpr 2).
     *  q = the fewest device pixels that are a whole number of CSS px: 1 at dpr 1, 5 at 1.25, 3 at 1.5, 2 at 2.
     *  Sizes and positions are kept on multiples of q; otherwise an edge row blends, a row doubles or goes. */
    function quantum(dpr) {
        for (let q = 1; q <= 64; q++) { const u = q / dpr; if (Math.abs(u - Math.round(u)) < 1e-6) return q; }
        return 1;
    }
    /** n device pixels rounded up to the layout quantum (the canvas backing; the game draws into its top left W·S x H·S). */
    function padded(n, dpr) { const q = quantum(dpr); return Math.ceil(n / q) * q; }
    /** Offset (CSS px) that puts a box whose left/top are at `left`, `top` CSS px on whole device pixels that are
     *  multiples of the layout quantum. */
    function snap(left, top, dpr) {
        const q = quantum(dpr), at = (v) => (Math.round(v * dpr / q) * q - v * dpr) / dpr;
        return [at(left), at(top)];
    }
    /** Fill the game content (contentSize, top left of the canvas) with a test pattern (§5): 'grey' (#808080,
     *  §5.4), 'rows' - game row y gets the grey 32 + 24 * (y mod 8), so a doubled or missing row shows (§5.4b) -
     *  or 'cols', the same per game column (under an aspect the columns are round(x*S*par) wide, crisp, unequal).
     *  The padding beyond the content stays black. par (1.4) default 1. */
    function testPattern(c, kind, W, H, S, par) {
        const [w, h] = contentSize(W, H, S, par), g = c.getContext('2d');
        g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height);
        if (kind === 'grey') { g.fillStyle = '#808080'; g.fillRect(0, 0, w, h); return; }
        if (kind === 'cols') {
            for (let x = 0; x < W; x++) {
                const v = 32 + 24 * (x % 8), x0 = Math.round(x * w / W), x1 = Math.round((x + 1) * w / W);
                g.fillStyle = 'rgb(' + v + ',' + v + ',' + v + ')';
                g.fillRect(x0, 0, x1 - x0, h);
            }
            return;
        }
        for (let y = 0; y < H; y++) {
            const v = 32 + 24 * (y % 8);
            g.fillStyle = 'rgb(' + v + ',' + v + ',' + v + ')';
            g.fillRect(0, y * S, w, S);
        }
    }

    /** A W x H RGBA test pattern as pixels (1.5): 'grey' #808080, 'rows' 32 + 24 * (y mod 8), 'cols' the same per column. */
    function patternPixels(kind, W, H) {
        const p = new Uint8ClampedArray(W * H * 4);
        for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
            const v = kind === 'grey' ? 0x80 : 32 + 24 * ((kind === 'cols' ? x : y) % 8), i = (y * W + x) * 4;
            p[i] = p[i + 1] = p[i + 2] = v; p[i + 3] = 255;
        }
        return p;
    }
    // the WebGL path's shaders (1.5): a full-screen triangle; SCALE puts the W x H frame into the framebuffer with every
    // game pixel exactly S x S device pixels (the frame's row 0 is the top, the framebuffer's row 0 the bottom, as GL has
    // it); BLUR_H a horizontal gaussian; FINAL samples the framebuffer for the canvas: exact rows, the columns resampled
    // by the aspect (linear between device columns; 1:1 texel fetch at par 1), the vertical blur and §3 as CSS defines
    // them (brightness, contrast, saturate), the padding beyond the content black.
    const GLSL = {
        vs: '#version 300 es\nvoid main() { vec2 p = vec2((gl_VertexID & 1) * 4 - 1, (gl_VertexID & 2) * 2 - 1); gl_Position = vec4(p, 0.0, 1.0); }',
        scale: '#version 300 es\nprecision highp float; uniform sampler2D tex; uniform ivec3 geo; out vec4 o;\n' +
               'void main() { ivec2 d = ivec2(gl_FragCoord.xy); ivec2 g = ivec2(d.x / geo.z, geo.y - 1 - d.y / geo.z);\n' +
               '  o = vec4(texelFetch(tex, g, 0).rgb, 1.0); }',
        blurh: '#version 300 es\nprecision highp float; uniform sampler2D tex; uniform float sigma; uniform vec2 size; out vec4 o;\n' +
               'void main() { int r = int(ceil(3.0 * sigma)); vec3 acc = vec3(0.0); float wsum = 0.0;\n' +
               '  for (int k = -r; k <= r; k++) { float w = exp(-float(k * k) / (2.0 * sigma * sigma));\n' +
               '    acc += w * texture(tex, (gl_FragCoord.xy + vec2(float(k), 0.0)) / size).rgb; wsum += w; }\n' +
               '  o = vec4(acc / wsum, 1.0); }',
        rect: '#version 300 es\nprecision highp float; uniform sampler2D tex; uniform ivec4 rect; uniform ivec2 src; uniform int lin; uniform int fh; out vec4 o;\n' +
              'void main() { ivec2 d = ivec2(gl_FragCoord.xy); int x = d.x - rect.x, y = (fh - 1 - d.y) - rect.y;\n' +
              '  if (x < 0 || y < 0 || x >= rect.z || y >= rect.w) discard;\n' +
              '  if (lin == 1) { o = vec4(texture(tex, vec2((float(x) + 0.5) / float(rect.z), (float(y) + 0.5) / float(rect.w))).rgb, 1.0); return; }\n' +
              '  o = vec4(texelFetch(tex, ivec2((x * src.x) / rect.z, (y * src.y) / rect.w), 0).rgb, 1.0); }',
        final: '#version 300 es\nprecision highp float; uniform sampler2D tex; uniform vec2 size; uniform vec2 content; uniform float pad;\n' +
               'uniform float par; uniform float shrink; uniform float sigma; uniform vec4 look; out vec4 o;\n' +
               'vec3 fetch(float x, float y) { vec2 uv = vec2((x + 0.5) / (par * shrink), (floor(y) + 0.5) / shrink) / size;\n' +
               '  return (par == 1.0 && shrink == 1.0 ? texelFetch(tex, ivec2(int(x), int(y)), 0) : texture(tex, uv)).rgb; }\n' +
               'void main() { float x = floor(gl_FragCoord.x), y = floor(gl_FragCoord.y) - pad;\n' +
               '  if (x >= content.x || y < 0.0) { o = vec4(0.0, 0.0, 0.0, 1.0); return; }\n' +
               '  vec3 c;\n' +
               '  if (sigma > 0.0) { int r = int(ceil(3.0 * sigma)); vec3 acc = vec3(0.0); float wsum = 0.0;\n' +
               '    for (int k = -r; k <= r; k++) { float yy = y + float(k); if (yy < 0.0 || yy >= content.y) continue;\n' +
               '      float w = exp(-float(k * k) / (2.0 * sigma * sigma)); acc += w * fetch(x, yy); wsum += w; }\n' +
               '    c = acc / wsum; } else c = fetch(x, y);\n' +
               '  c = c * look.x; c = (c - 0.5) * look.y + 0.5;\n' +
               '  float l = dot(c, vec3(0.2126, 0.7152, 0.0722)); c = mix(vec3(l), c, look.z);\n' +
               '  o = vec4(clamp(c, 0.0, 1.0), 1.0); }',
    };
    const isShared = (v) => typeof SharedArrayBuffer !== 'undefined' && v && v.buffer instanceof SharedArrayBuffer;

    /** The visible game canvas (1.5): the WebGL2 path when the browser has it and opts.gl is not 'off' ('on' insists:
     *  no fallback), otherwise the 2D path - the same API, so a page is written once; .gl is true on the WebGL path.
     *  1.13: opts.source '2d' = the page's pictures are 2D canvases: 'auto' takes the 2D path in WebKit. Methods:
     *    size(W, H, S, par, dpr, shrink) -> { backing, content, redrawn }   allocates the backing (padded, §1.4), the framebuffer
     *        (W*S x H*S always; 1.12: shrink < 1 - the stepless zoom - makes the content W*S*par*shrink x H*S*shrink, sampled linearly)
     *        and the textures in one call (W, H may change every frame, e.g. during the mode transition), sets the CSS size;
     *        1.5.1: a resized canvas shows the last picture again at once (redrawn) - from the last frame when W x H is
     *        the same, from the framebuffer when W*S x H*S is; otherwise (redrawn false) present() in the same frame
     *    look({ brightness, contrast, saturation, blur })   §3; the WebGL path in the shader, the 2D path as CSS filter (1.13: a small blur in WebKit
     *        on 2D canvases, seen from the next present() on, as in the shader)
     *    present({ pixels | source, draw }) -> bool          pixels: W x H RGBA (Uint8Array / Uint8ClampedArray /
     *        ImageData; a view over a SharedArrayBuffer is copied), source: a canvas / image / bitmap; draw(gl, fbo,
     *        { w: W*S, h: H*S }): the game draws into the presenter's framebuffer in device pixels before the aspect,
     *        row 0 at the bottom (GL); the presenter restores its own state afterwards. On the 2D path draw is not
     *        possible: present returns false and the game sends pixels (check .gl first).
     *    fill(kind) -> true                                  the test pattern (§5) through the same path
     *    info() -> { gl, content, backing, lost, restores }
     *  1.9: the WebGL context can be lost at any time (a phone in the background, a GPU switch, a driver reset). The
     *  presenter asks for it back (preventDefault on webglcontextlost), draws nothing while it is gone (.lost true,
     *  present() false) and on webglcontextrestored builds its programs, textures and framebuffers again at the
     *  current size; then it calls every onRestore(fn) callback (wb-scene attaches again by itself) - the page presents
     *  its next frame as always. onLost(fn) tells the page (to pause, to show a note). */
    class Presenter {
        constructor(canvas, opts) {
            opts = opts || {};
            this.canvas = canvas; this.W = 0; this.H = 0; this.S = 1; this.par = 1; this.dpr = 1;
            this.content = [0, 0]; this.backing = [0, 0]; this.lookv = { brightness: 100, contrast: 100, saturation: 100, blur: 0 };
            this.lost = false; this.restores = 0; this._onLost = []; this._onRestore = [];
            const want = opts.gl || 'auto', flat = want === 'off' || (want === 'auto' && opts.source === '2d' && readsBack());   // 1.13
            this.g = null; this.gl = false;
            if (!flat && canvas.getContext) {
                const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false, stencil: false, premultipliedAlpha: false, preserveDrawingBuffer: !!opts.preserve });
                if (gl) {
                    this._glInit(gl); this.gl = true;
                    if (canvas.addEventListener) {
                        canvas.addEventListener('webglcontextlost', (e) => {
                            if (e.preventDefault) e.preventDefault();          // without it the browser never restores the context
                            this.lost = true; this.last = null;
                            for (const fn of this._onLost) { try { fn(this); } catch (err) { console.error(err); } }
                        });
                        canvas.addEventListener('webglcontextrestored', () => {
                            this._glInit(this.g);                             // every program, texture and framebuffer is gone
                            this.lost = false; this.restores++; this.last = null;
                            if (this.W && this.H) this.size(this.W, this.H, this.S, this.par, this.dpr);
                            for (const fn of this._onRestore) { try { fn(this); } catch (err) { console.error(err); } }
                        });
                    }
                }
                else if (want === 'on') throw new Error('wb-obraz: no WebGL2');
            }
            this.soft = null; this.under = [null, null];                          // 1.13: the blur made on 2D canvases and the two canvases under the visible one
            if (!this.g) { this.ctx = canvas.getContext('2d'); this.frame = null; }
        }
        onLost(fn) { this._onLost.push(fn); return this; }
        onRestore(fn) { this._onRestore.push(fn); return this; }
        _program(gl, fs) {
            const mk = (type, src) => { const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh);
                if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error('wb-obraz shader: ' + gl.getShaderInfoLog(sh)); return sh; };
            const pr = gl.createProgram(); gl.attachShader(pr, mk(gl.VERTEX_SHADER, GLSL.vs)); gl.attachShader(pr, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(pr);
            if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error('wb-obraz program: ' + gl.getProgramInfoLog(pr));
            return pr;
        }
        _tex(gl) {
            const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
            return t;
        }
        _glInit(gl) {
            this.g = gl;
            this.vao = gl.createVertexArray();
            this.pScale = this._program(gl, GLSL.scale); this.pBlur = this._program(gl, GLSL.blurh); this.pFinal = this._program(gl, GLSL.final); this.pRect = this._program(gl, GLSL.rect);
            this.tFrame = this._tex(gl); this.tFbo = this._tex(gl); this.tBlur = this._tex(gl); this.tRect = this._tex(gl);
            this.fbo = gl.createFramebuffer(); this.fboBlur = gl.createFramebuffer();
            this.u = {};
            for (const [name, pr] of [['scale', this.pScale], ['blur', this.pBlur], ['final', this.pFinal], ['rect', this.pRect]]) {
                this.u[name] = {};
                for (const n of ['tex', 'geo', 'sigma', 'size', 'content', 'pad', 'par', 'shrink', 'look', 'rect', 'src', 'lin', 'fh']) this.u[name][n] = gl.getUniformLocation(pr, n);
            }
            this.fboSize = [0, 0]; this.frameSize = [0, 0]; this.copy = null;
            gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
        }
        size(W, H, S, par, dpr, shrink) {
            par = par > 0 ? par : 1; dpr = dpr || dprNow();
            shrink = shrink > 0 && shrink < 1 ? shrink : 1;                     // 1.12: the stepless shrink of the last pass
            const same = this.shrink === shrink;
            this.W = W; this.H = H; this.S = S; this.par = par; this.dpr = dpr; this.shrink = shrink;
            const [cw, ch] = contentSize(W, H, S, par, shrink), bw = padded(cw, dpr), bh = padded(ch, dpr);
            this.content = [cw, ch]; this.backing = [bw, bh];
            const c = this.canvas, resized = c.width !== bw || c.height !== bh;
            if (resized) { c.width = bw; c.height = bh; }                          // clears the canvas (both paths)
            if (c.style) { c.style.width = bw / dpr + 'px'; c.style.height = bh / dpr + 'px'; }
            const gl = this.lost ? null : this.g;                               // 1.9: nothing can be allocated without the context
            let fboChanged = false, frameChanged = false;
            if (this.lost) return { backing: this.backing, content: this.content, redrawn: false };
            if (gl) {
                const fw = Math.round(W * S), fh = Math.round(H * S);
                if (this.fboSize[0] !== fw || this.fboSize[1] !== fh) {
                    fboChanged = true;
                    this.fboSize = [fw, fh];
                    for (const [t, f] of [[this.tFbo, this.fbo], [this.tBlur, this.fboBlur]]) {
                        gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, fw, fh, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
                        gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
                    }
                    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
                }
                if (this.frameSize[0] !== W || this.frameSize[1] !== H) {
                    frameChanged = true; this.frameSize = [W, H];
                    gl.bindTexture(gl.TEXTURE_2D, this.tFrame); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
                }
            } else this.look(this.lookv);
            // 1.5.1: a resized canvas is blank until the next present - a page that draws only on a new game frame (the
            // Original mode) showed one empty frame at a mode change in Safari. The presenter shows the last picture again
            // at once: the last frame from its texture (pixels / source, same W x H), else the framebuffer (a draw()
            // content, same W*S x H*S); when neither survives the page must present() in the same display frame.
            let redrawn = false;
            if ((resized || fboChanged || !same) && this.last) {
                if (!gl) { if (this.last.src && this.last.W === W && this.last.H === H) { this._blit2d(this.last.src); redrawn = true; } }
                else if (this.last.kind === 'frame' && !frameChanged) { this._scale(); this._finish(); redrawn = true; }
                else if (!fboChanged) { this._finish(); redrawn = true; }
                if (!redrawn) this.last = null;
            }
            return { backing: this.backing, content: this.content, redrawn };
        }
        _unshared(p) {
            if (!this.copy || this.copy.length !== p.length) this.copy = new Uint8Array(p.length);
            this.copy.set(p); return this.copy;
        }
        _blit2d(src) { put(this._stage(), this.soft ? 0 : this.backing[0], src, this.W, this.H, this.S, this.par, this.shrink); this._soften(); }
        /** 1.13: the context the 2D path draws the content into, black: the visible canvas's, or - the blur made here - the one of the first of two layers under it,
         *  the content at (0, 0) and its rim around it. Each layer is drawn from only once it is done (docs/WB-KRESBA.md, 1.8); they only grow,
         *  and go when the blur is switched off. */
        _stage() {
            const g = this.soft ? this._layer(0) : this.ctx, r = this.soft ? RIM : 0, [w, h] = this.soft ? this.content : this.backing;
            if (r) g.setTransform(1, 0, 0, 1, r, r);
            g.fillStyle = '#000'; g.fillRect(-r, -r, w + 2 * r, h + 2 * r); return g;
        }
        _layer(i) {
            const w = this.content[0] + 2 * RIM, h = this.content[1] + 2 * RIM, c = this.under[i];
            if (!(c && c.width >= w && c.height >= h)) this.under[i] = sized(c, Math.max(w, c ? c.width : 0), Math.max(h, c ? c.height : 0));
            return this.under[i].getContext('2d');
        }
        _soften() {
            const s = this.soft; if (!s) return;
            const g = this.ctx, [w, h] = this.content, [bw, bh] = this.backing, lw = w + 2 * RIM, lh = h + 2 * RIM;
            soften(this._layer(1), this.under[0], lw, lh, 0, s.dx, s.dy, s.side); soften(g, this.under[1], lw, lh, -RIM, s.dx, -s.dy, s.side);
            g.fillStyle = '#000'; if (bw > w) g.fillRect(w, 0, bw - w, bh); if (bh > h) g.fillRect(0, h, bw, bh - h);
        }
        _scale() {
            const gl = this.g, [fw, fh] = this.fboSize;
            this._pass(this.pScale, this.fbo, fw, fh, this.tFrame);
            gl.uniform1i(this.u.scale.tex, 0); gl.uniform3i(this.u.scale.geo, this.W, this.H, this.S);
            gl.drawArrays(gl.TRIANGLES, 0, 3);
        }
        _finish() {
            const gl = this.g, S = this.S, [fw, fh] = this.fboSize, [cw, ch] = this.content, [bw, bh] = this.backing;
            const l = this.lookv, k = (v) => (typeof v === 'number' ? v : 100) / 100, sigma = l.blur > .05 ? l.blur / 100 * 0.8 * S : 0;
            let tex = this.tFbo;
            if (sigma > 0) {                                                             // the horizontal half of the blur
                this._pass(this.pBlur, this.fboBlur, fw, fh, this.tFbo);
                gl.uniform1i(this.u.blur.tex, 0); gl.uniform1f(this.u.blur.sigma, sigma); gl.uniform2f(this.u.blur.size, fw, fh);
                gl.drawArrays(gl.TRIANGLES, 0, 3); tex = this.tBlur;
            }
            this._pass(this.pFinal, null, bw, bh, tex);
            gl.uniform1i(this.u.final.tex, 0); gl.uniform2f(this.u.final.size, fw, fh); gl.uniform2f(this.u.final.content, cw, ch);
            gl.uniform1f(this.u.final.pad, bh - ch); gl.uniform1f(this.u.final.par, this.par); gl.uniform1f(this.u.final.sigma, sigma * (this.shrink || 1));
            gl.uniform1f(this.u.final.shrink, this.shrink || 1);                     // 1.12
            gl.uniform4f(this.u.final.look, k(l.brightness), k(l.contrast), k(l.saturation), 0);
            gl.drawArrays(gl.TRIANGLES, 0, 3);
        }
        look(v) {
            this.lookv = Object.assign({}, this.lookv, v || {});
            if (!this.g) {
                const k = this.shrink || 1, sigma = this.lookv.blur > .05 ? this.lookv.blur / 100 * 0.8 * this.S : 0, own = readsBack() && sigma * k * Math.max(1, this.par) <= SOFT_MAX;
                this.soft = own ? softness(sigma, this.par * k, k) : null;            // 1.13: WebKit
                if (!this.soft) for (let i = 0; i < 2; i++) if (this.under[i]) { this.under[i].width = this.under[i].height = 0; this.under[i] = null; }
                if (this.canvas.style) this.canvas.style.filter = filter(own ? Object.assign({}, this.lookv, { blur: 0 }) : this.lookv, this.S * k / this.dpr);
            }
            return this.lookv;
        }
        _upload(content) {
            const gl = this.g, W = this.W, H = this.H;
            gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.tFrame);
            if (content.pixels) {
                let p = content.pixels.data || content.pixels;                             // ImageData or a view
                if (isShared(p)) { if (!this.copy || this.copy.length !== p.length) this.copy = new Uint8Array(p.length); this.copy.set(p); p = this.copy; }
                if (!(p instanceof Uint8Array)) p = new Uint8Array(p.buffer, p.byteOffset, p.byteLength);
                gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, p);
            } else gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, content.source);
        }
        _pass(pr, fb, w, h, tex) {
            const gl = this.g;
            gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, w, h); gl.disable(gl.BLEND); gl.disable(gl.SCISSOR_TEST);
            gl.disable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE); gl.colorMask(true, true, true, true);
            gl.useProgram(pr); gl.bindVertexArray(this.vao); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex);
        }
        present(content) {
            content = content || {};
            const W = this.W, H = this.H, S = this.S;
            if (!W || !H || this.lost) return false;                            // 1.9: a lost context draws nothing
            if (content.rect && (content.source || content.pixels)) return this._rect(content);
            if (!this.g) {
                if (content.draw && !content.pixels && !content.source) return false;
                const g = this.ctx, [bw, bh] = this.backing;
                let src = content.source;
                if (content.pixels) {
                    if (!this.frame) this.frame = document.createElement('canvas');
                    if (this.frame.width !== W || this.frame.height !== H) { this.frame.width = W; this.frame.height = H; }
                    let p = content.pixels.data || content.pixels;
                    if (isShared(p)) p = this._unshared(p);                 // 1.9: ImageData refuses a view over shared memory (a threaded engine without WebGL2)
                    const img = content.pixels.data && !isShared(content.pixels.data) ? content.pixels : new ImageData(new Uint8ClampedArray(p.buffer, p.byteOffset, W * H * 4), W, H);
                    this.frame.getContext('2d').putImageData(img, 0, 0); src = this.frame;
                }
                if (src) { this._blit2d(src); this.last = content.draw ? null : { src, W, H }; }
                else { g.fillStyle = '#000'; g.fillRect(0, 0, bw, bh); this.last = null; }
                return !content.draw;
            }
            const gl = this.g, [fw, fh] = this.fboSize;
            if (content.pixels || content.source) { this._upload(content); this._scale(); }
            else { gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo); gl.viewport(0, 0, fw, fh); gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); }
            if (content.draw) { gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo); gl.viewport(0, 0, fw, fh); content.draw(gl, this.fbo, { w: fw, h: fh }); }
            this._finish();
            this.last = { kind: (content.pixels || content.source) && !content.draw ? 'frame' : 'fbo' };
            return true;
        }
        /** 1.7 (Alien Breed SE92 G3): a source of ANY size (a canvas / image / bitmap, or pixels with size [w, h]) into a
         *  rectangle rect = [x, y, w, h] of the W x H content, in game pixels: a hires title, an interlude, a terminal
         *  screen. The device pixel shows source pixel (i * sw) div dw (whole numbers), or the texture's linear sample
         *  with smooth: true. The rest of the content is black; draw (if any) comes on top; look and the aspect apply as
         *  always. The last picture is not kept for a resize - present again after size(). */
        _rect(content) {
            const S = this.S, [rx, ry, rw, rh] = content.rect, sz = content.size || [content.source.width, content.source.height];
            const dr = [Math.round(rx * S), Math.round(ry * S), Math.round(rw * S), Math.round(rh * S)];
            if (!this.g) {
                const [cw, ch] = this.content, par = this.par;
                let src = content.source;
                if (content.pixels) {
                    if (!this.rectFrame) this.rectFrame = document.createElement('canvas');
                    if (this.rectFrame.width !== sz[0] || this.rectFrame.height !== sz[1]) { this.rectFrame.width = sz[0]; this.rectFrame.height = sz[1]; }
                    let p = content.pixels.data || content.pixels;
                    if (isShared(p)) p = this._unshared(p);
                    this.rectFrame.getContext('2d').putImageData(content.pixels.data && !isShared(content.pixels.data) ? content.pixels : new ImageData(new Uint8ClampedArray(p.buffer, p.byteOffset, sz[0] * sz[1] * 4), sz[0], sz[1]), 0, 0); src = this.rectFrame;
                }
                const g = this._stage(), k = this.shrink || 1, fw = Math.round(this.W * S), fh = Math.round(this.H * S);
                if (par === 1 && k === 1) {
                    smooth(g, !!content.smooth); if (this.soft) rim(g, src, sz[0], sz[1], ...dr, cw, ch, RIM, dr[0] <= 0, dr[1] <= 0, dr[0] + dr[2] >= cw, dr[1] + dr[3] >= ch);
                    g.drawImage(src, 0, 0, sz[0], sz[1], dr[0], dr[1], dr[2], dr[3]); }
                else {                                                         // 1.13: the picture at the content's device pixels (a scene the page drew at S is there already), then the aspect and the shrink
                    if (sz[0] !== dr[2] || sz[1] !== dr[3]) {
                        this.rectBig = sized(this.rectBig, dr[2], dr[3]); const t = this.rectBig.getContext('2d'); t.clearRect(0, 0, dr[2], dr[3]);
                        smooth(t, !!content.smooth); t.drawImage(src, 0, 0, sz[0], sz[1], 0, 0, dr[2], dr[3]); src = this.rectBig; }
                    lastPass(g, src, dr[0], dr[1], dr[2], dr[3], fw, fh, par * k, k, cw, ch, this.soft ? 0 : this.backing[0]);
                }
                this._soften(); this.last = null;
                return true;
            }
            const gl = this.g, [fw, fh] = this.fboSize;
            gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.tRect);
            if (content.pixels) {
                let p = content.pixels.data || content.pixels;
                if (isShared(p)) { if (!this.copy || this.copy.length !== p.length) this.copy = new Uint8Array(p.length); this.copy.set(p); p = this.copy; }
                if (!(p instanceof Uint8Array)) p = new Uint8Array(p.buffer, p.byteOffset, p.byteLength);
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, sz[0], sz[1], 0, gl.RGBA, gl.UNSIGNED_BYTE, p);
            } else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, content.source);
            gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo); gl.viewport(0, 0, fw, fh); gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
            this._pass(this.pRect, this.fbo, fw, fh, this.tRect);
            gl.uniform1i(this.u.rect.tex, 0); gl.uniform4i(this.u.rect.rect, dr[0], dr[1], dr[2], dr[3]); gl.uniform2i(this.u.rect.src, sz[0], sz[1]);
            gl.uniform1i(this.u.rect.lin, content.smooth ? 1 : 0); gl.uniform1i(this.u.rect.fh, fh);
            gl.drawArrays(gl.TRIANGLES, 0, 3);
            if (content.draw) { gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo); gl.viewport(0, 0, fw, fh); content.draw(gl, this.fbo, { w: fw, h: fh }); }
            this._finish();
            this.last = { kind: 'fbo' };
            return true;
        }
        fill(kind) {
            if (!this.g && !(this.shrink < 1) && !this.soft) { testPattern(this.canvas, kind, this.W, this.H, this.S, this.par); this.last = null; return true; }   // 1.12: shrunk - through present
            return this.present({ pixels: patternPixels(kind, this.W, this.H) });
        }
        info() { return { gl: this.gl, content: this.content, backing: this.backing, lost: this.lost, restores: this.restores, shrink: this.shrink || 1 }; }
    }

    /** The game box .game: the CRT layer (redrawn only when its key changes), --crt-on, data-crt / data-mode,
     *  and the content on a whole device pixel by layout (1.3: position relative + left/top, no transform). */
    class Screen {
        constructor(gameEl, canvas, opts) {
            this.game = gameEl; this.canvas = canvas;
            this.crtEnhanced = (opts && opts.crtEnhanced) || 'screen';           // 1.8: 'original' = Enhanced draws the Original CRT
            this.edgeEnhanced = !!(opts && opts.edgeEnhanced);                  // 1.10: the darkened edges in Enhanced too
            this.edge = true;
            this.look = null;
            this.layer = gameEl.querySelector('.crt-layer');
            if (!this.layer) {
                this.layer = document.createElement('canvas'); this.layer.className = 'crt-layer';
                this.layer.setAttribute('aria-hidden', 'true'); gameEl.appendChild(this.layer);
            }
            // 1.5.2 (Superfrog): a game canvas added after .crt-layer (a scene module's own canvas) lies above the CRT and
            // hides it but the vignette; the layer belongs right after the canvas - moved when they share a parent, else warned
            if (canvas && canvas.parentNode && typeof canvas.compareDocumentPosition === 'function' && (canvas.compareDocumentPosition(this.layer) & 2)) {
                if (canvas.parentNode === this.layer.parentNode) canvas.parentNode.insertBefore(this.layer, canvas.nextSibling);
                if (typeof console !== 'undefined') console.warn('wb-obraz: the CRT layer was under the game canvas' + (canvas.parentNode === this.layer.parentNode ? ' - moved above it' : '') + ' (keep the canvas before .crt-layer)');
            }
            this.key = ''; this.pd = { P: 3, D: 1, shape: 'lines' }; this.ax = 0; this.ay = 0; this.on = 0;
            if (getComputedStyle(gameEl).position === 'static') gameEl.style.position = 'relative';
        }
        /** o = { mode, detail, shape, S, dpr, w, h, on }: w, h = the game content in device pixels (W*S x H*S). */
        crt(o) {
            const look = o.mode === 'enhanced' && this.crtEnhanced === 'original' ? 'original' : o.mode;   // 1.8
            const key = [o.w, o.h, o.S, o.dpr, look, o.detail, o.shape, o.shrink || 1].join(':');
            if (key !== this.key) { this.key = key; this.pd = Object.assign(drawCrt(this.layer, look, o.detail, o.S, o.dpr, Math.max(1, o.w), Math.max(1, o.h), o.shape, o.shrink), { look }); }
            this.look = look;
            this.on = o.on;
            this.game.style.setProperty('--crt-on', (+o.on).toFixed(3));
            this.game.dataset.crt = o.detail; this.game.dataset.mode = o.mode;
            const edge = o.mode !== 'enhanced' || this.edgeEnhanced;             // 1.10: Enhanced without the vignette
            if (edge !== this.edge) { this.edge = edge; if (edge) this.game.style.removeProperty('--crt-edge'); else this.game.style.setProperty('--crt-edge', '0'); }
            return this.pd;
        }
        /** §1.4 (1.3): the top left corner of the canvas content on a whole device pixel, by left/top. */
        align() {
            const r = this.canvas.getBoundingClientRect(); if (!r.width) return;
            const dpr = dprNow(), bw = this.canvas.clientLeft || 0, bt = this.canvas.clientTop || 0;
            const [nx, ny] = snap(r.left + bw - this.ax, r.top + bt - this.ay, dpr);
            if (Math.abs(nx - this.ax) < 1e-4 && Math.abs(ny - this.ay) < 1e-4) return;
            this.ax = nx; this.ay = ny;
            this.game.style.translate = ''; this.game.style.transform = '';
            this.game.style.left = nx ? nx.toFixed(4) + 'px' : ''; this.game.style.top = ny ? ny.toFixed(4) + 'px' : '';
        }
        /** Diagnostics (§5.6). */
        info() {
            const dpr = dprNow(), r = this.canvas.getBoundingClientRect(), l = this.layer.getBoundingClientRect();
            return { version: VERSION, origin: [(r.left + (this.canvas.clientLeft || 0)) * dpr, (r.top + (this.canvas.clientTop || 0)) * dpr],
                     backing: [this.canvas.width, this.canvas.height], crtLayer: [this.layer.width, this.layer.height],
                     box: [(r.width - 2 * (this.canvas.clientLeft || 0)) * dpr, (r.height - 2 * (this.canvas.clientTop || 0)) * dpr],   // 1.9: the canvas's content box in device pixels - it must be the backing (a border with border-box shrinks it: the picture is resampled)
                     crtOrigin: [l.left * dpr, l.top * dpr], crtOn: this.on, crtP: this.pd.P, crtD: this.pd.D, crtShape: this.pd.shape,
                     crtMode: this.game.dataset.mode, crtLook: this.look || this.game.dataset.mode, crtDetail: this.game.dataset.crt, crtEdge: this.edge, offset: [this.ax, this.ay] };
        }
    }
    return { VERSION, CRT_DETAILS, CRT_SHAPES, CRT_ROW, CRT_SCREEN, CRT_LINE, CRT_RGB, MODE_MS, VIEW_DEFAULTS, WORDS,
             deviceScale, zoomSteps, watchDpr, stepless, contentSize, blit, crtParams, drawCrt, filter, crtOn, smoothstep, zoomLabel, quantum, padded, snap,
             testPattern, patternPixels, GLSL, Presenter, Screen };
})();
if (typeof globalThis !== 'undefined') globalThis.WBOBRAZ = WBOBRAZ;
if (typeof module !== 'undefined') module.exports = WBOBRAZ;
