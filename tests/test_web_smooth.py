"""`arek web smooth` (the canon's module F): the analysis of sampled frames, the verdict against the limits, and the
measurement on the kit's synthetic page in Chromium (playwright, when installed)."""
import json
import os
import threading

import pytest

from arek import cli, web, websmooth

WEB = os.path.dirname(os.path.abspath(web.__file__))


def _samples(n=120, dt=16.7, step=1.0, jitter=0.0, drop_at=(), obj_step=0.5, missing=0):
    out, t, x, ox = [], 0.0, 0.0, 10.0
    for i in range(n):
        d = dt * (2.2 if i in drop_at else 1)
        t += d
        x += step + (jitter if i % 2 else -jitter)
        ox += obj_step
        out.append([t, [x, 0], [[1, ox, 5.0], [2, 100 - ox, 7.0]], missing * (i // 10), 1])
    return out


def test_analysis_and_verdict():
    r = websmooth.analyse(_samples())
    assert r['frames'] == 120 and r['dropped'] == 0 and r['cam_jitter'] == 0 and r['obj_jitter'] == 0 and r['missing_pct'] == 0 and r['ahead'] == 1
    assert abs(r['refresh_hz'] - 59.9) < 0.2
    r['latency_ms'], r['audio'] = 40, {'dropouts': 0}
    assert websmooth.verdict(r) == (True, [])
    r = websmooth.analyse(_samples(drop_at=(30, 70), jitter=0.4, missing=1))
    assert r['dropped'] == 2 and r['cam_jitter'] > 0.3 and r['missing_pct'] > 0
    r['latency_ms'], r['audio'] = 90, {'dropouts': 3}
    ok, fails = websmooth.verdict(r)
    assert not ok and len(fails) == 6 and any('90 ms' in f for f in fails) and any('dropouts 3' in f for f in fails)   # objects on a jittery camera jitter too
    r = websmooth.analyse(_samples(step=0.0))
    r['latency_ms'], r['audio'], r['latency_all'] = None, None, []
    ok, fails = websmooth.verdict(r)
    r['passed'], r['fails'] = ok, fails
    assert not ok and any('hardly moved' in f for f in fails) and any('no camera move' in f for f in fails)
    assert 'FAILED' in websmooth.format_result('chromium', r) and 'no sound hook' in websmooth.format_result('chromium', r)
    assert 'not available' not in websmooth.format_result('x', {'error': 'gone'}) and 'gone' in websmooth.format_result('x', {'error': 'gone'})


def _run(isolated, page='smooth-demo.html', **kw):
    srv = web.serve(WEB, 0, isolated=isolated)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        return websmooth.run('http://127.0.0.1:%d/%s' % (port, page), browsers=('chromium',), log=lambda *a: None, **kw)['chromium']
    finally:
        srv.shutdown()


def test_measure_the_synthetic_page_in_chromium():
    """With COOP/COEP the page's sound runs over shared memory from a worker: stalls of the main thread leave it alone."""
    pytest.importorskip('playwright')
    r = _run(True, seconds=3, stalls=3, stall_ms=150)
    assert 'error' not in r, r
    assert r['frames'] > 100 and r['cam_moving'] > 50 and r['latency_ms'] is not None
    assert r['audio'] and not r['audio']['simulated'] and r['audio']['dropouts'] == 0 and r['audio']['reserve_ms'] > 10, r['audio']
    assert r['passed'], r['fails']


def test_key_to_player_latency_on_the_scene_page():
    """1.5 (kit 0.9.16): a page with player() gets a key -> player latency beside key -> camera (reported, not judged);
    the scene page's frog leans into a held key."""
    pytest.importorskip('playwright')
    r = _run(True, page='scene-demo.html?s=2', seconds=2, stalls=1, stall_ms=50)
    assert 'error' not in r, r
    assert r['player_ms'] is not None and r['player_ms'] < 120 and len(r['player_all']) >= 3, r
    assert 'key -> player' in websmooth.format_result('chromium', r)
    assert 'p[2] !== p0[2]' in websmooth.PLAYER_JS                                        # 1.5.1 (KIT-GAPS 53): a change of the player's image counts too
    r0 = _run(True, page='smooth-demo.html', seconds=2, stalls=1, stall_ms=50)
    assert r0['player_ms'] is None and 'key -> player' not in websmooth.format_result('chromium', r0)


def test_messages_mode_runs_dry_under_stalls():
    """Without shared memory the page feeds the sound by messages: a 150 ms stall is longer than the 50 ms reserve."""
    pytest.importorskip('playwright')
    r = _run(False, seconds=2, stalls=3, stall_ms=150)
    assert 'error' not in r, r
    assert r['audio'] and not r['audio']['simulated'] and r['audio']['dropouts'] >= 1 and not r['passed']
    assert any('dropouts' in f for f in r['fails'])


def test_cli_smooth_needs_a_url():
    assert cli.main(['web', 'smooth']) != 0


def test_a_change_of_speed_is_no_jitter():
    """G43 (Alien Breed II): a camera at 1.66 px per display frame, then 0.83 (catching up with the player) has a speed
    deviation of 0.415 px but no jitter; a single uneven step is jitter."""
    steps = [1.66] * 60 + [0.83] * 60
    assert abs(websmooth._dev(steps) - 0.415) < 1e-9 and websmooth.jitter(steps) == (0.0, 0.0)
    bumpy = [1.0] * 30
    bumpy[15] = 1.5
    m, x = websmooth.jitter(bumpy)
    assert x == 0.5 and 0 < m < 0.05
    assert websmooth.jitter([1.4, 0.6] * 20)[0] > 0.7                            # alternating steps are jitter
    t, x0, samples = 0.0, 0.0, []
    for st in [0.0] * 5 + [1.66] * 60 + [0.0] * 3 + [0.83] * 60:                     # a stop between the stretches
        t += 16.7
        x0 += st
        samples.append([t, [x0, 0], None, None, None])
    r = websmooth.analyse(samples)
    assert r['cam_dev'] > 0.4 and r['cam_jitter'] == 0 and r['cam_moving'] == 120


def test_objects_judged_on_the_screen():
    """G44 (Alien Breed II): the camera scrolls 1.66 px per frame (fractional), the objects are drawn on whole device
    pixels (S = 2): one standing on the terrain and one walking 0.5 px per frame have steps on the screen within 1/S of
    each other - no jitter; an animation frame's 3 px offset is a jump, not jitter; without the scale they jitter."""
    t, cam, samples = 0.0, 0.0, []
    for i in range(120):
        t += 16.7
        cam -= 1.66
        drawn = lambda wx: round((wx - cam) * 2) / 2 + cam                            # where it is drawn, as world x
        oy = 50.0 + (3.0 if (i // 30) % 2 else 0.0)                                   # animation: 3 px every 30 frames
        samples.append([t, [cam, 0.0], [[7, drawn(100.0), oy], [8, drawn(140.0 + 0.5 * i), 60.0]], 0, 0])
    r = websmooth.analyse(samples, scale=2)
    assert r['obj_jitter'] == 0 and r['cam_jitter'] < 1e-6
    assert websmooth.analyse(samples)['obj_jitter'] > 0.05


def test_gaps_outside_the_game_are_not_judged():
    """1.2 (Alien Breed II): a map fly-over after a death (ready() false) is a gap: no dropped frame, no step across it."""
    t, x, samples = 0.0, 0.0, []
    for i in range(100):
        t += 16.7
        if 40 <= i < 70:
            if samples[-1] is not None:
                samples.append(None)
            x += 50.0                                                                 # the camera jumps meanwhile
            continue
        x += 1.0
        samples.append([t, [x, 0.0], None, 3, 1])
    r = websmooth.analyse(samples)
    assert r['gaps'] == 1 and r['frames'] == 70 and r['dropped'] == 0 and r['cam_jitter'] == 0 and r['missing_pct'] == 0


def test_renderer_load_and_gpu_flags():
    assert websmooth.load_average() is None or websmooth.load_average() >= 0
    assert '--use-angle=metal' in websmooth.GPU_ARGS['chromium'] and 'UNMASKED_RENDERER_WEBGL' in websmooth.RENDERER_JS
    r = {'passed': True, 'fails': [], 'frames': 10, 'refresh_hz': 60, 'dropped': 0, 'cam_jitter': 0, 'cam_jitter_max': 0, 'cam_moving': 9,
         'cam_dev': 0, 'obj_jitter': 0, 'missing_pct': 0, 'latency_ms': 40, 'latency_all': [40], 'audio': None,
         'renderer': 'ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))', 'load': [1.0, 1.5], 'notes': ['WebGL drawn in software']}
    line = websmooth.format_result('chromium', r)
    assert 'SwiftShader' in line and 'load 1.0 -> 1.5' in line and 'software' in line


def test_without_interpolation_jitter_is_reported_not_judged():
    """1.4 (Superfrog KIT-GAPS 38): an original mode draws a 50 Hz game's frames as they are - on a 60 Hz display every
    sixth display frame repeats the last game frame. The camera's 0 step ends a stretch of motion (its stretches are
    even), but an object moving on the screen steps 1 1 1 1 1 0 - jitter. With interp false the jitter and the missing
    passes are reported only; dropped frames, the latency and the sound still fail."""
    steps = [0.0 if i % 6 == 5 else 2.0 for i in range(120)]
    t, x, smp = 0.0, 0.0, []
    for i, st in enumerate(steps):
        t += 16.7
        x += st
        smp.append([t, [x, 0], [[1, 1.5 * x + 10, 5.0]], i // 4, 1])      # the object runs 1 px per game frame on the screen
    r = websmooth.analyse(smp)
    assert r['cam_jitter'] == 0 and r['obj_jitter'] > 0.1 and r['missing_pct'] > 0
    snd = {'reserve_ms': 30, 'latency_ms': 20, 'dropouts': 0, 'stalls': '10 x 150 ms', 'simulated': False}
    r.update(latency_ms=40, latency_all=[40], audio=snd)
    ok, fails = websmooth.verdict(r)
    assert not ok and any('object jitter' in f for f in fails) and any('missing' in f for f in fails)
    r['interp'] = False
    assert websmooth.verdict(r) == (True, [])
    r['passed'], r['fails'] = True, []
    assert 'not judged: no interpolation' in websmooth.format_result('chromium', r)
    r.update(dropped=3, latency_ms=95, audio=dict(snd, dropouts=2))
    ok, fails = websmooth.verdict(r)
    assert not ok and len(fails) == 3 and not any('jitter' in f or 'missing' in f for f in fails)


def test_cli_smooth_has_no_interp():
    assert cli.build_parser().parse_args(['web', 'smooth', 'http://x/', '--no-interp']).no_interp
    assert not cli.build_parser().parse_args(['web', 'smooth', 'http://x/']).no_interp


def test_measure_the_synthetic_page_without_interpolation():
    """The synthetic page with ?interp=0 says so by the hook: its objects' 50-on-60 steps on the screen are jitter,
    reported and not judged; the same page interpolating meets the limit."""
    pytest.importorskip('playwright')
    r = _run(True, page='smooth-demo.html?interp=0', seconds=3, stalls=2, stall_ms=100)
    assert 'error' not in r, r
    assert r['interp'] is False and r['obj_jitter'] > LIM, (r['obj_jitter'], r['fails'])
    assert not any('jitter' in f or 'missing' in f for f in r['fails']), r['fails']
    r2 = _run(True, seconds=3, stalls=2, stall_ms=100)
    assert r2['interp'] is True and r2['obj_jitter'] < LIM and r2['cam_jitter'] < LIM, (r2['obj_jitter'], r2['cam_jitter'])


LIM = websmooth.LIMITS['cam_jitter']


def test_a_vertical_scroller_with_the_keys_on_the_player():
    """1.6 (kit 1.0.27, Xenon 2 KIT-GAP 7): the camera judged on y, the key latency on the player, and an original camera
    that moves 1 px every 4 frames is reported, not failed, without interpolation."""
    smp = [[i * 16.7, [0, 4500 - i * 0.25], None, None, None] for i in range(200)]          # smooth: y only
    r = websmooth.analyse(smp, axis=1)
    assert r['axis'] == 'y' and r['cam_moving'] > 150 and r['cam_jitter'] < 0.05
    assert websmooth.analyse(smp)['cam_moving'] == 0                                       # judged on x it would not move
    r.update(latency_on='player', latency_ms=None, player_ms=40.0, audio=None)
    assert websmooth.verdict(r) == (True, [])
    assert websmooth.verdict(dict(r, player_ms=None))[1] == ['no player move after the key']
    assert websmooth.verdict(dict(r, player_ms=90.0))[1] == ['key -> player 90 ms']
    orig = [[i * 16.7, [0, 4500 - (i // 4)], None, None, None] for i in range(200)]        # original: 1 px every 4 frames
    r = websmooth.analyse(orig, axis=1)
    r.update(interp=False, latency_on='player', latency_ms=None, player_ms=40.0, audio=None)
    assert r['cam_moving'] == 0 and websmooth.verdict(r) == (True, [])
    assert websmooth.verdict(dict(r, interp=True))[1][0].startswith('the camera hardly moved')
    assert 'camera (y) jitter' in websmooth.format_result('chromium', dict(r, passed=True, fails=[], latency_all=[], player_all=[]))


def test_keys_on_the_player_in_the_browser():
    """1.6: keys_move='player' - no camera probe, the verdict takes key -> player."""
    pytest.importorskip('playwright')
    r = _run(True, page='scene-demo.html?s=2', seconds=2, stalls=1, stall_ms=50, keys_move='player')
    assert 'error' not in r, r
    assert r['latency_on'] == 'player' and r['latency_ms'] is None and r['latency_all'] == []
    assert r['player_ms'] is not None and not any('move after the key' in f for f in r['fails']), r['fails']


def test_the_games_own_latency_is_not_the_pages():
    """1.7 (kit 1.0.29, Xenon 2 KIT-GAP 9): a game that reads the joystick once per pass is 60-100 ms late on its own; the
    limit applies to what the page adds."""
    r = {'dropped': 0, 'cam_moving': 0, 'interp': False, 'latency_on': 'player', 'latency_ms': None, 'player_ms': 140.0, 'audio': None}
    assert websmooth.verdict(r)[1] == ['key -> player 140 ms']
    assert websmooth.verdict(dict(r, game_latency_ms=80.0)) == (True, [])                       # 60 ms added by the page
    assert websmooth.verdict(dict(r, game_latency_ms=60.0))[1] == ["key -> player 140 ms, 80 over the game's own 60"]
    line = websmooth.format_result('chromium', dict(r, game_latency_ms=80.0, passed=True, fails=[], frames=1, refresh_hz=60, cam_jitter=0, cam_jitter_max=0,
                                                    cam_dev=0, obj_jitter=0, missing_pct=None, latency_all=[], player_all=[140.0]))
    assert "(the game's own 80 ms)" in line


def test_a_camera_jump_ends_a_stretch():
    """1.7.1 (kit 1.0.31, Xenon 2 KIT-GAP 11): a respawn puts the camera back 108 px in one step; that step and its
    neighbours are not camera jitter."""
    ys, y = [], 4500.0
    for i in range(300):
        y += 108 if i == 150 else -0.278
        ys.append(y)
    smp = [[i * 16.67, [0, v], None, None, None] for i, v in enumerate(ys)]
    r = websmooth.analyse(smp, axis=1)
    assert r['cam_jitter'] < 0.01 and r['cam_jitter_max'] < 0.01 and r['cam_moving'] >= 290


def test_init_script_runs_before_the_page_and_headed_options_parse(tmp_path):
    """1.8 (kit 1.0.83): `init` runs in the page before its own scripts (a page's mode button to click, localStorage to
    set); --headed / --channel / --init reach run() (a headed Chrome is not run here)."""
    pytest.importorskip('playwright')
    init = "addEventListener('load', () => { const st = WBLONGRUN.status; WBLONGRUN.status = () => 'init ran: ' + st(); });"
    r = _run(True, 'scene-demo.html?s=2', seconds=2, stalls=1, stall_ms=50, init=init)
    assert 'error' not in r and r['status'].startswith('init ran: frames'), r.get('status')
    f = tmp_path / 'init.js'
    f.write_text(init)
    a = cli.build_parser().parse_args(['web', 'smooth', 'http://x/', '--headed', '--channel', 'chrome', '--init', '@' + str(f)])
    assert a.headed and a.channel == 'chrome' and a.init == '@' + str(f)
    assert websmooth.HEADED_ARGS['chromium'][0] == '--disable-backgrounding-occluded-windows'


def test_holds_a_standstill_inside_a_motion():
    """websmooth 1.10 (kit 1.0.84, SWIV): a moving object that stands still for 1-3 display frames between steps of one
    direction and then catches up is a hold; an even motion, a change of speed, a stop and a turn are not."""
    even = [2.5] * 60
    hitch = []
    for k in range(6):                                             # stands 2 frames every 10, then 3 steps in one
        hitch += [2.5] * 7 + [7.5, 0.0, 0.0]
    stop = [2.5] * 20 + [0.0] * 20 + [2.5] * 20
    turn = [2.5] * 20 + [0.0] + [-2.5] * 20
    slow = [2.5] * 20 + [1.2] * 20 + [2.5] * 20
    assert websmooth.holds(even) == (0, 48)
    h, m = websmooth.holds(hitch)
    assert h >= 8 and m > 40
    assert websmooth.holds(stop)[0] == 0 and websmooth.holds(turn)[0] == 0 and websmooth.holds(slow)[0] == 0


def test_holds_judged_for_objects_and_the_player():
    """The samples' sixth element is the player as drawn (player() on the screen); its holds and the objects' are judged per
    mille of their moving frames (limit 0.5); the jitter leaves the catch-up out as a jump, so it alone passes."""
    def run(hitch):
        out, t, ox, px = [], 0.0, 10.0, 50.0
        for i in range(400):
            t += 16.7
            st = (7.5 if i % 10 == 7 else 0.0 if i % 10 in (8, 9) else 2.5) if hitch else 2.5
            ox += st
            px += st
            out.append([t, [0, i * 0.25], [[1, ox, 5.0 + i * 0.25], [2, 900 - ox, 7.0 + i * 0.25]], 0, 1, [px % 300, 100.0]])
        return websmooth.analyse(out, axis=1)
    ok = run(False)
    assert ok['obj_holds'] == 0 and ok['player_holds'] == 0 and ok['obj_hold_moving'] > 600 and ok['player_moving'] > 300
    bad = run(True)
    assert bad['obj_jitter'] < 0.05                               # the catch-up is a jump to the jitter
    assert bad['obj_holds_pm'] > 50 and bad['player_holds_pm'] > 50
    bad['latency_ms'], bad['audio'], bad['latency_on'] = 40, None, 'camera'
    passed, fails = websmooth.verdict(bad)
    assert not passed and any('objects stood still' in f for f in fails) and any('the player stood still' in f for f in fails)
    ok['latency_ms'], ok['audio'] = 40, None
    assert websmooth.verdict(ok)[0], websmooth.verdict(ok)
    ok['passed'], ok['fails'], ok['latency_all'] = True, [], []
    assert 'player holds 0.0 per mille' in websmooth.format_result('chromium', ok)
    r = websmooth.analyse([[i * 16.7, [0, i * 0.25], [[1, i * 2.5, 5.0]], 0, 1] for i in range(100)], axis=1)   # no sixth element
    assert r['player_moving'] == 0 and r['player_holds_pm'] == 0.0


def test_the_pages_own_drawing_time_is_reported():
    """1.11 (SWIV: its JavaScript picture draws the scene's composition - cam() and objs() are the same on both paths, the
    drawing's main-thread time is what differs): drawMs() as the seventh element -> draw_ms [median, 95 %, max] and
    draw_over (frames over half a display interval), reported, not judged."""
    smp = _samples()
    for i, s in enumerate(smp):
        s.extend([None, 0.5 if i % 20 else 9.5])
    r = websmooth.analyse(smp)
    assert r['draw_ms'] == [0.5, 9.5, 9.5] and r['draw_over'] == 6
    assert websmooth.verdict(r, keys=False)[0]
    assert websmooth.analyse(_samples())['draw_ms'] is None
    r.update({'passed': True, 'fails': [], 'latency_ms': None, 'latency_all': [], 'audio': None})
    assert 'drawing 0.5 / 9.5 / 9.5 ms' in websmooth.format_result('chromium', r)


def _marks(n, hz=60.0, dev=0.0, seed=5, whole=0.0):
    """Marks of a browser: display frames 1000 / hz apart, every mark its frame's time + a normal deviation, rounded."""
    import random
    r = random.Random(seed)
    out = [1000 + i * 1000.0 / hz + (r.gauss(0, dev) if dev else 0.0) for i in range(n)]
    return [round(m / whole) * whole for m in out] if whole else out


def test_a_step_per_display_frame_beside_the_step_per_mark():
    """websmooth 1.13 (kit 1.26.0, Shadow of the Beast III's KIT-GAP G26): the marks are not the display. A page that
    draws by the marks (camera = speed x mark) is even by the marks and uneven per display frame; a page on the
    display's rhythm (camera = speed x the frame's own time) the other way round. Each is judged on its better basis and
    carries both numbers; exact marks give the marks' basis and the numbers of 1.12; a fixed basis judges on it."""
    P, v = 1000 / 60, 0.25                                            # 0.25 px a ms: 4.17 px a display frame
    marks = _marks(600, dev=0.45)
    by_marks = [[m, [v * (m - 1000), 0], None, 0, 1] for m in marks]
    by_frames = [[m, [v * i * P, 0], None, 0, 1] for i, m in enumerate(marks)]
    a, b = websmooth.analyse(by_marks), websmooth.analyse(by_frames)
    assert a['basis'] == 'marks' and a['cam_jitter'] < 0.001 and a['cam_jitter'] == a['cam_jitter_marks'] and a['cam_jitter_frames'] > 0.1
    assert b['basis'] == 'frames' and b['cam_jitter'] < 0.001 and b['cam_jitter'] == b['cam_jitter_frames'] and b['cam_jitter_marks'] > 0.1
    assert 0.5 < a['mark_dev_ms'] < 0.8 and a['mark_dev_ms'] == b['mark_dev_ms']          # the intervals: two marks' deviations
    assert a['cam_jitter_max_frames'] > 0.3 and b['cam_jitter_max'] == b['cam_jitter_max_frames'] < 0.001
    assert websmooth.verdict(dict(a, interp=True), keys=False)[0] and websmooth.verdict(dict(b, interp=True), keys=False)[0]
    fa, fb = websmooth.analyse(by_marks, basis='frames'), websmooth.analyse(by_frames, basis='marks')
    assert fa['basis'] == 'frames' and fa['cam_jitter'] == a['cam_jitter_frames'] and fb['basis'] == 'marks' and fb['cam_jitter'] == b['cam_jitter_marks']
    ok, fails = websmooth.verdict(dict(fa, interp=True), keys=False)
    assert not ok and fails[0].startswith('camera jitter')
    # the note: even by the marks, over the limit per display frame - and none the other way round or with exact marks
    assert 'per display frame' in websmooth.basis_notes(a)[0] and "display: 'even'" in websmooth.basis_notes(a)[0]
    assert websmooth.basis_notes(b) == [] and websmooth.basis_notes(fa) == []
    exact = [[1000 + i * P, [v * i * P, 0], None, 0, 1] for i in range(600)]
    e = websmooth.analyse(exact)
    assert e['basis'] == 'marks' and e['cam_jitter'] == e['cam_jitter_marks'] and e['cam_jitter_frames'] < 1e-6 and e['mark_dev_ms'] == 0 and websmooth.basis_notes(e) == []
    # whole milliseconds (WebKit): 16, 17, 17 - the same two pages
    wm = _marks(600, whole=1.0)
    w1 = websmooth.analyse([[m, [v * (m - 1000), 0], None, 0, 1] for m in wm])
    w2 = websmooth.analyse([[m, [v * i * P, 0], None, 0, 1] for i, m in enumerate(wm)])
    assert w1['basis'] == 'marks' and w1['cam_jitter_frames'] > 0.05 and w2['basis'] == 'frames' and w2['cam_jitter'] < 0.001


def test_per_display_frame_a_dropped_frame_counts_for_two_and_objects_follow_the_basis():
    """Two display frames between two samples: the step is two frames' worth on both bases. The objects, the holds and the
    back steps are judged on the basis the camera chose; a run whose camera stands chooses by its objects."""
    P, v = 1000 / 60, 0.25
    marks = _marks(600, dev=0.45)
    keep = [i for i in range(600) if i % 97 != 50]                    # every 97th display frame dropped
    s = [[marks[i], [v * i * P, 0], [[1, v * i * P + 100 + 0.12 * i * P, 50]], 0, 1] for i in keep]   # an object 2 px a frame on the screen
    r = websmooth.analyse(s)
    assert r['basis'] == 'frames' and r['dropped'] == 6 and r['cam_jitter'] < 0.001 and r['obj_jitter'] < 0.001 and r['obj_jitter'] == r['obj_jitter_frames']
    assert r['obj_jitter_marks'] > 0.03 and r['cam_jitter_marks'] > 0.1
    still = [[marks[i], [0, 0], [[1, 100 + 0.12 * i * P, 50]], 0, 1] for i in range(600)]
    q = websmooth.analyse(still)
    assert q['cam_moving'] == 0 and q['basis'] == 'frames' and q['obj_jitter'] < 0.001 and q['obj_jitter_marks'] > 0.03


def test_report_and_cli_name_the_basis(tmp_path, capsys):
    """The report shows the other basis when the two differ, and the note; --basis fixes it (also for --samples)."""
    P, v = 1000 / 60, 0.25
    marks = _marks(600, dev=0.45)
    f = tmp_path / 'm.json'
    f.write_text(json.dumps({'samples': [[m, [v * (m - 1000), 0], None, 0, 1] for m in marks]}))
    assert cli.main(['web', 'smooth', '--samples', str(f)]) == 0
    out = capsys.readouterr().out
    assert 'PASSED' in out and 'by the marks' in out and 'per display frame 0.' in out and "display: 'even'" in out
    assert cli.main(['web', 'smooth', '--samples', str(f), '--basis', 'frames']) == 1
    out = capsys.readouterr().out
    assert 'FAILED' in out and 'camera jitter' in out and 'per display frame' in out
    g = tmp_path / 'e.json'
    g.write_text(json.dumps({'samples': [[1000 + i * P, [v * i * P, 0], None, 0, 1] for i in range(600)]}))
    assert cli.main(['web', 'smooth', '--samples', str(g)]) == 0
    out = capsys.readouterr().out
    assert 'by the marks' not in out and 'per display frame' not in out          # exact marks: the line of 1.12


def test_the_displays_rhythm_on_the_page():
    """smooth-demo.html?even=1: wb-takt 1.9's display: 'even' on a page in a browser - every limit met, as without it."""
    pytest.importorskip('playwright')
    r = _run(True, page='smooth-demo.html?even=1', seconds=3, stalls=2, stall_ms=100)
    assert 'error' not in r, r
    assert r['passed'], r['fails']
    assert r['basis'] in ('marks', 'frames') and r['cam_jitter'] < 0.05 and 'mark_dev_ms' in r
