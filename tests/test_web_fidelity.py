"""`arek web fidelity` (module J, kit 1.23.0): the game's frames against the time that passed on display schedules, and
the page's own drawing against the Original's picture by layers. The rule and the schedules on their own; the kit's
synthetic scene page and a bare page in Chromium; wb-scene's still picture and wb-kresba's stages; the engine's
"waiting" that the count of frames rests on. No game data."""
import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from arek import bus, cli, host, web, webfidelity, webreplay

WEB = Path(web.__file__).parent
quiet = lambda *a: None


# --- the schedules and the rule ---------------------------------------------------------------------------------------

def test_schedules_are_what_they_say_and_repeat():
    s = webfidelity.schedule('59.94', 10)
    assert len(s) == 599 and all(abs(d - 1000 / 59.94) < 1e-9 for d in s)
    v = webfidelity.schedule('vrr', 10)
    assert 9990 < sum(v) < 10030 and min(v) >= 1000 / 144 - 1e-9 and max(v) <= 1000 / 48 + 1e-9 and max(v) - min(v) > 5
    assert v == webfidelity.schedule('vrr', 10) and v != webfidelity.schedule('vrr', 10, seed=2)
    h = webfidelity.schedule('hitch', 20)
    long, short = [d for d in h if d >= 150], [d for d in h if 25 <= d <= 90]
    assert long and short and all(abs(d - 1000 / 60) < 1e-9 or 25 <= d <= 400 for d in h) and len(long) + len(short) < 45
    w = webfidelity.schedule('switch', 8)
    rates = []
    for d in w:
        if not rates or abs(rates[-1] - 1000 / d) > 1e-6:
            rates.append(1000 / d)
    assert [round(r) for r in rates] == [60, 144, 50, 120] and 7990 < sum(w) < 8030
    for bad in ('fast', '2', '5000', ''):
        with pytest.raises(ValueError):
            webfidelity.schedule(bad, 1)
    assert webfidelity.parse_schedules(None) == webfidelity.SCHEDULES_DEFAULT and 'real' in webfidelity.SCHEDULES_DEFAULT
    assert webfidelity.parse_schedules(' 50, vrr ,real') == ('50', 'vrr', 'real')
    with pytest.raises(ValueError):
        webfidelity.parse_schedules('50,nope')


def test_the_rule_a_steady_display():
    s = webfidelity.schedule('60', 10)
    lo, hi, locked, flips = webfidelity.bounds(s, 50.0)
    assert abs(lo - 500) < 1e-6 and abs(hi - 500) < 1e-6 and not locked and flips == 0
    assert webfidelity.judge('60', s, 500, 50.0)['passed'] and webfidelity.judge('60', s, 498, 50.0)['passed']
    slow, fast = webfidelity.judge('60', s, 495, 50.0), webfidelity.judge('60', s, 506, 50.0)
    assert not slow['passed'] and slow['problem'].startswith('slow') and not fast['passed'] and fast['problem'].startswith('fast')
    assert slow['speed'] == 99.0 and slow['rate'] == 49.5 and slow['stalls'] == 0
    # 30 Hz: an interval of 1.67 game frames is owed in full - a page that makes one frame a display frame is at 60 %
    s = webfidelity.schedule('30', 10)
    r = webfidelity.judge('30', s, 300, 50.0)
    assert not r['passed'] and r['speed'] == 60.0 and 'ahead: 2' in r['problem'] and webfidelity.judge('30', s, 500, 50.0)['passed']
    # 24 Hz: every interval is over two game frames - nothing is owed, only running ahead fails
    s = webfidelity.schedule('24', 10)
    assert webfidelity.bounds(s, 50.0)[0] == 0 and webfidelity.judge('24', s, 240, 50.0)['passed'] and webfidelity.judge('24', s, 480, 50.0)['passed']
    assert not webfidelity.judge('24', s, 510, 50.0)['passed'] and webfidelity.judge('24', s, 480, 50.0)['stalls'] == len(s)
    assert 'every display interval' in webfidelity.format_pace(dict(webfidelity.judge('24', s, 480, 50.0), fps=50.0))


def test_the_rule_the_lock_and_the_delays():
    # the lock: at 50 Hz a game of 50.08 fps runs at the display's 50 - both rates are within the rule, nothing between is not
    s = webfidelity.schedule('50', 12)
    lo, hi, locked, flips = webfidelity.bounds(s, 50.08, first=100)
    assert locked and flips == 0 and abs(lo - 500) < 1e-6 and abs(hi - 500 * 50.08 / 50) < 1e-6
    assert webfidelity.lock_of(50, 50.08) == 1 and webfidelity.lock_of(100.2, 50) == 2 and webfidelity.lock_of(149, 50) == 3
    assert webfidelity.lock_of(60, 50) == 0 and webfidelity.lock_of(59.94, 50) == 0 and webfidelity.lock_of(51, 50.08) == 0
    # ... and the intervals before `first` count for the lock, not for the sum
    assert webfidelity.judge('50', s, 500, 50.08, first=100)['ticks'] == 500 and webfidelity.judge('50', s, 500, 50.08, first=100)['locked']
    # 50.3 Hz: locked, the game at 50.3 fps is the lock's tempo, 50 fps the game's own
    s = webfidelity.schedule('50.3', 10)
    assert webfidelity.judge('50.3', s, 503, 50.0)['passed'] and webfidelity.judge('50.3', s, 500, 50.0)['passed'] and not webfidelity.judge('50.3', s, 508, 50.0)['passed']
    # delays: over one longer than two game frames the game may stand, the rest is owed
    h = webfidelity.schedule('hitch', 20)
    lo, hi, _, _ = webfidelity.bounds(h, 50.0)
    stalled = sum(d for d in h if d > 40)
    assert abs(hi - sum(h) / 20) < 1e-6 and abs(lo - (sum(h) - stalled) / 20) < 1e-6 and lo < hi - 20
    r = webfidelity.judge('hitch', h, int(lo), 50.0)
    assert r['passed'] and r['stalls'] == len([d for d in h if d > 40]) and abs(r['stalled'] - stalled) < 0.1
    assert webfidelity.judge('hitch', h, int(hi), 50.0)['passed'] and not webfidelity.judge('hitch', h, int(lo) - 4, 50.0)['passed']
    assert 'the game stood' in webfidelity.format_pace(dict(r, fps=50.0))
    # a display that hovers at the lock's edge: every change of the lock starts the clock again, a frame of tolerance each
    v = webfidelity.schedule('vrr', 12.1, 50.08)
    lo, hi, locked, flips = webfidelity.bounds(v, 50.08, first=114)
    r = webfidelity.judge('vrr', v, int(hi) + 2 + flips, 50.08, first=114)
    assert locked and flips == 4 and r['passed'] and r['tol'] == 6 and 'it changed 4 times' in webfidelity.format_pace(dict(r, fps=50.08))
    assert not webfidelity.judge('vrr', v, int(hi) + 8, 50.08, first=114)['passed']
    # in real time the count is read between two display frames: two frames more
    s = webfidelity.schedule('60', 10)
    assert webfidelity.judge('real', s, 504, 50.0)['passed'] and not webfidelity.judge('60', s, 504, 50.0)['passed'] and not webfidelity.judge('real', s, 505, 50.0)['passed']


def test_command_line():
    a = cli.build_parser().parse_args(['web', 'fidelity', 'http://x/', '--schedules', '50,vrr', '--only', 'pace', '--skip', '5', '--fps', '50.08', '--every', '3'])
    assert (a.what, a.schedules, a.only, a.skip, a.fps, a.every, a.seconds, a.frames) == ('fidelity', '50,vrr', 'pace', 5, 50.08, 3, None, 300)
    assert cli.main(['web', 'fidelity']) != 0 and cli.main(['web', 'fidelity', 'http://127.0.0.1:1/', '--schedules', 'nope']) != 0
    # the replay takes any rate since 1.23.0 (59.94 was refused as not a whole number)
    assert cli.build_parser().parse_args(['web', 'replay', 'http://x/', '--hz', '59.94,60']).hz == '59.94,60'
    assert 'real: realNow' in webreplay.CLOCK_JS


# --- wb-scene's still picture (Node) ----------------------------------------------------------------------------------

STILL = r"""
const S = require(process.argv[1]);
const W = 48, H = 32;
let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
const idx = new Uint8Array(W * H); for (let i = 0; i < idx.length; i++) idx[i] = rnd() < 0.2 ? 255 : Math.floor(rnd() * 16);
const pal = new Uint8Array(H * 32 * 4);
for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = (c * 8 + r) & 255; pal[q + 1] = (r * 7 + 1) & 255; pal[q + 2] = (c * 3 + 50) & 255; pal[q + 3] = 255; }
const atlas = new Uint8Array(2 * 256); for (let i = 0; i < atlas.length; i++) atlas[i] = 16 + (i % 7);
const cells = new Uint16Array([0, 0xffff, 1, 1, 0, 0]);                       // a cell without a tile: nothing under the window's holes
const over = new Uint8Array(W * H).fill(255); over[5 * W + 5] = 30; over[9 * W + 11] = 31;   // the second one under the object
const obj = { id: 1, w: 4, h: 3, idx: new Uint8Array(12).fill(20), x: 10, y: 8 };
const spr = { k: 0, h: 2, idx: new Uint8Array(32).fill(25), x: 30, y: 20 };
const rec = { n: 7, t: 0, cam: [0, 0], limits: { x0: 0, x1: 0, y0: 0, y1: 0 }, window: { w: W, h: H, idx, pal, over },
              map: { gen: 1, atlas, nslots: 2, dirty: null, cols: 3, rows: 2, cells, origin: [0, 0] }, objects: [obj], sprites: [spr] };
const st = S.still(rec);
// the game's own picture, written apart: index and owner of every pixel
const want = new Int16Array(W * H), own = new Uint8Array(W * H);
for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
  let v = idx[y * W + x], o = 1;
  if (v === 255) { const c = cells[(y >> 4) * 3 + (x >> 4)]; if (c === 0xffff) { v = -1; o = 0; } else { v = atlas[c * 256 + (y & 15) * 16 + (x & 15)]; o = 2; } }
  if (over[y * W + x] !== 255) { v = over[y * W + x]; o = 5; }
  if (x >= 10 && x < 14 && y >= 8 && y < 11) { v = 20; o = 6; }
  if (x >= 30 && x < 46 && y >= 20 && y < 22) { v = 25; o = 7; }
  want[y * W + x] = v; own[y * W + x] = o;
}
let bad = 0, ownBad = 0; const counts = new Array(8).fill(0);
for (let i = 0; i < W * H; i++) { const y = (i / W) | 0, q = (y * 32 + want[i]) * 4, p = i * 4;
  const rgb = want[i] < 0 ? [0, 0, 0] : [pal[q], pal[q + 1], pal[q + 2]];
  if (st.pixels[p] !== rgb[0] || st.pixels[p + 1] !== rgb[1] || st.pixels[p + 2] !== rgb[2]) bad++;
  if (st.owner[i] !== own[i]) ownBad++; counts[st.owner[i]]++; }
const ref = S.reference(S.compose([rec], 0, { S: 1, extX: 0, extY: 0 }, {}, null)); let refBad = 0;
for (let i = 0; i < ref.length; i++) if (ref[i] !== st.pixels[i]) refBad++;
console.log(JSON.stringify({ v: S.VERSION, n: st.n, size: [st.w, st.h], bad, ownBad, refBad, counts, layers: st.layers, owners: S.OWNERS, comp: !!st.composition }));
"""


def test_wb_scene_still_is_the_record_and_names_every_pixels_layer():
    node = shutil.which('node')
    if not node:
        pytest.skip('no node')
    r = subprocess.run([node, '-e', STILL, str(WEB / 'wb-scene.js')], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o['v'] == '2.25' and o['n'] == 7 and o['size'] == [48, 32] and o['comp']
    assert o['bad'] == 0 and o['ownBad'] == 0 and o['refBad'] == 0, o
    assert o['layers'] == o['owners'] == ['none', 'window', 'map', 'back', 'or', 'over', 'objects', 'sprites']
    c = o['counts']
    assert c[6] == 12 and c[7] == 32 and c[5] == 1 and c[0] > 0 and c[1] > 1000 and c[2] > 100 and c[3] == c[4] == 0 and sum(c) == 48 * 32


# --- the engine's "waiting" -------------------------------------------------------------------------------------------

WAIT_DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "arek_engine.h"
static unsigned char *rd(const char *p, long *n) {
    FILE *f = fopen(p, "rb"); if (!f) exit(2);
    fseek(f, 0, SEEK_END); *n = ftell(f); fseek(f, 0, SEEK_SET);
    unsigned char *b = malloc((size_t)*n); if (fread(b, 1, (size_t)*n, f) != (size_t)*n) exit(2); fclose(f); return b;
}
static void nap(void) { struct timespec ts = { 0, 50000 }; nanosleep(&ts, 0); }
int main(int argc, char **argv) {          /* a page's replay: a permit, then at once "is the engine waiting?" */
    long n, dn; unsigned char *st = rd(argv[1], &n), *dk = rd(argv[3], &dn); int frames = atoi(argv[2]), stale = 0;
    if (engine_init(st, (int)n) || engine_set_disk(0, dk, (int)dn) || engine_run()) return 2;
    for (int f = 0; f < frames; f++) {
        for (int i = 0; i < 200000 && !engine_waiting(); i++) nap();
        if (!engine_waiting()) return 3;
        int d = engine_done();                 /* the first frame is made without a permit: 1 at the start */
        engine_allow(d + 1);
        if (engine_waiting() && engine_done() < d + 1) stale++;   /* "waiting" with the permitted frame not made */
    }
    for (int i = 0; i < 200000 && !engine_waiting(); i++) nap();
    printf("frames %d stale %d\n", engine_done(), stale);
    return 0;
}
'''


def test_engine_waiting_is_never_stale_after_a_permit(tmp_path):
    """Before 1.23.0 engine_waiting() was the thread's flag alone: it stayed set between engine_allow() and the thread's
    waking, so a page that asked right after its permit took the frame count from before it."""
    import test_host_engine as the
    if not bus.compiler():
        pytest.skip('no C compiler')
    the.build_state(tmp_path)
    out = tmp_path / 'lib'
    host.engine_build(str(out), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', lib=True, src=str(tmp_path / 'externs.c'), defines=['HOST_L4=f_001180'])
    (tmp_path / 'app.c').write_text(WAIT_DRIVER)
    subprocess.run([bus.compiler(), '-O2', '-pthread', '-I', str(out), str(tmp_path / 'app.c'), str(out / 'libarek_engine.a'), '-lm', '-o', str(tmp_path / 'app')], check=True)
    got = subprocess.run([str(tmp_path / 'app'), str(tmp_path / 'state.bin'), '400', str(tmp_path / 'disk.adf')], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr
    assert got.stdout.strip() == 'frames 401 stale 0'


# --- the pages in Chromium --------------------------------------------------------------------------------------------

def _serve(folder=WEB):
    srv = web.serve(str(folder), 0, isolated=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, 'http://127.0.0.1:%d/' % srv.server_address[1]


def _fidelity(url, **kw):
    pytest.importorskip('playwright')
    try:
        return webfidelity.run(url, log=quiet, **kw)
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise


def test_pace_of_the_scene_page_on_every_kind_of_display():
    """Two frames a display frame allowed (?ahead=2): the game keeps its 50 fps at 30 Hz, 59.94 Hz, a locked 100 Hz, a
    rate that walks, random delays and a rate that changes. One frame a display frame (the page's default): 60 % at 30 Hz."""
    srv, url = _serve()
    try:
        r = _fidelity(url + 'scene-demo.html?s=1&ahead=2', only='pace', schedules=('30', '59.94', '100', 'vrr', 'hitch', 'switch'), seconds=6, route='1:120,2:60,0:120')
        one = _fidelity(url + 'scene-demo.html?s=1', only='pace', schedules=('30', '60'), seconds=6)
    finally:
        srv.shutdown()
    runs = {x['name']: x for x in r['pace']['runs']}
    assert r['passed'] and r['pace']['passed'] and 'picture' not in r and r['pace']['fps'] == 50.0, r
    assert abs(runs['30']['speed'] - 100) < 0.5 and abs(runs['59.94']['speed'] - 100) < 0.5 and runs['100']['locked'] and runs['30']['ticks'] == 180
    assert runs['hitch']['stalls'] > 0 and runs['hitch']['frames'] < runs['hitch']['nominal'] - 5      # the game stood through the long delays
    assert all(not x['errors'] for x in runs.values())
    slow = {x['name']: x for x in one['pace']['runs']}
    assert not one['passed'] and not slow['30']['passed'] and abs(slow['30']['speed'] - 60) < 1 and 'ahead: 2' in slow['30']['problem'] and slow['60']['passed']


def test_pace_in_real_time():
    """The same count under the browser's own clock: 5 s of real frames."""
    srv, url = _serve()
    try:
        r = _fidelity(url + 'scene-demo.html?s=1&ahead=2', only='pace', schedules=('real',), seconds=5)
    finally:
        srv.shutdown()
    x = r['pace']['runs'][0]
    assert r['passed'] and x['name'] == 'real' and 4.9 < x['seconds'] < 5.3 and abs(x['frames'] - x['nominal']) <= 3 + x['stalls'] * 20, x


def test_picture_of_the_scene_page_and_three_planted_faults(tmp_path):
    """The scene's drawing of every record against the game's own picture: 0 pixels differ, every layer of the model was
    on the picture; a fault planted in one layer is found and counted on that layer."""
    srv, url = _serve()
    try:
        ok = _fidelity(url + 'scene-demo.html?s=1&ahead=2', only='picture', frames=200, route='1:120,2:60,8:20', out=str(tmp_path / 'p'))
        obj = _fidelity(url + 'scene-demo.html?s=1&bug=obj', only='picture', frames=120, route='1:120', out=str(tmp_path / 'o'))
        spr = _fidelity(url + 'scene-demo.html?s=1&bug=spr', only='picture', frames=60, every=3)
        pal = _fidelity(url + 'scene-demo.html?s=1&bug=pal', only='picture', frames=30)
        none = _fidelity(url + 'scene-demo.html?s=1&back=1', only='picture', frames=30)
    finally:
        srv.shutdown()
    p = ok['picture']
    layers = {x['name']: x for x in p['layers']}
    assert ok['passed'] and p['bad'] == 0 and p['frames'] >= 198 and p['pixels'] == p['frames'] * 320 * 200 and (p['w'], p['h']) == (320, 200), p
    assert p['moved'] >= 190 and p['owned'] and not p['problems'] and p['fps'] == 50.0
    assert all(layers[k]['pixels'] > 0 and layers[k]['bad'] == 0 for k in ('window', 'map', 'over', 'objects', 'sprites')) and layers['back']['pixels'] == 0
    names = sorted(Path(f).name for f in p['files'])
    assert names == ['diff.png', 'enhanced.png', 'layers.png', 'original.png'] and all(Path(f).read_bytes()[:8] == b'\x89PNG\r\n\x1a\n' for f in p['files'])
    assert (tmp_path / 'p' / 'original.png').read_bytes() == (tmp_path / 'p' / 'enhanced.png').read_bytes()
    text = webfidelity.format_picture(p)
    assert '0 of %d pixels differ' % p['pixels'] in text and 'never in the picture: not compared' in text and 'FAILED' not in text
    # an object one pixel to the right: its own pixels and the ground it should have left free
    q = obj['picture']
    lq = {x['name']: x for x in q['layers']}
    assert not obj['passed'] and q['bad'] > 0 and lq['objects']['bad'] > 0 and lq['sprites']['bad'] == 0 and lq['over']['bad'] == 0, q['layers']
    assert q['worst']['bad'] <= 16 * 16 and q['first'] >= 1 and 'pixels differ' in q['problems'][0] and q['rows']
    assert (tmp_path / 'o' / 'original.png').read_bytes() != (tmp_path / 'o' / 'enhanced.png').read_bytes()
    # the frog a pixel lower: two rows of 8 pixels in every frame, on the sprites and on what is under them
    q = spr['picture']
    lq = {x['name']: x for x in q['layers']}
    assert not spr['passed'] and q['frames'] == 20 and q['bad'] == 16 * q['frames'] and lq['sprites']['bad'] == 8 * q['frames'] and lq['objects']['bad'] == 0
    assert [r[:2] for r in q['rows']] == [[91, 91], [110, 110]]
    # the palette a row off: every layer on the picture differs
    q = pal['picture']
    assert not pal['passed'] and all(x['bad'] > 0 for x in q['layers'] if x['pixels'] > 1000) and q['bad'] > 0.2 * q['pixels']
    # a page that hands over no picture: nothing compared is not a pass
    assert not none['passed'] and none['picture']['frames'] == 0 and 'no frame was compared' in none['picture']['problems'][0]


BARE = """<!doctype html><html><body><script>
// a page with nothing but the hooks: a frame a display frame whatever the time, an 8 x 4 picture
const Q = new URLSearchParams(location.search), W = 8, H = 4; let done = 0;
const f = () => { done++; requestAnimationFrame(f); }; requestAnimationFrame(f);
const pic = (n, bad) => { const a = new Uint8Array(W * H * 4); for (let i = 0; i < W * H; i++) { a[i * 4] = Q.get('still') ? 7 : (n + i) & 255; a[i * 4 + 3] = 255; } if (bad) a[4 * 13 + 1] ^= 1; return a; };
const one = pic(0);
globalThis.WBLONGRUN = { done: () => Q.get('async') ? Promise.resolve(done) : done, fps: () => 25,
  picture: () => (Q.get('same') ? { n: done, w: W, h: H, original: one, enhanced: one } : Q.get('odd') && (done & 1) ? null
    : { n: done, w: W, h: H, original: pic(done), enhanced: pic(done, Q.get('bad')) }) };
</script></body></html>"""


def test_a_bare_page_the_contract_alone(tmp_path):
    """The hooks without the kit's modules: no owner map (one layer), a picture that never moves, frames without a
    picture, one buffer for both pictures - and a page that makes a frame a display frame runs ahead of the clock."""
    (tmp_path / 'index.html').write_text(BARE)
    srv, url = _serve(tmp_path)
    try:
        ok = _fidelity(url, only='picture', frames=50)
        bad = _fidelity(url + '?bad=1&async=1', only='picture', frames=50, skip=10)
        still = _fidelity(url + '?still=1', only='picture', frames=20)
        odd = _fidelity(url + '?odd=1', only='picture', frames=40)
        same = _fidelity(url + '?same=1', only='picture', frames=20)
        fast = _fidelity(url, only='pace', schedules=('100', '25'), seconds=4)
    finally:
        srv.shutdown()
    p = ok['picture']
    assert ok['passed'] and p['frames'] == 50 and p['pixels'] == 50 * 32 and not p['owned'] and p['fps'] == 25.0, p
    assert p['layers'] == [{'name': 'picture', 'pixels': 1600, 'bad': 0}] and 'no owner map' in webfidelity.format_picture(p)
    q = bad['picture']
    assert not bad['passed'] and q['bad'] == q['frames'] == 50 and q['n0'] == 11 and q['rows'] == [[1, 1, 50]] and q['worst']['bad'] == 1
    assert not still['passed'] and still['picture']['bad'] == 0 and 'never changed' in still['picture']['problems'][0]
    assert not odd['passed'] and odd['picture']['skipped'] > 10 and 'not covered' in odd['picture']['problems'][0]
    assert not same['passed'] and same['picture']['frames'] == 0 and 'one buffer' in same['picture']['problems'][0]
    runs = {x['name']: x for x in fast['pace']['runs']}
    assert not runs['100']['passed'] and runs['100']['problem'].startswith('fast') and abs(runs['100']['speed'] - 400) < 5
    assert runs['25']['passed'] and runs['25']['locked'] and fast['pace']['fps'] == 25.0   # a frame a display frame at 25 Hz is 25 fps


def test_command_and_the_replay_at_59_94(capsys):
    pytest.importorskip('playwright')
    srv, url = _serve()
    try:
        rc = cli.main(['web', 'fidelity', url + 'scene-demo.html?s=1&ahead=2', '--only', 'picture', '--frames', '40', '--route', '1:40', '--json'])
        out = json.loads(capsys.readouterr().out)
        rc2 = cli.main(['web', 'fidelity', url + 'scene-demo.html?s=1&bug=spr', '--only', 'picture', '--frames', '20'])
        text = capsys.readouterr().out
        r = webreplay.run(url + 'scene-demo.html?s=2', (50, 59.94, 143.86), 120, '1:60,2:60', log=quiet)
    finally:
        srv.shutdown()
    assert rc == 0 and out['passed'] and out['picture']['bad'] == 0 and 'shown' not in out['picture']
    assert rc2 == 1 and 'fidelity: FAILED' in text and 'sprites' in text
    assert r['equal'] and [x['hz'] for x in r['runs']] == [50, 59.94, 143.86] and all(x['done'] >= 120 for x in r['runs'])


HELD = """<!doctype html><html><body><script>
// a page that keeps `arek web replay` exact as games did before 1.23.2 (Turrican II): done() holds the game one frame past its
// count. Its clock owes 50 frames a second, two a display frame at most. hold(n) says where the tool reads; ?hold=0: no such hook
const Q = new URLSearchParams(location.search), FPS = 50; let done = 0, cap = Infinity, told = false, t0 = null;
const f = (t) => { if (t0 === null) t0 = t; const due = Math.min(Math.floor((t - t0) * FPS / 1000 + 1e-6), done + 2, cap); while (done < due) done++; requestAnimationFrame(f); };
requestAnimationFrame(f);
globalThis.WBLONGRUN = { fps: FPS, state: () => 'frame ' + done,
  done: () => { if (!told) cap = done + 1; return done; },
  hold: (n) => { told = true; cap = n; } };
if (Q.get('hold') === '0') delete globalThis.WBLONGRUN.hold;
</script></body></html>"""


def test_a_page_that_holds_the_game_for_the_replay_is_told_where(tmp_path):
    """Turrican II's KIT-GAP of 1.23.0: its done() held the game one frame past its count - that keeps the replay exact on a
    display slower than the game - and the pace, which asks done() after every tick, measured the hold: 60 % at 30 Hz.
    WBLONGRUN.hold(n) (1.23.2): the replay says its last frame, the pace says Infinity."""
    (tmp_path / 'index.html').write_text(HELD)
    srv, url = _serve(tmp_path)
    try:
        told = _fidelity(url, only='pace', schedules=('30', '60'), seconds=4)
        untold = _fidelity(url + '?hold=0', only='pace', schedules=('30', '60'), seconds=4)
        r = webreplay.run(url, (30, 50, 144), 302, log=quiet)
        r0 = webreplay.run(url + '?hold=0', (30, 50, 144), 302, log=quiet)
    finally:
        srv.shutdown()
    a, b = ({x['name']: x for x in q['pace']['runs']} for q in (told, untold))
    assert told['passed'] and abs(a['30']['frames'] - 200) <= 2 and abs(a['60']['frames'] - 200) <= 2, told['pace']['runs']
    assert not untold['passed'] and abs(b['30']['speed'] - 60) < 2 and b['30']['problem'].startswith('slow') and 'WBLONGRUN.hold(n)' in b['30']['problem']
    assert b['60']['passed']                                   # the hold shows only where a display frame owes more than one game frame
    assert r['equal'] and [(x['done'], x['hold']) for x in r['runs']] == [(302, True)] * 3
    assert r0['equal'] and [(x['done'], x['hold']) for x in r0['runs']] == [(302, False)] * 3   # the page's own hold, as before


def test_the_replay_and_the_picture_stop_where_they_say_on_the_scene_page():
    """The kit's scene page with two game frames a display frame (?ahead=2): at 30 Hz the replay ran past its last frame
    (303 for 302) and the states differed; told through hold(n) every rate ends on it. The picture run walks frame by
    frame the same way: every frame asked for is compared, also every third."""
    lines = []
    srv, url = _serve()
    try:
        pytest.importorskip('playwright')
        r = webreplay.run(url + 'scene-demo.html?s=1&ahead=2', (30, 50, 144), 302, '1:120,2:60,0:122', log=quiet)
        r0 = webreplay.run(url + 'scene-demo.html?s=1&ahead=2&hold=0', (30, 50, 144), 302, '1:120,2:60,0:122', log=lines.append)
        pic = _fidelity(url + 'scene-demo.html?s=1&ahead=2', only='picture', frames=90, every=3, route='1:90')
        one = _fidelity(url + 'scene-demo.html?s=1&ahead=2', only='picture', frames=40, route='1:40')
    finally:
        srv.shutdown()
    assert r['equal'] and [(x['hz'], x['done'], x['hold']) for x in r['runs']] == [(30, 302, True), (50, 302, True), (144, 302, True)]
    assert not r0['equal'] and [x['done'] for x in r0['runs']] == [303, 302, 302] and any('WBLONGRUN.hold(n)' in x for x in lines)
    p = pic['picture']
    assert pic['passed'] and p['frames'] == p['asked'] == 30 and (p['n0'], p['n1']) == (1, 88) and p['skipped'] == 0, p
    q = one['picture']
    assert one['passed'] and q['frames'] == q['asked'] == 40 and (q['n0'], q['n1']) == (1, 40), q


def test_a_hold_that_is_lifted_gives_the_withheld_permit():
    """wb-takt grants a frame once. A page held at frame n has the clock's grant n + 2 withheld; when the tool lifts the hold
    the page gives that permit itself, or the game stands for ever (Turrican II's page did, in real time)."""
    sync_api = pytest.importorskip('playwright.sync_api')
    srv, url = _serve()
    try:
        with sync_api.sync_playwright() as pw:
            try:
                br = pw.chromium.launch()
            except Exception as e:
                pytest.skip('no chromium for playwright: %s' % str(e)[:60])
            ctx = br.new_context()
            ctx.add_init_script(webreplay.CLOCK_JS)
            page = ctx.new_page()
            page.goto(url + 'scene-demo.html?s=1&ahead=2')
            page.wait_for_function('globalThis.WBLONGRUN', polling=100)
            got = page.evaluate("""() => { const L = globalThis.WBLONGRUN, tick = (n) => { for (let i = 0; i < n; i++) __wbClock.tick(1000 / 30); };
                L.hold(50); tick(60); const held = L.done(); tick(30); const still = L.done();
                L.hold(Infinity); const lifted = L.done(); tick(30); return [held, still, lifted, L.done()]; }""")
            br.close()
    finally:
        srv.shutdown()
    assert got[0] == got[1] == 50 and got[2] == 52 and 98 <= got[3] <= 104, got       # 52: the two frames the clock had granted; then 50 a second again


STAGES = r"""
(() => {
  const W = 48, H = 32, CY = 100;
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) >>> 0) / 4294967296;
  const idx = new Uint8Array(W * H); for (let i = 0; i < idx.length; i++) idx[i] = 1 + Math.floor(rnd() * 15);
  const pal = new Uint8Array(H * 32 * 4);
  for (let r = 0; r < H; r++) for (let c = 0; c < 32; c++) { const q = (r * 32 + c) * 4; pal[q] = (c * 8 + r) & 255; pal[q + 1] = (r * 7 + 9) & 255; pal[q + 2] = (c * 3 + 50) & 255; pal[q + 3] = 255; }
  const ob = { id: 8, w: 6, h: 5, idx: new Uint8Array(30).fill(20), x: 10, y: CY + 5, pass: 0 };
  const sp = { k: 0, h: 3, idx: new Uint8Array(48).fill(25), x: 20, y: 12 };
  const rec = { n: 3, t: 0, cam: [0, CY], limits: { x0: 0, x1: 0, y0: 0, y1: 1000 }, window: { w: W, h: H, idx, pal }, objects: [ob], sprites: [sp] };
  const terrain = (wy, x0, w, out) => { const y = wy - CY; if (y < 0 || y >= H) return false; for (let i = 0; i < w; i++) { const x = x0 + i; out[i] = x >= 0 && x < W ? idx[y * W + x] : 0; } return true; };
  const st = WBSCENE.still(rec), K = WBKRESBA.create(document), cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const g = cv.getContext('2d'), sr = WBKRESBA.stages(g, W, H), seen = [];
  K.paint(g, st.composition, 1, { terrain, top: (ctx) => { ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, 2, 1); } }, { subpixel: false, blend: false, stage: (n) => { seen.push(n); sr.stage(n); } });
  const e = sr.result(), px = g.getImageData(0, 0, W, H).data; let same = 0, ref = 0;
  for (let i = 0; i < px.length; i++) { if (px[i] === e.pixels[i]) same++; }
  for (let i = 0; i < W * H; i++) if (i > 1 && (px[i * 4] !== st.pixels[i * 4] || px[i * 4 + 1] !== st.pixels[i * 4 + 1] || px[i * 4 + 2] !== st.pixels[i * 4 + 2])) ref++;
  const at = (x, y) => e.layers[e.owner[y * W + x]], counts = {};
  for (let i = 0; i < W * H; i++) counts[e.layers[e.owner[i]]] = (counts[e.layers[e.owner[i]]] || 0) + 1;
  return { v: WBKRESBA.VERSION, seen, layers: e.layers, same: same === px.length, ref, obj: at(12, 7), spr: at(25, 13), ground: at(40, 30), top: at(1, 0), counts };
})()
"""


def test_wb_kresba_stages_name_the_stage_of_every_pixel():
    """wb-kresba 1.4: paint() tells its stages, the recorder keeps the stage that last changed each pixel - the owner map
    a page with a renderer from the game's state hands to the check. The picture is wb-scene's still picture."""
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
            o = p.evaluate(STAGES)
            b.close()
    except Exception as e:
        if 'Executable doesn' in str(e) or 'playwright install' in str(e):
            pytest.skip('no chromium for playwright')
        raise
    assert not errs, errs
    assert o['v'] == '1.5' and o['seen'] == ['ground', 'objects', 'sprites', 'top'] and o['layers'] == ['none', 'ground', 'objects', 'sprites', 'top']
    assert o['same'] and o['ref'] == 0, o                     # the recorder's pixels are the canvas; the canvas is the scene's still picture (but the two pixels of top)
    assert (o['obj'], o['spr'], o['ground'], o['top']) == ('objects', 'sprites', 'ground', 'top')
    assert o['counts'] == {'ground': 48 * 32 - 30 - 48 - 2, 'objects': 30, 'sprites': 48, 'top': 2}
