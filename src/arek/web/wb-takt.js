// wb-takt.js 1.9 - the clock of a rebuild's page (amiga-re-kit, docs/WB-PLYNULOST.md, module C). Extracted from
// the Alien Breed II page (tools/web/main.js: PACE, pump, loopIn) and Superfrog's (web/main.js, web/worker.js):
//   - the game's clock comes from requestAnimationFrame: frames of the game are allowed up to "now + the horizon", at
//     most `ahead` beyond what the engine has done; the horizon (1.4, Alien Breed II G57) is one DISPLAY frame + 2 ms
//     by default ('display': the game computes a frame in the last display frame before its time and reads the freshest
//     input - at 144 Hz 10 ms fresher than one game frame), 'game' = one game frame (the 1.0-1.3 behaviour, also before
//     the display's rate is measured), or a number of ms; on a display of k x 50 Hz (within 0.6 Hz) exactly one game
//     frame per k display frames (the lock), otherwise the game's own 50 Hz with interpolation between frames;
//   - the timeline: every game frame gets a time (the permit's nominal time); a frame made without a permit (a busy
//     scene makes several in one run, a thread runs ahead for the sound) gets the previous time + one frame and the
//     clock continues behind it (the old time from a ring was Alien Breed II's stutter);
//   - the picture is drawn behind the game: the camera and the sprites by latC (30 ms; 20 with an engine in a thread),
//     the objects by latO (40 ms; 1.3: fixed - the games run fixed 40-48 ms; set latOMax above latO for the adaptive
//     latency up to latOMax after the lengths of the drawing passes) so the next frame / pass for the interpolation is
//     there; without it the pair's fraction runs past 1 from the previous pair (extrapolation; wb-scene 1.7
//     extrapolateObjects lets the objects run one pass past the last one, so a fixed latO suffices);
//   - the keys reach the game at the event, not at the next display frame (keyboard()).
// The page owns the engine: it gives allow(n) (let the game run to frame n) and reads the frames it made; the module
// gives the permits, the times and the pairs for the interpolation. No game data.
//   const takt = WBTAKT.create({ fps: 50, ahead: 2, latC: 30, latO: 40, lock: 'auto', allow: (n) => engine.allow(n) });
//   rAF loop: takt.tick(ts, engine.done(), paused); for every new frame n: f.t = takt.stamp(n); takt.pass(t) when a
//   drawing pass completes; const { tv, tvO } = takt.view(ts); const p = takt.pair(frames, tv); camera = lerp(p.a, p.b, p.f)
//   takt.stats() -> { hz, k, fm, granted, ahead, missing, latC, latO, late } for the page's WBLONGRUN hooks.
//   takt.timeOf(n) -> the permit's time of frame n, or null when n was not granted (1.3.1, Superfrog KIT-GAPS 51: an
//   engine in a worker stamps its scene packet inside allow(g), before the page calls stamp(n)); no side effect.
// 1.7 (kit 1.0.78, SWIV): stats().late = [median, max] ms, how long after its time a frame reached stamp() (the last 256):
//   what the objects' latency must cover (WB-PLYNULOST.md 2.16) - an engine thread in a browser computes a frame 3x
//   slower than in Node (SWIV: 14-16 ms against 4-6) and its record comes 20-40 ms after the clock's expectation;
//   create({ now }) gives the clock's time source (default performance.now; the page loop simulator wb-pagesim passes its own).
// 1.8 (kit 1.18.0, fast loading): takt.tick(ts, done, paused, turbo) - turbo > 0 lets the game run that many frames
//   beyond `done` every display frame, without the clock (the page asks while the engine says it loads:
//   engine_loading() & ~1); the result has turbo: true and the page shows the newest frame only (or its own "loading").
//   The first tick without turbo starts the clock anew as reset(done) does - the page starts its scene anew too.
// 1.9 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G26): create({ display: 'even' }) - the picture's time on the display's
//   own rhythm. A browser's requestAnimationFrame mark is an estimate of the frame's time: Chrome in a window on a Mac gives
//   marks 15.7-17.7 ms apart (deviation 0.48 ms) while the frames reach the display 16.667 ms apart (0.001 ms), Safari
//   rounds its marks to 1 ms. A picture composed at "mark - latC" then moves 1.57-1.77 px a frame where the game moves 1.67.
//   takt.display(ts) follows the marks' rhythm instead of each mark: the period is the mean of 60 intervals (those within
//   20 % of their median), then every mark moves the time by whole periods, 5 % of what the mark says otherwise, and the
//   period by 0.0006 of it. A mark further than min(4 ms, 0.4 period) from the rhythm is taken as it is (another display,
//   a stall the rhythm did not survive), nine such start the measuring anew; the time never goes back, is never further
//   than that limit from the mark, and an exact mark gives the mark itself. A display without a steady rate (variable
//   refresh) has no rhythm to follow and its marks are the truth: no period is taken while the two halves of the 60
//   intervals differ by over 0.15 ms, and a running mean of the intervals over 0.3 ms off the period gives the period up -
//   until it is measured the time is the mark. view(ts) takes its times from it (and returns it as `ts`); tick() grants by
//   the mark as before. Without the option (the default) nothing changes.
//   stats().even = [the period in ms (0 while it is measured), marks taken as they are], null without the option.
'use strict';
const WBTAKT = (() => {
    const VERSION = '1.9';
    const nowMs = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());
    /** The display's rate from the last intervals: the median (Hz), 0 before 60 samples. */
    function medianHz(dts) {
        if (dts.length < 60) return 0;
        const s = [...dts].sort((a, b) => a - b);
        return 1000 / s[s.length >> 1];
    }
    /** The lock: k display frames per game frame when the display is k x fps within 0.6 Hz (k = 1..4), else 0. */
    function lockOf(hz, fps) {
        if (!hz) return 0;
        for (let j = 1; j <= 4; j++) if (Math.abs(hz / j - fps) < 0.6) return j;
        return 0;
    }
    class Takt {
        constructor(o) {
            o = o || {};
            this.fps = o.fps || 50; this.ahead = o.ahead || 2; this.LATC = o.latC != null ? o.latC : 30;
            this.LATO = o.latO != null ? o.latO : 40; this.latOMax = o.latOMax != null ? Math.max(o.latOMax, this.LATO) : this.LATO; this.lock = o.lock || 'auto';   // 1.3: fixed unless latOMax > latO
            this.allow = o.allow || (() => {}); this.extrap = !!o.extrapolate; this.horizon = o.horizon != null ? o.horizon : 'display';
            this.dts = []; this.last = 0; this.cnt = 0; this.hz = 0; this.k = 0;
            this.clock = 0; this.granted = 0; this.tg = new Float64Array(256); this.tgN = new Int32Array(256).fill(-1); this.lastT = 0;
            this.latO = this.LATO; this.lens = []; this.lastPass = -1; this.missing = 0; this.granting = 0;
            this.now = typeof o.now === 'function' ? o.now : nowMs; this.lateR = new Float64Array(256); this.lateN = 0;   // 1.7
            this.turbo = false;                                                        // 1.8
            this.even = o.display === 'even'; this.dg = { t: 0, P: 0, last: 0, dts: [], miss: 0, taken: 0, dr: 0, rm: new Float64Array(4), rt: new Float64Array(4), rn: 0, hm: -1, ht: 0 };   // 1.9
        }
        /** 1.9: the display's time of the frame whose mark is ts, on the display's own rhythm (see the header). The
         *  same mark again gives the same time. A mark older than the newest one is no new frame: one of the last four
         *  marks gives what it gave and goes on giving it (a paused page composes its frozen time every frame), any
         *  other time comes back as it is. */
        display(ts) {
            const g = this.dg;
            if (ts === g.last) return g.t;
            if (ts < g.last) {
                if (ts !== g.hm) { g.hm = ts; g.ht = ts; for (let i = 0; i < 4; i++) if (g.rm[i] === ts) g.ht = g.rt[i]; }
                return g.ht;
            }
            const d = g.last ? ts - g.last : 0;
            g.rm[g.rn & 3] = g.last; g.rt[g.rn++ & 3] = g.t; g.last = ts;
            if (!(d > 3 && d < 1000)) { g.t = Math.max(g.t, ts); return g.t; }         // the first mark, a pause: from the mark
            if (!g.P) {                                                                // the period: the mean of 60 intervals near their median
                g.t = Math.max(g.t, ts); if (d < 100) g.dts.push(d); if (g.dts.length < 60) return g.t;
                const m = g.dts.slice().sort((a, b) => a - b)[30], near = (x) => Math.abs(x - m) < 0.2 * m;
                const mean = (a) => { const ok = a.filter(near); return ok.length ? ok.reduce((x, y) => x + y, 0) / ok.length : 0; };
                const older = g.dts.slice(0, 30), newer = g.dts.slice(30);
                if (Math.abs(mean(older) - mean(newer)) > 0.15) { g.dts = newer; return g.t; }   // no steady rate (a variable-rate display): the marks
                g.P = mean(g.dts); g.dts = []; g.miss = 0; g.dr = 0; return g.t;
            }
            // the intervals' running mean against the period: a mark's own deviation cancels out in the next interval, a
            // display whose rate changes does not - its marks are the truth, the rhythm is not
            g.dr += (Math.max(-2, Math.min(2, d - Math.max(1, Math.round(d / g.P)) * g.P)) - g.dr) / 16;
            if (Math.abs(g.dr) > 0.3) { g.P = 0; g.taken++; g.t = Math.max(g.t, ts); return g.t; }
            const k = Math.max(1, Math.round((ts - g.t) / g.P)), e = ts - (g.t + k * g.P);
            if (Math.abs(e) > Math.min(4, 0.4 * g.P)) { g.t = Math.max(g.t, ts); g.taken++; if (++g.miss > 8) g.P = 0; return g.t; }
            g.miss = Math.max(0, g.miss - 0.05); g.P += 0.0006 * e; g.t += k * g.P + 0.05 * e;
            if (Math.abs(g.t - ts) < 1e-6) g.t = ts;                                   // an exact mark is the time itself
            return g.t;
        }
        /** The display's interval (ms) of one game frame: locked k / hz, else 1000 / fps. */
        fm() { return this.k ? 1000 * this.k / this.hz : 1000 / this.fps; }
        /** How far ahead of now a frame is granted (1.4): a display frame + 2 ms, a game frame, or the given ms. */
        horizonMs() { const h = this.horizon; return typeof h === 'number' ? h : h === 'game' || !this.hz ? this.fm() : 1000 / this.hz + 2; }
        /** Every display frame: measure the display, then (unless paused) grant frames up to now + the horizon.
         *  turbo (1.8): frames to grant beyond `done` now, whatever the clock says (loading); 0 / none = the clock. */
        tick(ts, done, paused, turbo) {
            if (this.even) this.display(ts);                                           // 1.9: the rhythm goes on while nothing is drawn
            if (this.last) { const d = ts - this.last; if (d > 3 && d < 45) { this.dts.push(d); if (this.dts.length > 120) this.dts.shift(); } }
            this.last = ts; this.cnt++;
            if (this.dts.length >= 60 && this.cnt % 30 === 0) {
                this.hz = medianHz(this.dts);
                const k = this.lock === 'off' ? 0 : this.lock === 'on' ? 1 : lockOf(this.hz, this.fps);
                if (k !== this.k) { this.k = k; this.clock = 0; }
            }
            const FM = this.fm();
            if (paused) { this.clock = 0; return { granted: this.granted, fm: FM, k: this.k }; }
            if (turbo > 0) {                                                           // 1.8: no clock - as far as the engine gets
                const g = done + Math.floor(turbo);
                this.turbo = true; this.clock = 0;
                if (g > this.granted) { this.granted = g; this.granting++; this.allow(g); }
                return { granted: this.granted, fm: FM, k: this.k, turbo: true };
            }
            if (this.turbo) { this.turbo = false; this.reset(done); }                  // the clock anew, the permits back to what is done
            if (!this.clock || ts - this.clock > 5 * FM) this.clock = ts;              // start, after a pause, a slow machine: from now
            let g = Math.max(this.granted, done);
            if (done > this.granted && this.lastT + FM > this.clock) this.clock = this.lastT + FM;   // the game ran past the permits: continue behind it
            const H = this.horizonMs();
            while (this.clock <= ts + H) {
                if (g < done + this.ahead) { g++; this.tg[g & 255] = this.clock; this.tgN[g & 255] = g; }
                this.clock += FM;
            }
            if (g > this.granted) { this.granted = g; this.granting++; this.allow(g); }
            return { granted: this.granted, fm: FM, k: this.k };
        }
        /** The permit's time of frame n, or null when it has none (a read without side effects, 1.3.1). */
        timeOf(n) { const ix = n & 255; return this.tgN[ix] === n ? this.tg[ix] : null; }
        /** The time (ms) of game frame n as the page takes it from the engine: its permit's time, or the previous
         *  frame's + one frame when it was made without a permit; never earlier than the previous. */
        stamp(n) {
            const ix = n & 255;
            const w = this.now();
            let t = this.tgN[ix] === n ? this.tg[ix] : (this.lastT ? this.lastT + this.fm() : w);
            if (this.lastT && t < this.lastT + 1) t = this.lastT + 1;
            this.lastT = t;
            this.lateR[this.lateN++ & 255] = w - t;                                    // 1.7: how late the frame came
            return t;
        }
        /** A drawing pass of the objects completed at time t (ms, the frame's time): its length feeds latO. 1.2 (Alien Breed
         *  II): a record of an older pass after a newer one (once in ~1500 frames in a browser) is not taken - a small
         *  step back is ignored (returns false), a big one (over 1 s: a new level, a restart) starts the axis anew. */
        pass(t) {
            if (this.lastPass >= 0 && t <= this.lastPass) {
                if (this.lastPass - t < 1000) return false;
                this.lens = []; this.lastPass = -1;
            }
            if (this.lastPass >= 0) { this.lens.push(t - this.lastPass); if (this.lens.length > 16) this.lens.shift(); }
            this.lastPass = t;
            return true;
        }
        /** The display times of this frame: the camera / sprites tv = ts - latC, the objects tvO = ts - latO (adaptive:
         *  the longest of the last 16 passes - the game's lead + 8 ms, within latO..latOMax, up 1 ms / down 0.1 ms per
         *  display frame; fixed when the engine extrapolates); under the lock the camera is one frame less 2 ms behind.
         *  1.9: with display: 'even' they are taken from display(ts), which is returned as `ts` (else the mark itself). */
        view(ts, newest) {
            const FM = this.fm();
            if (!this.extrap && this.lens.length && this.latOMax > this.LATO) {
                const nw = newest != null ? newest : (this.lastT || ts);
                const target = Math.min(this.latOMax, Math.max(this.LATO, Math.max(...this.lens) - (nw - ts) + 8)), d = target - this.latO;
                this.latO += d > 0 ? Math.min(1, d) : Math.max(-0.1, d);
            } else this.latO = this.LATO;
            const latC = this.k ? FM - 2 : this.LATC, latO = this.k ? Math.max(this.latO, 2 * FM - 2) : this.latO;
            const te = this.even ? this.display(ts) : ts;
            return { tv: te - latC, tvO: te - latO, latC, latO, ts: te };
        }
        /** The pair around time t in `list` (objects with .t ascending): { a, b, f } with f in 0..1; without the next
         *  one, extrapolate from the previous pair (f up to 2, ext: true) when allowed, else the last one alone
         *  (f 0, missing: true - counted). */
        pair(list, t, extrapolate) {
            let i = -1;
            for (let j = list.length - 1; j >= 0; j--) if (list[j].t <= t) { i = j; break; }
            if (i < 0) return list.length ? { a: list[0], b: null, f: 0, missing: false } : null;
            const a = list[i], b = list[i + 1] || null;
            if (b && b.t > a.t) return { a, b, f: Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t))) };
            const p = list[i - 1];
            if ((extrapolate != null ? extrapolate : this.extrap) && p && a.t > p.t)
                return { a: p, b: a, f: 1 + Math.min(1, Math.max(0, (t - a.t) / (a.t - p.t))), ext: true };
            this.missing++;
            return { a, b: null, f: 0, missing: true };
        }
        /** A restart, a jump or the end of frames the page allowed outside the clock (a jump to a level: allow(done + 24)):
         *  the timeline from zero and the permit taken back to `done` (allow(done)), so frames computed beyond it do not
         *  get times now + n frames and keep the timeline ahead for good (Alien Breed II: 140-172 ms of lead, the keys
         *  that much later). The page skips the frames it has not shown (its read position = done). */
        reset(done) {
            done = done || 0;
            this.clock = 0; this.granted = done; this.lastT = 0; this.tgN.fill(-1); this.lens = []; this.lastPass = -1; this.latO = this.LATO; this.missing = 0; this.lateN = 0;
            this.allow(done);
        }
        /** 1.7: [median, max] ms of how long after its time a frame reached stamp(), over the last 256; null before one. */
        late() {
            const k = Math.min(this.lateN, 256); if (!k) return null;
            const s = Array.from(this.lateR.subarray(0, k)).sort((a, b) => a - b);
            return [+s[k >> 1].toFixed(1), +s[k - 1].toFixed(1)];
        }
        stats() {
            return { version: VERSION, hz: this.hz ? +this.hz.toFixed(2) : 0, k: this.k, fm: +this.fm().toFixed(3), granted: this.granted,
                     ahead: this.lastT ? this.lastT - this.now() : 0, missing: this.missing, latC: this.k ? this.fm() - 2 : this.LATC, latO: this.latO, late: this.late(),
                     even: this.even ? [+this.dg.P.toFixed(4), this.dg.taken] : null };
        }
    }
    /** The keys as bits, changed at the event: map = { KeyCode: bit }; onchange(bits) runs at once (the game takes
     *  them in its next frame, not the next display frame). Returns { bits(), release(), dispose() }.
     *  1.5: no key stays down behind the page's back - a key pressed with Cmd / Ctrl / Alt is the browser's (it is neither
     *  taken nor prevented: Cmd+R reloads), and every key is released when Meta goes up (macOS sends no keyup for a key
     *  let go while Cmd is held), when the window loses the focus (blur does not bubble: the window is listened to as
     *  well as the target) and when the page is hidden.
     *  1.6 (kit 1.0.66): a modifier the map itself names is the game's key (ControlLeft = fire in SWIV, Xenon 2 and
     *  Turrican II): its own keydown carries its flag and was dropped as the browser's, so that key never went down;
     *  and the keys pressed while it is held (the arrows under fire) are the game's too. */
    function keyboard(target, map, onchange) {
        let bits = 0;
        const own = { ctrl: !!(map.ControlLeft || map.ControlRight), alt: !!(map.AltLeft || map.AltRight), meta: !!(map.MetaLeft || map.MetaRight) };
        const browsers = (e) => (e.metaKey && !own.meta) || (e.ctrlKey && !own.ctrl) || (e.altKey && !own.alt);
        const release = () => { if (bits) { bits = 0; if (onchange) onchange(0); } };
        const down = (e) => { const b = map[e.code]; if (!b || browsers(e)) return; if (!(bits & b)) { bits |= b; if (onchange) onchange(bits); } e.preventDefault(); };
        const up = (e) => { if (e.key === 'Meta' || e.code === 'MetaLeft' || e.code === 'MetaRight') { release(); return; }
            const b = map[e.code]; if (!b) return; if (bits & b) { bits &= ~b; if (onchange) onchange(bits); } };
        const hidden = () => { if (typeof document !== 'undefined' && document.hidden) release(); };
        const win = typeof window !== 'undefined' && window !== target && window.addEventListener ? window : null;
        const doc = typeof document !== 'undefined' && document.addEventListener ? document : null;
        target.addEventListener('keydown', down); target.addEventListener('keyup', up); target.addEventListener('blur', release);
        if (win) win.addEventListener('blur', release);
        if (doc) doc.addEventListener('visibilitychange', hidden);
        return { bits: () => bits, release, dispose() { target.removeEventListener('keydown', down); target.removeEventListener('keyup', up); target.removeEventListener('blur', release);
            if (win) win.removeEventListener('blur', release); if (doc) doc.removeEventListener('visibilitychange', hidden); } };
    }
    /** 1.5: the page's life - onHide() when the tab is hidden (rAF stops there while the sound and an engine thread go
     *  on: pause the game, suspend the AudioContext), onShow(hiddenMs) when it is back (reset the clock: takt.reset(done),
     *  scene.reset(), flush the sound). Returns { hidden(), dispose() }. */
    function lifecycle(handlers) {
        handlers = handlers || {};
        const doc = typeof document !== 'undefined' ? document : null;
        let since = doc && doc.hidden ? nowMs() : 0;
        const change = () => {
            if (doc.hidden) { if (!since) { since = nowMs(); if (handlers.onHide) handlers.onHide(); } }
            else if (since) { const ms = nowMs() - since; since = 0; if (handlers.onShow) handlers.onShow(ms); }
        };
        if (doc && doc.addEventListener) doc.addEventListener('visibilitychange', change);
        return { hidden: () => !!since, dispose() { if (doc && doc.removeEventListener) doc.removeEventListener('visibilitychange', change); } };
    }
    return { VERSION, medianHz, lockOf, Takt, create: (o) => new Takt(o), keyboard, lifecycle };
})();
if (typeof globalThis !== 'undefined') globalThis.WBTAKT = WBTAKT;
if (typeof module !== 'undefined') module.exports = WBTAKT;
