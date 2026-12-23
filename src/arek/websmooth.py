"""Smoothness of a rebuild's page as the canon measures it (docs/WB-PLYNULOST.md, module F): dropped display
frames, the evenness of the camera's and the objects' steps between display frames, missing interpolation
passes, the key-to-camera latency and sound dropouts under artificial stalls of the main thread - in Chromium
and WebKit (Playwright), each limit passed or failed.

The page provides ``globalThis.WBLONGRUN`` (1.1; ``arek web longrun`` reads the same):
  ready() -> bool; cam() -> [x, y] the camera in game pixels in this display frame (fractional when interpolated);
  objs() -> [[id, x, y], ...] the objects on screen with an identity, in the world in game pixels so that
  x - cam()[0] is where the object is drawn on the screen (optional; 1.2, G44: objects are judged on the screen);
  player() -> [x, y] or [x, y, image] the player as drawn on the screen (optional; 1.5: key -> player latency, reported, not
  judged; 1.5.1, Superfrog KIT-GAPS 53: a third value names the sprite's image - a player the camera tracks does not move on
  the screen, it changes its picture first, so a change of the image counts too);
  scale() -> S, device pixels per game pixel, when the page draws on whole device pixels (optional, 1.2: an object's
  steps on the screen are then judged within 1/S);
  missing() -> display frames drawn without the next game frame / pass for the interpolation, so far (optional);
  ahead() -> game frames computed ahead of the display (optional); audio() -> {reserve: ms, dropouts: n, latency: ms,
  simulated?: bool} (optional); status() -> text (optional); keys: {left, right} the key codes that move the camera
  (default ArrowLeft / ArrowRight).

    arek web smooth http://127.0.0.1:8920/smooth-demo.html [--seconds 30] [--browser chromium|webkit|all] [--json]

Limits (the canon, A): 0 dropped frames in the run; the camera's and the objects' jitter < 0.05 game px - the mean
deviation of a step from the median of the 3 steps around it within a moving stretch (1.1, G43: a change of speed
is not jitter; a step is judged per nominal display interval, so the display's own timing jitter does not count);
0 % missing passes; key -> camera latency (median of 5, left and right in turn) <= 70 ms; 0 sound dropouts over 10
stalls of 150 ms. More hooks (1.1): focus (a selector or [x, y] to click into the game; default the largest canvas),
prepare() (brings the page into the game, may return a promise), route ([[key, ms], ...] cycled while sampling).
1.2: while ready() is false (a map fly-over after a death, a menu) nothing is sampled or judged, and a latency probe
waits for it (up to 10 s) or is void and repeated (up to 10 more).
1.4 (Superfrog KIT-GAPS 38): interp() -> false when the page draws the game's frames as they are, without
interpolation (an original mode: a 50 Hz game on a 60 Hz display steps 0 or 1 frame per display frame, which is
jitter by definition); the camera's and the objects' jitter and the missing passes are then reported, not judged.
``--no-interp`` says the same for a page without the hook. Dropped frames, the key latency and the sound still count.
1.6 (kit 1.0.27, Xenon 2 KIT-GAP 7): axis -> 'x' (default) or 'y', the camera's axis that is judged (a vertical
auto-scroller); keysMove -> 'camera' (default) or 'player': when the keys move the player and not the camera, the key
latency judged is key -> player (player() needed) and the camera is not probed. Without interpolation the camera's
moving steps are reported, not judged (an original camera that moves 1 px every few frames has no moving stretch).
``--axis`` and ``--keys-move`` say the same for a page without the hooks.
1.7 (kit 1.0.29, Xenon 2 KIT-GAP 9): gameLatency -> ms (a number or a function), the original's own delay from a key to
the screen as the page measured it in its engine (a game that reads the joystick once per pass and shows its double
buffer a pass later: 60-100 ms by the phase); the limit then applies to what the page adds, measured - gameLatency.
State the median over the phases, not the worst. ``--game-latency MS`` says the same for a page without the hook.
1.7.1 (kit 1.0.31, Xenon 2 KIT-GAP 11): a camera step over CAM_JUMP game px (a respawn at a checkpoint, as wb-scene's
jumpMax shows it at once) ends a moving stretch like a stop, so it and its neighbours are not judged as jitter.
1.9 (kit 1.0.79, SWIV KIT-GAP 13): the key -> player probe waits until the player stands (position and presence unchanged for
10 display frames, up to 3 s, else the probe is void and repeated) and ends at a move in the key's direction over 0.5 game px,
or at a change of an image that held during the rest. SWIV's probes answered at the first change over 0.01 px - a
respawn's blinking (its hook lost the player every other frame) gave 7-15 ms and 93-261 ms where the page's real key ->
player latency was latO + 0-10 ms (39 ms at latO 40, 80 ms at 76).
1.8 (kit 1.0.78, SWIV): the objects' steps AGAINST their motion - a step whose sign is against the mean of the 9 steps around
it while that mean is over BACK_MEAN (an object of a stable id, on the screen, either axis) - are counted and judged per mille
of such moving steps (a page whose objects run past their newest pass and come back: SWIV's helicopters 2.5-10 px back,
which the jitter left out as jumps over OBJ_JUMP; SWIV's page in Chromium, 45 s: 1.9 / 2.6 per mille with ahead 4, latC 50,
latO 76, 6.2 / 6.6 with ahead 2, 30 / 40 - the limit 4 between); the steps over OBJ_JUMP are counted too (reported); the
objects' jitter is reported also as the mean over the objects (obj_jitter_mean; the limit stays on the worst object - a
short track can decide it, SWIV). late() -> [median,
max] ms, how long after its time a frame's record reached the page (wb-takt 1.7 takt.late(); optional, reported).
``--samples FILE`` judges samples made without a browser (wb-pagesim.js: the page's loop with the engine's time a frame
as a parameter) with the same measure: dropped frames, jitter, back steps, missing passes - no keys, no sound.
1.10 (kit 1.0.84, SWIV): holds - a moving object or player that stands still for 1-3 display frames between steps of one
direction and then catches up (``holds``) - are counted and judged per mille of the moving frames, the objects' and the
player's (player() is sampled every display frame now, the samples' sixth element); limit 0.5 each. The jitter left them
out (the catch-up is a step over OBJ_JUMP) and SWIV's page passed at 0.03 px while its player stood still twice every
160 ms: 58 per mille (Xenon 2: 0).
1.11 (kit 1.0.85, SWIV): drawMs() -> ms the page's own drawing took in this display frame (optional; sampled every display
frame, the samples' seventh element; reported as ``draw_ms`` = [median, 95th percentile, max] and ``draw_over`` = the frames
whose drawing took over half a display interval - not judged). A page that draws the scene's composition with a renderer of
its own (SWIV's JavaScript picture) shows the same cam() and objs() on both paths - the composition's positions; what the
renderer adds is its time on the main thread, and that is what drawMs() gives. When the renderer places the objects
elsewhere than the composition (its own rounding), objs() should give where it drew them.
1.12 (kit 1.16.1, Shadow of the Beast III's KIT-GAP G17): a step back is a step against the motion on BOTH its sides (the mean
of the 4 steps before it and of the 4 behind it), not against the mean of the 9 around it - a smooth turn that is faster on one
side (a camera that follows the player and catches up) counted its last small step before the zero as a step back: 14.7 per
mille on the game's page with a route that turns every 400 ms, 0.3 with a route that does not. Everything a turn is not
(an object that runs past its pass and comes back, a small step back before a jump at a stop) is counted as before.
1.13 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G26): a step per DISPLAY FRAME beside the step per mark. A sample's time
is the browser's requestAnimationFrame mark, and a step was judged per nominal interval of the marks (step / dt * nominal). That
is even for a page that draws by the marks - and the marks are not the display: Chrome in a window on a Mac gives them
15.7-17.7 ms apart while its frames reach the display 16.667 ms apart, WebKit gives whole milliseconds. Such a page moved its
camera 1.57-1.77 px a display frame where the game moves 1.67, and passed with a jitter of 0.000; a page that draws on the
display's own rhythm (wb-takt 1.9: display: 'even') failed for the same reason turned round. Now every step is brought to one
display frame both ways - by the marks (as before) and by the count of display frames between the two samples (round(dt /
nominal), 1 unless a frame was dropped) - and the run is judged on the basis on which its camera is more even (its objects,
when the camera hardly moved; the marks' basis unless the other is better by more than 0.001 px, so a run with exact marks - a
headless browser, wb-pagesim - is judged as it was, to the last digit). ``basis`` names it, ``cam_jitter_marks`` /
``cam_jitter_frames`` (+ ``_max``) and ``obj_jitter_marks`` / ``obj_jitter_frames`` give both, ``mark_dev_ms`` is the deviation of
the marks' intervals from the nominal one; the report shows the other basis when it differs, and a note says so when the page
is even by the marks and over the limit per display frame. ``--basis marks|frames`` (``basis=``) fixes the basis: a page that
draws on the display's rhythm is gated with ``--basis frames`` in a window.
"""
import json
import statistics

LIMITS = {'dropped': 0, 'cam_jitter': 0.05, 'obj_jitter': 0.05, 'missing_pct': 0.0, 'latency_ms': 70, 'dropouts': 0, 'obj_back_pm': 4.0,
          'obj_holds_pm': 0.5, 'player_holds_pm': 0.5}
BROWSERS = ('chromium', 'webkit')
OBJ_JUMP = 1.0                     # game px: a larger step of an object against the screen is a jump (animation, a new place), not jitter
CAM_JUMP = 40.0                    # game px: a larger camera step is a jump (wb-scene's jumpMax), it ends a moving stretch
BACK_MEAN = 0.3                    # game px a display frame: an object whose 9 steps around a step average more has a direction (1.8)
HOLD_MOVE = 0.3                    # game px a display frame: the median step of the 13 around a frame that makes it a moving one (1.10)
HOLD_FRAC = 0.15                   # a step under this share of that median is a standstill (1.10)
HOLD_MAX = 3                       # display frames: a standstill up to this long between steps of one direction is a hold (1.10)
BASIS_EPS = 0.001                  # game px: the jitter per display frame must be smaller by more than this to be the basis (1.13)

SAMPLE_START_JS = """() => { const H = globalThis.WBLONGRUN; const S = globalThis.__wbSmooth = { out: [], on: true };
    const f = (ts) => { if (!S.on) return;
        if (H.ready && !H.ready()) { if (S.out.length && S.out[S.out.length - 1] !== null) S.out.push(null); }   // 1.2: outside the game - a gap
        else S.out.push([ts, H.cam(), H.objs ? H.objs() : null, H.missing ? H.missing() : null, H.ahead ? H.ahead() : null, H.player ? H.player() : null, H.drawMs ? H.drawMs() : null]);
        requestAnimationFrame(f); };
    requestAnimationFrame(f); return true; }"""
SAMPLE_STOP_JS = "() => { const S = globalThis.__wbSmooth; S.on = false; return S.out; }"
FOCUS_JS = """() => { const H = globalThis.WBLONGRUN, f = H.focus; let el = null;
    if (Array.isArray(f)) return f;
    if (typeof f === 'string') el = document.querySelector(f);
    if (!el) { let best = 0; for (const c of document.querySelectorAll('canvas')) { const r = c.getBoundingClientRect(); if (r.width * r.height > best) { best = r.width * r.height; el = c; } } }
    if (!el) return [10, 10];
    const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }"""
LATENCY_JS = """([code, maxMs, axis]) => new Promise((res) => { const H = globalThis.WBLONGRUN; const x0 = H.cam()[axis || 0];
    const out = () => H.ready && !H.ready();
    const t0 = performance.now();
    const ev = (type) => new KeyboardEvent(type, { key: code.replace('Arrow', ''), code, bubbles: true, cancelable: true });
    window.dispatchEvent(ev('keydown')); document.dispatchEvent(ev('keydown'));
    const f = () => { const dt = performance.now() - t0;
        if (out()) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(-1); }   // the game left the screen: void
        else if (Math.abs(H.cam()[axis || 0] - x0) > 0.01) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(dt); }
        else if (dt > maxMs) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(null); }
        else requestAnimationFrame(f); };
    requestAnimationFrame(f); })"""
PLAYER_JS = """([code, maxMs, dir, rest, minMove]) => new Promise((res) => { const H = globalThis.WBLONGRUN; if (!H.player()) { res(null); return; }
    const out = () => H.ready && !H.ready();
    const ev = (type) => new KeyboardEvent(type, { key: code.replace('Arrow', ''), code, bubbles: true, cancelable: true });
    // 1.9 (SWIV KIT-GAP 13): the probe starts when the player stands - its position and its presence unchanged for `rest`
    // display frames (up to 3 s, else void) - and ends at a move IN THE KEY'S DIRECTION over `minMove` game px, or at a
    // change of the image when the image held during the rest (a player the camera tracks changes its picture first);
    // before, the first change over 0.01 px counted - a respawn's blinking, an animation or a drift answered the probe
    const same = (a, b) => a && b && Math.abs(a[0] - b[0]) < 0.01 && Math.abs(a[1] - b[1]) < 0.01;
    let last = null, still = 0, imgStill = 0; const w0 = performance.now();
    const wait = () => { const p = H.player();
        if (out()) { res(-1); return; }
        if (p && same(p, last)) { still++; imgStill = p.length > 2 && last.length > 2 && p[2] === last[2] ? imgStill + 1 : 0; } else { still = 0; imgStill = 0; }
        last = p;
        if (still >= rest) go(p, imgStill >= rest);
        else if (performance.now() - w0 > 3000) res(-1);
        else requestAnimationFrame(wait); };
    const go = (p0, img) => { const t0 = performance.now();
        window.dispatchEvent(ev('keydown')); document.dispatchEvent(ev('keydown'));
        const f = () => { const dt = performance.now() - t0, p = H.player();
            if (out()) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(-1); }
            else if (p && ((p[0] - p0[0]) * dir > minMove || (img && p.length > 2 && p0.length > 2 && p[2] !== p0[2]))) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(dt); }
            else if (dt > maxMs) { window.dispatchEvent(ev('keyup')); document.dispatchEvent(ev('keyup')); res(null); }
            else requestAnimationFrame(f); };
        requestAnimationFrame(f); };
    requestAnimationFrame(wait); })"""
PLAYER_REST = 10                   # display frames the player stands before a key probe (1.9)
PLAYER_MOVE = 0.5                  # game px in the key's direction that answer the probe (1.9)
STALL_JS = "(ms) => { const t = performance.now(); while (performance.now() - t < ms) {} return ms; }"


def _dev(steps):
    return statistics.pstdev(steps) if len(steps) > 1 else 0.0


def jitter(steps, window=3, jump=None, grid=0.0):
    """The jitter of a series of steps (1.1, G43): the deviation of every step from the median of the ``window`` steps
    around it - an even motion that changes its speed (a camera catching up with the player, an alien turning) is no
    jitter, a single uneven step is, and so is a step pattern that alternates (1.4 0.6 1.4 ...; a median of 5 would
    hide it). Returns ``(mean, max)`` of the absolute deviations."""
    h = window // 2
    devs = [abs(steps[i] - statistics.median(steps[i - h:i + h + 1])) for i in range(h, len(steps) - h)]
    if jump is not None:                                  # 1.2 (G44): a jump (an animation frame's offset) is no jitter
        devs = [d for d in devs if d <= jump]
    if grid:                                              # 1.2 (G44): drawn on whole device pixels, a step is off by up to 1/S
        devs = [max(0.0, d - grid - 1e-9) for d in devs]
    return (statistics.fmean(devs), max(devs)) if devs else (0.0, 0.0)


def backsteps(steps):
    """1.8 (kit 1.0.78, SWIV): ``(back, moving)`` - the steps whose mean of the 9 steps around them is over BACK_MEAN (the
    object has a direction there; a stop and a slow drift do not; nor do the 9 steps around a jump over CAM_JUMP) and
    of them those against it. An even or an uneven motion that does not turn back has none, at any rounding to device
    pixels (rounding keeps the order).

    1.12 (kit 1.16.1, Shadow of the Beast III's KIT-GAP G17): against it = against the mean of the 4 steps BEFORE the step
    and against the mean of the 4 BEHIND it. Against the mean of all 9 a smooth turn was a back step: a camera that follows
    the player and catches up after a turn (1.3 px a frame before it, 2.8 behind it) takes every thing that stands in the
    world through zero on the screen, and the last small step before the zero - 1.32 1.12 0.96 0.76 [0.13] -0.73 -1.37 -2.31
    -2.76 - has the 9 steps' mean against it (the faster side wins). A step back has the motion on BOTH its sides against
    it; a turn has one side with it."""
    back = moving = 0
    for i in range(4, len(steps) - 4):
        w = steps[i - 4:i + 5]
        if max(abs(v) for v in w) > CAM_JUMP:          # a jump (an object placed anew, a wrap) is no motion: no direction there
            continue
        m = sum(w) / 9.0
        if abs(m) > BACK_MEAN:
            moving += 1
            s = steps[i]
            if abs(s) > 0.01 and s * sum(w[:4]) < 0 and s * sum(w[5:]) < 0:
                back += 1
    return back, moving


def holds(steps):
    """1.10 (kit 1.0.84, SWIV): ``(held, moving)`` - the moving display frames (the median of the 13 steps around one is at
    least HOLD_MOVE) and of them the holds: a standstill (a step under HOLD_FRAC of that median) of 1..HOLD_MAX frames between
    steps of the same direction. It is what a page draws when its scene has no pair for an object's newest pass - the
    object stands, then catches up with a step the jitter leaves out as a jump (over OBJ_JUMP). A stop, a turn and a slow
    drift are no holds. SWIV's player in Chrome: 58 per mille of 1233 moving frames (the scene lost its pair every 4 passes
    when the game set a flag that was a part of the object's id), its objects 1-2 per mille; Xenon 2: 0 of 1271 and 0 of 41317."""
    held = moving = 0
    n = len(steps)
    for i in range(6, n - 6):
        m = sorted(abs(v) for v in steps[i - 6:i + 7])[6]
        if m < HOLD_MOVE:
            continue
        moving += 1
        lim = HOLD_FRAC * m
        if abs(steps[i]) >= lim:
            continue
        a = i
        while a > 0 and abs(steps[a - 1]) < lim and i - a <= HOLD_MAX:
            a -= 1
        b = i + 1
        while b < n and abs(steps[b]) < lim and b - i <= HOLD_MAX:
            b += 1
        if b - a <= HOLD_MAX and a > 0 and b < n and steps[a - 1] * steps[b] > 0:
            held += 1
    return held, moving


def _stretches(pts, norm, k):
    """The steps of a track ``[(sample index, x, y), ...]`` on axis ``k`` (1 / 2) per nominal display interval, split
    where the track misses a sample."""
    out, cur = [], []
    for a, b in zip(pts, pts[1:]):
        if b[0] != a[0] + 1:
            if cur:
                out.append(cur)
            cur = []
            continue
        cur.append((b[k] - a[k]) * norm[a[0]])
    if cur:
        out.append(cur)
    return out


def overjumps(steps, window=3, jump=OBJ_JUMP):
    """1.8: the steps further than ``jump`` from the median of the ``window`` steps around them (left out of the jitter)."""
    h = window // 2
    return sum(1 for i in range(h, len(steps) - h) if abs(steps[i] - statistics.median(steps[i - h:i + h + 1])) > jump)


def _motion(samples, pairs, norm, scale, axis):
    """1.13: what of ``analyse`` depends on how a step is brought to one display frame - ``norm``: the factor of the step
    that starts at sample i. The camera's and the objects' evenness, back steps and holds."""
    samples_in = [s for s in samples if s is not None]
    steps, last = [], None
    for i, a, b in pairs:
        if last is not None and i != last + 1:
            steps.append(0.0)                             # a gap ends a stretch of motion
        st = (b[1][axis] - a[1][axis]) * norm[i]
        steps.append(0.0 if abs(st) > CAM_JUMP else st)     # 1.7.1: a jump ends a stretch, as a stop does
        last = i
    # the camera's moving stretches (a stop - a wall, the map's edge, a key let go - ends a stretch); the jitter is
    # judged within the stretches
    runs, cur = [], []
    for st in steps:
        if abs(st) > 1e-6:
            cur.append(st)
        else:
            if len(cur) >= 5:
                runs.append(cur)
            cur = []
    if len(cur) >= 5:
        runs.append(cur)
    moving = [st for r in runs for st in r]
    cam_dev = _dev(moving)
    jm = [jitter(r) for r in runs]
    cam_jit = max((m for m, _ in jm), default=0.0)
    cam_jit_max = max((x for _, x in jm), default=0.0)
    obj_dev = obj_jit = obj_jit_mean = 0.0
    obj_back = obj_moving = obj_over = 0
    obj_held = obj_hmov = 0
    if samples_in and samples_in[0][2] is not None:
        # 1.2 (G44): an object is judged on the screen (its world position less the camera): its steps there are within
        # 1/S of each other when the page draws on whole device pixels (scale), a step over OBJ_JUMP game px (an
        # animation frame's offset, an object placed anew) is left out of the jitter
        tracks = {}
        for i, s in enumerate(samples):
            if s is None:
                continue
            cx, cy = s[1][0], s[1][1]
            for o in s[2] or []:
                tracks.setdefault(o[0], []).append((i, o[1] - cx, o[2] - cy))
        devs, jits = [], []
        for pts in tracks.values():
            sx = [(b[1] - a[1]) * norm[a[0]] for a, b in zip(pts, pts[1:]) if b[0] == a[0] + 1]
            sy = [(b[2] - a[2]) * norm[a[0]] for a, b in zip(pts, pts[1:]) if b[0] == a[0] + 1]
            if len(sx) > 6:
                devs.append(max(_dev(sx[1:-1]), _dev(sy[1:-1])))
                g = 1.0 / scale if scale else 0.0
                jits.append(max(jitter(sx, jump=OBJ_JUMP, grid=g)[0], jitter(sy, jump=OBJ_JUMP, grid=g)[0]))
                for st in (sx, sy):                       # 1.8: steps against the motion, steps over OBJ_JUMP
                    b, m = backsteps(st)
                    obj_back += b
                    obj_moving += m
                    obj_over += overjumps(st)
            for k in (1, 2):                              # 1.10: holds, within the stretches the track has every sample of
                for st in _stretches(pts, norm, k):
                    h, m = holds(st)
                    obj_held += h
                    obj_hmov += m
        obj_dev = max(devs) if devs else 0.0
        obj_jit = max(jits) if jits else 0.0
        obj_jit_mean = statistics.fmean(jits) if jits else 0.0
    pl_held = pl_mov = 0                                  # 1.10: the player as drawn (player() on the screen), when sampled
    ppts = [(i, s[5][0], s[5][1]) for i, s in enumerate(samples) if s is not None and len(s) > 5 and s[5]]
    for k in (1, 2):
        for st in _stretches(ppts, norm, k):
            h, m = holds(st)
            pl_held += h
            pl_mov += m
    return {'cam_dev': cam_dev, 'cam_jitter': cam_jit, 'cam_jitter_max': cam_jit_max, 'cam_moving': len(moving),
            'obj_dev': obj_dev, 'obj_jitter': obj_jit, 'obj_jitter_mean': obj_jit_mean, 'obj_back': obj_back, 'obj_moving': obj_moving, 'obj_over': obj_over,
            'obj_holds': obj_held, 'obj_hold_moving': obj_hmov, 'player_holds': pl_held, 'player_moving': pl_mov}


def analyse(samples, scale=None, axis=0, basis=None):
    """``[[ts, cam, objs, missing, ahead(, player(, drawMs))], ...]`` of one run -> the metrics; ``scale``: S, device px per game px, when
    the page draws its objects on whole device pixels (their steps on the screen are then judged within 1/S); ``axis``:
    0 or 1, the camera's coordinate that is judged (1.6); ``basis`` (1.13): 'marks' / 'frames' - how a step is brought to one
    display frame; None takes the one on which the camera is more even (see the module's 1.13)."""
    # 1.2: None marks a gap - the page's ready() was false (a map fly-over after a death, a menu); nothing is
    # judged across it
    pairs = [(i, a, b) for i, (a, b) in enumerate(zip(samples, samples[1:])) if a is not None and b is not None]
    gaps = sum(1 for s in samples if s is None)
    samples_in = [s for s in samples if s is not None]
    dts = [b[0] - a[0] for _, a, b in pairs]
    nominal = statistics.median(dts) if dts else 16.7
    dropped = sum(1 for d in dts if d > 1.5 * nominal)
    # a step is judged per display frame. By the marks (step / dt * nominal): the requestAnimationFrame timestamps, which a
    # page interpolates by, do not count, an uneven motion does. By the frames (1.13: step / the count of display frames in
    # dt): what a display that shows its frames one even interval apart shows of a page, whatever the marks say
    norms = {'marks': {i: (nominal / (b[0] - a[0]) if b[0] > a[0] else 1.0) for i, a, b in pairs},
             'frames': {i: (1.0 / max(1, round((b[0] - a[0]) / nominal)) if nominal > 0 else 1.0) for i, a, b in pairs}}
    both = {k: _motion(samples, pairs, norms[k], scale, axis) for k in ('marks', 'frames')}
    if basis not in ('marks', 'frames'):
        key = 'cam_jitter' if both['marks']['cam_moving'] >= 10 else 'obj_jitter'
        basis = 'frames' if both['frames'][key] < both['marks'][key] - BASIS_EPS else 'marks'
    m = both[basis]
    mark_dev = statistics.pstdev([d - max(1, round(d / nominal)) * nominal for d in dts]) if len(dts) > 1 and nominal > 0 else 0.0
    miss = [s[3] for s in samples_in if s[3] is not None]
    missing_pct = 100.0 * (miss[-1] - miss[0]) / max(1, len(samples_in) - 1) if len(miss) > 1 else None
    ahead = [s[4] for s in samples_in if s[4] is not None]
    draws = sorted(float(s[6]) for s in samples_in if len(s) > 6 and isinstance(s[6], (int, float)))   # 1.11: the page's own drawing
    draw_ms = [round(statistics.median(draws), 2), round(draws[min(len(draws) - 1, int(0.95 * len(draws)))], 2), round(draws[-1], 2)] if draws else None
    return {'draw_ms': draw_ms, 'draw_over': sum(1 for d in draws if d > nominal / 2) if draws else None,
            'frames': len(samples_in), 'gaps': gaps, 'refresh_hz': round(1000.0 / nominal, 1) if nominal else None, 'dropped': dropped,
            'cam_dev': round(m['cam_dev'], 4), 'cam_jitter': round(m['cam_jitter'], 4), 'cam_jitter_max': round(m['cam_jitter_max'], 4), 'cam_moving': m['cam_moving'],
            'obj_dev': round(m['obj_dev'], 4), 'obj_jitter': round(m['obj_jitter'], 4), 'obj_jitter_mean': round(m['obj_jitter_mean'], 4), 'obj_back': m['obj_back'], 'obj_moving': m['obj_moving'],
            'obj_back_pm': round(1000.0 * m['obj_back'] / m['obj_moving'], 2) if m['obj_moving'] else 0.0, 'obj_over': m['obj_over'], 'missing_pct': missing_pct,
            'obj_holds': m['obj_holds'], 'obj_hold_moving': m['obj_hold_moving'], 'obj_holds_pm': round(1000.0 * m['obj_holds'] / m['obj_hold_moving'], 2) if m['obj_hold_moving'] else 0.0,
            'player_holds': m['player_holds'], 'player_moving': m['player_moving'], 'player_holds_pm': round(1000.0 * m['player_holds'] / m['player_moving'], 2) if m['player_moving'] else 0.0,
            'ahead': statistics.median(ahead) if ahead else None, 'axis': 'xy'[axis],
            'basis': basis, 'mark_dev_ms': round(mark_dev, 3),                    # 1.13
            'cam_jitter_marks': round(both['marks']['cam_jitter'], 4), 'cam_jitter_max_marks': round(both['marks']['cam_jitter_max'], 4),
            'cam_jitter_frames': round(both['frames']['cam_jitter'], 4), 'cam_jitter_max_frames': round(both['frames']['cam_jitter_max'], 4),
            'obj_jitter_marks': round(both['marks']['obj_jitter'], 4), 'obj_jitter_frames': round(both['frames']['obj_jitter'], 4)}


def basis_notes(r):
    """1.13: what the other basis says when the run passes on the marks' - the page is even by the marks and its camera's
    jitter per display frame is over the limit: on a display that shows its frames one even interval apart it is not even."""
    if r.get('basis') == 'marks' and r.get('interp', True) is not False and r.get('cam_moving', 0) >= 10 \
            and r.get('cam_jitter', 0) < LIMITS['cam_jitter'] <= r.get('cam_jitter_frames', 0):
        return ["per display frame the camera's jitter is %.3f px (max %.3f): the page draws by the requestAnimationFrame marks, whose intervals "
                "deviate %.2f ms from the display's (wb-takt 1.9: display: 'even'; --basis frames judges it)" % (
                    r['cam_jitter_frames'], r['cam_jitter_max_frames'], r.get('mark_dev_ms', 0.0))]
    return []


def _other(r):
    """1.13: the camera's jitter on the other basis, for the report - when the two differ."""
    b = r.get('basis')
    if b not in ('marks', 'frames'):
        return ''
    o = 'frames' if b == 'marks' else 'marks'
    if abs(r.get('cam_jitter_' + o, 0) - r.get('cam_jitter_' + b, 0)) <= BASIS_EPS and abs(r.get('cam_jitter_max_' + o, 0) - r.get('cam_jitter_max_' + b, 0)) <= BASIS_EPS:
        return ''
    name = {'marks': 'by the marks', 'frames': 'per display frame'}
    return ' %s; %s %.3f px (max %.3f)' % (name[b], name[o], r['cam_jitter_' + o], r['cam_jitter_max_' + o])


def verdict(r, keys=True):
    """The limits applied: ``(passed, fails)``. 1.4: without interpolation (``r['interp']`` false) the jitter and the
    missing passes are not judged. 1.8: ``keys`` false - samples without a browser (``--samples``): no key latency, no
    sound, and a camera that did not move is not judged (the run had no scrolling)."""
    fails = []
    interp = r.get('interp', True) is not False
    if r.get('dropped', 0) > LIMITS['dropped']:
        fails.append('dropped frames %d' % r['dropped'])
    if interp and r.get('cam_moving', 0) < 10:              # 1.6: without interpolation reported, not judged
        if keys:
            fails.append('the camera hardly moved (%d steps): hold a key, set keys, or axis' % r.get('cam_moving', 0))
    elif interp and r['cam_jitter'] >= LIMITS['cam_jitter']:
        fails.append('camera jitter %.3f px' % r['cam_jitter'])
    if interp and r.get('obj_jitter', 0) >= LIMITS['obj_jitter']:
        fails.append('object jitter %.3f px' % r['obj_jitter'])
    if interp and r.get('obj_moving', 0) >= 100 and r.get('obj_back_pm', 0) > LIMITS['obj_back_pm']:   # 1.8
        fails.append('objects stepped back %d times against their motion (%.1f per mille of %d moving steps)' % (r['obj_back'], r['obj_back_pm'], r['obj_moving']))
    if interp and r.get('obj_hold_moving', 0) >= 200 and r.get('obj_holds_pm', 0) > LIMITS['obj_holds_pm']:   # 1.10
        fails.append('objects stood still and caught up %d times (%.1f per mille of %d moving frames)' % (r['obj_holds'], r['obj_holds_pm'], r['obj_hold_moving']))
    if interp and r.get('player_moving', 0) >= 100 and r.get('player_holds_pm', 0) > LIMITS['player_holds_pm']:
        fails.append('the player stood still and caught up %d times (%.1f per mille of %d moving frames)' % (r['player_holds'], r['player_holds_pm'], r['player_moving']))
    if interp and r.get('missing_pct') is not None and r['missing_pct'] > LIMITS['missing_pct']:
        fails.append('missing passes %.1f %%' % r['missing_pct'])
    if not keys:
        return not fails, fails
    on = r.get('latency_on', 'camera')                       # 1.6: the keys move the player, not the camera
    lat = r.get('player_ms') if on == 'player' else r.get('latency_ms')
    own = r.get('game_latency_ms') or 0                      # 1.7: the original's own delay is not the page's
    if lat is None:
        fails.append('no %s move after the key' % on)
    elif lat - own > LIMITS['latency_ms']:
        fails.append('key -> %s %.0f ms' % (on, lat) + (', %.0f over the game\'s own %.0f' % (lat - own, own) if own else ''))
    a = r.get('audio')
    if a and a.get('dropouts', 0) > LIMITS['dropouts']:
        fails.append('sound dropouts %d' % a['dropouts'])
    return not fails, fails


def measure(page, seconds=30.0, stalls=10, stall_ms=150, reps=5, log=None, interp=None, axis=None, keys_move=None, game_latency=None, basis=None):
    """The phases on an open page: (1.1) focus - a click into the game (``WBLONGRUN.focus``: a selector or [x, y],
    default the largest canvas; G41), prepare - ``WBLONGRUN.prepare()`` brings the page into the game and resolves
    when it is there (a promise or a value; G42); scroll - the keys of ``WBLONGRUN.route`` ([[key, ms], ...], cycled;
    default the right key for the whole run) held in turn while every display frame is sampled; latency - key presses
    dispatched in the page, alternating left and right; stalls - busy loops in the main thread, the sound's counters
    before and after. ``interp``: None asks the page (``WBLONGRUN.interp()``, default true), False / True say it.
    ``axis`` ('x' / 'y') and ``keys_move`` ('camera' / 'player'): None asks the page (``WBLONGRUN.axis``,
    ``WBLONGRUN.keysMove``; 1.6); ``game_latency`` (ms): None asks the page (``WBLONGRUN.gameLatency``; 1.7); ``basis``: see ``analyse``
    (1.13). Returns the metrics dict."""
    page.wait_for_function('globalThis.WBLONGRUN', timeout=30000)
    if page.evaluate('typeof globalThis.WBLONGRUN.prepare === "function"'):
        page.evaluate('async () => { await globalThis.WBLONGRUN.prepare(); return true; }')
    page.wait_for_function('!WBLONGRUN.ready || WBLONGRUN.ready()', timeout=120000)
    keys = page.evaluate("Object.assign({left: 'ArrowLeft', right: 'ArrowRight'}, globalThis.WBLONGRUN.keys || {})")
    x, y = page.evaluate(FOCUS_JS)
    page.mouse.click(x, y)
    route = page.evaluate('globalThis.WBLONGRUN.route || null') or [[keys['right'], seconds * 1000]]
    page.wait_for_timeout(200)
    page.evaluate(SAMPLE_START_JS)
    left, i, held = seconds * 1000.0, 0, None
    while left > 0:
        key, ms = route[i % len(route)]
        ms = min(float(ms), left)
        if held:
            page.keyboard.up(held)
        held = key
        page.keyboard.down(key)
        page.wait_for_timeout(ms)
        left -= ms
        i += 1
    if held:
        page.keyboard.up(held)
    samples = page.evaluate(SAMPLE_STOP_JS)
    axis = axis or page.evaluate("globalThis.WBLONGRUN.axis || 'x'")
    keys_move = keys_move or page.evaluate("globalThis.WBLONGRUN.keysMove || 'camera'")
    r = analyse(samples, page.evaluate('globalThis.WBLONGRUN.scale ? WBLONGRUN.scale() : null'), 1 if axis == 'y' else 0, basis=basis)
    r['latency_on'] = 'player' if keys_move == 'player' else 'camera'
    if game_latency is None:
        game_latency = page.evaluate("(() => { const g = globalThis.WBLONGRUN.gameLatency; return typeof g === 'function' ? g() : (g === undefined ? null : g); })()")
    r['game_latency_ms'] = float(game_latency) if game_latency else None
    r['interp'] = bool(page.evaluate('typeof globalThis.WBLONGRUN.interp === "function" ? !!WBLONGRUN.interp() : true')) if interp is None else bool(interp)
    page.wait_for_timeout(400)
    lats, void = [], 0
    for k in range(reps + 10 if r['latency_on'] == 'camera' else 0):   # 1.2: a probe outside the game does not count; up to 10 more
        if len(lats) >= reps:
            break
        try:                                              # wait until the page is in the game again (10 s)
            page.wait_for_function('!WBLONGRUN.ready || WBLONGRUN.ready()', timeout=10000)
        except Exception:
            void += 1
            continue
        lat = page.evaluate(LATENCY_JS, [keys['right'] if k % 2 == 0 else keys['left'], 1000, 1 if axis == 'y' else 0])
        if lat is not None and lat >= 0:
            lats.append(lat)
        elif lat is not None:
            void += 1
        page.wait_for_timeout(400)
    r['latency_void'] = void
    r['latency_ms'] = round(statistics.median(lats), 1) if lats else None
    r['latency_all'] = [round(x, 1) for x in lats]
    r['player_ms'], r['player_all'] = None, []                                 # 1.5 (kit 0.9.16): key -> the player as drawn, when the page gives player()
    if page.evaluate('typeof globalThis.WBLONGRUN.player === "function"'):
        pl = []
        for k in range(reps + 10):
            if len(pl) >= reps:
                break
            try:
                page.wait_for_function('!WBLONGRUN.ready || WBLONGRUN.ready()', timeout=10000)
            except Exception:
                continue
            lat = page.evaluate(PLAYER_JS, [keys['right'] if k % 2 == 0 else keys['left'], 1000, 1 if k % 2 == 0 else -1, PLAYER_REST, PLAYER_MOVE])
            if lat is not None and lat >= 0:
                pl.append(lat)
            page.wait_for_timeout(400)
        r['player_ms'] = round(statistics.median(pl), 1) if pl else None
        r['player_all'] = [round(x, 1) for x in pl]
    if page.evaluate('typeof globalThis.WBLONGRUN.audio === "function"'):
        a0 = page.evaluate('globalThis.WBLONGRUN.audio()')
        for _ in range(stalls):
            page.evaluate(STALL_JS, stall_ms)
            page.wait_for_timeout(600)
        a1 = page.evaluate('globalThis.WBLONGRUN.audio()')
        r['audio'] = {'reserve_ms': a1.get('reserve'), 'latency_ms': a1.get('latency'), 'dropouts': (a1.get('dropouts') or 0) - (a0.get('dropouts') or 0),
                      'stalls': '%d x %d ms' % (stalls, stall_ms), 'simulated': bool(a1.get('simulated'))}
    else:
        r['audio'] = None
    r['status'] = page.evaluate('globalThis.WBLONGRUN.status ? String(WBLONGRUN.status()) : ""')
    r['late'] = page.evaluate('typeof globalThis.WBLONGRUN.late === "function" ? WBLONGRUN.late() : null')   # 1.8
    r['passed'], r['fails'] = verdict(r)
    if basis_notes(r):
        r['notes'] = basis_notes(r)
    return r


RENDERER_JS = """() => { try { const c = document.createElement('canvas'), g = c.getContext('webgl2') || c.getContext('webgl');
    if (!g) return 'no WebGL'; const e = g.getExtension('WEBGL_debug_renderer_info');
    return String(e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : g.getParameter(g.RENDERER)); } catch (x) { return 'unknown'; } }"""
GPU_ARGS = {'chromium': ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist']}   # 1.3 (G45): the Mac's GPU, not SwiftShader
# 1.8 (kit 1.0.83): a headed browser (the real Chrome with channel='chrome') keeps its timers and frames when its window is not
# in front - without these Chromium throttles an occluded window and the run measures the throttling
HEADED_ARGS = {'chromium': ['--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding', '--disable-background-timer-throttling',
                            '--autoplay-policy=no-user-gesture-required']}


def load_average():
    """The machine's 1-minute load average, None where the platform has none (1.3, G45: a loaded machine drops frames)."""
    import os
    try:
        return round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        return None


def run(url, seconds=30.0, browsers=BROWSERS, stalls=10, stall_ms=150, log=print, viewport=(1280, 800), gpu=False, interp=None,
        axis=None, keys_move=None, game_latency=None, headed=False, channel=None, init=None, basis=None):
    """The measurement in every browser of ``browsers`` that is installed: ``{browser: metrics}``. Every result carries
    the WebGL renderer (headless Chromium draws WebGL in software, SwiftShader) and the load average before and after;
    ``gpu``: launch Chromium on the GPU (``GPU_ARGS``; macOS: ANGLE on Metal); ``interp``: see ``measure``. 1.8: ``headed``
    = a window (with ``HEADED_ARGS``: not throttled behind other windows), ``channel`` = an installed browser for Chromium
    ('chrome' = the real Google Chrome - SWIV's first real numbers came from there: records 6-7 ms late where headless
    Chromium showed 14-16 ms engine frames), ``init`` = a script run in the page before its own (a mode button to click,
    localStorage to set)."""
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as pw:
        for name in browsers:
            try:
                kw = {'headless': not headed, 'args': (GPU_ARGS.get(name, []) if gpu else []) + (HEADED_ARGS.get(name, []) if headed else [])}
                if channel and name == 'chromium':
                    kw['channel'] = channel
                br = getattr(pw, name).launch(**kw)
            except Exception as e:                      # not installed: say so, go on
                out[name] = {'error': str(e).splitlines()[0][:160]}
                log('%s: not available (%s)' % (name, out[name]['error']))
                continue
            page = br.new_page(viewport={'width': viewport[0], 'height': viewport[1]})
            if init:
                page.add_init_script(init)
            page.goto(url)
            la0 = load_average()
            try:
                out[name] = measure(page, seconds, stalls, stall_ms, interp=interp, axis=axis, keys_move=keys_move, game_latency=game_latency, basis=basis)
                out[name]['renderer'] = page.evaluate(RENDERER_JS)
                out[name]['load'] = [la0, load_average()]
                if 'swiftshader' in out[name]['renderer'].lower():
                    out[name].setdefault('notes', []).append('WebGL drawn in software (SwiftShader): the presenter runs on the CPU here; --gpu measures the GPU')
            finally:
                br.close()
            log(format_result(name, out[name]))
    return out


def _back(r):
    return ((' (mean over objects %.3f; back %d of %d moving steps = %.1f per mille, over %g px %d)' % (
        r.get('obj_jitter_mean', 0.0), r['obj_back'], r['obj_moving'], r['obj_back_pm'], OBJ_JUMP, r['obj_over']) if r.get('obj_moving') else '')
        + (', holds %.1f per mille' % r['obj_holds_pm'] if r.get('obj_hold_moving') else '')            # 1.10
        + (', player holds %.1f per mille' % r['player_holds_pm'] if r.get('player_moving') else ''))


def judge_samples(data, scale=None, axis=None, interp=None, basis=None):
    """1.8: samples made without a browser - a list ``[[ts, cam, objs, missing, ahead], ...]`` or ``{samples, scale, axis,
    interp, late, extrapolated, shown}`` (what wb-pagesim's run() returns, written as JSON) - judged as ``measure`` judges
    a page, without the keys and the sound. Returns the metrics dict."""
    if isinstance(data, list):
        data = {'samples': data}
    sc = scale if scale is not None else data.get('scale')
    ax = axis or data.get('axis') or 'x'
    r = analyse(data['samples'], sc, 1 if ax == 'y' else 0, basis=basis)
    r['interp'] = bool(data.get('interp', True)) if interp is None else bool(interp)
    for k in ('late', 'extrapolated', 'shown', 'lost'):
        if data.get(k) is not None:
            r[k] = data[k]
    r['passed'], r['fails'] = verdict(r, keys=False)
    if basis_notes(r):
        r['notes'] = basis_notes(r)
    return r


def format_samples(name, r):
    """1.8: one line of a ``--samples`` judgement."""
    return ('%s: %s - %d frames at %s Hz, %d dropped; camera%s jitter %.3f px%s (%d steps), objects jitter %.3f px%s, missing passes %s%s%s; %s%s' % (
        name, 'PASSED' if r['passed'] else 'FAILED', r['frames'], r['refresh_hz'], r['dropped'], ' (y)' if r.get('axis') == 'y' else '',
        r['cam_jitter'], _other(r), r['cam_moving'], r['obj_jitter'], _back(r), '%.1f %%' % r['missing_pct'] if r['missing_pct'] is not None else 'n/a',
        (', objects past their newest pass in %d of %d frames' % (r['extrapolated'], r['shown'])) if r.get('shown') else '',
        (', records late %s / %s ms' % tuple(r['late'])) if r.get('late') else '',
        '; '.join(r['fails']) if r['fails'] else 'every limit met', ''.join(' · ' + n for n in r.get('notes', []))))


def format_result(name, r):
    if 'error' in r:
        return '%s: %s' % (name, r['error'])
    a = r.get('audio')
    fmt = lambda v: ('%.0f' % v) if isinstance(v, (int, float)) else str(v)
    nj = '' if r.get('interp', True) is not False else ' (not judged: no interpolation)'
    aud = ('sound reserve %s ms, latency %s ms, dropouts %d over %s%s' % (fmt(a['reserve_ms']), fmt(a['latency_ms']), a['dropouts'], a['stalls'], ' (simulated by the page)' if a['simulated'] else '')) if a else 'no sound hook'
    return ('%s: %s - %d frames at %s Hz, %d dropped; camera%s jitter %.3f px%s (max %.3f; %d steps, speed deviation %.3f), objects jitter %.3f px%s, missing passes %s%s; '
            'key -> camera %s ms %s%s; %s; %s' % (
                name, 'PASSED' if r['passed'] else 'FAILED', r['frames'], r['refresh_hz'], r['dropped'], ' (y)' if r.get('axis') == 'y' else '',
                r['cam_jitter'], _other(r), r['cam_jitter_max'], r['cam_moving'], r['cam_dev'], r['obj_jitter'], _back(r),
                '%.1f %%' % r['missing_pct'] if r['missing_pct'] is not None else 'n/a', nj, r['latency_ms'], r['latency_all'],
                ((', key -> player %s ms %s' % (r['player_ms'], r['player_all'])) if r.get('player_ms') is not None else '')
                + (' (the game\'s own %.0f ms)' % r['game_latency_ms'] if r.get('game_latency_ms') else ''), aud,
                ('; '.join(r['fails']) if r['fails'] else 'every limit met') + (' · ' + r['status'] if r.get('status') else '')
                + (' · records late %s / %s ms' % tuple(r['late']) if r.get('late') else '')
                + (' · drawing %s / %s / %s ms (median / 95 %% / max), %d frames over half an interval' % (tuple(r['draw_ms']) + (r.get('draw_over') or 0,)) if r.get('draw_ms') else '')
                + (' · WebGL %s' % r['renderer'] if r.get('renderer') else '') + (' · load %s -> %s' % tuple(r['load']) if r.get('load') else '')
                + ''.join(' · ' + n for n in r.get('notes', []))))
