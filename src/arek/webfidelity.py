"""The fidelity check: the game at its own speed whatever the display does, and the page's own drawing equal to the
Original's picture, by layers (docs/WB-PLYNULOST.md, module J).

`arek web replay` proves that the display never touches the game: after N game frames the state is the same at every
display rate. It does not say how long the N frames took. `arek web smooth` measures the motion as the display shows
it, and takes the page's own drawing for granted. This check answers the two questions left:

PACE - after the same time, has the game made the frames an Amiga would have? The page runs under the virtual clock of
`arek web replay` on display schedules: steady rates (any number: 59.94, 75, 240), a rate that keeps changing (`vrr`:
48-144 Hz), random delays (`hitch`), a rate that changes while the game runs (`switch`: 60, 144, 50, 120 Hz) - and, as
`real`, under the browser's own clock in real time. For each one the game's frames are counted against the time that
passed. The rule the kit holds itself to:

    the game makes fps frames a second, or the lock's rate (display / k) while the display's median rate sits within
    0.6 Hz of k x fps (wb-takt's lock, k = 1..4); a display interval of up to two game frames is owed in full - the
    game keeps real time on any display of 25 Hz and faster -, over a longer delay the game may stand; and it never
    runs ahead of the clock.

The tolerance is 2 game frames a schedule, one more for every change of the lock (the clock starts again in phase
with the display: up to a frame either way - a display that hovers at the lock's edge pays it every time) and two
more in real time (the count is read between two display frames at both ends). A page that grants one frame a
display frame (wb-takt `ahead: 1`) runs at 30 fps on a 30 Hz display - a phone or a laptop saving power: this is where
it shows.

PICTURE - is the page's own renderer (Enhanced: wb-scene, wb-kresba, a renderer from the game's state) the Original's
picture when it is asked for the Original's view? The page hands over both pictures of one game frame and, pixel by
pixel, the layer its own picture took the pixel from; the check plays the game along a route and counts the pixels
that differ, by layer and by rows, and keeps the worst frame as pictures. It passes with 0 differing pixels, and only
when the picture moved and every frame asked for was compared: two equal black screens prove nothing.

The page provides ``globalThis.WBLONGRUN`` with the hooks of `arek web replay` (done(), prepare(), inputs(); hold(n), 1.14,
when the page holds the game for the replay: this check says hold(Infinity) for the pace and the next frame for the
picture) and, 1.13:
  fps            (optional) the game's own rate, a number or a function (default --fps, else 50);
  picture()      -> { n, w, h, original, enhanced, owner, layers } or null (nothing to compare at this frame), may be
                 a promise: n the game frame both pictures belong to (the frame done() reports), original / enhanced
                 RGBA of w x h (what the game showed in its window; what the page's own renderer draws of the same
                 frame at scale 1, the Original's field of view, the frame's own time - no interpolation, no filter),
                 owner (optional) a byte a pixel: the index into layers of the layer the enhanced pixel came from.
                 wb-scene's WBSCENE.still(rec) and wb-kresba's WBKRESBA.stages(ctx, w, h) make enhanced / owner / layers.

    arek web fidelity http://127.0.0.1:8920/scene-demo.html?ahead=2 --route 1:120,2:60,0:120 --out build/fidelity

Needs playwright with Chromium (the `web` extra), no display: the clock is virtual but for `real`.
"""
import base64
import random
from pathlib import Path

from . import webreplay

SCHEDULES_DEFAULT = ('30', '50', '59.94', '60', '75', '100', '120', '144', '165', '240', 'vrr', 'hitch', 'switch', 'real')
NAMED = ('vrr', 'hitch', 'switch', 'real')
TOL = 2.0                          # game frames: a schedule's count may be this far outside what the rule allows
TOL_REAL = 2.0                     # ... and this much more in real time: the count is read between two display frames at both ends
OWED = 2.0                         # game frames: a display interval up to this long is owed in full (wb-takt's default `ahead`), a longer one not at all
LOCK_HZ = 0.6                      # wb-takt's lock: the display within this of k x fps
WARM_TICKS, WARM_MS = 100, 2000.0  # before the measure: the clock has measured the display (60 intervals, then every 30)
SWITCH = (60.0, 144.0, 50.0, 120.0)
LAYER_COLOURS = ((0, 0, 0), (70, 130, 220), (60, 170, 90), (150, 110, 200), (220, 200, 60), (230, 130, 50), (220, 70, 70),
                 (240, 240, 240), (90, 200, 200), (200, 90, 170), (130, 130, 130), (170, 220, 120))


def lock_of(hz, fps):
    """wb-takt's lock: k display frames a game frame when the display is k x fps within 0.6 Hz (k = 1..4), else 0."""
    for k in (1, 2, 3, 4):
        if abs(hz / k - fps) < LOCK_HZ:
            return k
    return 0


def schedule(name, seconds, fps=50.0, seed=1):
    """The display's intervals (ms) of schedule `name` over `seconds`: a rate in Hz as text ('59.94'), 'vrr' (the rate
    walks between 48 and 144 Hz), 'hitch' (60 Hz with a delay of 25-400 ms every 0.5-1.5 s), 'switch' (a quarter each
    at 60, 144, 50 and 120 Hz). The same name, seconds and seed give the same list."""
    total, out, t = seconds * 1000.0, [], 0.0
    rnd = random.Random('%s/%d' % (name, seed))
    if name == 'vrr':
        hz = 60.0
        while t < total:
            hz += rnd.uniform(-2.5, 2.5)
            hz = 96.0 - hz if hz < 48.0 else 288.0 - hz if hz > 144.0 else hz
            out.append(1000.0 / hz)
            t += out[-1]
    elif name == 'hitch':
        due = rnd.uniform(500.0, 1500.0)
        while t < total:
            d = 1000.0 / 60
            if t >= due:
                d = rnd.uniform(25.0, 90.0) if rnd.random() < 0.6 else rnd.uniform(150.0, 400.0)
                due = t + d + rnd.uniform(500.0, 1500.0)
            out.append(d)
            t += d
    elif name == 'switch':
        for i, hz in enumerate(SWITCH):
            while t < total * (i + 1) / len(SWITCH):
                out.append(1000.0 / hz)
                t += out[-1]
    else:
        try:
            hz = float(name)
        except ValueError:
            raise ValueError('schedule %r: a rate in Hz (59.94) or one of %s' % (name, ', '.join(NAMED)))
        if not 5.0 <= hz <= 1000.0:
            raise ValueError('schedule %r: a rate between 5 and 1000 Hz' % name)
        out = [1000.0 / hz] * max(1, int(round(seconds * hz)))
    return out


def parse_schedules(text):
    """``"50,59.94,vrr"`` -> ('50', '59.94', 'vrr'); None / '' -> the default set. Every name is checked."""
    names = tuple(p.strip() for p in text.split(',') if p.strip()) if text else SCHEDULES_DEFAULT
    for n in names:
        if n != 'real':
            schedule(n, 0.1)
    return names


def bounds(dts, fps, first=0):
    """The game frames the rule allows over the intervals dts[first:] (ms): (lo, hi, whether the lock was in force,
    how many times it changed). The lock is taken as wb-takt takes it - the median of the last 120 intervals of
    3-45 ms, at least 60 of them, decided every 30 display frames - so the intervals before `first` count for it; the
    page's clock decides at display frames of its own, so the rate of any decision of the last 30 is allowed."""
    lo = hi = 0.0
    win, recent, locked, flips, held = [], [], False, 0, 0
    for i, d in enumerate(dts):
        if 3.0 < d < 45.0:
            win.append(d)
            if len(win) > 120:
                win.pop(0)
        rate = None
        if len(win) >= 60:
            hz = 1000.0 / sorted(win)[len(win) >> 1]
            k = lock_of(hz, fps)
            if k:
                rate = hz / k
        recent.append(rate)
        if len(recent) > 31:
            recent.pop(0)
        if (i + 1) % 30 == 0:                             # a decision as the clock makes them
            k = lock_of(1000.0 / sorted(win)[len(win) >> 1], fps) if len(win) >= 60 else 0
            if k != held and i >= first:
                flips += 1
            held = k
        if i < first:
            continue
        rates = [fps] + [r for r in recent if r]
        locked = locked or len(rates) > 1
        if d * fps / 1000.0 <= OWED + 1e-9:
            lo += d * min(rates) / 1000.0
        hi += d * max(rates) / 1000.0
    return lo, hi, locked, flips


def judge(name, dts, frames, fps, first=0):
    """One schedule's verdict: the frames the game made over dts[first:] against the rule."""
    part = dts[first:]
    ms = sum(part)
    lo, hi, locked, flips = bounds(dts, fps, first)
    tol = TOL + flips + (TOL_REAL if name == 'real' else 0.0)
    fm = 1000.0 / fps
    nominal = ms / fm
    stalls = [d for d in part if d > OWED * fm + 1e-6]
    r = {'name': name, 'ticks': len(part), 'seconds': round(ms / 1000.0, 3), 'frames': frames, 'nominal': round(nominal, 2),
         'lo': round(lo, 2), 'hi': round(hi, 2), 'speed': round(100.0 * frames / nominal, 2) if nominal else 0.0,
         'rate': round(1000.0 * frames / ms, 3) if ms else 0.0, 'stalls': len(stalls),
         'stalled': round(sum(stalls), 1), 'locked': locked, 'flips': flips, 'tol': tol}
    r['passed'] = lo - tol - 1e-6 <= frames <= hi + tol + 1e-6
    if frames < lo - tol - 1e-6:
        r['problem'] = 'slow: %d game frames, the rule owes at least %.0f (%.1f fps of %g)' % (frames, lo, r['rate'], fps)
        if not stalls and max(part) > fm:
            r['problem'] += (' - a display slower than the game needs two frames a display frame (wb-takt ahead: 2); a page that holds the game in done() for '
                             '`arek web replay` needs WBLONGRUN.hold(n), through which the tools say where')
    elif frames > hi + tol + 1e-6:
        r['problem'] = 'fast: %d game frames, the clock allows %.0f (%.1f fps of %g) - a loading in turbo? measure a stretch without it' % (frames, hi, r['rate'], fps)
    return r


# After a tick the page must have finished what the clock allowed before the next one: done() of a page whose engine runs
# in a thread waits for it, but an engine built with a kit before 1.23.0 still says "waiting" for an instant after its
# permit (engine_waiting was the thread's flag alone), so the count is read again after half a millisecond of real time
# until two reads agree. A page that answers at once (the engine in the page's own thread) is not waited for.
SETTLE_JS = """(() => {
    const L = globalThis.WBLONGRUN, C = globalThis.__wbClock;
    const turn = () => new Promise((res) => { const ch = new MessageChannel(); ch.port1.onmessage = () => { ch.port1.close(); res(); }; ch.port2.postMessage(0); });
    const pause = async (ms) => { const t = C.real(); do { await turn(); } while (C.real() - t < ms); };
    globalThis.__wbSettle = async () => {
        const r = L.done();
        if (!r || typeof r.then !== 'function') return r;
        let d = await r;
        for (let i = 0; i < 1000; i++) { await pause(0.5); const e = await L.done(); if (e === d) break; d = e; }
        return d;
    };
})()"""

# the pace under the virtual clock: every display interval ticks the clock, then the page finishes what it was granted
PACE_JS = """async (dts) => {
    let d = 0;
    for (const dt of dts) { __wbClock.tick(dt); __wbClock.ticks++; d = await __wbSettle(); }
    return d;
}"""

# the pace in real time: the browser's own frames for `ms`, the game's frames at both ends, the intervals as measured
REAL_JS = """async (ms) => {
    const L = globalThis.WBLONGRUN, ts = [];
    const d0 = await L.done(), t0 = performance.now();
    await new Promise((res) => { const f = (t) => { ts.push(t); if (performance.now() - t0 >= ms) res(); else requestAnimationFrame(f); }; requestAnimationFrame(f); });
    const d1 = await L.done(), t1 = performance.now();
    return { d0, d1, ms: t1 - t0, ts };
}"""

# the comparer, the kit's own code in the page: the two pictures of a frame, the differing pixels by layer and by row
PICTURE_JS = """(() => {
    const st = { frames: 0, skipped: 0, repeated: 0, bad: 0, badFrames: 0, first: -1, worst: null, last: null, names: null, own: [], badBy: [],
                 rows: null, w: 0, h: 0, moved: 0, prev: null, n0: -1, n1: -1, owned: false };
    const b64 = (u8) => { let s = ''; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); };
    const bytes = (a) => new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
    async function compare() {
        const p = await globalThis.WBLONGRUN.picture();
        if (!p) { st.skipped++; return -1; }
        if (p.n === st.n1) { st.repeated++; return -1; }
        const w = p.w | 0, h = p.h | 0, N = w * h, a = p.original, b = p.enhanced;
        if (!(N > 0) || !a || !b || a.length !== N * 4 || b.length !== N * 4)
            throw new Error('WBLONGRUN.picture(): original and enhanced must be RGBA of w x h (' + w + ' x ' + h + '), got ' + (a && a.length) + ' and ' + (b && b.length) + ' bytes');
        if (a === b || (a.buffer === b.buffer && a.byteOffset === b.byteOffset)) throw new Error('WBLONGRUN.picture(): original and enhanced are one buffer');
        if (st.w && (st.w !== w || st.h !== h)) throw new Error('WBLONGRUN.picture(): the size changed from ' + st.w + ' x ' + st.h + ' to ' + w + ' x ' + h);
        if (!st.w) { st.w = w; st.h = h; st.rows = new Int32Array(h); }
        const own = p.owner && p.owner.length === N ? p.owner : null, names = own && p.layers ? p.layers : ['picture'];
        if (p.owner && !own) throw new Error('WBLONGRUN.picture(): owner must be w x h bytes, got ' + p.owner.length);
        if (own) st.owned = true;
        if (!st.names) st.names = [];
        for (let i = 0; i < names.length; i++) if (st.names[i] === undefined) { st.names[i] = String(names[i]); st.own[i] = st.own[i] || 0; st.badBy[i] = st.badBy[i] || 0; }
        let bad = 0, moved = !st.prev;
        const pv = st.prev;
        for (let i = 0, q = 0; i < N; i++, q += 4) {
            const o = own ? own[i] : 0;
            st.own[o] = (st.own[o] || 0) + 1;
            if (a[q] !== b[q] || a[q + 1] !== b[q + 1] || a[q + 2] !== b[q + 2]) { bad++; st.badBy[o] = (st.badBy[o] || 0) + 1; st.rows[(i / w) | 0]++; }
            if (!moved && (a[q] !== pv[q] || a[q + 1] !== pv[q + 1] || a[q + 2] !== pv[q + 2])) moved = true;
        }
        if (st.prev && moved) st.moved++;
        st.prev = bytes(a).slice();
        const keep = () => ({ n: p.n, bad, a: st.prev, b: bytes(b).slice(), own: own ? bytes(own).slice() : null });
        if (bad) { st.badFrames++; if (st.first < 0) st.first = p.n; if (!st.worst || bad > st.worst.bad) st.worst = keep(); }
        st.last = bad && st.worst.n === p.n ? st.worst : keep();
        st.bad += bad; st.frames++; if (st.n0 < 0) st.n0 = p.n; st.n1 = p.n;
        return bad;
    }
    function result(pictures) {
        const rows = []; let y0 = -1, sum = 0;
        for (let y = 0; y <= st.h; y++) { const v = y < st.h ? st.rows[y] : 0; if (v) { if (y0 < 0) { y0 = y; sum = 0; } sum += v; } else if (y0 >= 0) { rows.push([y0, y - 1, sum]); y0 = -1; } }
        const names = st.names || [], layers = [];
        for (let i = 0; i < Math.max(names.length, st.own.length); i++) layers.push({ name: names[i] === undefined ? 'layer ' + i : names[i], pixels: st.own[i] || 0, bad: st.badBy[i] || 0 });
        const k = st.worst || st.last;
        return { frames: st.frames, skipped: st.skipped, repeated: st.repeated, w: st.w, h: st.h, pixels: st.frames * st.w * st.h, bad: st.bad, badFrames: st.badFrames,
                 first: st.first, worst: st.worst ? { n: st.worst.n, bad: st.worst.bad } : null, layers, owned: st.owned, rows, moved: st.moved, n0: st.n0, n1: st.n1,
                 shown: pictures && k ? { n: k.n, bad: k.bad, original: b64(k.a), enhanced: b64(k.b), owner: k.own ? b64(k.own) : null } : null };
    }
    globalThis.__wbFidelity = { compare, result, next: 0 };
})()"""

# --skip: game frames played before the measure (a title, a loading), a game frame a display frame
SKIP_JS = """async (o) => {
    let d = await __wbSettle(), ticks = 0;
    while (d < o.until && ticks < o.max) { __wbClock.tick(o.dt); __wbClock.ticks++; ticks++; d = await __wbSettle(); }
    return d;
}"""

PICTURE_RUN_JS = """async (o) => {
    const F = globalThis.__wbFidelity, L = globalThis.WBLONGRUN, hold = typeof L.hold === 'function';
    let d = await __wbSettle(), ticks = 0;
    while (d < o.until && ticks < o.max) {
        if (hold) await L.hold(Math.max(F.next, d + 1));        // 1.23.2: the page stops at the frame compared next - none is made unseen
        __wbClock.tick(o.dt); __wbClock.ticks++; ticks++; d = await __wbSettle();
        if (d >= F.next) { await F.compare(); F.next = d + o.every; }
    }
    return { done: d, ticks };
}"""


def _open(br, url, clock, init, viewport):
    ctx = br.new_context(viewport={'width': viewport[0], 'height': viewport[1]})
    if clock:
        ctx.add_init_script(webreplay.CLOCK_JS)
    if init:
        ctx.add_init_script(init)
    page = ctx.new_page()
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)[:200]))
    page.goto(url)
    try:
        page.wait_for_function('globalThis.WBLONGRUN', timeout=30000, polling=100)   # by a timer: the page's frames stand under the virtual clock
    except Exception:
        ctx.close()
        raise ValueError('the page has no globalThis.WBLONGRUN after 30 s (a release build without the test hooks?)')
    return ctx, page, errs


def _prepare(page, route, need=('done',)):
    for name in need:
        if not page.evaluate('typeof globalThis.WBLONGRUN.%s === "function"' % name):
            raise ValueError('the page has no WBLONGRUN.%s() hook' % name + (': its own drawing is not checked (--only pace for the speed alone)' if name == 'picture' else ''))
    if page.evaluate('typeof globalThis.WBLONGRUN.prepare === "function"'):
        page.evaluate('async () => { await globalThis.WBLONGRUN.prepare(); return true; }')
    has = page.evaluate('typeof globalThis.WBLONGRUN.inputs === "function"')
    if has:
        page.evaluate('(s) => globalThis.WBLONGRUN.inputs(s)', route or [])
    # 1.23.2 (Turrican II KIT-GAP): the tool says that it reads nowhere in particular - the game runs free. A page that holds the
    # game in done() for `arek web replay` (one frame past its count) was measured at that hold: 60 % on a 30 Hz display
    page.evaluate(webreplay.HOLD_JS, None)
    return has


def _skip(page, skip, rate, clock=True):
    """Play until the page has made `skip` game frames: under the virtual clock a game frame a display frame (a page that
    loads in turbo gets there sooner), without it in real time."""
    if skip <= 0:
        return
    if clock:
        d = page.evaluate(SKIP_JS, {'until': skip, 'max': skip * 4 + 1000, 'dt': 1000.0 / rate})
    else:
        d = 0
        for _ in range(int(skip / rate * 10) + 300):
            d = page.evaluate('async () => await globalThis.WBLONGRUN.done()')
            if d >= skip:
                break
            page.wait_for_timeout(200)
    if d < skip:
        raise RuntimeError('--skip %d: the page made only %d game frames (does the engine run on the page\'s clock?)' % (skip, d))


def page_fps(page):
    """The page's own WBLONGRUN.fps (a number or a function), or None."""
    v = page.evaluate('(() => { const f = globalThis.WBLONGRUN.fps; return typeof f === "function" ? f() : typeof f === "number" ? f : null; })()')
    return float(v) if v else None


def pace_one(br, url, name, seconds, fps, route=None, init=None, seed=1, viewport=(1280, 800), skip=0):
    """One schedule against the page; fps None = the page's own, else 50; skip = game frames played first. Returns
    judge()'s verdict."""
    real = name == 'real'
    ctx, page, errs = _open(br, url, not real, init, viewport)
    try:
        _prepare(page, route)
        rate = fps or page_fps(page) or 50.0
        if real:
            _skip(page, skip, rate, False)
            page.wait_for_timeout(WARM_MS)
            m = page.evaluate(REAL_JS, seconds * 1000.0)
            ts = m['ts']
            dts = [b - a for a, b in zip(ts, ts[1:])] or [m['ms']]
            scale = m['ms'] / sum(dts) if sum(dts) else 1.0          # the intervals over exactly the time between the two counts
            r = judge(name, [d * scale for d in dts], m['d1'] - m['d0'], rate)
        else:
            warm_s = max(WARM_MS / 1000.0, WARM_TICKS * (1.0 / float(name) if name not in NAMED else 1 / 48.0))
            dts = schedule(name, warm_s + seconds, rate, seed)
            page.evaluate(SETTLE_JS)
            _skip(page, skip, rate)
            first, t = 0, 0.0
            while first < len(dts) - 1 and (first < WARM_TICKS or t < WARM_MS):
                t += dts[first]
                first += 1
            d0 = page.evaluate('async () => await globalThis.__wbSettle()')
            for i in range(0, first, 200):
                d0 = page.evaluate(PACE_JS, dts[i:min(i + 200, first)])
            d1 = d0
            for i in range(first, len(dts), 200):
                d1 = page.evaluate(PACE_JS, dts[i:i + 200])
            r = judge(name, dts, d1 - d0, rate, first)
        r['fps'] = rate
        r['errors'] = errs[:5]
        if errs:
            r['passed'] = False
            r.setdefault('problem', 'the page reported an error: ' + errs[0])
        return r
    finally:
        ctx.close()


def format_pace(r):
    label = r['name'] if r['name'] in NAMED else r['name'] + ' Hz'
    s = '  %-9s %6d display frames %7.2f s  %6d game frames  %7.2f %%' % (label, r['ticks'], r['seconds'], r['frames'], r['speed'])
    if r['stalls'] and r['stalls'] == r['ticks']:
        s += '  every display interval is longer than two game frames: the game may fall behind'
    elif r['stalls']:
        lost = max(0.0, r['nominal'] - r['frames']) * 1000.0 / r['fps']
        s += '  %d delays over two game frames, %.2f s in all: the game stood %.2f s' % (r['stalls'], r['stalled'] / 1000.0, lost / 1000.0)
    elif r.get('locked'):
        s += '  the lock: %.2f-%.2f frames allowed' % (r['lo'], r['hi']) + (', it changed %d times' % r['flips'] if r.get('flips') else '')
    return s + ('' if r['passed'] else '   FAILED: ' + r.get('problem', ''))


def picture_run(br, url, frames, every=1, fps=None, route=None, init=None, pictures=False, viewport=(1280, 800), log=None, skip=0):
    """Play `frames` game frames under the virtual clock, two display frames a game frame (so the page never makes two
    game frames between two looks), and compare the two pictures of every `every`-th; returns the comparer's result
    with `passed` and `problems`. Up to two frames may go uncompared (the first ones, granted together)."""
    ctx, page, errs = _open(br, url, True, init, viewport)
    try:
        _prepare(page, route, ('done', 'picture'))
        rate = fps or page_fps(page) or 50.0
        page.evaluate(SETTLE_JS)
        _skip(page, skip, rate)
        page.evaluate(PICTURE_JS)
        d0 = page.evaluate('async () => await globalThis.__wbSettle()')
        page.evaluate('(n) => { globalThis.__wbFidelity.next = n; }', d0 + 1)
        d, step = d0, max(20, min(100, frames // 5 or 1))
        while d < d0 + frames:
            until = min(d + step, d0 + frames)
            try:
                m = page.evaluate(PICTURE_RUN_JS, {'until': until, 'max': (until - d) * 20 + 400, 'dt': 500.0 / rate, 'every': max(1, every)})
            except Exception as e:                       # the comparer refused what picture() gave
                at = str(e).find('WBLONGRUN.picture()')
                if at < 0:
                    raise
                raise ValueError(str(e)[at:].splitlines()[0])
            if m['done'] < until:
                raise RuntimeError('the page made only %d of %d game frames after %d display frames (does the engine run on the page\'s clock?)' % (m['done'] - d0, frames, m['ticks']))
            d = m['done']
            if log:
                log('  picture: %d of %d game frames' % (min(d - d0, frames), frames))
        r = page.evaluate('(p) => globalThis.__wbFidelity.result(p)', bool(pictures))
    finally:
        ctx.close()
    asked = len(range(0, frames, max(1, every)))
    problems = []
    if errs:
        problems.append('the page reported an error: ' + errs[0])
    if not r['frames']:
        problems.append('no frame was compared: picture() gave nothing in %d game frames' % frames)
    else:
        if r['bad']:
            problems.append('%d pixels differ in %d of %d frames (the first: frame %d, the worst: frame %d with %d)' % (r['bad'], r['badFrames'], r['frames'], r['first'], r['worst']['n'], r['worst']['bad']))
        if r['frames'] > 1 and not r['moved']:
            problems.append('the Original\'s picture never changed in %d frames: equal pictures of a game that stands prove nothing (give a --route that moves it)' % r['frames'])
        if r['skipped'] or r['frames'] < asked - 2:
            problems.append('%d of %d frames compared (%d without a picture): the rest is not covered' % (r['frames'], asked, r['skipped']))
    r.update({'fps': rate, 'asked': asked, 'errors': errs[:5], 'problems': problems, 'passed': not problems})
    return r


def format_picture(r):
    out = []
    if r['frames']:
        out.append('  %d frames (game frames %d-%d), %d x %d: %d of %d pixels differ' % (r['frames'], r['n0'], r['n1'], r['w'], r['h'], r['bad'], r['pixels']))
        if r['owned']:
            out.append('  %-14s %12s %10s' % ('layer', 'pixels', 'differ'))
            for la in r['layers']:
                if la['name'] == 'none' and not la['pixels']:
                    continue
                out.append('  %-14s %12d %10d%s' % (la['name'], la['pixels'], la['bad'], '' if la['pixels'] else '   never in the picture: not compared'))
        else:
            out.append('  the page gives no owner map: the difference is not split by layers')
        if r['rows']:
            rows = sorted(r['rows'], key=lambda x: -x[2])[:8]
            out.append('  rows: ' + ', '.join('%d-%d (%d)' % (a, b, n) if b > a else '%d (%d)' % (a, n) for a, b, n in sorted(rows)) + (' ...' if len(r['rows']) > 8 else ''))
    for p in r['problems']:
        out.append('  FAILED: ' + p)
    return '\n'.join(out)


def write_pictures(r, folder):
    """The frame kept by the comparer (the worst one, else the last) as original.png, enhanced.png, diff.png (the
    differing pixels in magenta over the dimmed Original) and layers.png (the owner map); returns the files."""
    from .headless.shot import write_png
    s = r.get('shown')
    if not s:
        return []
    w, h = r['w'], r['h']
    a, b = base64.b64decode(s['original']), base64.b64decode(s['enhanced'])
    rgb = lambda px: bytes(v for i in range(0, w * h * 4, 4) for v in px[i:i + 3])
    diff = bytearray(w * h * 3)
    for i in range(w * h):
        q = i * 4
        diff[i * 3:i * 3 + 3] = (255, 0, 255) if a[q:q + 3] != b[q:q + 3] else bytes(v // 3 for v in a[q:q + 3])
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    files = [write_png(out / 'original.png', w, h, rgb(a)), write_png(out / 'enhanced.png', w, h, rgb(b)), write_png(out / 'diff.png', w, h, bytes(diff))]
    if s.get('owner'):
        own = base64.b64decode(s['owner'])
        files.append(write_png(out / 'layers.png', w, h, bytes(v for o in own for v in LAYER_COLOURS[o % len(LAYER_COLOURS)])))
    return [str(f) for f in files]


def run(url, only=None, schedules=None, seconds=10.0, fps=None, frames=300, every=1, route=None, out=None, init=None, seed=1,
        browser='chromium', log=print, viewport=(1280, 800), skip=0):
    """Both parts against the page (only: 'pace' or 'picture' for one of them; skip: game frames played before each
    measure - a title, a loading; the route's frames count from the start, the skipped ones included):
    ``{'pace': {'runs': [...], 'passed'}, 'picture': {...}, 'passed'}``."""
    from playwright.sync_api import sync_playwright
    sched = webreplay.parse_route(route) if isinstance(route, str) else (route or [])
    names = parse_schedules(schedules) if isinstance(schedules, str) or schedules is None else tuple(schedules)
    res = {'url': url}
    with sync_playwright() as pw:
        br = getattr(pw, browser).launch()
        try:
            if only in (None, 'pace'):
                log('pace: the game\'s frames against the time that passed (%g s a schedule)' % seconds)
                runs = []
                for name in names:
                    r = pace_one(br, url, name, seconds, fps, sched, init, seed, viewport, skip)
                    runs.append(r)
                    log(format_pace(r))
                res['pace'] = {'runs': runs, 'fps': runs[0]['fps'] if runs else fps, 'passed': bool(runs) and all(r['passed'] for r in runs)}
            if only in (None, 'picture'):
                log('picture: the page\'s own drawing at the Original\'s view against the Original (%d game frames)' % frames)
                try:
                    p = picture_run(br, url, frames, every, fps, sched, init, pictures=bool(out), viewport=viewport, skip=skip)
                except ValueError as e:
                    p = {'frames': 0, 'problems': [str(e)], 'passed': False}
                if out and p.get('shown'):
                    p['files'] = write_pictures(p, out)
                p.pop('shown', None)
                log(format_picture(p))
                if p.get('files'):
                    log('  frame %s as pictures: %s' % (p['worst']['n'] if p.get('worst') else p['n1'], ', '.join(p['files'])))
                res['picture'] = p
        finally:
            br.close()
    res['passed'] = all(res[k]['passed'] for k in ('pace', 'picture') if k in res)
    log('fidelity: ' + ('PASSED' if res['passed'] else 'FAILED'))
    return res
