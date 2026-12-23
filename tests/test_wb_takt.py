"""wb-takt.js (the canon's clock, module C): its permits, timeline, pairs, lock and keyboard in Node; the page
side runs in `arek web smooth` over smooth-demo.html."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from arek import web

WEB = Path(web.__file__).parent
node = shutil.which('node')


def js(expr):
    if not node:
        pytest.skip('no node')
    code = "const T = require(%s); const r = (%s); console.log(JSON.stringify(r));" % (json.dumps(str(WEB / 'wb-takt.js')), expr)
    return json.loads(subprocess.run([node, '-e', code], capture_output=True, text=True, check=True).stdout)


def test_lock_and_rate():
    assert js('T.VERSION') == '1.9' and 'wb-takt.js' in web.FILES
    assert js('[60, 100.3, 49.9, 150, 144, 200.5, 0].map((h) => T.lockOf(h, 50))') == [0, 2, 1, 3, 0, 4, 0]
    assert js('T.medianHz(Array(59).fill(16.7))') == 0 and abs(js('T.medianHz(Array(60).fill(16.667))') - 60) < 0.01


def test_permits_timeline_and_pairs():
    r = js("""(() => { const allowed = []; const t = T.create({ allow: (n) => allowed.push(n) }); let done = 0, ts = 1000; const g = [];
        for (let i = 0; i < 6; i++) { const r = t.tick(ts, done, false); g.push(r.granted); while (done < r.granted) { done++; t.stamp(done); } ts += 16.667; }
        const stamps = [t.stamp(done + 1), t.stamp(done + 2)];                       // frames without a permit: the previous + one frame
        const paused = t.tick(ts, done + 2, true).granted;
        return { g, allowed, lastT: t.lastT, stamps, paused, fm: t.fm() }; })()""")
    assert r['g'] == [2, 2, 3, 4, 5, 6] and r['allowed'] == [2, 3, 4, 5, 6] and r['fm'] == 20
    assert r['stamps'][1] - r['stamps'][0] == 20 and r['paused'] == 6
    p = js("""(() => { const t = T.create({}); const L = [{t: 1000}, {t: 1020}, {t: 1040}];
        return [t.pair(L, 1030), t.pair(L, 1050, true), t.pair(L, 1050, false), t.pair(L, 990), t.missing, t.pair([], 5)]; })()""")
    assert p[0] == {'a': {'t': 1020}, 'b': {'t': 1040}, 'f': 0.5}
    assert p[1] == {'a': {'t': 1020}, 'b': {'t': 1040}, 'f': 1.5, 'ext': True}
    assert p[2] == {'a': {'t': 1040}, 'b': None, 'f': 0, 'missing': True} and p[4] == 1
    assert p[3]['a'] == {'t': 1000} and p[3]['b'] is None and p[5] is None


def test_view_lag_adapts_and_lock_changes_it():
    r = js("""(() => { const t = T.create({ latC: 30, latO: 60, latOMax: 120 }); const v0 = t.view(1000, 1000);
        for (const x of [1000, 1080, 1160, 1240]) t.pass(x);                         // passes 80 ms apart: latO climbs 1 ms a frame towards 88 - lead + 8
        const steps = []; for (let i = 0; i < 40; i++) steps.push(t.view(1240 + i * 16, 1240 + i * 16).latO);
        t.hz = 100; t.k = 2; const locked = t.view(5000, 5000);
        return { v0: [v0.latC, v0.latO, v0.tv, v0.tvO], steps: steps.slice(0, 3), last: steps[39], locked: [locked.latC, locked.latO] }; })()""")
    assert r['v0'] == [30, 60, 970, 940] and r['steps'] == [61, 62, 63] and 85 <= r['last'] <= 88
    assert r['locked'] == [18, 88]                                                  # under the lock: a frame (20 ms) less 2, objects >= 2 frames - 2
    s = js("(() => { const t = T.create({}); t.hz = 59.94; t.reset(7); return [t.granted, t.lastT, t.stats().k, t.stats().fm]; })()")
    assert s == [7, 0, 0, 20]
    # 1.1: frames allowed outside the clock (a jump: allow(done + 24)) - reset takes the permit back to done and the next
    # frames get times from the clock again, not now + n frames (Alien Breed II)
    r = js("""(() => { const allowed = []; const t = T.create({ allow: (n) => allowed.push(n) });
        t.allow(30 + 24); t.reset(30); const back = allowed[allowed.length - 1];
        const g = t.tick(5000, 30, false).granted; const t31 = t.stamp(31);
        return [back, g, t31]; })()""")
    assert r[0] == 30 and r[1] == 32 and r[2] == 5000


def test_fixed_latency_by_default_and_the_clock_under_skips_pauses_and_overruns():
    """1.3: latO is fixed (40) unless latOMax is above it; two game frames in one slow display frame get permit times a frame
    apart; a lock switch restarts the clock with the locked interval; after a pause the clock starts from now; when the
    game ran past the permits the clock continues behind it."""
    r = js("""(() => { const t = T.create({}); for (const x of [1000, 1080, 1160, 1240]) t.pass(x); const v = []; for (let i = 0; i < 10; i++) v.push(t.view(1240 + i * 16, 1240 + i * 16).latO);
        return [t.LATO, t.latOMax, v[0], v[9]]; })()""")
    assert r == [40, 40, 40, 40]
    r = js("""(() => { const t = T.create({}); let done = 0; const g = t.tick(1000, 0, false).granted; const s = []; while (done < g) { done++; s.push(t.stamp(done)); }
        const slow = t.tick(1000 + 50, done, false).granted; const s2 = []; while (done < slow) { done++; s2.push(t.stamp(done)); }
        return [g, s, slow, s2]; })()""")
    assert r[0] == 2 and r[1] == [1000, 1020] and r[2] == 4 and r[3] == [1040, 1060]              # 50 ms later: two frames, a frame apart on the grid
    r = js("""(() => { const t = T.create({}); let ts = 1000; for (let i = 0; i < 90; i++) { t.tick(ts, 0, true); ts += 10; } const a = [t.hz, t.k, t.fm(), t.clock];
        for (let i = 0; i < 150; i++) { t.tick(ts, 0, true); ts += 16.667; } return [a, [Math.round(t.hz), t.k, t.fm()]]; })()""")
    assert r[0] == [100, 2, 20, 0] and r[1] == [60, 0, 20]                                         # 100 Hz: locked k = 2, the clock restarted; 60 Hz: unlocked
    r = js("""(() => { const t = T.create({}); let done = 0; const g = t.tick(1000, 0, false).granted; while (done < g) { done++; t.stamp(done); }
        t.tick(1016, done, true); const g2 = t.tick(5000, done, false).granted; const s3 = t.stamp(done + 1); return [g, g2, s3]; })()""")
    assert r == [2, 4, 5000]                                                                       # after the pause the next frame's time is now, not the old timeline
    r = js("""(() => { const t = T.create({ ahead: 2 }); let done = 0; const g = t.tick(1000, 0, false).granted; while (done < g) { done++; t.stamp(done); }
        const free = [t.stamp(3), t.stamp(4), t.stamp(5)]; done = 5;                           // three frames made without a permit (the sound's reserve)
        const g2 = t.tick(1016, done, false).granted; const s6 = t.stamp(6); return [free, g2, s6, t.clock]; })()""")
    assert r[0] == [1040, 1060, 1080] and r[1] == 5 and r[2] == 1100 and r[3] == 1100            # the game is ahead of the display: no new permit yet, the clock continues behind it (frame 6 at 1100)
    r = js("""(() => { const t = T.create({}); const g = t.tick(1000, 0, false).granted; const a = [t.timeOf(1), t.timeOf(2), t.timeOf(3), t.lastT]; t.stamp(1); return [g, a, t.timeOf(1), t.lastT]; })()""")
    assert r == [2, [1000, 1020, None, 0], 1000, 1000]                                            # 1.3.1: timeOf reads the permit's time without moving the timeline
    r = js("""(() => { const out = []; for (const h of ['display', 'game', 12]) { const t = T.create({ horizon: h }); t.hz = 144; out.push([t.tick(1000, 0, false).granted, +t.horizonMs().toFixed(2)]); }
        const u = T.create({}); out.push([u.tick(1000, 0, false).granted, u.horizonMs()]); return out; })()""")
    assert r == [[1, 8.94], [2, 20], [1, 12], [2, 20]]                                          # 1.4 (G57): at 144 Hz a frame is granted a display frame + 2 ms ahead, not a game frame; unmeasured display = a game frame


def test_keyboard_changes_bits_at_the_event():
    r = js("""(() => { const H = {}; const target = { addEventListener: (k, f) => { H[k] = f; }, removeEventListener: () => {} };
        const seen = []; const kb = T.keyboard(target, { ArrowRight: 1, ArrowLeft: 2 }, (b) => seen.push(b));
        const ev = (code) => ({ code, preventDefault() {} });
        H.keydown(ev('ArrowRight')); H.keydown(ev('ArrowRight')); H.keydown(ev('ArrowLeft')); H.keyup(ev('ArrowRight')); H.keydown(ev('KeyX')); H.blur();
        return [seen, kb.bits()]; })()""")
    assert r == [[1, 3, 2, 0], 0]


def test_pass_ignores_an_older_record():
    """1.2 (Alien Breed II): an older pass after a newer one is not taken; a big step back restarts the axis."""
    r = js("""(() => { const t = T.create({}); const a = [t.pass(1000), t.pass(1080), t.pass(1060), t.pass(1160)];
        const lens = t.lens.slice(); const b = t.pass(100); return [a, lens, b, t.lens.length, t.lastPass]; })()""")
    assert r == [[True, True, False, True], [80, 80], True, 0, 100]


def test_turbo_runs_without_the_clock_and_hands_back_to_it():
    """wb-takt 1.8 (kit 1.18.0, fast loading): tick(ts, done, paused, turbo) grants `turbo` frames beyond what is done
    in every display frame, whatever the clock says; the first tick without it starts the clock anew - the permits go
    back to what is done (allow(done)), then one game frame per 20 ms again."""
    r = js("""(() => { const allowed = []; const t = T.create({ allow: (n) => allowed.push(n) }); let done = 0, ts = 1000; const out = [];
        for (let i = 0; i < 3; i++) { const r = t.tick(ts, done, false); while (done < r.granted) { done++; t.stamp(done); } ts += 16.667; }
        const before = done;
        for (let i = 0; i < 4; i++) { const r = t.tick(ts, done, false, 12); out.push([r.granted - done, !!r.turbo]); done += 7; ts += 16.667; }   // the engine made 7 of the 12
        const a0 = allowed.length;
        const first = t.tick(ts, done, false, 0); const g1 = first.granted - done, back = allowed[a0];
        for (let k = 0; k < 2; k++) { while (done < t.granted) { done++; t.stamp(done); } ts += 16.667; t.tick(ts, done, false); }
        const paused = t.tick(ts, done, true, 12);
        return { before, out, g1, back, turboAfter: !!first.turbo, lead: t.granted - done, pausedTurbo: !!paused.turbo, done }; })()""")
    assert r['before'] == 3 and r['out'] == [[12, True]] * 4            # 12 beyond what is done, each display frame
    assert r['back'] == 3 + 4 * 7 and not r['turboAfter']               # allow(done): the permits the game did not use are taken back
    assert 1 <= r['g1'] <= 2 and 0 <= r['lead'] <= 2                    # ... and the clock grants a frame or two again
    assert not r['pausedTurbo']                                         # a pause wins


# wb-takt 1.9: the marks of a browser - display frames 1000 / hz apart, every mark its frame's time + a deviation (sd, ms; as
# good as normal), rounded (round, ms), with dropped frames (drop: the share of frames after which 1-2 are missing) and stalls
# (stall ms every 400 frames). run(): the times display() gives for them - how uneven their steps are against the display's.
MARKS = """const marks = (hz, n, o) => { o = o || {}; let seed = o.seed || 7; const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
    const gauss = () => { let s = -6; for (let i = 0; i < 12; i++) s += rnd(); return s; }; const P = 1000 / hz, out = []; let t = o.t0 || 1000;
    for (let i = 0; i < n; i++) { let k = 1; if (o.drop && rnd() < o.drop) k = 2 + Math.floor(rnd() * 2); if (o.stall && i % 400 === 399) k = Math.round(o.stall / P); t += k * P;
        let m = t + (o.sd ? gauss() * o.sd : 0); if (o.round) m = Math.round(m / o.round) * o.round; out.push([m, t, k]); }
    return out; };
const p99 = (a) => a.slice().sort((x, y) => x - y)[Math.floor(0.99 * a.length)];
const run = (hz, o, t) => { t = t || T.create({ display: 'even' }); const M = marks(hz, 3000, o), P = 1000 / hz; let prev = null, back = 0, far = 0, exact = 0; const un = [], raw = [], off = [];
    M.forEach(([m, tr, k], i) => { const e = t.display(m); if (prev) { if (e <= prev[0]) back++; if (Math.abs(e - m) > Math.min(4, 0.4 * P) + 1e-9) far++;
        if (i > 400) { un.push(Math.abs(e - prev[0] - k * P)); raw.push(Math.abs(m - prev[1] - k * P)); off.push(e - tr); } } if (e === m) exact++; prev = [e, m]; });
    return { even: p99(un), marks: p99(raw), off: off.reduce((a, b) => a + b, 0) / off.length, back, far, exact, st: t.stats().even }; };
"""


def test_the_displays_rhythm_from_marks_that_jitter():
    """wb-takt 1.9 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G26): display(ts) follows the rhythm of the marks, not
    each mark. Marks 0.48 ms off their frames' times (Chrome in a window on a Mac) are 1.6 ms off an even step in 1 of
    100 frames; the times display() gives are within 0.1 ms of it at every refresh rate, never go back, are never
    further from the mark than the limit, and are not early or late on average. Dropped frames and stalls of 150 ms do
    not unlock it; marks rounded to 1 ms (WebKit) come out 0.02 ms even."""
    r = js("(() => { %s return [50, 60, 75, 120, 144].map((hz) => run(hz, { sd: 0.48 })); })()" % MARKS)
    for hz, q in zip([50, 60, 75, 120, 144], r):
        assert q['marks'] > 1.5 and q['even'] < 0.1 and q['back'] == 0 and q['far'] == 0 and abs(q['off']) < 0.1, (hz, q)
        assert abs(q['st'][0] - 1000 / hz) < 0.01 and q['st'][1] == 0, (hz, q)        # the period, no mark taken as it is
    d, s, w, w2 = js("(() => { %s return [run(60, { sd: 0.48, drop: 0.02 }), run(60, { sd: 0.48, stall: 150 }), run(60, { round: 1 }), run(120, { round: 1 })]; })()" % MARKS)
    for q in (d, s):
        assert q['marks'] > 1.5 and q['even'] < 0.1 and q['back'] == 0 and q['far'] == 0 and q['st'][1] == 0, q
    for q in (w, w2):
        assert q['marks'] > 0.6 and q['even'] < 0.03 and q['back'] == 0 and q['st'][1] == 0, q


def test_exact_marks_are_the_time_and_the_default_is_the_mark():
    """Marks that are exactly even (a headless browser, wb-pagesim) come back as they are, to the bit - a page that turns
    the option on is measured there as before. Without the option view() is the mark less the latency, as in 1.8, and
    stats().even is null; with it view() gives display()'s time, also as `ts`."""
    r = js("(() => { %s return [run(60, {}), run(59.94, {}), run(144, {})]; })()" % MARKS)
    assert [q['exact'] for q in r] == [3000] * 3 and all(q['even'] < 1e-9 and q['st'][1] == 0 for q in r)
    v = js("""(() => { %s const a = T.create({ latC: 40, latO: 66 }), b = T.create({ latC: 40, latO: 66, display: 'even' }), M = marks(60, 400, { sd: 0.48 });
        let same = 0, mine = 0, evened = 0; const st = [a.stats().even, null];
        for (const [m] of M) { const va = a.view(m), vb = b.view(m), e = b.display(m);
            if (va.tv === m - 40 && va.tvO === m - 66 && va.ts === m) same++; if (vb.ts === e && vb.tv === e - 40 && vb.tvO === e - 66) mine++; if (e !== m) evened++; }
        st[1] = b.stats().even; return { same, mine, evened, st }; })()""" % MARKS)
    assert v['same'] == 400 and v['mine'] == 400 and v['evened'] > 300 and v['st'][0] is None and abs(v['st'][1][0] - 16.667) < 0.01


def test_marks_without_the_rhythm_are_taken_as_they_are():
    """A display of another rate (the window moved to a 120 Hz one): the marks are further than the limit from the old
    rhythm, they are taken as they are, and after nine of them the period is measured anew - a second later the times
    are on the new rhythm. A pause (no frame for seconds) starts from the mark with the period kept. The time never
    goes back and is never further than min(4 ms, 0.4 period) from the mark."""
    r = js("""(() => { %s const t = T.create({ display: 'even' }); const a = run(60, { sd: 0.3 }, t), p60 = t.stats().even[0];
        const M = marks(120, 600, { sd: 0.3, t0: 1000 + 3001 * 1000 / 60 + 4.2, seed: 3 }); let prev = -1, back = 0, far = 0; const un = [];
        M.forEach(([m, tr, k], i) => { const e = t.display(m); if (e <= prev) back++; if (Math.abs(e - m) > 0.4 * 1000 / 120 + 1e-9) far++; if (i > 200) un.push(Math.abs(e - prev - 1000 / 120)); prev = e; });
        const st = t.stats().even, m0 = M[M.length - 1][0] + 5000.3, e0 = t.display(m0), e1 = t.display(m0 + 1000 / 120), e2 = t.display(m0 + 2000 / 120);
        return { a, p60, st, back, far, un: p99(un), pause: [e0 - m0, e1 - e0, e2 - e1], after: t.stats().even }; })()""" % MARKS)
    assert abs(r['p60'] - 16.667) < 0.01 and abs(r['st'][0] - 8.333) < 0.01 and 1 <= r['st'][1] <= 12, r    # a few marks off the old rhythm, taken as they are
    assert r['back'] == 0 and r['far'] == 0 and r['un'] < 0.1
    assert r['pause'][0] == 0 and abs(r['pause'][1] - 8.333) < 0.01 and abs(r['pause'][2] - 8.333) < 0.01 and r['after'] == r['st']


def test_the_rhythm_goes_on_in_tick_and_a_frozen_time_holds():
    """tick() moves the rhythm on while the page composes nothing (the original's picture, a menu), so the first view()
    is on it. A paused page composes the time it froze every display frame while tick() goes on: one of the last four
    marks keeps giving the time it gave, so the picture does not shift by the mark's deviation when the game is paused;
    any other older time comes back as it is, and the same mark twice in a frame gives one time."""
    r = js("""(() => { %s const M = marks(60, 600, { sd: 0.48 }), out = { held: [], other: [], twice: 0 };
        const t = T.create({ display: 'even', latC: 40 }); for (let i = 0; i < 300; i++) t.tick(M[i][0], 0, false);   // nothing drawn for 5 s
        const v = t.view(M[300][0]); out.first = [v.ts - M[300][1], v.ts - M[300][0], v.tv - (v.ts - 40)];
        for (const lag of [0, 1, 3, 4, 200]) { const u = T.create({ display: 'even' }), got = [];
            for (let i = 0; i < 400; i++) { u.tick(M[i][0], 0, false); const a = u.view(M[i][0]), b = u.view(M[i][0]); got.push(a.ts); if (a.ts !== b.ts) out.twice++; }
            const fm = M[399 - lag][0], fe = got[399 - lag]; let moved = 0, raw = 0;
            for (let i = 400; i < 500; i++) { u.tick(M[i][0], 0, true); const w = u.view(fm).ts; if (w !== fe) moved++; if (w === fm) raw++; }
            (lag < 4 ? out.held : out.other).push([moved, raw, fe !== fm]); }
        return out; })()""" % MARKS)
    assert abs(r['first'][0]) < 0.3 and r['first'][1] != 0 and r['first'][2] == 0          # on the rhythm (the marks: 0.48 ms off), not on its own mark
    assert r['held'] == [[0, 0, True]] * 3 and r['twice'] == 0                             # the last marks: the time they gave, for good
    assert r['other'] == [[100, 100, True]] * 2                                            # an older time: as it is


def test_a_display_without_a_steady_rate_keeps_its_marks():
    """A variable-rate display: its marks are the truth and there is no rhythm to follow. The rate walks between 48 and 144 Hz
    (the schedule vrr of arek web fidelity): the times are the marks but for the few frames until a period taken by chance is
    given up - a rhythm held there made 1 step in 20 wrong by 3 ms. After it the display settles at 60 Hz and the rhythm
    is back within two seconds."""
    from arek import webfidelity
    for sd in (0.0, 0.48):
        r = js("""(() => { %s const iv = %s, sd = %s, n = marks(60, iv.length + 600, { sd: 1 }).map(([m, t]) => (m - t) * sd); let tr = 1000, prev = null, same = 0, back = 0; const t = T.create({ display: 'even' }), bad = [];
            iv.forEach((d, i) => { tr += d; const m = tr + n[i], e = t.display(m); if (e === m) same++; if (prev) { if (e < prev[0]) back++; bad.push(Math.abs((e - prev[0]) - (m - prev[1]))); } prev = [e, m]; });
            const un = []; for (let i = 0; i < 600; i++) { tr += 1000 / 60; const e = t.display(tr + n[iv.length + i]); if (i > 200) un.push(Math.abs(e - prev[0] - 1000 / 60)); prev = [e]; }
            return { n: iv.length, same, back, bad: bad.sort((a, b) => a - b)[Math.floor(0.95 * bad.length)], un: p99(un), st: t.stats().even }; })()""" % (MARKS, json.dumps(webfidelity.schedule('vrr', 40, seed=3)), sd))
        assert r['same'] > 0.9 * r['n'] and r['bad'] < 0.05 and r['back'] == 0, (sd, r)    # 95 of 100 steps are the marks' own
        assert r['un'] < 0.12 and abs(r['st'][0] - 16.667) < 0.02, (sd, r)
