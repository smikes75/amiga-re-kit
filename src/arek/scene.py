"""arek scene analyse - the structure of a game's picture from one run of its host, with no hint from the game.

The host's trace driver records what the display was given and what it drew (``host_trace ... --displog PREFIX``,
docs/SCENE-ANALYSE.md); this module reads that log and tells:

- the layers: the rows that move as one piece, per source (a playfield, the extra planes of a score line, every sprite
  channel), their speed against the main band, what they are made of and whether the display scrolls them or the game
  draws them anew;
- the objects: rows whose picture moves by itself or changes (the player, enemies, animations);
- the colours the Copper rewrites while the picture is drawn, and whether they stand on the screen;
- the memory cells that go with a layer (the camera, a layer's counter), from a trace with the whole RAM per frame.

Everything is a measurement of the run: a layer the run never moves cannot be told from a fixed one, and a scroll that
never stops cannot be told from a frame counter - so the run should move the camera both ways across and down, and
stop. No game data, nothing inferred from names.

    frames, px = load(prefix)                 # PREFIX.dl + PREFIX.px
    r = analyse(prefix)                       # the whole report as a dict (json.dumps-able)
    print(format_report(r))
    open('scene-draft.js', 'w').write(adapter_js(r))

The pictures are compared with numpy (``pip install "amiga-re-kit[scene]"``)."""
import os
import struct
from collections import Counter, defaultdict
from fractions import Fraction

MAGIC = b'ARDL'
VERSION = 1
SEARCH_X, SEARCH_Y = 16, 8        # a layer's step per frame the comparison looks for: +-16 px across, +-8 rows down
MAIN_SHARE = 0.67                 # a row follows its source's main motion in this share of the frames that tell
MIN_FRAMES = 12                   # a row needs this many frames with a known shift to take part
AGREE = 0.9                       # rows of one band agree on this share of the frames both know
GAP = 4                           # rows without content a band may bridge
FETCH = struct.Struct('<HBBHhh9H6I')


class SceneError(ValueError):
    pass


def _np():
    try:
        import numpy
    except ImportError:
        raise SceneError('arek scene analyse compares pictures with numpy: pip install "amiga-re-kit[scene]" (or pip install numpy)')
    return numpy


# ------------------------------------------------------------------------------------------------ the display log
def load(prefix):
    """The display log of ``host_trace --displog PREFIX``.

    -> ``frames`` [{'frame', 'writes': [(line, cck, register, by the Copper, value)], 'fetch': {line: {...}}}] and
    ``px``, a numpy memmap (frames, lines) of rows ``i`` (the playfield's index before priorities; 253 no bitplane
    data, 254 not drawn, 255 outside the display window) and ``s`` (every sprite's two bits, channel k at bits 2k)."""
    np = _np()
    try:
        with open(prefix + '.dl', 'rb') as f:
            d = f.read()
    except OSError as e:
        raise SceneError('no display log %s.dl (%s): record one with host_trace ... --displog PREFIX' % (prefix, e.strerror))
    if d[:4] != MAGIC:
        raise SceneError('%s.dl is no display log (host_trace --displog)' % prefix)
    ver, lines, width = struct.unpack_from('<3H', d, 4)
    if ver != VERSION:
        raise SceneError('%s.dl: display log version %d, this kit reads %d' % (prefix, ver, VERSION))
    frames, wr, fe, i, n = [], [], {}, 10, len(d)
    try:
        while i < n:
            t = d[i]
            if t == 0x57:                                   # 'W'
                line, cck, off, val = struct.unpack_from('<4H', d, i + 1)
                wr.append((line, cck, off & 0x1fe, off >> 15, val)); i += 9
            elif t == 0x4c:                                 # 'L'
                v, npl, hr, nw, b0, b1, con0, con1, con2, m1, m2, ddf0, ddf1, diw0, diw1, *pt = FETCH.unpack_from(d, i + 1)
                fe[v] = dict(n=npl, hr=hr, nw=nw, base=(b0, b1), con0=con0, con1=con1, con2=con2, mod=(m1, m2), ddf=(ddf0, ddf1), diw=(diw0, diw1), pt=pt)
                i += 1 + FETCH.size
            elif t == 0x45:                                 # 'E'
                frames.append(dict(frame=struct.unpack_from('<I', d, i + 1)[0], writes=wr, fetch=fe)); wr, fe = [], {}; i += 5
            else:
                raise SceneError('%s.dl: unknown record %r at offset %d' % (prefix, bytes([t]), i))
    except struct.error:
        pass                                                # a run that was stopped in mid-frame: the whole frames count
    dt = np.dtype([('i', 'u1', width), ('s', '<u2', width)])
    try:
        rows = os.path.getsize(prefix + '.px') // dt.itemsize
    except OSError as e:
        raise SceneError('no pictures %s.px (%s)' % (prefix, e.strerror))
    nf = min(len(frames), rows // lines)
    if not nf:
        raise SceneError('%s holds no whole frame' % prefix)
    px = np.memmap(prefix + '.px', dtype=dt, mode='r', shape=(nf * lines,))
    return frames[:nf], px.reshape(nf, lines)


def window(px, frames=None):
    """The display window as most of the sampled frames have it: (first row, last row, first column, last column)."""
    np = _np()
    seen = Counter()
    for k in range(1, len(px), max(1, len(px) // 40)):
        ok = px[k]['i'] < 253
        if not ok.any():
            continue
        rows, cols = np.nonzero(ok.any(1))[0], np.nonzero(ok.any(0))[0]
        seen[(int(rows.min()), int(rows.max()), int(cols.min()), int(cols.max()))] += 1
    if not seen:
        hires = frames and any(r['hr'] for fr in frames[::max(1, len(frames) // 20)] for r in fr['fetch'].values())
        raise SceneError('the run shows a hires picture: scene analyse reads lowres pictures only' if hires else
                         'no frame of the run shows bitplane data: nothing to analyse (is the game showing a picture in these frames?)')
    return seen.most_common(1)[0][0]


def sources(px, frames, win):
    """The pictures the layers are looked for in, each (frames, rows, columns) of small numbers with 0 = nothing:
    'PF' (the playfield's index), or 'PF1' / 'PF2' of a dual playfield; 'PF+' - the planes that only some lines fetch
    over the picture's own (a score line in a fifth plane); 'SPR0'..'SPR7' - every sprite channel by itself, as layers
    of sprites lie over each other. -> the pictures and the bitplanes (0-5) of every playfield source."""
    np = _np()
    v0, v1, x0, x1 = win
    I = np.array(px['i'][:, v0:v1 + 1, x0:x1 + 1]); S = np.array(px['s'][:, v0:v1 + 1, x0:x1 + 1])
    dual = n = 0; counts = Counter()
    for fr in frames[::max(1, len(frames) // 50)]:
        for v, r in fr['fetch'].items():
            if v0 <= v <= v1:
                n += 1; dual += bool(r['con0'] & 0x400); counts[r['n']] += 1
    out, planes = {}, {}
    I0 = np.where(I >= 253, 0, I).astype(np.uint8)
    if n and dual > n / 2:
        out['PF1'] = ((I0 & 1) | ((I0 >> 1) & 2) | ((I0 >> 2) & 4)).astype(np.uint8); planes['PF1'] = [0, 2, 4]
        out['PF2'] = (((I0 >> 1) & 1) | ((I0 >> 2) & 2) | ((I0 >> 3) & 4)).astype(np.uint8); planes['PF2'] = [1, 3, 5]
    else:
        n0 = counts.most_common(1)[0][0] if counts else 6
        more = sum(c for k, c in counts.items() if k > n0)
        if 0 < n0 < 6 and more > 0.005 * n:
            out['PF'] = (I0 & ((1 << n0) - 1)).astype(np.uint8); planes['PF'] = list(range(n0))
            out['PF+'] = (I0 >> n0).astype(np.uint8); planes['PF+'] = list(range(n0, 6))
        else:
            out['PF'] = I0; planes['PF'] = list(range(6))
    for k in range(8):
        c = ((S >> (2 * k)) & 3).astype(np.uint8)
        if c.any(axis=(1, 2)).mean() > 0.02:
            out['SPR%d' % k] = c
    return out, planes


# ------------------------------------------------------------------------------------------------ how every row moved
def shifts(L):
    """L (frames, rows, columns) -> per frame and row: ``mx``, ``my`` (the row's picture moved right by mx and down by
    my since the frame before), ``q`` (pixels that do not fit that shift), ``hi`` (how many more do not fit the next
    best shift across - 0: the row cannot tell), ``nz`` (pixels of content)."""
    np = _np()
    F, R, W = L.shape
    D, T = SEARCH_X, SEARCH_Y
    if W <= 4 * D:
        raise SceneError('the display window is %d px wide: too narrow to follow a layer' % W)
    cand = sorted(((my, mx) for my in range(-T, T + 1) for mx in range(-D, D + 1)), key=lambda c: (abs(c[0]), abs(c[1]), c))
    cmy = np.array([c[0] for c in cand]); cmx = np.array([c[1] for c in cand])
    mxs = np.zeros((F, R), np.int8); mys = np.zeros((F, R), np.int8); q = np.full((F, R), 9999, np.int32)
    hi = np.zeros((F, R), np.int32); nz = np.zeros((F, R), np.int32)
    BIG = 1 << 20
    ar = np.arange(R)
    for f in range(1, F):
        B = L[f][:, D:W - D]; A = L[f - 1]
        nz[f] = (B != 0).sum(1)
        live = np.nonzero((nz[f] > 0) | A.any(1))[0]
        if not len(live):
            q[f] = 0; continue
        m = np.full((len(cand), R), BIG, np.int32)
        r0, r1 = max(0, int(live[0]) - T), min(R, int(live[-1]) + T + 1)      # a sprite's rows: the others are empty in both frames
        m[:, :r0] = 0; m[:, r1:] = 0
        for ci, (my, mx) in enumerate(cand):
            lo, up = max(r0, my), min(r1, R + my)           # rows v with 0 <= v - my < R
            if lo < up:
                m[ci, lo:up] = (B[lo:up] != A[lo - my:up - my, D - mx:W - D - mx]).sum(1)
        b = m.argmin(0); mb = m[b, ar]
        mxs[f] = cmx[b]; mys[f] = cmy[b]; q[f] = mb
        other = (cmy[:, None] == cmy[b][None, :]) & (cmx[:, None] != cmx[b][None, :])
        hi[f] = np.where(other, m, BIG).min(0) - mb
    return mxs, mys, q, hi, nz


def _known(q, hi, nz, W):
    """A row's shift is known: one shift fits better than the others, and what does not fit it is small against the
    row's content (an animated sprite does not move as a row)."""
    np = _np()
    return (hi >= 2) & (q <= np.maximum(1, np.minimum(W // 50, nz // 16)))


def _consensus(mx, my, kn, rows, wt=None):
    """Per frame the shift most of the rows measured -> cx, cy, how many rows measured it (with ``wt``, a weight per
    frame and row: the shift with most weight, its weight) and the frame's whole count / weight."""
    np = _np()
    F = mx.shape[0]; cx = np.zeros(F, np.int32); cy = np.zeros(F, np.int32); n = np.zeros(F, np.float64); tot = np.zeros(F, np.float64)
    code = (mx[:, rows].astype(np.int32) + 64) * 256 + (my[:, rows].astype(np.int32) + 64)
    k = kn[:, rows]; w = None if wt is None else wt[:, rows]
    for f in range(F):
        c = code[f][k[f]]
        if len(c):
            if w is None:
                vals, cnt = np.unique(c, return_counts=True)
            else:
                vals, inv = np.unique(c, return_inverse=True); cnt = np.bincount(inv, weights=w[f][k[f]])
            i = cnt.argmax()
            cx[f] = vals[i] // 256 - 64; cy[f] = vals[i] % 256 - 64; n[f] = cnt[i]; tot[f] = cnt.sum()
    return cx, cy, n, tot


def _segment(mx, my, kn):
    """Rows from the top down: a row joins the band above while it moves as that band's last rows do."""
    R = mx.shape[1]
    strong = kn.sum(0) >= MIN_FRAMES
    bands, cur, gap = [], [], 0
    for r in range(R):
        if not strong[r]:
            gap += 1
            if gap > GAP and cur:
                bands.append(cur); cur = []
            continue
        if cur:
            cx, cy, cn, _ = _consensus(mx, my, kn, cur[-6:])
            j = kn[:, r] & (cn > 0)
            if j.sum() < MIN_FRAMES or float(((mx[j, r] == cx[j]) & (my[j, r] == cy[j])).mean()) < AGREE:
                bands.append(cur); cur = []
        cur.append(r); gap = 0
    if cur:
        bands.append(cur)
    return bands


def _runs(rows, strong):
    """Rows (sorted) -> stretches; a stretch bridges up to GAP rows that are in no band (rows without content)."""
    out, cur = [], []
    for r in rows:
        if cur and (r - cur[-1] > GAP + 1 or any(strong[x] for x in range(cur[-1] + 1, r))):
            out.append(cur); cur = []
        cur.append(r)
    if cur:
        out.append(cur)
    return out


def _inside(mx, my, has, wt, rows, cx, cy, k):
    """What moves inside a band otherwise than the band: of the rows that have one best shift in a frame the band's
    step is known in, the ones with another shift. -> [{'dx', 'dy' (against the band, px a frame), 'share' (of the
    band's votes), 'rows': [first, last] (window rows, the middle 80 %)}] - a part of the picture that moves by itself
    (a waterfall), or at another speed when the band's own speed does not change."""
    np = _np()
    rows = np.asarray(rows)
    sel = has[:, rows] & k[:, None]
    dx = mx[:, rows].astype(np.int32) - cx[:, None]; dy = my[:, rows].astype(np.int32) - cy[:, None]
    off = sel & ((dx != 0) | (dy != 0))
    w = wt[:, rows]; tot = float(w[sel].sum())
    if off.sum() < 60 or tot <= 0:
        return []
    code = (dx[off] + 64) * 256 + (dy[off] + 64)
    vals, inv = np.unique(code, return_inverse=True); ws = np.bincount(inv, weights=w[off])
    rr = np.broadcast_to(rows[None, :], off.shape)[off]
    out = []
    for i in ws.argsort()[::-1][:2]:
        if ws[i] >= 0.08 * tot and (inv == i).sum() >= 60:
            at = np.sort(rr[inv == i])
            out.append(dict(dx=int(vals[i] // 256 - 64), dy=int(vals[i] % 256 - 64), share=round(float(ws[i] / tot), 3),
                            rows=[int(at[len(at) // 10]), int(at[len(at) * 9 // 10])]))
    fastf = np.abs(cx) >= 4                                 # frames in which a part at another speed shows: 3/4 of 4 px is a px less
    fast = off & fastf[:, None] & (dy == 0)
    totf = float(w[sel & fastf[:, None]].sum())
    if not out and fast.sum() >= 60 and totf > 0:
        q8 = np.rint(8.0 * mx[:, rows][fast] / np.broadcast_to(cx[:, None], fast.shape)[fast]).astype(np.int64)
        okq = (q8 >= 0) & (q8 < 8)
        if okq.sum() >= 60:
            ws = np.bincount(q8[okq], weights=w[fast][okq], minlength=8); rr = np.broadcast_to(rows[None, :], off.shape)[fast][okq]
            for i in ws.argsort()[::-1][:2]:
                if ws[i] >= 0.08 * totf:
                    at = np.sort(rr[q8[okq] == i])
                    out.append(dict(ratio=i / 8.0, share=round(float(ws[i] / totf), 3), rows=[int(at[len(at) // 10]), int(at[len(at) * 9 // 10])]))
    return out


def display_scroll(frames, win, k0):
    """What the display itself did to every row of the window between two frames: the shift of the picture its bitplane
    pointer (plane k0) and BPLCON1 give. -> hx, hy (frames, rows; right / down as the measured shifts), ok (both frames
    fetched the row and the step is a small one - not a ring's wrap passing the row), and the distance of two buffers
    shown in turn (0: one buffer)."""
    np = _np()
    v0, v1 = win[0], win[1]; R = v1 - v0 + 1; F = len(frames)
    P = np.full((F, R), -1, np.int64); B = np.zeros((F, R), np.int64)
    for f, fr in enumerate(frames):
        fe = fr['fetch']
        for r in range(R):
            x = fe.get(v0 + r)
            if x is not None and x['n'] > k0:
                P[f, r] = x['pt'][k0]; B[f, r] = x['base'][k0 & 1]
    ok = np.zeros((F, R), bool); ok[1:] = (P[1:] >= 0) & (P[:-1] >= 0)
    dp = np.zeros((F, R), np.int64); dp[1:] = P[1:] - P[:-1]
    db = np.zeros((F, R), np.int64); db[1:] = B[1:] - B[:-1]
    K = 0
    big = np.abs(dp[ok & (np.abs(dp) > 2048)])
    if len(big) >= 0.1 * ok.sum() and len(big):             # two buffers shown in turn: the pointers go back and forth by one distance
        K = int(np.median(big))
        if float((np.abs(big - K) < 1024).mean()) >= 0.8:
            dp = np.where(dp > K - 1024, dp - K, np.where(dp < -(K - 1024), dp + K, dp))
        else:
            K = 0
    stride = np.zeros(R, np.int64)                          # the bytes from a row to the next, as most frames have them
    both = (P[:, 1:] >= 0) & (P[:, :-1] >= 0)
    for r in range(R - 1):
        d = (P[:, r + 1] - P[:, r])[both[:, r]]
        if len(d):
            vals, cnt = np.unique(d, return_counts=True); stride[r] = vals[cnt.argmax()]
    stride[R - 1] = stride[R - 2] if R > 1 else 0
    told = np.zeros(R, np.int64)                            # what the row's own fetch says: its words and its modulo
    for r in range(R):
        c = Counter()
        for fr in frames[::max(1, F // 40)]:
            x = fr['fetch'].get(v0 + r)
            if x is not None and x['n'] > k0:
                m = x['mod'][k0 & 1]
                c[2 * x['nw'] + (m - 65536 if m >= 32768 else m)] += 1
        if c:
            told[r] = c.most_common(1)[0][0]
    for r in range(1, R):                                   # the last row of a band: the next row has pointers of its own
        if stride[r] != told[r] and stride[r - 1] == told[r - 1] and told[r] == told[r - 1]:
            stride[r] = told[r]
    bits = db - 8 * dp
    st = np.where(stride > 0, stride, 1)[None, :]
    rows = np.where(stride[None, :] > 0, np.rint(bits / (8.0 * st)), 0).astype(np.int64)
    hx = bits - rows * 8 * st; hy = rows
    ok &= (np.abs(hy) <= 16) & (np.abs(hx) <= 64)
    return np.where(ok, hx, 0).astype(np.int32), np.where(ok, hy, 0).astype(np.int32), ok, K


def _chains(hx, hy, hok):
    """The rows the display scrolls together: groups of rows whose pointers and BPLCON1 step alike over the run (a
    Copper list gives every band pointers of its own). -> [(rows, Hx, Hy, Hk)] of the groups that move."""
    np = _np()
    R = hx.shape[1]
    code = np.where(hok, (hx.astype(np.int64) + 512) * 4096 + (hy.astype(np.int64) + 512), -1)
    moves = hok & ((hx != 0) | (hy != 0))
    groups = []
    for r in range(R):
        if moves[:, r].sum() < MIN_FRAMES:
            continue
        for g in groups:
            for o in (g[-1], g[0]):
                j = (code[:, r] >= 0) & (code[:, o] >= 0) & (moves[:, r] | moves[:, o])
                if j.sum() >= MIN_FRAMES and float((code[j, r] == code[j, o]).mean()) >= 0.9:
                    break
            else:
                continue
            g.append(r); break
        else:
            groups.append([r])
    out = []
    for g in groups:
        Hx, Hy, Hn, Ht = _consensus(hx, hy, hok, g)
        Hk = (Ht > 0) & (Hn >= 0.5 * Ht)
        out.append((g, np.where(Hk, Hx, 0).astype(np.int32), np.where(Hk, Hy, 0).astype(np.int32), Hk))
    return out


def find_bands(res, W, frames=None, win=None, planes=None):
    """The bands of every source and what each is: a layer (fixed, with the main band, by itself) or objects.

    A playfield first gets its main motion and the rows that follow it; the other rows are cut into bands from the top
    down, as a sprite channel's are. The main motion is the display's own scroll (bitplane pointers and BPLCON1) when
    the rows' pictures bear it out: a bitmap the display scrolls is one layer, whatever moves inside it (a waterfall
    that out-votes the camera where the sky is flat) - less its rows that stand on the screen (a score drawn into it
    anew every frame). Else it is the shift most of the source's information has, every row with one best shift voting
    with the weight of how clearly it tells."""
    np = _np()
    out = []
    for name, (mx, my, q, hi, nz) in res.items():
        F, R = mx.shape
        kn = _known(q, hi, nz, W); kn[0] = False
        has = hi >= 2; has[0] = False
        wt = np.minimum(hi, 64) * has
        src = 'SPR' if name[:3] == 'SPR' else name; ch = [int(name[3:])] if name[:3] == 'SPR' else []
        Mx, My, Mn, Mt = _consensus(mx, my, has, list(range(R)), wt)
        medt = float(np.median(Mt[Mt > 0])) if (Mt > 0).any() else 0.0
        Mk = (Mt > 0) & (Mn >= 0.3 * Mt) & (Mt >= 0.2 * medt)
        Mx = np.where(Mk, Mx, 0); My = np.where(Mk, My, 0)
        hk = has & Mk[:, None]
        same = (mx == Mx[:, None]) & (my == My[:, None])
        # the frames that tell: the row or the main motion steps, and the row either has the main shift as its best one
        # or fits another one well (a row at the window's edge whose picture came from outside it tells nothing)
        tell = hk & (((Mx != 0) | (My != 0))[:, None] | (mx != 0) | (my != 0)) & (same | kn)
        nt = tell.sum(0); na = (tell & same).sum(0)
        main = np.where(nt >= 8, na >= MAIN_SHARE * np.maximum(1, nt), (hk.sum(0) >= MIN_FRAMES) & (nt == na))
        if src == 'SPR':                                    # a sprite channel's bands lie under each other: from the top down
            main[:] = False
        scrolled = []                                       # the bands the display scrolls: (rows, their steps)
        if src != 'SPR' and frames is not None and planes and planes.get(name):
            hx, hy, hok, _K = display_scroll(frames, win, planes[name][0])
            for g, Hx, Hy, Hk in _chains(hx, hy, hok):
                chain = np.zeros(R, bool); chain[g] = True
                mov = Hk & ((Hx != 0) | (Hy != 0))
                if mov.sum() < MIN_FRAMES:
                    continue
                hs = has & chain[None, :]
                for_h = (wt * (hs & (mx == Hx[:, None]) & (my == Hy[:, None]))).sum(1); all_h = (wt * hs).sum(1)
                told = mov & (all_h > 0)
                borne = for_h >= 0.2 * all_h                 # the frame's pictures bear the display's step out
                far = told & ((np.abs(Hx) >= 8) | (np.abs(Hy) >= 4))        # its long steps too: a fine scroll that wraps (15 -> 0) under a picture drawn anew is no scroll
                if told.sum() >= MIN_FRAMES and float(borne[told].mean()) >= 0.9 and (far.sum() < 5 or float(borne[far].mean()) >= 0.8):
                    t0 = kn & mov[:, None]                  # a row of the bitmap that stands on the screen while the display scrolls it
                    fixed = (t0.sum(0) >= 8) & ((t0 & (mx == 0) & (my == 0)).sum(0) >= MAIN_SHARE * t0.sum(0))
                    if (chain & ~fixed).any():
                        scrolled.append((chain & ~fixed, (Hx, Hy, Hk.copy())))
            if scrolled:
                main = np.zeros(R, bool)
                for rows_c, _h in scrolled:
                    main |= rows_c
        rest = kn.copy(); rest[:, main] = False
        strong = main | (rest.sum(0) >= MIN_FRAMES)
        content = nz > 0

        def band(rows, cx, cy, k, coh, dom):
            hkr = has[:, rows] & k[:, None]
            agree = float((wt[:, rows] * ((mx[:, rows] == cx[:, None]) & (my[:, rows] == cy[:, None]) & hkr)).sum() / max(1.0, float((wt[:, rows] * hkr).sum())))
            c = content[:, rows].any(1); both = c.copy(); both[1:] &= c[:-1]; both[0] = False
            return dict(src=src, ch=list(ch), r0=rows[0], r1=rows[-1], rows=rows, cx=cx, cy=cy, kn=k, coh=agree if dom else coh, agree=agree, dom=dom,
                        exact=float(kn[:, rows].sum() / max(1, has[:, rows].sum())), share=float(k[both].mean()) if both.any() else 0.0, seen=int(both.sum()),
                        inside=_inside(mx, my, has, wt, rows, cx, cy, k) if src != 'SPR' else [])

        for rows_c, hw in scrolled:
            for rows in _runs([int(r) for r in np.nonzero(rows_c)[0]], strong | (main & ~rows_c)):
                out.append(band(rows, hw[0], hw[1], hw[2], 1.0, True)); out[-1]['hw'] = True
        for rows in _runs([int(r) for r in np.nonzero(main)[0]], strong) if not scrolled else []:
            cx, cy, cn, ct = _consensus(mx, my, has, rows, wt)       # the stretch's own steps (two stretches at one speed need not step in the same frames)
            k = (ct > 0) & (cn >= 0.3 * ct) & (ct >= 0.2 * (float(np.median(ct[ct > 0])) if (ct > 0).any() else 0.0))
            out.append(band(rows, np.where(k, cx, 0).astype(np.int32), np.where(k, cy, 0).astype(np.int32), k, 1.0, True))
        for rows in _segment(mx, my, rest):
            cx, cy, cn, _ = _consensus(mx, my, rest, rows)
            votes = rest[:, rows].sum(1)
            coh = float((cn[votes > 0] / votes[votes > 0]).mean()) if (votes > 0).any() else 0.0
            med = float(np.median(votes[votes > 0])) if (votes > 0).any() else 0.0
            few = cn < max(1.0, 0.25 * med)                 # only a few of the band's rows know their shift: a jump further than the search - or objects drawn over it
            lx, ly, ln, lt = _consensus(mx, my, has, rows, wt)
            loose = few & (lt > 0) & (ln >= 0.6 * lt) & (has[:, rows].sum(1) >= max(2.0, 0.25 * med))
            cx = np.where(loose, lx, np.where(few, 0, cx)); cy = np.where(loose, ly, np.where(few, 0, cy))
            out.append(band(rows, cx.astype(np.int32), cy.astype(np.int32), (cn > 0) & ~few | loose, coh, False))
    if not out:
        raise SceneError('no row of the picture has content that moves or stands still long enough: nothing to analyse')
    pf = [b for b in out if b['src'] != 'SPR'] or out
    ref = max(pf, key=lambda b: len(b['rows']) * (1 + int(((b['cx'] != 0) | (b['cy'] != 0)).sum())))
    rs = (ref['cx'] != 0) | (ref['cy'] != 0)
    for b in out:
        F = len(b['kn'])
        j = b['kn'] & ref['kn']
        sx = np.abs(ref['cx'][j]).sum(); sy = np.abs(ref['cy'][j]).sum()
        b['rx'] = float((b['cx'][j] * np.sign(ref['cx'][j])).sum() / sx) if sx >= 40 else None
        b['ry'] = float((b['cy'][j] * np.sign(ref['cy'][j])).sum() / sy) if sy >= 40 else None
        e = 0.0                                             # how far the band gets from ratio x the main band over the run
        for ax, r in (('cx', b['rx']), ('cy', b['ry'])):
            if r is not None:
                es = []
                for rr in {r, float(Fraction(r).limit_denominator(12))}:
                    d = np.cumsum(np.where(j, b[ax] - rr * ref[ax], 0)); es.append(float(np.abs(d - np.median(d)).max()))
                e = max(e, min(es))
        b['err'] = e; b['main'] = b is ref
        b['moved'] = (int(np.abs(b['cx'][b['kn']]).sum()), int(np.abs(b['cy'][b['kn']]).sum()))
        st = (b['cx'] != 0) | (b['cy'] != 0)
        nst = int((st & j).sum())
        b['with_main'] = float((st & rs & j).sum() / nst) if nst else 1.0
        b['own'] = None
        if nst >= 40 and b['with_main'] < 0.5:              # by itself: an even motion while the camera stands
            kx = b['cx'][b['kn']]; ky = b['cy'][b['kn']]
            (_, n_), = Counter(zip(kx.tolist(), ky.tolist())).most_common(1)
            if n_ >= 0.8 * len(kx) or float(np.abs(np.diff(np.cumsum(kx), 2)).mean()) < 0.6:
                b['own'] = (float(-kx.mean()), float(-ky.mean()))
        tot = float(np.abs(b['cx'][j]).sum() + np.abs(b['cy'][j]).sum())
        mono = float(abs((b['cx'][j] * np.sign(ref['cx'][j])).sum()) + abs((b['cy'][j] * np.sign(ref['cy'][j])).sum())) / tot if tot else 1.0
        # one piece: its rows agree on the shift (whatever is drawn over them), in most of the frames that show it
        rigid = (b['dom'] or (b['coh'] >= 0.9 and b['agree'] >= 0.9)) and b['share'] >= 0.7 and int(b['kn'].sum()) >= min(60, F // 2)
        b['still'] = nst <= max(7, 0.03 * int(j.sum())) and b['share'] >= 0.8
        # a layer goes one way against the camera and steps when it steps; an animated object's steps go both ways
        b['layer'] = bool(rigid and (b['main'] or b['still'] or b['own'] is not None or (b['with_main'] >= 0.93 and mono >= 0.9)))
    return out, ref


def _same_motion(a, b):
    j = a['kn'] & b['kn']
    return bool(j.sum() >= 30 and float(((a['cx'][j] == b['cx'][j]) & (a['cy'][j] == b['cy'][j])).mean()) >= 0.9)


def merge_layers(bands):
    """Sprite channels that move alike on rows that touch -> one layer; neighbouring bands that are no layers -> one
    region of objects; a few rows that look like a layer inside the objects of their own channel -> those objects; the
    extra planes of lines that move as the picture under them -> that picture."""
    out = []
    for b in sorted(bands, key=lambda b: (b['src'], not b['layer'], b['r0'], b['ch'])):
        hit = None
        for o in out:
            if o['src'] != b['src'] or o['layer'] != b['layer'] or b['r0'] > o['r1'] + 3 or o['r0'] > b['r1'] + 3:
                continue
            if b['src'] != 'SPR' and b['layer']:
                continue
            if not b['layer'] or _same_motion(o, b):
                hit = o; break
        if hit is None:
            out.append(dict(b, rows=list(b['rows']), ch=list(b['ch']))); continue
        lead = hit if hit['kn'].sum() >= b['kn'].sum() else b; nh = len(hit['rows'])
        rows = sorted(set(hit['rows']) | set(b['rows']))
        hit.update({k: lead[k] for k in ('cx', 'cy', 'kn', 'rx', 'ry', 'err', 'moved', 'still', 'own', 'with_main')}, r0=rows[0], r1=rows[-1], rows=rows,
                   ch=sorted(set(hit['ch']) | set(b['ch'])), exact=min(hit['exact'], b['exact']), main=hit['main'] or b['main'],
                   agree=(hit['agree'] * nh + b['agree'] * len(b['rows'])) / (nh + len(b['rows'])), inside=sorted(hit['inside'] + b['inside'], key=lambda x: -x['share'])[:2] if not b['layer'] else hit['inside'])
    keep = []
    for b in out:
        if b['src'] == 'SPR' and b['layer'] and len(b['rows']) <= 3 and any(
                o['src'] == 'SPR' and not o['layer'] and o['r0'] <= b['r0'] and b['r1'] <= o['r1'] and set(b['ch']) <= set(o['ch']) for o in out):
            continue
        if b['src'] == 'PF+' and b['layer'] and any(o['src'] == 'PF' and o['layer'] and o['r0'] <= b['r0'] and b['r1'] <= o['r1'] and _same_motion(o, b) for o in out):
            continue
        keep.append(b)
    return sorted(keep, key=lambda b: (b['r0'], b['src'], b['ch']))


# ------------------------------------------------------------------------------------------------ what a band is made of
def composition(b, frames, win, planes):
    """A sprite layer: its channels and how often the Copper sets one again on a line. A playfield: its planes, the
    bytes fetched a row, the distance of the rows and of the planes in memory, the memory the run showed, and the ring
    of rows when the pointers are set again inside the band."""
    v0 = win[0]
    mid = [frames[len(frames) * k // 4] for k in (1, 2, 3)]
    if b['src'] == 'SPR':
        most = 0
        for fr in mid:
            per = defaultdict(Counter)
            for line, cck, off, cop, val in fr['writes']:
                if 0x140 <= off <= 0x17e and (off & 6) == 0 and v0 + b['r0'] - 1 <= line <= v0 + b['r1'] and ((off - 0x140) >> 3) in b['ch']:
                    per[(off - 0x140) >> 3][line] += 1
            most = max([most] + [max(c.values()) for c in per.values()])
        return dict(kind='sprites', channels=list(b['ch']), times_a_line=most)
    mine = planes.get(b['src'], list(range(6)))
    f = None
    for fr in mid:
        rows = [v0 + r for r in b['rows'] if v0 + r in fr['fetch'] and any(k < fr['fetch'][v0 + r]['n'] for k in mine)]
        if rows:
            f = fr['fetch']; break
    if f is None:
        return dict(kind='planes')
    r = f[rows[0]]; pl = [k for k in mine if k < r['n']]
    k0, k1 = pl[0], pl[-1]
    steps = Counter(f[v + 1]['pt'][k0] - f[v]['pt'][k0] for v in rows if v + 1 in f and f[v + 1]['n'] > k0)
    stride = steps.most_common(1)[0][0] if steps else None
    ends = [fr['fetch'][v] for fr in frames[2:] for v in (v0 + b['r0'], v0 + b['r1']) if v in fr['fetch'] and fr['fetch'][v]['n'] > k1]
    ring = None
    if stride and stride > 0 and len(b['rows']) >= 8:       # the pointers set again inside the band, at a row that moves: a ring of rows
        at = Counter(); length = Counter(); n = 0
        for fr in frames[2:]:
            fe = fr['fetch']
            for rr in range(b['r0'], b['r1']):
                x, y = fe.get(v0 + rr), fe.get(v0 + rr + 1)
                if x and y and x['n'] > k0 and y['n'] > k0 and y['pt'][k0] - x['pt'][k0] != stride and (x['pt'][k0] + stride - y['pt'][k0]) % stride == 0:
                    at[rr] += 1; length[(x['pt'][k0] + stride - y['pt'][k0]) // stride] += 1; n += 1
                    break
        if n >= 0.1 * len(frames) and len(at) >= 4:
            (ln, c), = length.most_common(1)
            if ln > 0 and c >= 0.8 * n:
                ring = dict(rows=int(ln), frames=n)
    return dict(kind='planes', planes=[k + 1 for k in pl], row_bytes=2 * r['nw'], next_row=stride, plane_at=[r['pt'][k] - r['pt'][k0] for k in pl],
                memory=[min(e['pt'][k0] for e in ends), max(e['pt'][k1] for e in ends) + 2 * r['nw']] if ends else None, ring=ring)


def hardware(b, frames, win, comp):
    """Is the band's motion the display's (bitplane pointers and BPLCON1) or is its picture drawn anew at standing
    pointers? -> {'buffers': bytes between two buffers shown in turn or 0, 'pointers': share of the moving frames the
    pointers explain, 'stand': share in which the pointers do not move, 'fine': share in which BPLCON1 moves}"""
    np = _np()
    if b['src'] == 'SPR' or not comp.get('planes'):
        return None
    v0 = win[0]; k0 = comp['planes'][0] - 1; pf = k0 & 1
    v = v0 + b['rows'][len(b['rows']) // 2]
    pts, bases = [], []
    for fr in frames:
        r = fr['fetch'].get(v)
        pts.append(r['pt'][k0] if r and r['n'] > k0 else -1); bases.append(r['base'][pf] if r else 0)
    pts = np.array(pts, np.int64); bases = np.array(bases, np.int64)
    ok = (pts[1:] >= 0) & (pts[:-1] >= 0)
    if not ok.any():
        return None
    dp = np.diff(pts); K = 0
    big = np.abs(dp[ok & (np.abs(dp) > 2048)])
    if len(big) >= 0.1 * ok.sum():                          # two buffers shown in turn: the pointer goes back and forth by one distance
        K = int(np.median(big))
        if float((np.abs(big - K) < 1024).mean()) >= 0.8:
            dp = np.where(dp > K - 1024, dp - K, np.where(dp < -(K - 1024), dp + K, dp))
        else:
            K = 0
    stride = comp.get('next_row') or 0
    db = np.diff(bases); bits = db - 8 * dp                 # the picture's shift in px: a row of the buffer is 8 x stride px
    if stride > 0:
        rows = np.rint(bits / (8.0 * stride)).astype(np.int64)
        hx, hy = bits - rows * 8 * stride, rows
    else:
        hx, hy = bits, np.zeros_like(bits)
    kn = b['kn'][1:] & ok; mv = kn & ((b['cx'][1:] != 0) | (b['cy'][1:] != 0))
    n = int(mv.sum())
    if not n:
        return dict(buffers=K, pointers=None, stand=float((dp[ok] == 0).mean()), fine=float((db[ok] != 0).mean()))
    fit = (hx == b['cx'][1:]) & ((hy == b['cy'][1:]) | (np.abs(hy) > 16))     # a jump of many rows: the ring's wrap passed the row
    return dict(buffers=K, pointers=float(fit[mv].mean()), stand=float((dp[mv] == 0).mean()), fine=float((db[mv] != 0).mean()))


# ------------------------------------------------------------------------------------------------ colours
def colours(frames, main=None, v0=0):
    """The colour registers written more than once a frame, or with values that change over the run: on how many rows,
    how many values, and whether the rows and the values are the same in every frame. A write from outside the Copper
    has no row (-1). ``main``: the main band's steps down per frame - rows that move with it are told."""
    np = _np()
    per = defaultdict(list)
    for fr in frames[2:]:
        d = defaultdict(list)
        for line, cck, off, cop, val in fr['writes']:
            if 0x180 <= off <= 0x1be:
                d[(off - 0x180) >> 1].append((line if cop else -1, val & 0xfff))
        for c in range(32):
            per[c].append(tuple(d.get(c, ())))
    out = []
    for c in range(32):
        sets = Counter(per[c])
        common, share = sets.most_common(1)[0]
        if not common and len(sets) == 1:
            continue
        lines = sorted(set(l for t in sets for l, _ in t if l >= 0))
        rows_of = [tuple(l for l, _ in t) for t in per[c]]
        e = dict(colour=c, rows=max(len(set(r)) for r in rows_of), first=lines[0] if lines else -1, last=lines[-1] if lines else -1,
                 values=len(set(v for t in sets for _, v in t)), sets=len(sets), rows_stand=len(set(rows_of)) == 1, share=share / len(per[c]),
                 cpu=any(l < 0 for t in sets for l, _ in t), with_main=False)
        e['moves'] = None
        if e['rows_stand'] and e['sets'] > 1 and e['rows'] >= 16 and main is not None:      # the rows stand, the values go through them: a gradient that scrolls
            ln = [l for l in rows_of[0] if l >= 0]; cut = [0] + [i + 1 for i in range(len(ln) - 1) if ln[i + 1] != ln[i] + 1] + [len(ln)]
            a, b_ = max(zip(cut[:-1], cut[1:]), key=lambda ab: ab[1] - ab[0])          # the longest stretch of rows next to each other
            G = np.array([[v for l, v in t if l >= 0][a:b_] for t in per[c]], np.int32)
            if G.ndim == 2 and G.shape[1] == b_ - a >= 32:
                T = 8; n = G.shape[1]; sh = np.zeros(len(G), np.int32); kn_ = np.zeros(len(G), bool)
                for f in range(1, len(G)):
                    mm = [int((G[f][T:n - T] != G[f - 1][T - t:n - T - t]).sum()) for t in range(-T, T + 1)]
                    o = np.argsort(mm, kind='stable')
                    if mm[o[0]] == 0 and mm[o[1]] > 0:
                        sh[f] = o[0] - T; kn_[f] = True
                m = np.asarray(main)[2:2 + len(G)]; j = kn_[:len(m)] & (np.abs(m) <= T)
                if np.abs(m[j]).sum() >= 40:
                    e['moves'] = float((sh[:len(m)][j] * np.sign(m[j])).sum() / np.abs(m[j]).sum())
        if not e['rows_stand'] and main is not None and e['rows'] >= 2:
            pos = np.array([max([l for l in r if l >= 0] or [-1]) for r in rows_of]); d = np.diff(pos); ok = (pos[1:] >= 0) & (pos[:-1] >= 0)
            m = np.asarray(main)[3:3 + len(d)]
            st = ok[:len(m)] & ((d[:len(m)] != 0) | (m != 0)) & (np.abs(d[:len(m)]) <= 16)
            e['with_main'] = bool(st.sum() >= 8 and float((d[:len(m)][st] == m[st]).mean()) >= 0.8)
        out.append(e)
    return out


# ------------------------------------------------------------------------------------------------ memory cells
def cells(src):
    """Every word and byte of a trace's memory ranges that changes like a counter (mostly small steps): -> frame
    numbers, addresses, sizes, steps per frame (frames - 1, cells) int8, and the length a cell wraps at (0: it does
    not). ``src``: a trace's path (host_trace OUT.vtr with --range of the whole RAM, raw) or its records ({'frame',
    'ranges': {start: bytes}}). Of a frame with several records the last is taken."""
    np = _np()
    if isinstance(src, (str, os.PathLike)):
        from .headless import trace
        recs, what = trace.records(str(src)), str(src)
    else:
        recs, what = src, 'the trace'
    last, lay = {}, None
    for rec in recs:
        if lay is None:
            lay = sorted((s, len(b)) for s, b in rec['ranges'].items() if isinstance(b, (bytes, bytearray, memoryview)))
            if not lay:
                raise SceneError('%s holds no memory ranges: record it with --range 0:80000 (and c00000:80000 for slow RAM), without h' % what)
        last[rec['frame']] = rec
    fr = sorted(last)
    if len(fr) < 30:
        raise SceneError('%s holds %d frames: too few to follow a memory cell' % (what, len(fr)))
    F = len(fr); addrs, sizes, cols, mods = [], [], [], []
    for s, ln in lay:
        CH = 1 << 16
        for lo in range(0, ln, CH):
            hi = min(ln, lo + CH)
            blk = np.empty((F, hi - lo), np.uint8)
            for i, n in enumerate(fr):
                blk[i] = np.frombuffer(last[n]['ranges'][s], np.uint8, hi - lo, lo)
            a = blk[:, :(hi - lo) & ~1].reshape(F, -1, 2); w = (a[:, :, 0].astype(np.int32) << 8) | a[:, :, 1]
            for size, v in ((2, w), (1, blk.astype(np.int32))):
                d = np.diff(v, axis=0)
                d = ((d + 32768) & 65535) - 32768 if size == 2 else ((d + 128) & 255) - 128
                nzc = (d != 0).sum(0); wild = (np.abs(d) > 24).sum(0)
                keep = np.nonzero((nzc >= 8) & (wild * 4 <= nzc))[0]
                if not len(keep):
                    continue
                dd = d[:, keep].copy(); md = np.zeros(len(keep), np.int32)
                span = (v[:, keep].max(0) - v[:, keep].min(0)).astype(np.int64)
                back = (np.abs(dd) > 24) | ((span <= 48)[None, :] & (2 * np.abs(dd) > span[None, :] + 1))
                for c in np.nonzero(back.sum(0) >= 2)[0]:    # a counter that wraps (0..15, 0..31, a ring's 320 rows): its steps back are one length less the step it made
                    col = dd[:, c]; at = np.nonzero(back[:, c])[0]; mg = np.abs(col[at])
                    lo_, hi_ = int(mg.max()) + 1, int(mg.min()) + 24
                    if lo_ > hi_ or len(at) * 3 > (col != 0).sum():
                        continue
                    M = lo_ if lo_ % 4 == 0 else (lo_ + 7) // 8 * 8
                    if M > hi_:
                        M = lo_
                    col[at] = col[at] - np.sign(col[at]) * M; md[c] = M
                dd[np.abs(dd) > 24] = -128                   # a new value: not a step (follow() counts it as a break)
                addrs.append(s + lo + keep * size); sizes.append(np.full(len(keep), size)); cols.append(dd.astype(np.int8)); mods.append(md)
    if not cols:
        return fr, np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((F - 1, 0), np.int8), np.zeros(0, np.int32)
    return fr, np.concatenate(addrs), np.concatenate(sizes), np.concatenate(cols, axis=1), np.concatenate(mods)


def _even(dX, k):
    """The band moved at one pace the whole run (the same net step in every stretch of it): nothing tells its position
    from a clock then."""
    np = _np()
    edges = np.linspace(0, len(dX), 13).astype(int)
    xb = np.array([dX[a:b].sum() for a, b in zip(edges[:-1], edges[1:])], np.float64)
    return bool(abs(xb.mean()) > 2 and xb.std() < 0.2 * abs(xb.mean()))


def follow(Cl, X, kn, top=5):
    """The cells that go with a band whose position per trace frame is X (known where kn):
    -> [{'addr', 'size', 'together', 'per_px', 'error', 'ahead', 'same': [addresses with the same steps]}], best first.
    ``together``: of the frames in which the band or the cell stepped, the share in which both did - a counter of this
    very layer steps exactly when its picture does, a cell of another layer that is merely proportional does not.
    ``per_px`` / ``error``: the cell's units per pixel of the band and how far it gets from that multiple over the run
    (px), None when the cell is no multiple of the band's position. ``ahead``: frames the cell is ahead of the picture."""
    np = _np()
    fr, addr, size, d, mod = Cl
    F1 = d.shape[0]
    if not d.shape[1]:
        return []
    new = d == -128                                         # frames in which a cell took a new value
    d = np.where(new, 0, d).astype(np.int8)
    k = kn[1:] & kn[:-1]
    dX = np.diff(X).astype(np.float32) * k
    if np.abs(dX).sum() < 40:
        return []
    edges = np.linspace(0, F1, 13).astype(int)              # a coarse filter: the cell's net step in 12 stretches of the run is one multiple of the band's
    cs = np.vstack([np.zeros((1, d.shape[1]), np.int32), np.cumsum(d, axis=0, dtype=np.int32)])
    cb = (cs[edges[1:]] - cs[edges[:-1]]).astype(np.float32); xb = np.array([dX[a:b].sum() for a, b in zip(edges[:-1], edges[1:])], np.float32)
    a = (cb * xb[:, None]).sum(0) / max(1e-6, float((xb * xb).sum()))
    lin = (np.abs(a) > 0.01) & (np.abs(cb - a[None, :] * xb[:, None]).max(0) <= np.abs(a) * 16 + 2)
    nb = int((dX != 0).sum()); nzc = (d != 0).sum(0)
    cand = np.nonzero(lin | ((nzc > 0.5 * nb) & (nzc < 2 * nb)))[0]
    out = []
    for lag in range(-3, 4):
        a0, a1 = max(0, -lag), min(F1, F1 - lag)
        kk = k[a0:a1]; bx = dX[a0:a1] != 0
        dc = d[a0 + lag:a1 + lag][:, cand]
        cz = (dc != 0) & kk[:, None]
        J = (cz & bx[:, None]).sum(0) / np.maximum(1, (cz | bx[:, None]).sum(0))
        dxl = dX[a0:a1]
        way = np.sign(np.convolve(dxl, np.ones(7), 'same'))   # the way the band goes around a frame (a cell need not step in the very frame the picture does)
        adx = float((dxl * way).sum())
        if adx <= 0:
            continue
        dcf = dc.astype(np.float32) * kk[:, None]
        sl = (dcf * way[:, None]).sum(0) / adx                # the cell's units per px, from the steps: one jump of the game does not turn it
        x = np.cumsum(dxl); x0 = x - x.mean(); den = float((x0 * x0).sum())
        if den > 0:                                         # a counter of tiles steps too seldom for that: the line through its positions
            y = np.cumsum(dcf, axis=0); slr = ((y - y.mean(0)) * x0[:, None]).sum(0) / den
            sl = np.where(np.abs(sl) < 0.4, slr, sl)
        nw = new[a0 + lag:a1 + lag][:, cand] & kk[:, None]
        nw &= (nw.sum(0) <= max(3, len(dxl) // 150))[None, :]     # a cell that takes new values all the time is not broken, it is something else
        for again in (True, False):
            E = dcf - sl[None, :] * dxl[:, None]
            asl = np.maximum(np.abs(sl), 1e-3)
            jump = (np.abs(E) >= 3 * asl[None, :]) & (np.abs(sl) >= 0.4)[None, :]  # a frame in which cell and picture part by 3 px and more
            nj = jump.sum(0); few_j = nj <= max(2, len(dxl) // 250)
            brk_at = (jump & few_j[None, :]) | nw            # a few of them in a run: breaks (a respawn, a pass of two frames), told with the cell
            if again:                                       # the slope once more without the breaks' frames
                den2 = adx - (brk_at * (dxl * way)[:, None]).sum(0)
                sl = np.where((np.abs(sl) >= 0.4) & (den2 > 0.5 * adx), (np.where(brk_at, 0, dcf) * way[:, None]).sum(0) / np.maximum(den2, 1e-6), sl)
        E[brk_at] = 0
        rms = np.cumsum(E, axis=0).std(0) / asl
        brk = np.where(few_j, nj, 0) + nw.sum(0)
        linear = (np.abs(sl) > 0.01) & (rms < 1.5) & lin[cand]
        coarse = ~linear & lin[cand] & (np.abs(sl) >= 1 / 64) & (np.abs(sl) < 0.5) & (rms < 0.4 / np.maximum(np.abs(sl), 1e-3))
        if coarse.any():                                    # a counter of tiles: every step of it while the band goes its way
            near = np.convolve(dX[a0:a1], np.ones(7), 'same')
            for i in np.nonzero(coarse)[0]:
                st = np.nonzero(dc[:, i] != 0)[0]
                coarse[i] = len(st) >= 6 and float((np.sign(dc[st, i]) * np.sign(sl[i]) == np.sign(near[st])).mean()) >= 0.9
        linear |= coarse
        for i in np.nonzero(linear | (J >= 0.9))[0]:
            out.append((-round(float(J[i]), 2), round(float(rms[i]), 2) if linear[i] else 99.0, int(addr[cand[i]]), int(size[cand[i]]),
                        float(sl[i]) if linear[i] else 0.0, lag, int(cand[i]), int(brk[i]) if linear[i] else 0))
    best = {}
    for h in out:
        key = h[2:4]
        rank = lambda t: (t[1] >= 99, t[0], t[1], abs(t[5]))     # a lag at which the cell is a multiple of the band before one at which it only steps with it
        if key not in best or rank(h) < rank(best[key]):
            best[key] = h
    dense = nb > 0.85 * int(k.sum())                        # a band that steps in nearly every frame: only the error tells the cells apart
    hits = sorted(best.values(), key=(lambda h: (h[1], h[0])) if dense else None)
    words = {h[2] for h in hits if h[3] == 2}
    hits = [h for h in hits if not (h[3] == 1 and h[2] % 2 == 1 and (h[2] - 1) in words)]      # a word's low byte
    groups, seen = [], {}
    for h in hits:
        key = d[:, h[6]].tobytes()
        if key in seen:
            groups[seen[key]]['same'].append(h[2]); continue
        seen[key] = len(groups)
        groups.append(dict(addr=h[2], size=h[3], together=-h[0], per_px=None if h[1] >= 99 else h[4], error=None if h[1] >= 99 else h[1], ahead=-h[5], same=[], wraps=int(mod[h[6]]), breaks=h[7]))
    return groups[:top]


# ------------------------------------------------------------------------------------------------ the whole report
def analyse(prefix, trace=None, memory=True, progress=None):
    """The report of a run as a dict: 'run', 'window', 'main', 'layers' (layers and regions of objects, top down),
    'colours', 'memory'. ``trace``: the trace with whole-RAM ranges (default PREFIX.vtr when it exists)."""
    np = _np()
    say = progress or (lambda s: None)
    frames, px = load(prefix)
    if len(frames) < 60:
        raise SceneError('the run has %d frames: too few (record 500 or more with the camera moving)' % len(frames))
    win = window(px, frames); v0, v1, x0, x1 = win; W = x1 - x0 + 1
    say('the pictures of %d frames' % len(frames))
    src, planes = sources(px, frames, win)
    res = {}
    for name, L in src.items():
        say('how the rows of %s move' % name)
        res[name] = shifts(L)
    del src
    bands, ref = find_bands(res, W, frames, win, planes)
    shown = merge_layers(bands)
    fmid = None
    for fr in frames[len(frames) // 2:]:
        if (v0 + v1) // 2 in fr['fetch']:
            fmid = fr['fetch'][(v0 + v1) // 2]; break
    F = len(frames)
    pace = [float(-ref[ax][ref['kn']].sum()) / max(1, int(ref['kn'].sum())) for ax in ('cx', 'cy')]
    even = [_even(-ref[ax][1:].astype(np.float64) * ref['kn'][1:], None) for ax in ('cx', 'cy')]
    out = dict(run=dict(frames=F, first=frames[0]['frame'], last=frames[-1]['frame']),
               window=dict(rows=[v0, v1], columns=[x0, x1], width=W, height=v1 - v0 + 1, planes=fmid['n'] if fmid else 0,
                           dual=bool(fmid and fmid['con0'] & 0x400), ham=bool(fmid and fmid['con0'] & 0x800), hires=bool(fmid and fmid['hr'])),
               main=dict(source=ref['src'], rows=[ref['r0'] + v0, ref['r1'] + v0], moved=list(ref['moved']), pace=pace, even=even,
                         known=round(float(ref['kn'].mean()), 3)),
               layers=[], colours=colours(frames, ref['cy'], v0), memory=[])
    for b in shown:
        comp = composition(b, frames, win, planes)
        e = dict(source=b['src'], rows=[b['r0'] + v0, b['r1'] + v0], window_rows=[b['r0'], b['r1']], made_of=comp, main=bool(b['main']))
        if not b['layer']:
            e.update(kind='objects', rigid=round(b['agree'], 3), inside=b['inside'])
        else:
            e.update(kind='main' if b['main'] else 'fixed' if b['still'] else 'own' if b['own'] is not None else 'follows' if (b['rx'] is not None or b['ry'] is not None) else 'unknown',
                     across=b['rx'], down=b['ry'], error=round(b['err'], 2), own=list(b['own']) if b['own'] is not None else None,
                     drawn_over=round(1 - b['exact'], 3), display=hardware(b, frames, win, comp), inside=b['inside'])
        out['layers'].append(e)
    tr = trace or (prefix + '.vtr' if os.path.exists(prefix + '.vtr') else None)
    if memory and tr:
        say('the memory cells of %s' % (tr if isinstance(tr, str) else 'the trace'))
        Cl = cells(tr)
        idx = {fr['frame']: i for i, fr in enumerate(frames)}
        keep = [i for i, n in enumerate(Cl[0]) if n in idx]
        if len(keep) >= 30:
            lo, hi = keep[0], keep[-1] + 1                  # the trace's frames the display log holds (one stretch)
            Cl = (Cl[0][lo:hi], Cl[1], Cl[2], Cl[3][lo:hi - 1], Cl[4])
            sel = np.array([idx.get(n, 0) for n in Cl[0]]); inlog = np.array([n in idx for n in Cl[0]])
            done = set()
            for b, e in sorted(zip(shown, out['layers']), key=lambda p: (not p[0]['main'], p[0]['r0'])):
                if not b['layer']:
                    continue
                for ax, name in (('cx', 'across'), ('cy', 'down')):
                    dser = -b[ax].astype(np.int64)          # the layer's own camera: the picture going left = the camera going right
                    if np.abs(dser).sum() < 40 or (ax, dser.tobytes()) in done:
                        continue
                    done.add((ax, dser.tobytes()))
                    kk = b['kn'][sel] & inlog
                    g = follow(Cl, np.cumsum(dser)[sel], kk)
                    out['memory'].append(dict(source=b['src'], rows=e['rows'], axis=name, cells=g, even=_even(np.diff(np.cumsum(dser)[sel]) * (kk[1:] & kk[:-1]), None)))
        else:
            out['memory_note'] = 'the trace and the display log share %d frames: no memory search' % len(keep)
    elif memory:
        out['memory_note'] = 'no trace with memory ranges (host_trace OUT.vtr ... --range 0:80000): no memory search'
    return out


def _nice(x):
    if abs(x) < 0.02:
        return '0'
    fr = Fraction(x).limit_denominator(12)
    return str(fr) if abs(float(fr) - x) < 0.03 * max(1, abs(x)) else '%.3f' % x


def _per_px(x):
    """A cell's units per px as a fraction when it is a simple one (the slope is measured: a little off)."""
    for den in (1, 2, 4, 8, 16, 32, 64, 3, 5, 6, 10, 12):
        num = round(x * den)
        if num and abs(num) <= 64 and abs(num / den - x) <= (0.02 if abs(x) >= 0.4 else 0.06) * abs(x):
            return str(Fraction(num, den))
    return '%.3g' % x


def _made(c):
    if c.get('kind') == 'sprites':
        t = 'sprites %s' % ','.join(str(k) for k in c['channels'])
        return t + (', one up to %d times on a line (its position written in mid-line)' % c['times_a_line'] if c['times_a_line'] > 1 else '')
    if not c.get('planes'):
        return ''
    t = 'BPL%s, %d bytes a row' % ('/'.join(str(k) for k in c['planes']), c['row_bytes'])
    if c['next_row'] is not None:
        t += ', the next row %+d bytes' % c['next_row']
    if len(c['plane_at']) > 1:
        t += ', planes at %s' % ' '.join('%+d' % o for o in c['plane_at'][1:])
    return t + (', memory $%05x-$%05x' % tuple(c['memory']) if c['memory'] else '')


def _display(e):
    h = e.get('display'); t = []
    ring = (e['made_of'] or {}).get('ring')
    if ring:
        t.append('a ring of %d rows: the pointers are set again inside the band, at a row that moves with the scroll' % ring['rows'])
    if h:
        if h['buffers']:
            t.append('two buffers shown in turn (%d bytes apart)' % h['buffers'])
        if h['pointers'] is None:
            if h['stand'] > 0.95:
                t.append('the pointers stand')
        elif h['stand'] > 0.95 and h['fine'] < 0.05:
            t.append('the pointers and BPLCON1 stand: the picture is drawn anew (blitter / CPU)')
        elif h['stand'] > 0.95:
            t.append('the pointers stand, BPLCON1 gives the fine shift, the rest is drawn anew (blitter / CPU)')
        elif h['pointers'] > 0.9:
            t.append('scrolled by the display: pointers + BPLCON1 give the measured shift in %d %% of the moving frames' % round(100 * h['pointers']))
        else:
            t.append('pointers + BPLCON1 give the measured shift in %d %% of the moving frames' % round(100 * h['pointers']))
    for x in e.get('inside') or []:
        if 'ratio' in x:
            t.append('inside it, window rows %d-%d: a part goes at about %s of its speed across (%d %% of what its rows tell in the fast frames) - a layer drawn into the same rows' % (
                x['rows'][0], x['rows'][1], _nice(x['ratio']), round(100 * x['share'])))
        else:
            t.append('inside it, window rows %d-%d: a part moves %+d, %+d px a frame against it (%d %% of what its rows tell) - by itself, or a layer drawn into the same rows' % (
                x['rows'][0], x['rows'][1], x['dx'], x['dy'], round(100 * x['share'])))
    if e.get('drawn_over', 0) > 0.1:
        t.append('objects are drawn into it (%d %% of its rows x frames are not a pure shift)' % round(100 * e['drawn_over']))
    return t


def format_report(r):
    """The report as text."""
    w = r['window']; L = []
    L.append('RUN     frames %d-%d (%d)' % (r['run']['first'], r['run']['last'], r['run']['frames']))
    L.append('WINDOW  %d x %d: beam rows %d-%d, columns %d-%d; %d bitplanes%s%s%s' % (w['width'], w['height'], w['rows'][0], w['rows'][1], w['columns'][0], w['columns'][1],
             w['planes'], ', dual playfield' if w['dual'] else '', ', HAM' if w['ham'] else '', ', hires' if w['hires'] else ''))
    m = r['main']
    L.append('MAIN    %s rows %d-%d: moved %d px across and %d px down in the run' % (m['source'], m['rows'][0], m['rows'][1], m['moved'][0], m['moved'][1]))
    if m['moved'][0] + m['moved'][1] < 40:
        L.append('        the picture hardly moved: record a run in which the camera moves both ways, or the layers cannot be told apart')
    for ax, name in ((0, 'across'), (1, 'down')):
        if m['even'][ax]:
            L.append('        %s at one pace the whole run (%+.2f px a frame): a scroll that runs by itself? Its position cannot be told from a clock - record a run in which it stops (a pause)' % (name, m['pace'][ax]))
    if m['known'] < 0.8:
        L.append('        its step is known in %d %% of the frames only (further than %d px across / %d rows a frame, or a new picture)' % (round(100 * m['known']), SEARCH_X, SEARCH_Y))
    L += ['', 'LAYERS  (rows that move as one piece; the speed is against the main band)']
    for e in r['layers']:
        rows = '%-4s rows %3d-%-3d' % (e['source'], e['rows'][0], e['rows'][1])
        if e['kind'] == 'objects':
            L.append('  %s  objects: no motion as one piece (the rows agree in %d %%)   %s' % (rows, round(100 * e['rigid']), _made(e['made_of'])))
            for d in _display(dict(e, display=None, drawn_over=0)):
                L.append('  %s  %s' % (' ' * 17, d))
            continue
        rt = (lambda x: '-' if x is None else _nice(x) if e['error'] <= 3 * max(1.0, abs(x)) else '~%.2f' % x)    # a band 3 times as fast rounds 3 times as far
        sp = {'fixed': 'fixed on the screen', 'unknown': 'too little seen to tell'}.get(e['kind'])
        if e['kind'] == 'own':
            sp = 'by itself: %+.2f, %+.2f px a frame' % tuple(e['own'])
        elif sp is None:
            sp = 'across %s' % rt(e['across']) + (', down %s' % rt(e['down']) if e['down'] is not None else '')
        L.append('  %s  %-24s %s%s' % (rows, sp, '[MAIN] ' if e['main'] else '', _made(e['made_of'])))
        for d in _display(e):
            L.append('  %s  %s' % (' ' * 17, d))
    L += ['', 'COLOURS written more than once a frame, or changing over the run']
    once = []
    for c in r['colours']:
        if c['rows'] < 2:
            if c['sets'] > 1:
                once.append(c)
            continue
        kind = ('the same in every frame: fixed on the screen' if c['sets'] == 1 else
                'the rows stand, the values move through them at %s of the main band\'s speed down (a gradient that scrolls)' % _nice(c['moves']) if c.get('moves') is not None and abs(c['moves']) > 0.05 else
                'the rows stand, the values change (%d sets)' % c['sets'] if c['rows_stand']
                else 'the rows move with the main band (a zone of the map)' if c['with_main'] else 'the rows move (%d sets)' % c['sets'])
        L.append('  COLOR%02d  on %3d rows (%d-%d), %3d values; %s' % (c['colour'], c['rows'], c['first'], c['last'], c['values'], kind))
    if once:
        L.append('  set once a frame with values that change (a fade, a pulse, colour cycling): %s' % ' '.join('%02d' % c['colour'] for c in once))
    if len(L) and L[-1].startswith('COLOURS'):
        L.append('  none')
    if r['memory']:
        L += ['', 'MEMORY  cells that go with a layer, best first (ahead: frames the cell is ahead of the picture)']
        for mrec in r['memory']:
            L.append('  %s rows %d-%d %s:%s%s' % (mrec['source'], mrec['rows'][0], mrec['rows'][1], mrec['axis'], '' if mrec['cells'] else '  none',
                                              '   (one pace the whole run: a frame counter fits as well)' if mrec.get('even') and mrec['cells'] else ''))
            for c in mrec['cells']:
                if c['per_px'] is None:
                    unit = 'no multiple of it'
                else:
                    unit = '%s per px, error %.2f px' % (_per_px(c['per_px']), c['error'])
                    if c['error'] > 1.5:
                        unit += ' (a coarse counter: one step per %d px)' % round(1 / abs(c['per_px']))
                if c.get('wraps'):
                    unit += ', wraps at %d' % c['wraps']
                if c.get('breaks'):
                    unit += ', %d break%s' % (c['breaks'], '' if c['breaks'] == 1 else 's')
                more = '' if not c['same'] else '   (+%d with the same steps: %s%s)' % (len(c['same']), ' '.join('$%x' % a for a in c['same'][:4]), ' ...' if len(c['same']) > 4 else '')
                L.append('     $%06x.%s  steps with it in %3d %% of the frames; %s; ahead %+d%s' % (c['addr'], 'w' if c['size'] == 2 else 'b', round(100 * c['together']), unit, c['ahead'], more))
    elif r.get('memory_note'):
        L += ['', 'MEMORY  ' + r['memory_note']]
    return '\n'.join(L)


# ------------------------------------------------------------------------------------------------ a draft of the adapter
def _best_cell(r, e, axis):
    """The first cell of the layer's axis that is a multiple of its position."""
    for m in r['memory']:
        if m['source'] == e['source'] and m['rows'] == e['rows'] and m['axis'] == axis:
            for c in m['cells']:
                if c['per_px'] is not None and c['error'] <= 1.0:
                    return c
    return None


def adapter_js(r, version=''):
    """A draft of the page's scene adapter from a report: the window, the camera's cells and the table of layers
    (wb-scene's rec.layers: id, band, cam), with a function that gives every layer's camera from the game's memory.
    A draft: every number is the run's measurement, a layer's origin is the adapter's to choose."""
    def cell(c):
        if c is None:
            return 'null'
        per = _per_px(c['per_px'])                          # the simple fraction the report prints, when it is one
        per = float(Fraction(per)) if '.' not in per and 'e' not in per else c['per_px']
        return '{ addr: 0x%x, size: %d, perPx: %.6g%s }' % (c['addr'], c['size'], per, ', wraps: %d' % c['wraps'] if c.get('wraps') else '')
    main = next((e for e in r['layers'] if e['main']), None)
    L = ['// A draft of a scene adapter, written by `arek scene analyse`%s from ONE run (frames %d-%d).' % (' ' + version if version else '', r['run']['first'], r['run']['last']),
         '// Every number is a measurement of that run: check it against the game\'s code before it is used.',
         '// wb-scene\'s rec.layers: { id, band: [y0, y1] window rows, cam: [x, y] the layer\'s own pixel at the window\'s',
         '// top-left }. A layer\'s position is known up to a constant: add the origin of your picture of the layer.',
         'export const WINDOW = { rows: [%d, %d], columns: [%d, %d], width: %d, height: %d };' % (*r['window']['rows'], *r['window']['columns'], r['window']['width'], r['window']['height'])]
    if main is not None:
        L.append('// the main band: %s rows %d-%d' % (main['source'], *main['rows']))
        cam = [_best_cell(r, main, 'across'), _best_cell(r, main, 'down')]
        for ax, c in zip('xy', cam):
            if c is not None and c.get('wraps'):
                L.append('// CAMERA.%s wraps at %d: the fine part only - join it with the counter of tiles the report lists (1/N per px)' % (ax, c['wraps']))
        L.append('export const CAMERA = { x: %s, y: %s };' % (cell(cam[0]), cell(cam[1])))
    else:
        L.append('export const CAMERA = { x: null, y: null };')
    L.append('export const LAYERS = [')
    for e in r['layers']:
        if e['kind'] in ('objects', 'unknown') or e['main']:
            continue
        mo = e['made_of'] or {}
        what = 'sprites: [%s]' % ', '.join(str(k) for k in mo['channels']) if mo.get('kind') == 'sprites' else 'planes: [%s]' % ', '.join(str(k) for k in mo.get('planes', []))
        sp = ['%.4g' % (0 if e['kind'] == 'fixed' or e[k] is None else e[k]) for k in ('across', 'down')]
        L.append("  { id: '%s-%d', source: '%s', %s, band: [%d, %d], kind: '%s', speed: [%s, %s], cells: [%s, %s] }," % (
            e['source'].lower().replace('+', 'x'), e['window_rows'][0], e['source'], what, e['window_rows'][0], e['window_rows'][1], e['kind'], sp[0], sp[1],
            cell(_best_cell(r, e, 'across')), cell(_best_cell(r, e, 'down'))))
    L += ['];',
          '/** A cell\'s value: peek(addr) reads one byte of the game\'s memory. */',
          'export function read(peek, c) { return c.size === 2 ? (peek(c.addr) << 8 | peek(c.addr + 1)) : peek(c.addr); }',
          '/** The main band\'s camera [x, y] from the game\'s memory (0 where no cell was found). */',
          'export function camera(peek) { return [CAMERA.x ? read(peek, CAMERA.x) / CAMERA.x.perPx : 0, CAMERA.y ? read(peek, CAMERA.y) / CAMERA.y.perPx : 0]; }',
          '/** rec.layers of one frame: a layer with a cell of its own goes by it, the others by their speed against the camera. */',
          'export function layers(peek, cam = camera(peek)) {',
          '  return LAYERS.map((l) => ({ id: l.id, band: l.band, cam: [0, 1].map((a) => l.cells[a] ? read(peek, l.cells[a]) / l.cells[a].perPx : l.speed[a] * cam[a]) }));',
          '}', '']
    return '\n'.join(L)
