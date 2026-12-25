"""The reference wb-obraz.js (display contract 1.5): its pure functions in Node, the package
files, `arek web copy`. The browser checks (arek web test) need Chromium and run separately."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from arek import cli, webtest

WEB = Path(__file__).parent.parent / 'src' / 'arek' / 'web'
node = shutil.which('node')


def js(expr):
    if not node:
        pytest.skip('no node')
    code = "const O = require(%s); const r = (%s); console.log(JSON.stringify(r));" % (json.dumps(str(WEB / 'wb-obraz.js')), expr)
    return json.loads(subprocess.run([node, '-e', code], capture_output=True, text=True, check=True).stdout)


def test_version_and_scale():
    assert js('O.VERSION') == '1.13'
    assert js('O.deviceScale(2, 320, 320, 1.25, 10)') == 3          # round(2 * 1.25)
    assert js('O.deviceScale(2, 336, 448, 2, 10)') == 3             # wider window: zoom counts in W0
    assert js('O.deviceScale(6, 320, 320, 2, 2.4)') == 4            # limited by the window
    assert js('O.deviceScale(0, 320, 320, 1.5, 2.4)') == 3          # fit: floor(2.4 * 1.5)
    # 1.4: an aspect divides the zoom (the picture is wider), fit is the page's limit as before
    assert js('O.deviceScale(2, 320, 320, 2, 10, 1.015)') == 4 and js('O.deviceScale(3, 320, 320, 1, 10, 1.5)') == 2
    assert js('O.deviceScale(0, 320, 320, 1, 2.9, 1.5)') == 2 and js('O.deviceScale(2, 320, 320, 1, 10, 0)') == 2


def test_content_size_and_patterns_with_an_aspect():
    assert js('O.contentSize(320, 256, 3, 1)') == [960, 768] and js('O.contentSize(320, 256, 3, 1.015)') == [974, 768]
    assert js('O.contentSize(320, 200, 2, 0.857)') == [548, 400] and js('O.contentSize(320, 256, 3)') == [960, 768]
    # a fake canvas records the fills: rows stay S high and content wide, columns are round(x*S*par) wide and crisp
    rects = js("""(() => { const rects = []; const c = { width: 40, height: 8, getContext: () => ({ fillRect(x, y, w, h) {
        rects.push([this.fillStyle, x, y, w, h]); } }) };
        O.testPattern(c, 'rows', 8, 2, 2, 1.5); O.testPattern(c, 'cols', 8, 2, 2, 1.25); return rects; })()""")
    rows = [r for r in rects if r[0].startswith('rgb(') and r[3] == 24]
    assert [r[1:] for r in rows] == [[0, 0, 24, 2], [0, 2, 24, 2]] and [r[0] for r in rows] == ['rgb(32,32,32)', 'rgb(56,56,56)']
    cols = [r for r in rects if r[0].startswith('rgb(') and r[4] == 4]
    assert [(r[1], r[3]) for r in cols] == [(0, 3), (3, 2), (5, 3), (8, 2), (10, 3), (13, 2), (15, 3), (18, 2)]   # 20 px over 8 columns
    assert sum(r[3] for r in cols) == 20


def test_layout_quantum():
    # whole CSS pixels: dpr 2 needs even device pixels (Alien Breed: 617 = 308.5 CSS px painted a row off)
    assert js('[1, 1.25, 1.5, 1.75, 2, 3].map(O.quantum)') == [1, 5, 3, 7, 2, 3]
    assert js('[O.padded(768, 1.25), O.padded(768, 1.5), O.padded(768, 2), O.padded(879, 2)]') == [770, 768, 768, 880]
    dx, dy = js('O.snap(10, 308.5, 2)')
    assert abs((308.5 + dy) * 2 - round((308.5 + dy) * 2)) < 1e-9 and ((308.5 + dy) * 2) % 2 == 0
    # 208.796875 CSS px at dpr 1.25 = 260.996 device px -> moved to 260 (a multiple of 5)
    dx, dy = js('O.snap(256, 208.796875, 1.25)')
    assert abs(dx) < 1e-9 and abs((208.796875 + dy) * 1.25 - 260) < 1e-9
    for dpr in (1.25, 1.5):
        assert webtest.quantum(dpr) == js('O.quantum(%s)' % dpr)


def test_crt_params_and_drawing():
    assert js("O.crtParams('original', 'strong', 3)") == {'P': 3, 'D': 2}
    assert js("O.crtParams('original', 'fine', 1)") == {'P': 2, 'D': 1}
    assert js("O.crtParams('enhanced', 'standard', 5)") == {'P': 3, 'D': 1}
    # a fake canvas records the dark rows: Original S=4 standard -> P 4, D 2, rows 2-3, 6-7
    rows = js("""(() => { const rects = []; const c = { getContext: () => ({ clearRect() {}, fillRect(x, y, w, h) {
        if (this.fillStyle.startsWith('rgba(0,0,0')) rects.push([x, y, w, h]); } }) };
        const r = O.drawCrt(c, 'original', 'standard', 4, 2, 12, 8); return [r, rects]; })()""")
    assert rows[0] == {'P': 4, 'D': 2, 'shape': 'lines'} and rows[1] == [[0, 2, 12, 2], [0, 6, 12, 2]]
    grid = js("""(() => { const rects = []; const c = { getContext: () => ({ clearRect() {}, fillRect(x, y, w, h) {
        if (this.fillStyle.startsWith('rgba(0,0,0')) rects.push([x, y, w, h]); } }) };
        O.drawCrt(c, 'original', 'standard', 4, 2, 8, 4, 'grid'); return rects; })()""")
    assert [2, 0, 2, 2] in grid and [0, 2, 8, 2] in grid               # a column end and a row


def test_zoom_label_with_an_aspect():
    assert js("O.zoomLabel(2, 4, 2, 320, 320, null, 1)") == '2×'
    assert js("O.zoomLabel(2, 4, 2, 320, 320, null, 1.5)") == '2× · actually 3×'
    assert js("O.zoomLabel(0, 2, 1, 320, 320, null, 1.5)") == 'auto (3×)'                 # 1.11: zoom 0 is 'auto'


def test_check_layout_with_an_aspect():
    fails = []
    info = {'scale': 3, 'W': 320, 'H': 256, 'par': 1.04, 'content': [998, 768], 'backing': [998, 768], 'origin': [10, 20],
            'crtLayer': [998, 768], 'crtOrigin': [10, 20], 'P': 2, 'D': 1}
    webtest.check_layout(info, 'enhanced', 'fine', 1, fails, 't')
    assert fails == []
    info['content'] = [960, 768]
    webtest.check_layout(info, 'enhanced', 'fine', 1, fails, 't')
    assert fails and 'content' in fails[0] and 'par 1.04' in fails[0]


def test_filter_and_labels():
    assert js("O.filter({blur: 0}, 2)") == 'none'
    assert js("O.filter({blur: 20, brightness: 110}, 1.5)") == 'brightness(1.100) blur(0.24px)'
    assert js("O.zoomLabel(3, 5, 2, 320, 320)") == '3× · limited to 2.5×'
    assert js("O.zoomLabel(0, 4, 2, 320, 320, {fit: 'do okna'})") == 'do okna (2×)'
    assert js("[O.crtOn(0, 1, 1), O.crtOn(0.5, 1, 1), O.crtOn(1, 1, 1), O.crtOn(0.5, 1, 0)]") == [1, 0.4, 1, 0.5]


def test_web_copy_and_package_files(tmp_path, capsys):
    assert (WEB / 'demo.html').exists() and 'wbObrazTest' in (WEB / 'demo.html').read_text()
    assert cli.main(['web', 'copy', str(tmp_path / 'web')]) == 0
    out = capsys.readouterr().out
    data = (tmp_path / 'web' / 'wb-obraz.js').read_bytes()
    assert hashlib.sha256(data).hexdigest() in out and 'wb-obraz 1.13' in out


def test_png_decoder_reads_the_kits_png():
    from arek.headless import shot
    import tempfile, os
    rgb = bytes([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'x.png')
        shot.write_png(p, 2, 2, rgb)
        w, h, rows = webtest.png_rgb(open(p, 'rb').read())
    assert (w, h) == (2, 2) and rows == [[(10, 20, 30), (40, 50, 60)], [(70, 80, 90), (100, 110, 120)]]


def test_global_name_for_es_modules():
    # an ES module that imports nothing reads the module through globalThis (SF-sonet KIT-GAPS 15)
    assert js("(() => { delete globalThis.WBOBRAZ; delete require.cache[require.resolve(%s)]; require(%s); "
              "return typeof globalThis.WBOBRAZ.quantum; })()" % ((json.dumps(str(WEB / 'wb-obraz.js')),) * 2)) == 'function'
    assert 'wbObrazTest.set(mode' in (WEB / 'wb-obraz.js').read_text()


def test_presenter_2d_path_and_patterns():
    """1.5: the Presenter falls back to the 2D path when the canvas has no WebGL2 (a fake canvas records the fills), the
    pixel patterns match testPattern's greys, and the shaders are there for the WebGL path."""
    rows = js("Array.from(O.patternPixels('rows', 2, 3)).filter((v, i) => i % 4 === 0)")
    assert rows == [32, 32, 56, 56, 80, 80]
    cols = js("Array.from(O.patternPixels('cols', 3, 1)).filter((v, i) => i % 4 === 0)")
    assert cols == [32, 56, 80] and js("O.patternPixels('grey', 1, 1)[0]") == 128 and js("O.patternPixels('grey', 1, 1)[3]") == 255
    assert js("[O.GLSL.vs, O.GLSL.scale, O.GLSL.final].every((s) => s.startsWith('#version 300 es'))")
    assert js("O.GLSL.final.includes('par') && O.GLSL.final.includes('look') && O.GLSL.scale.includes('geo')")
    r = js("""(() => { const calls = []; const c = { width: 0, height: 0, style: {}, getContext(kind) {
        if (kind !== '2d') return null; return { fillStyle: '', fillRect(x, y, w, h) { calls.push(['fill', this.fillStyle, x, y, w, h]); },
            drawImage() { calls.push(['draw']); }, putImageData() { calls.push(['put']); } }; } };
        const p = new O.Presenter(c, { gl: 'auto' }); const sz = p.size(8, 2, 2, 1, 1.25);
        const noDraw = p.present({ draw: () => {} }); p.fill('rows');
        return { gl: p.gl, sz, noDraw, css: c.style, w: c.width, h: c.height, calls: calls.length, rows: calls.filter((k) => k[0] === 'fill' && k[1].startsWith('rgb(')).map((k) => k.slice(2)), info: p.info() }; })()""")
    assert r['gl'] is False and r['noDraw'] is False and r['sz'] == {'backing': [20, 5], 'content': [16, 4], 'redrawn': False}
    assert r['w'] == 20 and r['h'] == 5 and r['css']['width'] == '16px' and r['css']['height'] == '4px'   # padded to the quantum 5 at dpr 1.25
    assert r['rows'] == [[0, 0, 16, 2], [0, 2, 16, 2]] and r['info'] == {'gl': False, 'content': [16, 4], 'backing': [20, 5], 'lost': False, 'restores': 0, 'shrink': 1}
    assert js("(() => { try { new O.Presenter({ getContext: () => null }, { gl: 'on' }); return 'no'; } catch (e) { return e.message; } })()") == 'wb-obraz: no WebGL2'


def test_webtest_gl_url():
    assert webtest.with_gl('http://x/demo.html', 1) == 'http://x/demo.html?gl=1'
    assert webtest.with_gl('http://x/demo.html?test=1', 0) == 'http://x/demo.html?test=1&gl=0'


RESIZE_PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000">
<canvas id="c" style="display:block;image-rendering:pixelated"></canvas><script src="wb-obraz.js"></script><script>
const GL = new URLSearchParams(location.search).get('gl'), W = 40, H = 20;
const pr = new WBOBRAZ.Presenter(document.getElementById('c'), { gl: GL === '1' ? 'on' : 'off' });
const px = new Uint8ClampedArray(W * H * 4); for (let i = 0; i < W * H; i++) { px[4 * i] = 200; px[4 * i + 1] = 100; px[4 * i + 2] = 50; px[4 * i + 3] = 255; }
window.step = (s, draw) => pr.size(W, H, s, 1, 1).redrawn || (draw ? pr.present({ pixels: px }) : false);
pr.size(W, H, 2, 1, 1); pr.present({ pixels: px }); window.ready = true;
</script>"""


def test_presenter_redraws_after_a_resize(tmp_path):
    """1.5.1 (Alien Breed II in Safari): a resize without a present shows the last picture, not a blank canvas -
    on both paths, for a change of S (a new framebuffer, redrawn from the last frame) and of the backing only."""
    pytest.importorskip('playwright')
    import threading
    from playwright.sync_api import sync_playwright
    from arek import web
    shutil.copy(WEB / 'wb-obraz.js', tmp_path / 'wb-obraz.js')
    (tmp_path / 'r.html').write_text(RESIZE_PAGE)
    srv = web.serve(tmp_path, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for gl in (0, 1):
                page = br.new_page(viewport={'width': 400, 'height': 200})
                page.goto('http://127.0.0.1:%d/r.html?gl=%d' % (port, gl))
                page.wait_for_function('window.ready')
                assert page.evaluate('step(3, false)') is True                     # S 2 -> 3: redrawn without a present
                page.wait_for_timeout(100)
                w, h, rows = webtest.png_rgb(page.screenshot())
                assert rows[30][100] == (200, 100, 50) and rows[59][119] == (200, 100, 50), (gl, rows[30][100])
                page.close()
            br.close()
    finally:
        srv.shutdown()


LAYER_PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000">
<div class="game" style="position:relative"><canvas class="crt-layer" aria-hidden="true"></canvas></div>
<script src="wb-obraz.js"></script><script>
const warns = []; const w0 = console.warn; console.warn = (m) => { warns.push(String(m)); w0(m); };
const game = document.querySelector('.game'), cv = document.createElement('canvas'); cv.id = 'c'; cv.width = 64; cv.height = 32;
if (new URLSearchParams(location.search).get('after') === '1') game.appendChild(cv); else game.insertBefore(cv, game.firstChild);
const sc = new WBOBRAZ.Screen(game, cv);
window.result = { warns, order: !!(cv.compareDocumentPosition(sc.layer) & Node.DOCUMENT_POSITION_FOLLOWING), parent: sc.layer.parentNode === game, kids: game.children.length };
</script>"""


def test_crt_layer_stays_above_the_game_canvas(tmp_path):
    """1.5.2 (Superfrog): a game canvas appended after .crt-layer hid the CRT; the Screen moves the layer right above the
    canvas and warns; a canvas before the layer is left alone; `arek web test` §5.5 reads the order."""
    pytest.importorskip('playwright')
    import threading
    from playwright.sync_api import sync_playwright
    from arek import web
    shutil.copy(WEB / 'wb-obraz.js', tmp_path / 'wb-obraz.js')
    (tmp_path / 'l.html').write_text(LAYER_PAGE)
    srv = web.serve(tmp_path, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            out = {}
            for tail in ('?after=1', ''):
                p = b.new_page()
                p.goto('http://127.0.0.1:%d/l.html%s' % (port, tail))
                p.wait_for_function('window.result')
                out[tail] = (p.evaluate('window.result'), p.evaluate(webtest.ORDER_JS))
                p.close()
            b.close()
    finally:
        srv.shutdown()
    r, order = out['?after=1']
    assert r['order'] is True and r['parent'] is True and r['kids'] == 2 and order is True
    assert len(r['warns']) == 1 and 'moved above it' in r['warns'][0]
    r, order = out['']
    assert r['order'] is True and r['warns'] == [] and order is True


def test_present_rect_on_the_2d_path():
    """1.7 (Alien Breed SE92 G3): a source of another size into a rectangle of the content - the 2D path clears the backing
    and draws the source into rect * S (* par horizontally), nearest unless smooth."""
    r = js("""(() => { const calls = []; const g = { fillStyle: '', imageSmoothingEnabled: true, imageSmoothingQuality: '', fillRect(x, y, w, h) { calls.push(['fill', this.fillStyle, x, y, w, h]); },
        drawImage(src, sx, sy, sw, sh, dx, dy, dw, dh) { calls.push(['draw', src.width, src.height, sx, sy, sw, sh, dx, dy, dw, dh, this.imageSmoothingEnabled]); }, putImageData() {} };
        const c = { width: 0, height: 0, style: {}, getContext(kind) { return kind === '2d' ? g : null; } };
        const p = new O.Presenter(c, { gl: 'off' }); p.size(8, 4, 2, 1, 1);
        const src = { width: 640, height: 256 };
        const ok = p.present({ source: src, rect: [1, 0, 6, 4] }); const ok2 = p.present({ source: src, rect: [0, 0, 8, 4], smooth: true });
        return { ok, ok2, calls: calls.filter((k) => k[0] === 'draw'), last: p.last }; })()""")
    assert r['ok'] is True and r['ok2'] is True and r['last'] is None
    assert r['calls'][0] == ['draw', 640, 256, 0, 0, 640, 256, 2, 0, 12, 8, False]        # rect [1, 0, 6, 4] at S 2: device (2, 0, 12, 8), nearest
    assert r['calls'][1] == ['draw', 640, 256, 0, 0, 640, 256, 0, 0, 16, 8, True]


def test_a_2d_source_takes_the_2d_path_in_webkit():
    """1.13 (kit 1.28.0, Shadow of the Beast III's KIT-GAP G33: Safari): WebKit reads a 2D canvas back through the processor for a texture - with
    source: '2d' a Presenter on 'auto' does not ask for WebGL there (navigator.vendor 'Apple Computer, Inc.': Safari and every browser
    on iOS). Everything else as before: another browser, no word about the source, gl 'on' and 'off'."""
    r = js("""(() => { const out = {}; for (const [name, vendor] of [['safari', 'Apple Computer, Inc.'], ['chrome', 'Google Inc.'], ['firefox', ''], ['none', undefined]]) {
        Object.defineProperty(globalThis, 'navigator', { value: { vendor }, configurable: true, writable: true });
        for (const o of [{ gl: 'auto', source: '2d' }, { source: '2d' }, { gl: 'auto' }, { gl: 'on', source: '2d' }, { gl: 'off', source: '2d' }]) {
            const asked = [], c = { style: {}, getContext: (kind) => { asked.push(kind); return kind === '2d' ? {} : null; } }; let gl; try { gl = new O.Presenter(c, o).gl; } catch (e) { gl = 'error'; }
            (out[name] = out[name] || []).push(asked.join('+') + (gl === false ? '' : ' ' + gl)); } } return out; })()""")
    other = ['webgl2+2d', 'webgl2+2d', 'webgl2+2d', 'webgl2 error', '2d']                    # a fake canvas without WebGL2: 'auto' falls back, 'on' says so
    assert r == {'safari': ['2d', '2d', 'webgl2+2d', 'webgl2 error', '2d'], 'chrome': other, 'firefox': other, 'none': other}, r


PATHS_PAGE = r"""
(() => {
  // 1.13: one picture on both paths, pixel by pixel. Neighbouring pixels differ by at most RANGE levels: a software sampler (Chromium without a graphics card)
  // weighs in sixteenths
  const RANGE = 48; let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff, mk = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
  const noise = (w, h) => { const p = new Uint8Array(w * h * 4); for (let i = 0; i < p.length; i++) p[i] = i % 4 === 3 ? 255 : 100 + rnd() * RANGE; return p; };
  const canvasOf = (w, h) => { const c = mk(w, h); c.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(noise(w, h).buffer), w, h), 0, 0); return c; };
  const read = (pr) => { const [w, h] = pr.backing; if (!pr.g) return pr.ctx.getImageData(0, 0, w, h).data; const gl = pr.g, b = new Uint8Array(w * h * 4), o = new Uint8Array(w * h * 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, b); for (let y = 0; y < h; y++) o.set(b.subarray((h - 1 - y) * w * 4, (h - y) * w * 4), y * w * 4); return o; };
  const P = [new WBOBRAZ.Presenter(mk(8, 8), { gl: 'on' }), new WBOBRAZ.Presenter(mk(8, 8), { gl: 'off' })], out = [];
  for (const [W, H, S] of [[100, 40, 5], [96, 40, 3], [75, 30, 2]]) for (const [par, sh] of [[1, 1], [1.04, 1], [0.8572, 1], [1, 0.83], [1.04, 0.83], [1.04, 0.62]])
    for (const [kind, content] of [['pixels', { pixels: noise(W, H) }], ['scene', { source: canvasOf(W * S, H * S), rect: [0, 0, W, H] }], ['smooth', { source: canvasOf(W * 2, H), rect: [0, 0, W, H], smooth: true }]]) {
      const im = P.map((p) => { p.size(W, H, S, par, 1.25, sh); p.present(content); return read(p); }), [w, h] = P[0].backing, [cw, ch] = P[0].content; let max = 0, black = 0;
      // the content's last column and first row lie half outside the picture under a fraction: their one mixed row / column is the edge's
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let c = 0, i = (y * w + x) * 4; c < 3; c++) { const d = Math.abs(im[0][i + c] - im[1][i + c]); if (x >= cw || y >= ch) black = Math.max(black, im[0][i + c], im[1][i + c]); else if (d > max) max = d; }
      out.push([kind + ' ' + [S, par, sh].join(' '), max, black]); }
  return out;
})()
"""


@pytest.mark.parametrize('browser', ['chromium', 'webkit'])
def test_the_2d_path_draws_what_the_webgl_path_draws(browser):
    """1.13 (KIT-GAP G33): the picture on the 2D path is the WebGL path's, also under a pixel aspect and the stepless shrink: every game pixel S x S
    device pixels first, then one linear sample at exactly par x shrink. Up to 1.12 the columns resampled themselves (soft) and a
    scene drawn at S was resampled by the nearest column (uneven). A picture in pixels, a scene already in device pixels, a smooth one."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = getattr(pw, browser).launch()
            p = b.new_page()
            p.set_content('<!doctype html><html><body></body></html>')
            p.add_script_tag(path=str(WEB / 'wb-obraz.js'))
            if not p.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
                b.close()
                pytest.skip('no WebGL2 in this %s' % browser)
            out = p.evaluate(PATHS_PAGE)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no %s for playwright' % browser)
        raise
    assert len(out) == 54 and all(o[2] == 0 for o in out), [o for o in out if o[2]]
    assert all(o[1] <= 6 for o in out), [o for o in out if o[1] > 6]


SOFT_PAGE = r"""
(() => {
  // 1.13: the blur on both paths, pixel by pixel, and how wide a sharp edge gets
  let seed = 5; const rnd = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff, mk = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
  const filled = (W, H, f) => { const p = new Uint8Array(W * H * 4); for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const i = (y * W + x) * 4; for (let c = 0; c < 3; c++) p[i + c] = f(x, y, c); p[i + 3] = 255; } return p; };
  const read = (pr) => { const [w, h] = pr.backing; if (!pr.g) return pr.ctx.getImageData(0, 0, w, h).data; const gl = pr.g, b = new Uint8Array(w * h * 4), o = new Uint8Array(w * h * 4);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, b); for (let y = 0; y < h; y++) o.set(b.subarray((h - 1 - y) * w * 4, (h - y) * w * 4), y * w * 4); return o; };
  // the rule of docs/WB-KRESBA.md 1.8: within one present() no canvas is changed after it was drawn from
  let drawn = new Set(), changed = 0; for (const C of [CanvasRenderingContext2D, globalThis.OffscreenCanvasRenderingContext2D]) if (C) for (const fn of ['drawImage', 'fillRect', 'clearRect', 'putImageData']) {
    const was = C.prototype[fn]; C.prototype[fn] = function (...a) { if (drawn.has(this.canvas)) changed++; if (fn === 'drawImage') drawn.add(a[0]); return was.apply(this, a); }; }
  const width = (im, w, y, x0, x1) => { let s = 0, m = 0, v = 0; const d = []; for (let x = x0; x < x1; x++) d.push(im[(y * w + x + 1) * 4] - im[(y * w + x) * 4]); d.forEach((q, i) => { s += q; m += q * i; }); m /= s; d.forEach((q, i) => { v += q * (i - m) ** 2; }); return Math.sqrt(Math.max(0, v / s)); };
  const P = ['on', 'off'].map((gl) => new WBOBRAZ.Presenter(mk(8, 8), { gl })), out = { rows: [], css: [], again: 0 };
  for (const [W, H, S, blur] of [[60, 30, 2, 40], [60, 30, 3, 20], [50, 24, 4, 20], [40, 20, 6, 20], [36, 16, 6, 35], [30, 14, 8, 20], [24, 12, 12, 20]]) for (const [par, sh] of [[1, 1], [1.04, 1], [0.8572, 1], [1.04, 0.83]]) {
    const edge = filled(W, H, (x) => x < W / 2 ? 0 : 255), noise = filled(W, H, () => 100 + rnd() * 48), row = [[S, blur, par, sh].join(' ')], ims = [];
    for (const px of [noise, edge]) {
      const im = P.map((p) => { p.size(W, H, S, par, 1.25, sh); p.look({ blur }); drawn = new Set(); p.present({ pixels: px }); drawn = new Set(); return read(p); }), [w, h] = P[0].backing, [cw, ch] = P[0].content; let max = 0, black = 0;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let c = 0, i = (y * w + x) * 4; c < 3; c++) if (x >= cw || y >= ch) black = Math.max(black, im[0][i + c], im[1][i + c]); else max = Math.max(max, Math.abs(im[0][i + c] - im[1][i + c]));
      row.push(max, black); ims.push(im); if (px === edge) row.push(...im.map((q) => width(q, w, h >> 1, Math.round(cw / 2) - 12, Math.round(cw / 2) + 12))); }
    // a presenter that has shown larger pictures before draws the same as a new one
    const q = new WBOBRAZ.Presenter(mk(8, 8), { gl: 'off' }); q.look({ blur }); q.size(W, H, S, par, 1.25, sh); q.present({ pixels: edge }); const n = read(q); let off = 0; for (let i = 0; i < n.length; i++) off = Math.max(off, Math.abs(n[i] - ims[1][1][i])); out.again = Math.max(out.again, off);
    out.rows.push(row); out.css.push(P[1].canvas.style.filter || 'none'); }
  out.changed = changed; const p = P[1], held = () => p.under.map((c) => c ? 1 : 0).join('');
  p.size(40, 20, 6, 1, 2); p.look({ blur: 20, brightness: 120 }); out.knobs = [p.canvas.style.filter, held()]; p.look({ blur: 60 }); out.wide = [p.canvas.style.filter, held()];
  p.look({ blur: 20 }); p.present({ pixels: filled(40, 20, () => 9) }); out.on = held(); p.look({ blur: 0, brightness: 100 }); out.off = [p.canvas.style.filter, held()]; return out;
})()
"""


@pytest.mark.parametrize('browser', ['chromium', 'webkit'])
def test_a_small_blur_on_the_2d_path_of_webkit_is_the_webgl_paths(browser):
    """1.13 (Shadow of the Beast III on the first candidate of 1.28.0): WebKit's CSS blur() has a smallest width - 1.84 device pixels at dpr 2 where the
    Enhanced default at S = 6 asks for 0.96, so the 2D path showed a picture twice as soft. There it is made on 2D canvases: as wide as the shader's, the
    other knobs still CSS, the padding black, no canvas changed after it was drawn from, nothing left of a larger picture. Chromium runs the
    same code under WebKit's name."""
    pytest.importorskip('playwright')
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = getattr(pw, browser).launch()
            p = b.new_page()
            p.set_content('<!doctype html><html><body></body></html>')
            p.evaluate("Object.defineProperty(navigator, 'vendor', { value: 'Apple Computer, Inc.' })")
            p.add_script_tag(path=str(WEB / 'wb-obraz.js'))
            if not p.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
                b.close()
                pytest.skip('no WebGL2 in this %s' % browser)
            r = p.evaluate(SOFT_PAGE)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no %s for playwright' % browser)
        raise
    assert len(r['rows']) == 28 and set(r['css']) == {'none'} and r['changed'] == 0, r
    assert all(q[2] == q[4] == 0 for q in r['rows']), r['rows']                          # the padding
    a, c = (9, 30) if browser == 'chromium' else (5, 12)                                # noise of 48 levels, an edge of 255 (Chromium's software sampler weighs in sixteenths)
    assert all(q[1] <= a and q[3] <= c and abs(q[5] - q[6]) < .1 for q in r['rows']), [q for q in r['rows'] if q[1] > a or q[3] > c or abs(q[5] - q[6]) >= .1]
    assert r['again'] == 0, r['again']
    assert r['knobs'] == ['brightness(1.2)', '11'] and r['wide'] == ['brightness(1.2) blur(1.44px)', '00'] and r['on'] == '11' and r['off'] == ['none', '00'], r


RECT_PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000">
<canvas id="c" style="display:block;image-rendering:pixelated"></canvas><script src="wb-obraz.js"></script><script>
const GL = new URLSearchParams(location.search).get('gl'), W = 8, H = 4;
const pr = new WBOBRAZ.Presenter(document.getElementById('c'), { gl: GL === '1' ? 'on' : 'off' });
pr.size(W, H, 4, 1, 1);
const src = document.createElement('canvas'); src.width = 2; src.height = 1;
const g = src.getContext('2d'); g.fillStyle = '#ff0000'; g.fillRect(0, 0, 1, 1); g.fillStyle = '#0000ff'; g.fillRect(1, 0, 1, 1);
window.show = (smooth, rect) => pr.present({ source: src, rect, smooth });
window.showPixels = () => pr.present({ pixels: new Uint8Array([0, 255, 0, 255, 255, 255, 0, 255]), size: [2, 1], rect: [2, 1, 4, 2] });
window.ready = true;
</script>"""


def test_present_rect_on_both_paths(tmp_path):
    """1.7: a 2 x 1 source (red | blue) into the whole 8 x 4 content at S 4 - the left half red, the right blue on the WebGL
    path and on the 2D path alike (nearest: a hard edge); with smooth the edge blends; pixels + size into a sub-rectangle
    leave the rest black."""
    pytest.importorskip('playwright')
    import threading
    from playwright.sync_api import sync_playwright
    from arek import web
    shutil.copy(WEB / 'wb-obraz.js', tmp_path / 'wb-obraz.js')
    (tmp_path / 'q.html').write_text(RECT_PAGE)
    srv = web.serve(tmp_path, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for gl in (0, 1):
                page = br.new_page(viewport={'width': 100, 'height': 60})
                page.goto('http://127.0.0.1:%d/q.html?gl=%d' % (port, gl))
                page.wait_for_function('window.ready')
                assert page.evaluate('show(false, [0, 0, 8, 4])') is True
                page.wait_for_timeout(50)
                w, h, rows = webtest.png_rgb(page.screenshot())
                assert rows[8][4] == (255, 0, 0) and rows[8][15] == (255, 0, 0) and rows[8][16] == (0, 0, 255) and rows[8][31] == (0, 0, 255), (gl, rows[8][14:18])
                assert page.evaluate('show(true, [0, 0, 8, 4])') is True
                page.wait_for_timeout(50)
                w, h, rows = webtest.png_rgb(page.screenshot())
                mid = rows[8][16]
                assert 0 < mid[0] < 255 and 0 < mid[2] < 255 and rows[8][1] == (255, 0, 0) and rows[8][30] == (0, 0, 255), (gl, mid)
                assert page.evaluate('showPixels()') is True
                page.wait_for_timeout(50)
                w, h, rows = webtest.png_rgb(page.screenshot())
                assert rows[1][1] == (0, 0, 0) and rows[6][10] == (0, 255, 0) and rows[6][20] == (255, 255, 0) and rows[14][10] == (0, 0, 0), (gl, rows[6][8:24])
                page.close()
            br.close()
    finally:
        srv.shutdown()


def test_check_layout_with_the_original_crt_in_enhanced():
    """1.8 (kit 1.0.32, Xenon 2 KIT-GAP 12): Screen.info().crtLook names the pattern drawn; web test expects the Original's
    period in Enhanced when the page draws the Original CRT there."""
    info = {'scale': 3, 'W': 320, 'H': 256, 'content': [960, 768], 'backing': [960, 768], 'origin': [10, 20],
            'crtLayer': [960, 768], 'crtOrigin': [10, 20], 'P': 3, 'D': 2, 'crtLook': 'original'}
    fails = []
    webtest.check_layout(info, 'enhanced', 'strong', 1, fails, 't')
    assert fails == []
    webtest.check_layout(dict(info, crtLook=None), 'enhanced', 'strong', 1, fails, 't')
    assert fails and 'P 3 D 2' in fails[0]


def test_the_original_crt_in_enhanced_on_the_demo_page():
    """1.8: demo.html?crtenh=original draws the very same CRT layer in both modes and passes `arek web test --quick`; the
    default keeps Enhanced's own grid."""
    pytest.importorskip('playwright')
    import threading
    from playwright.sync_api import sync_playwright
    from arek import web
    srv = web.serve(WEB, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    alpha = """(() => { const l = document.querySelector('.crt-layer'), d = l.getContext('2d').getImageData(0, 0, l.width, l.height).data;
        let s = 0; for (let i = 3; i < d.length; i += 4) s += d[i]; return s; })()"""
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            out = {}
            for tail in ('?crtenh=original', ''):
                p = b.new_page(viewport={'width': 1280, 'height': 900})
                p.goto('http://127.0.0.1:%d/demo.html%s' % (port, tail))
                p.wait_for_function('window.wbObrazTest')
                res = []
                for mode in ('original', 'enhanced'):
                    info = p.evaluate("(m) => wbObrazTest.set(m, {zoom: 2, crtDetail: 'strong', crt: true, blur: 0, par: 1})", mode)
                    res.append((p.evaluate(alpha), info['P'], info['D'], info.get('crtLook')))
                out[tail] = res
                p.close()
            b.close()
        r = webtest.run('http://127.0.0.1:%d/demo.html?crtenh=original' % port, quick=True, log=lambda *a: None)
    finally:
        srv.shutdown()
    o, e = out['?crtenh=original']
    assert o == e and e[3] == 'original'                                               # the same layer, alpha for alpha
    o, e = out['']
    assert o[0] != e[0] and e[3] == 'enhanced' and e[1] == 4 and e[2] == 1             # the default: Enhanced's own grid
    assert r['checks'] > 20 and r['fails'] == [], r['fails'][:5]


def test_enhanced_crt_without_the_darkened_edges():
    """1.10 (kit 1.0.88, the user 2026-11-17): the CRT vignette (.game::after, --crt-edge) by the detail in Original, none
    in Enhanced (an inline --crt-edge 0, which a page's own copy of the rule obeys too); { edgeEnhanced: true } keeps it."""
    pytest.importorskip('playwright')
    import re
    import threading
    from playwright.sync_api import sync_playwright
    from arek import web
    srv = web.serve(WEB, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    edge = """(() => { const g = document.querySelector('.game'); return [getComputedStyle(g, '::after').boxShadow, g.style.getPropertyValue('--crt-edge')]; })()"""
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            out = {}
            for tail in ('', '?edge=1'):
                p = b.new_page(viewport={'width': 1280, 'height': 900})
                p.goto('http://127.0.0.1:%d/demo.html%s' % (port, tail))
                p.wait_for_function('window.wbObrazTest')
                for mode in ('original', 'enhanced', 'original'):
                    info = p.evaluate("(m) => wbObrazTest.set(m, {zoom: 2, crtDetail: 'strong', crt: true, blur: 0, par: 1})", mode)
                    sh, inline = p.evaluate(edge)
                    a = re.match(r'rgba\(0, 0, 0, ([0-9.]+)\)', sh)
                    out.setdefault(tail, []).append((float(a.group(1)) if a else (1.0 if sh.startswith('rgb(0, 0, 0)') else None), inline,
                                                     info.get('crtEdge')))
                p.close()
            b.close()
    finally:
        srv.shutdown()
    o1, e, o2 = out['']
    assert abs(o1[0] - .65) < 1e-6 and o1[1] == '' and e[0] == 0 and e[1].strip() == '0' and o2 == o1, out
    assert all(abs(x[0] - .65) < 1e-6 and x[1] == '' for x in out['?edge=1']), out
    assert [x[2] for x in out['']] in ([True, False, True], [None] * 3), out   # info().crtEdge when the page's set() passes it on


def test_zoom_steps_are_the_exact_zooms():
    """1.11: zoomSteps - one zoom per whole device scale that fits, each turned back into that S by deviceScale."""
    assert js('O.zoomSteps(320, 320, 1, 3.4)') == [1, 2, 3]
    assert js('O.zoomSteps(320, 320, 2, 2.6)') == [.5, 1, 1.5, 2, 2.5]
    assert js('O.zoomSteps(320, 320, 1.25, 2.6)') == [.8, 1.6, 2.4]
    assert js('O.zoomSteps(320, 320, 1, .4)') == [1]                                   # at least S = 1
    for w0, w, dpr, lim, par in ((320, 320, 1.5, 3.1, 1), (320, 320, 1, 4.2, 1.04), (336, 448, 2, 2.2, 1), (320, 384, 1.25, 3, 1.04)):
        ok = js('O.zoomSteps(%s, %s, %s, %s, %s).map((z, i) => O.deviceScale(z, %s, %s, %s, %s, %s) === i + 1)' % (w0, w, dpr, lim, par, w0, w, dpr, lim, par))
        assert ok and all(ok), (w0, w, dpr, lim, par)
    assert js("typeof O.watchDpr(() => 0)") == 'function'                               # Node: no window, stop() only


def test_watch_dpr_follows_the_ratio():
    """1.11: watchDpr arms one media query for the current ratio and again after each change; stop() ends it. (A headless
    Chromium fires neither the query nor resize on an emulated ratio change - the browser part is a fake here.)"""
    r = js("""(() => { const ls = []; let dpr = 1;
        globalThis.window = { get devicePixelRatio() { return dpr; }, matchMedia: (q) => { const m = { q, l: [],
            addEventListener: (e, f) => m.l.push(f), removeEventListener: (e, f) => { m.l = m.l.filter((x) => x !== f); } }; ls.push(m); return m; } };
        const got = [], fire = () => ls[ls.length - 1].l.slice().forEach((f) => f()), stop = O.watchDpr((d) => got.push(d));
        dpr = 2; fire(); dpr = 1.5; fire(); stop(); dpr = 1; fire();
        return [got, ls.map((m) => m.q), ls.map((m) => m.l.length)]; })()""")
    assert r[0] == [2, 1.5]
    assert r[1] == ['(resolution: 1dppx)', '(resolution: 2dppx)', '(resolution: 1.5dppx)'] and r[2] == [0, 0, 0]


def test_stepless_scale():
    """1.12: stepless - real device pixels per game row, drawn at the next whole S and shrunk; whole values stay exact."""
    r = js('[O.stepless(2.37, 320, 320, 1, 3), O.stepless(0, 320, 320, 1, 2.6), O.stepless(3, 320, 320, 2, 9), O.stepless(9, 320, 320, 1, 2.5), '
           'O.stepless(.3, 320, 320, 1, 3), O.stepless(2.5, 320, 320, 1, 9, 1.25)]')
    assert r[0]['S'] == 3 and abs(r[0]['shrink'] - .79) < 1e-9 and abs(r[0]['real'] - 2.37) < 1e-9
    assert r[1]['S'] == 3 and abs(r[1]['real'] - 2.6) < 1e-9                          # auto: the whole window
    assert r[2] == {'S': 6, 'shrink': 1, 'real': 6}                                    # whole: exact, as 1.11
    assert r[3]['S'] == 3 and abs(r[3]['real'] - 2.5) < 1e-9                          # at most the window
    assert r[4] == {'S': 1, 'shrink': 1, 'real': 1}                                    # at least one device pixel per row
    assert r[5] == {'S': 2, 'shrink': 1, 'real': 2}                                    # the pixel width divides
    assert js('[O.contentSize(320, 256, 3, 1, .79), O.contentSize(320, 256, 3, 1, 1), O.contentSize(320, 256, 3, 1)]') == [[758, 607], [960, 768], [960, 768]]


STEPLESS_PAGE = """<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="wb.css">
<style>.game::after,.game::before{display:none!important}.crt-layer{transition:none!important}body{margin:0;background:#000}.game{width:auto;display:inline-block}</style>
<div class="game"><canvas id="screen"></canvas></div>
<script src="wb-obraz.js"></script><script>
const O = WBOBRAZ, W = 320, H = 256, q = new URLSearchParams(location.search);
const game = document.querySelector('.game'), c = document.getElementById('screen');
const pr = new O.Presenter(c, { gl: q.get('gl') === '0' ? 'off' : 'on' }), scr = new O.Screen(game, c, {});
window.run = (real, kind, crt, shape) => {
  const dpr = devicePixelRatio, st = O.stepless(real / dpr, W, W, dpr, 100, 1);
  const r = pr.size(W, H, st.S, 1, dpr, st.shrink); pr.fill(kind);
  scr.crt({ mode: 'original', detail: 'strong', shape: shape || 'lines', S: st.S, dpr, w: r.backing[0], h: r.backing[1], on: crt ? 1 : 0, shrink: st.shrink }); scr.align();
  game.querySelector('.crt-layer').style.display = crt ? '' : 'none';
  return Object.assign({ content: r.content }, scr.info());
};
</script>"""


@pytest.mark.parametrize('gl', ['1', '0'])
def test_stepless_rows_and_crt_in_the_browser(tmp_path, gl):
    """1.12 in Chromium (the WebGL and the 2D path): a stepless picture keeps every game row - each has a device row of
    exactly its colour, no device row has a colour that is not its row's or a neighbour's - the canvas is its backing (no
    CSS resize), and the Original CRT has one line at the end of every game row (lines and grid); dpr 1 and 2."""
    pw = pytest.importorskip('playwright.sync_api')
    np = pytest.importorskip('numpy')
    Image = pytest.importorskip('PIL.Image')
    import io
    import threading
    from arek import web
    for f in ('wb-obraz.js', 'wb.css'):
        shutil.copy(WEB / f, tmp_path / f)
    (tmp_path / 'p.html').write_text(STEPLESS_PAGE)
    srv = web.serve(str(tmp_path), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    grey = lambda y: 32 + 24 * (y % 8)
    H, res = 256, []
    try:
        with pw.sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:                                # no browser installed
                pytest.skip(str(e))
            for dpr in (1, 2):
                pg = b.new_page(viewport={'width': 1600, 'height': 1300}, device_scale_factor=dpr)
                pg.goto('http://127.0.0.1:%d/p.html?gl=%s' % (srv.server_address[1], gl))
                pg.wait_for_function('() => !!window.run')
                for real in (2.37, 2.5, 4.62):
                    info = pg.evaluate('([r]) => run(r, "rows", false)', [real])
                    a = np.asarray(Image.open(io.BytesIO(pg.locator('#screen').screenshot())).convert('RGB'))[:, :, 0].astype(int)
                    cw, ch = info['content']; col = a[:ch, cw // 2]
                    lost = [y for y in range(H) if not (abs(col[int(np.floor(y * ch / H)):int(np.ceil((y + 1) * ch / H))] - grey(y)) <= 2).any()]
                    bad = sum(1 for j, v in enumerate(col) if not any(abs(v - grey(min(H - 1, max(0, int((j + .5) * H / ch) + d)))) <= 2 or
                              min(grey(min(H - 1, max(0, int((j + .5) * H / ch) + d))) for d in (-1, 0, 1)) - 2 <= v <= max(grey(min(H - 1, max(0, int((j + .5) * H / ch) + d))) for d in (-1, 0, 1)) + 2 for d in (-1, 0, 1)))
                    lines = []
                    for shape in ('lines', 'grid'):
                        pg.evaluate('([r, s]) => run(r, "grey", true, s)', [real, shape])
                        g = np.asarray(Image.open(io.BytesIO(pg.locator('#screen').screenshot())).convert('L')).astype(int)[:ch, 100:112].max(axis=1)
                        lines.append(sum(1 for y in range(1, H - 1) if (lambda band: band.max() - band.min() > 8)(g[int(np.floor(y * ch / H)):int(np.ceil((y + 1) * ch / H))])))
                    res.append((dpr, real, info['box'] == info['backing'], len(lost), bad, lines))
                pg.close()
            b.close()
    finally:
        srv.shutdown()
    for dpr, real, boxok, lost, bad, lines in res:
        assert boxok and lost == 0 and bad == 0 and lines == [H - 2, H - 2], (gl, dpr, real, boxok, lost, bad, lines)


def test_webtest_pins_the_line_crt_and_the_whole_zoom():
    """webtest 1.6 (kit 1.0.95, SWIV KIT-GAP 23): every wbObrazTest.set() of `arek web test` asks for the line CRT and the
    whole-scale path (§5 measures them), so a page whose defaults are the grid or the stepless zoom (SWIV's Enhanced) is
    measured the same and needs no workaround in its test hook."""
    import re
    src = (Path(webtest.__file__)).read_text()
    calls = re.findall(r"wbObrazTest\.set\(m, \{([^}]*)\}\)", src)
    assert len(calls) == 3 and all('crtShape: "lines"' in c and 'stepless: false' in c for c in calls), calls


def test_webtest_a_fractional_period_is_a_failure_not_a_crash():
    """webtest 1.6.1 (kit 1.0.98, Turrican KIT-GAP 39): a page that answers set() with a fractional CRT period or content
    size (it drew the stepless zoom) gets a §5.4 failure that names the values; whole values pass and become ints."""
    fails = []
    good = {'P': 3.0, 'content': [912.0, 768.0]}
    assert webtest._whole_period(good, '§5.4 t', fails) and good['P'] == 3 and good['content'] == [912, 768] and not fails
    assert not webtest._whole_period({'P': 2.61, 'content': [793.2, 768]}, '§5.4 t', fails)
    assert len(fails) == 1 and 'P 2.61' in fails[0] and 'stepless: false' in fails[0]
    assert not webtest._whole_period({'P': 3, 'backing': [912.5, 768]}, '§5.4b t', fails) and fails[1].startswith('§5.4b t')
