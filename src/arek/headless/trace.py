"""Continuous trace of the original: every breakpoint (or watchpoint) hit
writes one record and the emulation keeps running.

Needs a VAHeadless built with one of the trace patches:

``vamiga-trace.patch`` (c59425d)
    ``VAHL_TRACE=<file>``: per breakpoint hit a ``VTR1`` record =
    header + chip RAM (``VAHL_TRACE_LEN`` bytes, default 512 KB).
``vamiga-trace-ranges-899da5d.patch`` (899da5d, on top of the headless patch)
    as above, plus ``VAHL_TRACE_RANGES=start:len,...`` (hex) -> ``VTR2``
    records holding only those ranges (chip, slow RAM, even custom
    registers or CIA through ``spypeek``), and watchpoints -> ``VTW2``
    records that also carry the PC of the instruction that touched the
    address.
``vamiga-inputs-reglog-899da5d.patch`` (on top of trace-ranges)
    ``VAHL_INPUTS=<file>``: input per frame - line k holds the keys of frame k
    (``R L U D F S`` = right, left, up, down, fire on joystick 2, space; 1.0.22: ``B`` / ``C`` =
    the left / right button of the mouse on port 1 held, ``m<dx>:<dy>`` = its counters move by dx, dy steps in that frame), applied
    at the first breakpoint hit of each frame with v < 100 (put the breakpoint in
    the VBL handler). Frame exact; RetroShell ``wait 1 frames`` waits 1.4 frames
    on average. ``VAHL_REGLOG``: every write to DMACON, INTENA, INTREQ, ADKCON and
    AUD0-3 (``read_reglog``). ``VAHL_AUDLOG``: every sample Paula outputs (``read_audlog``).
    ``VAHL_TRACE_SKIP=N`` / ``VAHL_TRACE_FROM_FRAME=F``: no records for the
    first N hits / before frame F. A range ``start:lenh`` records an FNV-1a 64 hash
    instead of the bytes (``rec['hashes']``).

``vamiga-shots-regset-899da5d.patch`` (on top of buslog)
    ``VAHL_SHOTS=<prefix>``, ``VAHL_SHOTS_FRAMES=first:last``: the picture of every finished frame in
    the window as ``<prefix>_<frame>.raw`` (converted to PNG by ``capture``), the run goes on;
    ``VAHL_REGLOG_REGS=0e0-0f6,08e,090``: which registers ``VAHL_REGLOG`` records (CPU and Copper
    writes with the beam) instead of DMACON/INTENA/INTREQ/ADKCON/AUDx.
``vamiga-poke-899da5d.patch`` (on top of shots-regset)
    ``VAHL_POKE=<file>``: write into the running machine when a frame begins or at the first
    breakpoint hit at a PC, then go on (``write_pokes``, ``arek trace run --poke``) - e.g. a game's
    own password bytes, to reach a later world without playing there.
``vamiga-buslog-899da5d.patch`` (on top of inputs-reglog)
``vamiga-frames-899da5d.patch`` (1.0.36, on top of all seven, apply last)
    ``VAHL_INPUTS_V=lo:hi``: the lines whose first breakpoint hit in a frame takes that frame's input (default 0:99, the
    VBL) - a game without a VBL handler, waiting for a raster line low on the screen, gives its own window (Amiga Dash);
    ``VAHL_SHOTS_LIST=a:b,c,d:e``: several frame windows or single frames for ``VAHL_SHOTS`` in one run.
    ``VAHL_BUSLOG=<file>``, ``VAHL_BUSLOG_FRAMES=first:last``: who used the chip bus in every DMA
    slot of every line, the cycles the CPU waited for it (with its PC) and every blit
    (``read_buslog``, ``bus_summary``, ``bus_line``; ``arek trace bus``). The ground truth for a
    model of bus contention.

Record layout (little endian, as the host writes it)::

    24 x u32: magic, address, hit counter, Agnus frame, v, h, SR,
              D0..D7, A0..A7, n   (n = RAM length for VTR1, range count otherwise)
    VTW2 only: u32 PC of the accessing instruction
    VTR1: n bytes of RAM from address 0
    VTR2/VTW2: n x (u32 start, u32 length, length bytes); length with bit 31 set:
               8 bytes FNV-1a 64 of the range instead of the bytes

The patch only reads (``spypeek``); a trace never changes the run it records.
"""
import re
import os
import struct
import zlib

VTR1, VTR2, VTW2 = 0x31525456, 0x32525456, 0x32575456
KINDS = {VTR1: 'VTR1', VTR2: 'VTR2', VTW2: 'VTW2'}
MAGIC = {name: magic for magic, name in KINDS.items()}
PACKED = b'VTP1'                        # pack(): u32 count, then zlib of records XORed with the previous one
HEAD = struct.Struct('<24I')


class TraceError(ValueError):
    pass


def inputs_first_frame(src, window=(0, 99)):
    """The frame in which the original took line 0 of ``--inputs``: its first record with the beam line inside the input
    window (``VAHL_INPUTS_V``, default 0:99) - line k then applies in that frame + k. For ``host_trace --inputs-first``
    (1.0.46): a state captured lower in a frame starts one frame earlier and ran every line a frame early. None when the
    trace has no such record (then the original applied no line at all). The trace must hold the hits from the arming
    on (no ``--skip`` / ``--from-frame``)."""
    lo, hi = window
    for r in (records(src) if isinstance(src, (str, bytes, bytearray, memoryview)) else src):
        if r['kind'] != 'VTW2' and lo <= r['v'] <= hi:
            return r['frame']
    return None


def inputs_index(src, frame, window=(0, 99)):
    """1.6.0 (ABTA KIT-GAP G10): how many lines of ``--inputs`` the original took before ``frame`` - one in every frame
    with a breakpoint hit inside the input window, none in a frame without (Tower Assault's VBL at line 136 in frame 8513).
    For ``host_trace --inputs-index`` from a state captured in ``frame``. The trace must hold the hits from the arming on."""
    lo, hi = window
    took = set()
    for r in (records(src) if isinstance(src, (str, bytes, bytearray, memoryview)) else src):
        if r['frame'] >= frame:
            break
        if r['kind'] != 'VTW2' and lo <= r['v'] <= hi:
            took.add(r['frame'])
    return len(took)


def inputs_state(src, window=(0, 99), pcs=None):
    """1.6.1 (ABTA KIT-GAP G12): where the emulator's VAHL_INPUTS stood when a ``--capture-at`` run stopped, from that
    run's own trace (its last record is the stop): ``(n, taken)`` - n lines taken (one in every frame with a breakpoint
    hit inside the window, the stop's hit included: the patch takes the line before it stops), ``taken`` = the stop's
    frame has already had its line. The state's ``@input n taken``; host_trace goes on from there as the emulator does.
    None when the trace has no records. The trace must hold the hits from the arming on (no ``--skip`` / ``--from-frame``).
    ``pcs``: count only the hits of these breakpoints - as a run without the others (the capture's own stop address,
    which takes a line too: Tower Assault's $C00ABC in frames whose VBL came below line 99) would have."""
    lo, hi = window
    took, last = set(), None
    for r in (records(src) if isinstance(src, (str, bytes, bytearray, memoryview)) else src):
        last = r
        if r['kind'] != 'VTW2' and lo <= r['v'] <= hi and (pcs is None or r['pc'] in pcs):
            took.add(r['frame'])
    if last is None:
        return None
    return len(took), last['frame'] in took


def records(src):
    """Yield one dict per record from a trace file path or bytes:
    ``kind, addr, hit, frame, v, h, sr, d[8], a[8], pc, ranges{start: bytes}``,
    ``hashes{start: (length, fnv1a64)}`` for hashed ranges.
    ``pc`` is the accessing instruction for watchpoint records (VTW2), the
    breakpoint address otherwise. A packed file (``pack``) is read the same way."""
    data = src if isinstance(src, (bytes, bytearray, memoryview)) else open(src, 'rb').read()
    packed = bytes(data[:4]) == PACKED
    if packed:
        data = zlib.decompress(bytes(data[8:]))
    data = memoryview(data)
    pos, n = 0, len(data)
    prev = {}

    def bytes_of(start, ln, what):
        raw = bytes(take(ln, what))
        if packed and (start, ln) in prev:
            raw = _xor(raw, prev[(start, ln)])
        prev[(start, ln)] = raw
        return raw

    def take(k, what):
        nonlocal pos
        if pos + k > n:
            raise TraceError('truncated %s at offset %d (need %d bytes, %d left)' % (what, pos, k, n - pos))
        out = data[pos:pos + k]
        pos += k
        return out

    while pos < n:
        h = HEAD.unpack(take(HEAD.size, 'header'))
        if h[0] not in KINDS:
            raise TraceError('unknown record magic %08x at offset %d' % (h[0], pos - HEAD.size))
        rec = {'kind': KINDS[h[0]], 'addr': h[1], 'hit': h[2], 'frame': h[3], 'v': h[4], 'h': h[5],
               'sr': h[6], 'd': list(h[7:15]), 'a': list(h[15:23]), 'pc': h[1], 'ranges': {},
               'hashes': {}}
        if h[0] == VTW2:
            rec['pc'] = struct.unpack('<I', take(4, 'watchpoint pc'))[0]
        if h[0] == VTR1:
            rec['ranges'][0] = bytes_of(0, h[23], 'RAM')
        else:
            for _ in range(h[23]):
                start, ln = struct.unpack('<II', take(8, 'range header'))
                if ln & 0x80000000:
                    rec['hashes'][start] = (ln & 0x7fffffff, struct.unpack('<Q', take(8, 'range hash'))[0])
                else:
                    rec['ranges'][start] = bytes_of(start, ln, 'range data')
        yield rec


def _xor(a, b):
    return (int.from_bytes(a, 'big') ^ int.from_bytes(b, 'big')).to_bytes(len(a), 'big')


def encode(rec, prev=None):
    """One record (a dict as ``records`` yields) as bytes. A native engine that writes the same
    layout (docs/HEADLESS.md) can be compared with the original by ``arek trace compare``.
    ``prev``: {(start, length): bytes} of the previous record - XOR against it (``pack``)."""
    kind = rec.get('kind', 'VTR2')
    ranges, hashes = rec.get('ranges', {}), rec.get('hashes', {})
    n = len(ranges[0]) if kind == 'VTR1' else len(ranges) + len(hashes)
    d, a = list(rec.get('d', [0] * 8)), list(rec.get('a', [0] * 8))
    out = [HEAD.pack(MAGIC[kind], rec.get('addr', 0), rec.get('hit', 0), rec.get('frame', 0), rec.get('v', 0),
                     rec.get('h', 0), rec.get('sr', 0), *d, *a, n)]
    if kind == 'VTW2':
        out.append(struct.pack('<I', rec.get('pc', 0)))

    def body(start, data):
        if prev is not None:
            key = (start, len(data))
            old, prev[key] = prev.get(key), data
            return _xor(data, old) if old is not None else data
        return data
    if kind == 'VTR1':
        out.append(body(0, ranges[0]))
        return b''.join(out)
    for start, data in ranges.items():
        out.append(struct.pack('<II', start, len(data)) + body(start, data))
    for start, (ln, hv) in hashes.items():
        out.append(struct.pack('<IIQ', start, ln | 0x80000000, hv))
    return b''.join(out)


def pack(src, out):
    """Write the trace ``src`` packed: every range XORed with the same range of the previous
    record, the whole zlib-compressed (most RAM does not change between hits). ``records``
    reads it back unchanged. Returns (records, bytes before, bytes after)."""
    prev, parts, n = {}, [], 0
    for rec in records(src):
        parts.append(encode(rec, prev))
        n += 1
    raw = b''.join(parts)
    blob = PACKED + struct.pack('<I', n) + zlib.compress(raw, 6)
    with open(out, 'wb') as f:
        f.write(blob)
    before = os.path.getsize(src) if not isinstance(src, (bytes, bytearray, memoryview)) else len(src)
    return n, before, len(blob)


def read(rec, addr, fmt='H'):
    """Big-endian value at ``addr`` from the record's RAM ranges (``struct``
    format letter, e.g. 'B', 'h', 'H', 'I'), or None when not captured."""
    k = struct.calcsize('>' + fmt)
    for start, data in rec['ranges'].items():
        if start <= addr and addr + k <= start + len(data):
            return struct.unpack_from('>' + fmt, data, addr - start)[0]
    return None


_FNV_SRC = (b'#include <stdint.h>\n#include <stddef.h>\n'
            b'uint64_t arek_fnv(const unsigned char *p, size_t n) { uint64_t h = 0xcbf29ce484222325ull;'
            b' for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 0x100000001b3ull; } return h; }\n')
_FNV_C = None


def _fnv_c():
    """1.1.0 (JUMP-amiga): FNV-1a 64 in C through ctypes, built once into $AREK_CACHE (default ~/.cache/arek) with
    $CC (default cc) - 512 KB per record in Python made a suite against host_trace --full take minutes. None when
    there is no compiler: the Python loop then, the same hash."""
    global _FNV_C
    if _FNV_C is None:
        _FNV_C = False
        try:
            import ctypes
            import hashlib
            import subprocess
            d = os.environ.get('AREK_CACHE') or os.path.join(os.path.expanduser('~'), '.cache', 'arek')
            os.makedirs(d, exist_ok=True)
            so = os.path.join(d, 'fnv-%s.so' % hashlib.sha1(_FNV_SRC).hexdigest()[:12])
            if not os.path.exists(so):
                c = so[:-3] + '.c'
                with open(c, 'wb') as f:
                    f.write(_FNV_SRC)
                subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-shared', '-fPIC', '-o', so + '.tmp', c], check=True, capture_output=True, timeout=120)
                os.replace(so + '.tmp', so)
            fn = ctypes.CDLL(so).arek_fnv
            fn.restype, fn.argtypes = ctypes.c_uint64, [ctypes.c_char_p, ctypes.c_size_t]
            _FNV_C = fn
        except Exception:
            _FNV_C = False
    return _FNV_C or None


def fnv1a64(data, native=True):
    """The hash a ``start:lenh`` range records (1.1.0: long data in C when a compiler is there, same value)."""
    fn = _fnv_c() if native and len(data) >= 1024 else None
    if fn:
        b = bytes(data)
        return fn(b, len(b))
    h = 0xcbf29ce484222325
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & 0xffffffffffffffff
    return h


def parse_range(spec):
    """'start:len' or 'start:lenh' (hex) -> (start, length, hashed)."""
    start, _, ln = spec.partition(':')
    hashed = ln.endswith('h')
    return int(start, 16), int(ln.rstrip('h'), 16), hashed


def ranges_arg(ranges):
    """[(start, length[, hashed]), ...] -> the ``VAHL_TRACE_RANGES`` string."""
    return ','.join('%x:%x%s' % (r[0], r[1], 'h' if len(r) > 2 and r[2] else '') for r in ranges)


INPUT_KEYS = set('RLUDFSBC')
INPUT_MOUSE = re.compile(r'm(-?\d+):(-?\d+)')   # 1.0.22: the mouse of port 1 moves by dx, dy counter steps in the frame
INPUT_KEY = re.compile(r'[Kk][0-7][0-9a-f]')    # 1.0.65: a raw key pressed (K) or released (k) in the frame, code in two lower-case hex digits


def check_inputs(path):
    """An input file: one line per frame, the letters R L U D F S (joystick 2 and space) and, since 1.0.22, B / C (the
    left / right button of the mouse on port 1 held) and one ``m<dx>:<dy>`` (its counters move by dx, dy steps in that
    frame) in any order; empty = nothing held. 1.0.65: raw key events ``K<hh>`` (pressed) and ``k<hh>`` (released), hh =
    the key's raw code in two LOWER-CASE hex digits (``K60`` left shift down, ``k4c`` cursor up released) - an event of
    that frame, not a held state; several in a line reach the keyboard in their order. Returns the number of frames."""
    n = 0
    with open(path) as f:
        for n, line in enumerate(f, 1):
            rest = INPUT_MOUSE.sub('', INPUT_KEY.sub('', line.strip()), count=1)
            bad = set(rest) - INPUT_KEYS
            if bad:
                raise TraceError('%s line %d: %r - only R L U D F S B C, one m<dx>:<dy> and K<hh> / k<hh> (one line per frame)'
                                 % (path, n, ''.join(sorted(bad))))
    return n


def inputs_use_keys(path):
    """Does the input file have raw key events (needs vamiga-keys-899da5d.patch in the build)?"""
    with open(path) as f:
        return any(INPUT_KEY.search(line) for line in f)


def inputs_use_mouse(path):
    """Does the input file move the mouse or hold its buttons (needs vamiga-mouse-899da5d.patch in the build)?"""
    with open(path) as f:
        return any(INPUT_MOUSE.search(INPUT_KEY.sub('', line)) or 'B' in line or 'C' in line for line in f)


def env(path, ranges=None, length=None, inputs=None, reglog=None, audlog=None, skip=None,
        from_frame=None, buslog=None, bus_frames=None, reglog_regs=None, shots=None, shot_frames=None,
        poke=None, inputs_v=None):
    """Environment for a traced run of the patched VAHeadless. ``shot_frames``: (first, last), or (1.0.36) a list of
    windows and single frames [(a, b), c, ...] or the text 'a:b,c'; ``inputs_v``: (lo, hi) lines for the input of a frame."""
    e = {'VAHL_TRACE': str(path)}
    if ranges:
        e['VAHL_TRACE_RANGES'] = ranges_arg(ranges)
    if length:
        e['VAHL_TRACE_LEN'] = str(length)
    if inputs:
        check_inputs(inputs)
        e['VAHL_INPUTS'] = os.path.abspath(inputs)
        if inputs_v is not None:
            e['VAHL_INPUTS_V'] = '%d:%d' % tuple(inputs_v)
    if reglog:
        e['VAHL_REGLOG'] = os.path.abspath(reglog)
    if audlog:
        e['VAHL_AUDLOG'] = os.path.abspath(audlog)
    if skip:
        e['VAHL_TRACE_SKIP'] = str(skip)
    if from_frame is not None:
        e['VAHL_TRACE_FROM_FRAME'] = str(from_frame)
    if buslog:
        e['VAHL_BUSLOG'] = os.path.abspath(buslog)
        if bus_frames:
            e['VAHL_BUSLOG_FRAMES'] = '%d:%d' % tuple(bus_frames)
    if reglog_regs:
        e['VAHL_REGLOG_REGS'] = reglog_regs
    if shots:
        if not shot_frames:
            raise TraceError('shots need a frame window (first, last)')
        e['VAHL_SHOTS'] = os.path.abspath(shots)
        wins = shot_windows(shot_frames)
        if len(wins) > 64:                                  # 1.1.0: a step makes single frames; the build takes 64 windows -
            wins = shot_windows(shot_frames, step=False)    # the whole windows then, the frames between deleted after the run
        if len(wins) == 1:
            e['VAHL_SHOTS_FRAMES'] = '%d:%d' % wins[0]
        else:                                               # 1.0.36: several windows need vamiga-frames-899da5d.patch
            e['VAHL_SHOTS_LIST'] = ','.join('%d:%d' % w for w in wins)
    if poke:
        e['VAHL_POKE'] = os.path.abspath(poke)
    return e


def shot_windows(frames, step=True):
    """(first, last), [(a, b), c, ...] or 'a:b,c' -> [(a, b), ...] (1.0.36). 1.1.0 (JUMP-amiga): 'a:b:s' is every s-th
    frame from a to b - single frames; ``step=False`` gives its whole window (a, b) instead."""
    if isinstance(frames, str):
        out = []
        for part in frames.split(','):
            bits = part.strip().split(':')
            a = int(bits[0]); b = int(bits[1]) if len(bits) > 1 and bits[1] else a
            s = int(bits[2]) if len(bits) > 2 and bits[2] else 1
            if s < 1:
                raise ValueError('shot frames: a step must be 1 or more (%s)' % part)
            out.extend([(f, f) for f in range(a, b + 1, s)] if s > 1 and step else [(a, b)])
        return out
    frames = list(frames)
    if len(frames) == 2 and all(isinstance(x, int) for x in frames):
        return [(frames[0], frames[1])]
    return [(w, w) if isinstance(w, int) else (int(w[0]), int(w[1])) for w in frames]


def parse_poke(spec):
    """'F<frame>:ADDR=HEX' (when frame <frame>, decimal, begins) or 'PC:ADDR=HEX' (at the first
    breakpoint hit at PC, hex) -> (kind, when, addr, bytes); HEX may be @FILE (its bytes)."""
    left, _, value = spec.partition('=')
    when, _, addr = left.partition(':')
    if not (when and addr and value):
        raise TraceError('poke %r: F<frame>:ADDR=HEX or PC:ADDR=HEX' % spec)
    if when[0] in 'Ff' and when[1:].isdigit():
        kind, at = 'F', int(when[1:])
    else:
        kind, at = 'P', int(when.lstrip('$'), 16)
    data = open(value[1:], 'rb').read() if value.startswith('@') else bytes.fromhex(value)
    return kind, at, int(addr.lstrip('$'), 16), data


def write_pokes(specs, path):
    """The VAHL_POKE file for ``specs`` (numbers in hex, as the patch reads them)."""
    with open(path, 'w') as f:
        for kind, at, addr, data in (parse_poke(s) for s in specs):
            f.write('%s %x %x %s\n' % (kind, at, addr, data.hex()))
    return path


def shot_files(prefix):
    """The pictures a run with ``shots`` wrote: [(frame, path.raw)], by frame."""
    import glob
    out = []
    for p in glob.glob(os.path.abspath(prefix) + '_*.raw'):
        tail = p[len(os.path.abspath(prefix)) + 1:-4]
        if tail.isdigit():
            out.append((int(tail), p))
    return sorted(out)


# vamiga-buslog-899da5d.patch: BusOwner of vAmiga 899da5d
BUS_OWNERS = ['none', 'CPU', 'refresh', 'disk', 'aud0', 'aud1', 'aud2', 'aud3'] + \
    ['bpl%d' % k for k in range(1, 9)] + ['spr%d' % k for k in range(8)] + ['copper', 'blitter', 'blocked']
BUS_LETTER = '.CRDAAAA' + '12345678' + 'SSSSSSSS' + 'cbx'


def read_buslog(src):
    """A ``VAHL_BUSLOG`` file: ``{'lines': {(frame, v): owners}, 'waits': [...], 'blits': [...]}``.
    owners: one BusOwner byte per DMA slot (``BUS_OWNERS``); a wait: frame, v, h, slots, pc, owner
    (of the slot the CPU asked for); a blit: frame, v, h, bltcon0/1, size, pointers, modulos,
    and ``end`` (frame, v, h) when the blit ended inside the log."""
    data = src if isinstance(src, (bytes, bytearray)) else open(src, 'rb').read()
    pos, n, lines, waits, blits = 0, len(data), {}, [], []
    open_blit = None
    while pos < n:
        tag = data[pos:pos + 1]
        try:
            if tag == b'L':
                frame, v, cnt = struct.unpack_from('<IHH', data, pos + 1)
                lines[(frame, v)] = bytes(data[pos + 9:pos + 9 + cnt])
                pos += 9 + cnt
            elif tag == b'W':
                frame, v, h, slots, pc, owner = struct.unpack_from('<IHHHIb', data, pos + 1)
                waits.append({'frame': frame, 'v': v, 'h': h, 'slots': slots, 'pc': pc,
                              'owner': BUS_OWNERS[owner] if 0 <= owner < len(BUS_OWNERS) else owner})
                pos += 16
            elif tag == b'B':
                f = struct.unpack_from('<IHHHHHHIIIIhhhh', data, pos + 1)
                open_blit = {'frame': f[0], 'v': f[1], 'h': f[2], 'bltcon0': f[3], 'bltcon1': f[4],
                             'width': f[5], 'height': f[6], 'pt': list(f[7:11]), 'mod': list(f[11:15]), 'end': None}
                blits.append(open_blit)
                pos += 41
            elif tag == b'E':
                frame, v, h = struct.unpack_from('<IHH', data, pos + 1)
                if open_blit is not None and open_blit['end'] is None:
                    open_blit['end'] = (frame, v, h)
                pos += 9
            else:
                raise TraceError('buslog: unknown record %r at offset %d' % (tag, pos))
        except struct.error:
            raise TraceError('buslog: truncated record at offset %d' % pos) from None
    return {'lines': lines, 'waits': waits, 'blits': blits}


def bus_summary(log):
    """Per frame: DMA slots by owner (grouped: CPU, refresh, disk, audio, bitplane, sprite, copper,
    blitter, free), CPU waits (count, slots) and blits."""
    group = ['free', 'CPU', 'refresh', 'disk'] + ['audio'] * 4 + ['bitplane'] * 8 + ['sprite'] * 8 + \
        ['copper', 'blitter', 'blocked']
    out = {}
    for (frame, v), owners in log['lines'].items():
        row = out.setdefault(frame, {'lines': 0, 'slots': {}, 'cpu_waits': 0, 'cpu_wait_slots': 0, 'blits': 0})
        row['lines'] += 1
        for o in owners:
            g = group[o] if 0 <= o < len(group) else str(o)
            row['slots'][g] = row['slots'].get(g, 0) + 1
    for w in log['waits']:
        row = out.setdefault(w['frame'], {'lines': 0, 'slots': {}, 'cpu_waits': 0, 'cpu_wait_slots': 0, 'blits': 0})
        row['cpu_waits'] += 1
        row['cpu_wait_slots'] += w['slots']
    for b in log['blits']:
        out.setdefault(b['frame'], {'lines': 0, 'slots': {}, 'cpu_waits': 0, 'cpu_wait_slots': 0, 'blits': 0})['blits'] += 1
    return dict(sorted(out.items()))


def bus_line(owners):
    """A line of the bus map as letters: . free, C CPU, R refresh, D disk, A audio, 1-8 bitplanes,
    S sprites, c Copper, b blitter, x blocked."""
    return ''.join(BUS_LETTER[o] if 0 <= o < len(BUS_LETTER) else '?' for o in owners)


REG_NAMES = {0x096: 'DMACON', 0x09a: 'INTENA', 0x09c: 'INTREQ', 0x09e: 'ADKCON'}
for _ch in range(4):
    for _off, _n in ((0, 'LCH'), (2, 'LCL'), (4, 'LEN'), (6, 'PER'), (8, 'VOL'), (10, 'DAT')):
        REG_NAMES[0x0a0 + 16 * _ch + _off] = 'AUD%d%s' % (_ch, _n)


def reg_name(reg):
    """Name of a custom register offset (the audio set above, else the Copper's names)."""
    if reg in REG_NAMES:
        return REG_NAMES[reg]
    from ..copper import regname
    return regname(reg)


def read_reglog(src):
    """Records of a ``VAHL_REGLOG`` file (16 bytes each): ``frame, v, h, reg, name, value,
    pc, agnus`` (agnus = written by DMA, not by the CPU)."""
    data = src if isinstance(src, (bytes, bytearray)) else open(src, 'rb').read()
    if len(data) % 16:
        raise TraceError('reglog length %d is not a multiple of 16' % len(data))
    out = []
    for frame, beam, rv, pc in struct.iter_unpack('<4I', data):
        reg = rv >> 16
        out.append({'frame': frame, 'v': beam >> 16, 'h': beam & 0xffff, 'reg': reg,
                    'name': reg_name(reg), 'value': rv & 0xffff,
                    'pc': pc & 0xffffff, 'agnus': bool(pc >> 24)})
    return out


def reglog_from(path, frame):
    """Drop a register log's records before ``frame`` (in place). Returns how many are left."""
    with open(path, 'rb') as f:
        data = f.read()
    data = data[:len(data) - len(data) % 16]
    keep = [data[k:k + 16] for k in range(0, len(data), 16) if struct.unpack_from('<I', data, k)[0] >= frame]
    with open(path, 'wb') as f:
        f.write(b''.join(keep))
    return len(keep)


def encode_reglog(rows):
    """The ``VAHL_REGLOG`` layout for a rebuild's own register writes, so ``arek parity`` compares
    sound both ways: rows as ``read_reglog`` returns them (``frame, v, h, reg, value, pc, agnus``;
    missing keys are 0 / False) or tuples ``(frame, reg, value)`` / ``(frame, v, h, reg, value)``."""
    out = []
    for r in rows:
        if isinstance(r, dict):
            frame, v, h, reg, value = r['frame'], r.get('v', 0), r.get('h', 0), r['reg'], r['value']
            pc, agnus = r.get('pc', 0), r.get('agnus', False)
        elif len(r) == 3:
            (frame, reg, value), v, h, pc, agnus = r, 0, 0, 0, False
        else:
            frame, v, h, reg, value = r[:5]
            pc, agnus = (r[5] if len(r) > 5 else 0), (r[6] if len(r) > 6 else False)
        out.append(struct.pack('<4I', frame, ((v & 0xffff) << 16) | (h & 0xffff), ((reg & 0xffff) << 16) | (value & 0xffff),
                               (pc & 0xffffff) | (0x01000000 if agnus else 0)))
    return b''.join(out)


def read_audlog(src):
    """Samples of a ``VAHL_AUDLOG`` file (12 bytes each): ``(frame, v, h, sample*volume, channel)``."""
    data = src if isinstance(src, (bytes, bytearray)) else open(src, 'rb').read()
    if len(data) % 12:
        raise TraceError('audlog length %d is not a multiple of 12' % len(data))
    return [(frame, beam >> 16, beam & 0xffff, struct.unpack('<h', struct.pack('<H', sc >> 16))[0], sc & 0xffff)
            for frame, beam, sc in struct.iter_unpack('<3I', data)]


def arm_events(t, breaks=(), watches=()):
    """RetroShell events that arm the trace at second ``t``: breakpoints and
    watchpoints with ignore count 0 (the patch records instead of stopping)."""
    ev = [(t, 'debugger')]
    ev += [(t, 'break at $%x 0' % b) for b in breaks]
    ev += [(t, 'watch at $%x 0' % w) for w in watches]
    ev.append((t, 'commander'))
    return ev


PATCH_OF = {'VAHL_TRACE': 'vamiga-trace*.patch', 'VAHL_TRACE_RANGES': 'vamiga-trace-ranges-899da5d.patch',
            'VAHL_INPUTS': 'vamiga-inputs-reglog-899da5d.patch', 'VAHL_REGLOG': 'vamiga-inputs-reglog-899da5d.patch',
            'VAHL_AUDLOG': 'vamiga-inputs-reglog-899da5d.patch', 'VAHL_TRACE_SKIP': 'vamiga-inputs-reglog-899da5d.patch',
            'VAHL_TRACE_FROM_FRAME': 'vamiga-inputs-reglog-899da5d.patch',
            'VAHL_BUSLOG': 'vamiga-buslog-899da5d.patch', 'VAHL_BUSLOG_FRAMES': 'vamiga-buslog-899da5d.patch',
            'VAHL_REGLOG_REGS': 'vamiga-shots-regset-899da5d.patch', 'VAHL_SHOTS': 'vamiga-shots-regset-899da5d.patch',
            'VAHL_SHOTS_FRAMES': 'vamiga-shots-regset-899da5d.patch', 'VAHL_POKE': 'vamiga-poke-899da5d.patch',
            'VAHL_MOUSE_OFF': 'vamiga-mouse-899da5d.patch', 'VAHL_KEYS_OFF': 'vamiga-keys-899da5d.patch',
            'VAHL_INPUTS_V': 'vamiga-frames-899da5d.patch', 'VAHL_SHOTS_LIST': 'vamiga-frames-899da5d.patch',
            'VAHL_STOP_FRAME': 'vamiga-stop-899da5d.patch'}   # 1.0.36   # 1.0.22: the mouse in VAHL_INPUTS and `mouse1 move` (the env switches it off)


def no_trace_reason(out, breaks, watches, t_arm, t_end, patched, ended):
    """Why a traced run wrote no trace. 1.2.1 (KRAK-amiga KIT-GAP 1): the old text asked only about the patch, also
    when the patch was there and the game simply had not reached the breakpoint before ``--end`` (it started after
    6.4 s, the run ended at 6 s) - and that sent the search to the emulator. ``ended``: the end picture was saved."""
    what = ', '.join(['breakpoint $%x' % b for b in breaks] + ['watchpoint $%x' % w for w in watches])
    if ended:
        text = ('no trace written: %s not hit between --arm %g s and --end %g s (the run reached the end); arm earlier, '
                'end later or check the address' % (what, t_arm, t_end))
    else:
        text = 'no trace written and the run did not reach --end %g s (no end picture %s.png)' % (t_end, out)
    if not patched:
        text += '; VAHL could not be checked for a trace patch (see docs/HEADLESS.md)'
    return text + ' (see %s.log)' % out


def require_patch(vahl, variables):
    """The binary must know every environment variable the run relies on; a build
    without the patch ignores it silently (or stops at the first breakpoint and hangs)."""
    with open(vahl, 'rb') as f:
        blob = f.read()
    missing = [v for v in variables if v.encode() not in blob]
    if missing:
        raise TraceError('%s was not built with %s (it does not know %s) - see docs/HEADLESS.md'
                         % (vahl, ', '.join(sorted({PATCH_OF[v] for v in missing})), ', '.join(missing)))


def capture(conf, out, events, t_arm, t_end, breaks=(), watches=(), ranges=None, adf=None,
            timeout=1200, setup=(), inputs=None, reglog=None, audlog=None, skip=None, from_frame=None,
            buslog=None, bus_frames=None, reglog_regs=None, shots=None, shot_frames=None, pokes=None, inputs_v=None,
            capture_at=None, capture_dir=None, capture_addr=None, capture_regions=(), capture_ram=524288, at_frames=False):
    """Run the original with ``events`` (``[(second, retroshell command)]``),
    arm the trace at ``t_arm`` and stop at ``t_end``. Writes ``out`` (the
    trace), ``out + '.retrosh'`` (the script) and ``out + '.log'``; returns
    the number of records.

    1.0.55 ``capture_at`` = F with ``capture_dir``: the first breakpoint hit in frame F or later (at ``capture_addr``,
    when given) is recorded and STOPS the run; the machine is dumped into ``capture_dir`` as ``arek bpstate`` does
    (cpu.json with the CIAs and the drive, creg.bin, the RAM) - a state and a trace of one run, with the run's own
    inputs file and frame numbers. Needs a build with vamiga-stop-899da5d.patch (VAHL_STOP_FRAME).

    1.8.0 ``at_frames`` (ABTA KIT-GAP G19): the frame every second's events ran in goes to ``out + '.at.json'``
    ([{"t", "frame", "v", "h", "commands"}], read back by ``at_frames_of``) - a rebuild that gets the same events (a
    disk out of the drive, another one in) applies them in those frames. The script asks the debugger for the beam
    before each second's commands (shot.build_script stamp); the trace itself is the same with and without."""
    from . import shot
    if not breaks and not watches and not (buslog or reglog or audlog or shots or pokes):
        raise TraceError('nothing to trace: give breakpoints and/or watchpoints (or only logs/shots/pokes)')
    if inputs and not breaks:
        # 1.0.43: the patched emulator applies a line of the inputs file when a breakpoint is hit (vamiga-inputs-reglog);
        # without one the game ran idle and the pictures / logs looked like a measurement with those inputs
        raise TraceError('inputs are applied at breakpoint hits: give the breakpoint the frame is counted by (--break ADDR, '
                         'e.g. the level-3 handler) - without one no line of %s would be used' % inputs)
    poke = write_pokes(pokes, out + '.poke') if pokes else None
    adf = shot.check_disk(conf, adf or conf.get('ADF1'))
    e = env(out, ranges, inputs=inputs, reglog=reglog, audlog=audlog, skip=skip, from_frame=from_frame,
            buslog=buslog, bus_frames=bus_frames, reglog_regs=reglog_regs, shots=shots, shot_frames=shot_frames,
            poke=poke, inputs_v=inputs_v)
    stop = None
    if capture_at is not None:
        from . import bpstate
        if not capture_dir or not breaks:
            raise TraceError('--capture-at needs --capture-dir and a breakpoint (the stop is a breakpoint hit)')
        if os.path.exists(capture_dir):
            raise TraceError('choose a new folder for the capture: %s' % capture_dir)
        os.makedirs(capture_dir)
        stop = bpstate.stop_script(os.path.abspath(capture_dir), 'f%d' % capture_at, capture_ram, capture_regions)
        e['VAHL_STOP_FRAME'] = str(capture_at)
        e['VAHL_ONSTOP'] = stop[0]
        if capture_addr is not None:
            e['VAHL_STOP_ADDR'] = '%x' % capture_addr
        # 1.13.6 (SOTB3 KIT-GAP G14): BPL1MOD / BPL2MOD are not in the emulator's dump - off a register log of this run
        own_log = os.path.join(os.path.abspath(capture_dir), 'regs_f%d.vrl' % capture_at)
        logged = bpstate.logged_regs_env(conf, own_log, reglog, reglog_regs)
        e.update(logged)
    needed = [k for k in e if k not in ('VAHL_TRACE_LEN', 'VAHL_ONSTOP', 'VAHL_STOP_ADDR')]
    if any(len(r) > 2 and r[2] for r in ranges or ()):
        needed.append('VAHL_TRACE_SKIP')            # hashed ranges came with the inputs/reglog patch
    if inputs and inputs_use_mouse(inputs):
        needed.append('VAHL_MOUSE_OFF')             # 1.0.22: mouse tokens need the mouse patch, else they are silently ignored
    if inputs and inputs_use_keys(inputs):
        needed.append('VAHL_KEYS_OFF')              # 1.0.65: raw key tokens need the keys patch
    if conf.get('VAHL') and os.path.isfile(conf['VAHL']):
        require_patch(conf['VAHL'], needed)
    from . import config
    config.require(conf, 'ROM')
    # 1.0.39: nothing of an earlier run may survive into this one - a stale reglog or picture was returned as this run's
    # 1.2.1: the end picture by an absolute path - VAHeadless saved a relative one into /tmp (as .raw), so it was never
    # next to the trace; it now tells whether the run reached --end, and is kept as out.png
    end = os.path.abspath(out)
    for old in [out, out + '.log', out + '.at.json', end + '.png', end + '.raw', reglog, audlog, buslog]:
        if old and os.path.exists(old):
            os.unlink(old)
    for _, raw in shot_files(shots) if shots else ():
        for old in (raw, raw[:-4] + '.png'):
            if os.path.exists(old):
                os.unlink(old)
    arm = arm_events(t_arm, breaks, watches) if (breaks or watches) else []
    script = shot.build_script(conf, adf, list(events) + arm,
                               t_end, end + '.png', setup, stamp=at_frames)
    with open(out + '.retrosh', 'w') as f:
        f.write(script)
    log = shot.run_script(conf, script, capture=True, timeout=timeout, env=e, log_path=out + '.log')
    if at_frames:
        import json
        batches = {}
        for t, cmd in sorted(list(events) + arm, key=lambda x: x[0]):
            if t <= t_end:
                batches.setdefault(t, []).append(cmd)
        rows = [{'t': t, 'frame': f, 'v': v, 'h': h, 'commands': cmds}
                for (t, cmds), (f, v, h) in zip(batches.items(), shot.at_frames(log))]
        with open(out + '.at.json', 'w') as f:
            json.dump(rows, f, indent=1)
    if stop:
        from . import bpstate
        if not os.path.exists(stop[1]):
            raise TraceError('the run did not stop for the capture: no breakpoint hit in frame %d or later before the end '
                             '(see %s.log)' % (capture_at, out))
        st = bpstate.parse_stop(log, stop[1], stop[2])
        extra = {}
        if logged:                                    # 1.13.6: BPL1MOD / BPL2MOD off the run's register log
            st['regs_logged'] = bpstate.logged_regs_fill(st, os.path.abspath(reglog) if reglog else own_log, not reglog, reglog_regs)
        if inputs and skip is None and from_frame is None and os.path.exists(out):     # 1.6.1 (ABTA G12): VAHL_INPUTS at the stop
            win = tuple(inputs_v) if inputs_v else (0, 99)
            got = inputs_state(out, win)
            if got:
                extra = dict(inputs_taken=got[0], inputs_frame_taken=got[1], inputs_v=list(win), trace_path=os.path.abspath(out),
                             inputs_breaks=[b for b in breaks], capture_addr=capture_addr)
        bpstate.write_capture(capture_dir, st, conf, adf, os.path.basename(stop[1]), events=list(events), breakpoint=st.get('pc'),
                              capture_at=capture_at, trace=os.path.basename(out), inputs=os.path.basename(inputs) if inputs else None,
                              **extra)
        with open(os.path.join(capture_dir, 'capture.log'), 'w') as f:
            f.write(log)
    if reglog and from_frame is not None and os.path.exists(reglog):
        # 1.0.57 (SWIV): --from-frame holds for the register log too - the build logs from power-on, and a comparison with
        # a rebuild that starts at that frame counted the Kickstart's writes as frames only the original has
        reglog_from(reglog, from_frame)
    ended = os.path.exists(end + '.raw')
    if ended:
        try:
            shot.raw_to_png(end + '.raw', end + '.png')
            os.remove(end + '.raw')
        except shot.HeadlessError:
            pass                                     # an odd size: keep the raw as it came
    if not os.path.exists(out):
        if not (buslog or reglog or audlog or shots or pokes):
            patched = bool(conf.get('VAHL') and os.path.isfile(conf['VAHL']))   # require_patch above checked VAHL_TRACE
            raise TraceError(no_trace_reason(out, breaks, watches, t_arm, t_end, patched, ended))
        open(out, 'wb').close()                      # only logs or pictures were wanted; no breakpoint was hit
    got = set()
    want = [f for a, b in shot_windows(shot_frames) for f in range(a, b + 1)] if shots else []
    keep = set(want)
    for frame, raw in shot_files(shots) if shots else ():
        if frame not in keep:                        # 1.1.0: between the frames of a step
            os.remove(raw)
            continue
        shot.raw_to_png(raw, raw[:-4] + '.png')
        got.add(frame)
    if shots:                                        # 1.0.39: every asked picture must be there
        lost = [f for f in want if f not in got]
        if lost:
            raise TraceError('%d of %d asked pictures were not written (frames %s%s): the run ended before them, or the '
                             'build takes at most 64 windows (see %s.log)' % (len(lost), len(want), ', '.join(str(f) for f in lost[:8]),
                                                                           ', ...' if len(lost) > 8 else '', out))
    return sum(1 for _ in records(out))


def at_frames_of(out):
    """The rows ``capture(..., at_frames=True)`` wrote beside trace ``out``: [{"t", "frame", "v", "h", "commands"}]."""
    import json
    with open(out + '.at.json') as f:
        return json.load(f)


def summary(src, fields=None):
    """One row per record: hit, frame, beam, kind, pc, and ``fields``
    (``{name: (addr, fmt)}``) read from the captured ranges."""
    rows = []
    for r in records(src):
        row = {'hit': r['hit'], 'frame': r['frame'], 'v': r['v'], 'h': r['h'], 'kind': r['kind'],
               'addr': r['addr'], 'pc': r['pc'], 'sr': r['sr'], 'd': r['d'], 'a': r['a'],
               'ranges': {('%x' % s): len(b) for s, b in r['ranges'].items()},
               'hashes': {('%x' % s): '%016x' % hv for s, (_, hv) in r['hashes'].items()}}
        for name, (addr, fmt) in (fields or {}).items():
            row[name] = read(r, addr, fmt)
        rows.append(row)
    return rows


def format_summary(rows, fields=()):
    L = ['%d records' % len(rows)]
    for r in rows:
        extra = ' '.join('%s=%s' % (k, r[k]) for k in fields)
        L.append('%5d  frame %6d  beam %3d,%3d  %s  %06x  pc %06x  %s' % (
            r['hit'], r['frame'], r['v'], r['h'], r['kind'], r['addr'], r['pc'], extra))
    return '\n'.join(L)
