"""The host of a translation (path B): the C files a rebuild includes around the output of
``arek recomp`` so the translated game runs with the kit's models - time from the bus model
per DMA slot, the beam, interrupts, the CIAs, Paula's audio DMA and output, the OCS picture
line by line - and the drivers that run it against the original's captures. Extracted from the
Alien Breed II project (docs/HOST.md).

    arek host copy DIR                  # arek_host.h, arek_display.h, arek_audio.h, arek_host_disk.h, the drivers, the engine (plus `arek bus copy`)
    arek host state CAPTURE OUT         # a bpstate capture -> the state folder the trace driver starts from
    arek host pack STATE OUT.bin        # the state folder as one file for the engine (engine_init)
    arek host engine OUT --game game.c --l3 f_x --entry f_y [--native] [--run]   # the emcc (or cc) command for arek_host_engine.c
    arek host engine OUT ... --lib [--target arm64-apple-ios17.0[-simulator]] --run   # a static library + header for an app (1.2.0)

``render(ram, cop1lc, regs)`` runs the C renderer (``arek_display_render.c``) on a chip RAM image
and returns the frame's pixels, the way ``arek.display.render`` does in Python: the tests hold the
two against each other and ``arek selftest display --c`` holds the C one against the emulator.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = tuple(sorted(f for f in os.listdir(HERE) if f.endswith(('.h', '.c', '.js'))))   # every source of the host (G55: a list forgot a header)
STATE_MAGIC = b'AREKSTATE1\0'
ENGINE_API = ('engine_alloc', 'engine_init', 'engine_set_disk', 'engine_run', 'engine_waiting', 'engine_ended', 'engine_error',
              'engine_done', 'engine_allow', 'engine_keys', 'engine_keys2', 'engine_key', 'engine_fr_frame', 'engine_fr_aud0',
              'engine_fr_naud', 'engine_fr_led', 'engine_aud_ring', 'engine_aud_size', 'engine_rgb', 'engine_rgb_w', 'engine_rgb_h',
              'engine_pix', 'engine_pix_w', 'engine_pix_h', 'engine_led', 'engine_frame_no', 'engine_peek8', 'engine_poke8',
              'engine_disk_reads', 'engine_disk_fails', 'engine_hash_hex', 'engine_stop', 'engine_parked', 'engine_threaded',
              'engine_aud_written', 'engine_aud_read', 'engine_aud_low', 'engine_hash_on', 'engine_cpu_speed',
              'engine_dac', 'engine_keyboard', 'engine_picture', 'engine_aud_gain', 'engine_aud_limit_min',
              'engine_aud_mix', 'engine_aud_counts', 'engine_cop_seen', 'engine_cop_words',
              'engine_save', 'engine_saved', 'engine_save_data', 'engine_save_free', 'engine_load', 'engine_save_id',
              'engine_load_disk', 'engine_fast_load', 'engine_loading', 'engine_disk_idle')


def copy(dest):
    """Copy the host's sources into ``dest`` (a project's lib folder, next to ``arek bus copy``). Returns the paths."""
    os.makedirs(dest, exist_ok=True)
    out = []
    for name in FILES:
        shutil.copy(os.path.join(HERE, name), os.path.join(dest, name))
        out.append(os.path.join(dest, name))
    return out


def compiler():
    return shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')


def compile_render(out=None, cc=None):
    """Build ``arek_display_render`` (one frame from a RAM image with the C renderer). Returns the executable."""
    cc = cc or compiler()
    if not cc:
        raise RuntimeError('no C compiler (cc, gcc or clang) for the renderer')
    out = out or os.path.join(tempfile.mkdtemp(prefix='arek-host'), 'arek_display_render')
    subprocess.run([cc, '-O2', '-I', HERE, '-o', out, os.path.join(HERE, 'arek_display_render.c'), '-lm'], check=True)
    return out


def render(ram, cop1lc, regs=None, exe=None, lines=312):
    """The C renderer on ``ram`` (bytes): ``(pixels, rgb)`` - ``pixels[v][h]`` 12-bit colours (bit 12 = EHB half
    bright) for ``lines`` lines, ``rgb`` the 716 x 285 RGB24 screenshot. ``regs``: {offset: value} at the frame start.
    ``render.hires`` afterwards holds {v: [912 pixels]} of the lines drawn in hires (as ``Frame.hires``)."""
    exe = exe or compile_render()
    d = tempfile.mkdtemp(prefix='arek-render')
    rp, raw, pix = os.path.join(d, 'ram.bin'), os.path.join(d, 'out.raw'), os.path.join(d, 'out.pix')
    with open(rp, 'wb') as f:
        f.write(bytes(ram))
    args = [exe, rp, '%x' % cop1lc, raw, pix]
    if regs:
        words = [0] * 0x100
        for off, v in regs.items():
            words[off >> 1] = v & 0xffff
        rg = os.path.join(d, 'regs.txt')
        with open(rg, 'w') as f:
            f.write(' '.join('%x' % w for w in words) + '\n')
        args.append(rg)
    subprocess.run(args, check=True)
    with open(pix, 'rb') as f:
        data = f.read()
    width = 456
    pixels = [list(struct.unpack('<%dH' % width, data[v * width * 2:(v + 1) * width * 2])) for v in range(min(lines, 312))]
    pos = 312 * width * 2
    flags = data[pos:pos + 312]
    pos += 312
    hires = {}
    for v in range(312):
        if flags[v]:
            hires[v] = list(struct.unpack('<%dH' % (2 * width), data[pos:pos + 4 * width]))
            pos += 4 * width
    with open(raw, 'rb') as f:
        rgb = f.read()
    shutil.rmtree(d, ignore_errors=True)
    render.hires = hires
    return pixels, rgb


def state(capture, out, trace=None, inputs_pcs=None):
    """The state folder a host driver starts from (``arek_host_trace.c``), from an ``arek bpstate`` capture folder:
    ``chip.bin`` (chip RAM from 0), ``slow.bin`` (the first extra region, zeros without one), ``creg.bin`` (the custom
    registers, ``bpstate.chip_regs``), ``state.txt`` (D0-D7, A0-A7; SR, beam time in CCK, INTREQ, PC; CIA-A PRA SDR ICR,
    JOY0DAT JOY1DAT POTGOR; frame; 1.0.49, when the capture has the CIAs: for CIA-A then CIA-B the latch, counter and
    control register of timer A and of timer B, the interrupt mask and the ICR - a state taken in the middle of a game
    keeps its running timers and their interrupts). SR comes from cpu.json ``sr`` or from record 0 of ``trace`` (a trace armed at the
    same stop); the CIA and joystick values from cpu.json ``chips`` (``ciaa``) when the build prints them, else
    defaults (PRA $FE, POTGOR $5500). Returns the metadata dict."""
    from ..headless import bpstate
    capture = os.path.abspath(capture)
    with open(os.path.join(capture, 'cpu.json')) as f:
        meta = json.load(f)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(capture, meta['ram_file']), 'rb') as f:
        chip = f.read()
    with open(os.path.join(out, 'chip.bin'), 'wb') as f:
        f.write(chip[:0x80000].ljust(0x80000, b'\0'))
    slow = b''
    if meta.get('regions'):
        with open(os.path.join(capture, meta['regions'][0]['file']), 'rb') as f:
            slow = f.read()
    with open(os.path.join(out, 'slow.bin'), 'wb') as f:
        f.write(slow[:0x80000].ljust(0x80000, b'\0'))
    with open(os.path.join(out, 'creg.bin'), 'wb') as f:
        f.write(bpstate.chip_regs(meta.get('chips', {})))
    if meta.get('isp') is None and os.path.exists(os.path.join(capture, 'capture.log')):
        # 1.4.0: a capture from before 1.4.0 has ISP / USP only in its log (`r cpu`)
        with open(os.path.join(capture, 'capture.log'), errors='replace') as f:
            regs = bpstate.parse_regs(f.read())
        meta['isp'], meta['usp'] = regs.get('isp'), regs.get('usp')
    sr = meta.get('sr')
    if sr is None and trace:
        from ..headless import trace as tr
        r0 = next(iter(tr.records(trace)))
        if r0['pc'] != meta['pc']:
            raise ValueError('trace record 0 (pc %x) is not the capture stop (pc %x)' % (r0['pc'], meta['pc']))
        sr = r0['sr']
    if sr is None:
        ccr = meta.get('ccr') or {}
        sr = 0x2000 | (ccr.get('x', 0) << 4) | (ccr.get('n', 0) << 3) | (ccr.get('z', 0) << 2) | (ccr.get('v', 0) << 1) | ccr.get('c', 0)
    chips = meta.get('chips', {})
    cia = chips.get('ciaa', {})
    pa = chips.get('paula', {})
    v, h = meta['beam']['position']
    with open(os.path.join(out, 'state.txt'), 'w') as f:
        f.write(' '.join('%x' % x for x in meta['d']) + '\n' + ' '.join('%x' % x for x in meta['a']) + '\n')
        f.write('%x %d %x %x\n' % (sr, v * 227 + h, pa.get('INTREQ', 0) if isinstance(pa.get('INTREQ', 0), int) else 0, meta['pc']))
        f.write('%x %x %x %x %x %x\n' % (cia.get('PRA', 0xfe) if isinstance(cia.get('PRA', 0xfe), int) else 0xfe,
                                         cia.get('SDR', 0) if isinstance(cia.get('SDR', 0), int) else 0,
                                         cia.get('ICR', 0) if isinstance(cia.get('ICR', 0), int) else 0,
                                         0, 0, 0x5500))
        f.write('%d\n' % meta['beam']['frame'])
        cias = [bpstate.cia_regs(chips.get(n), clock=meta['beam'].get('clock')) for n in ('ciaa', 'ciab')]
        if all(cias):                                    # 1.0.49: the timers, masks and pending bits of both CIAs
            f.write(' '.join('%x %x %x %x %x %x %x %x' % (c['LA'], c['TA'], c['CRA'], c['LB'], c['TB'], c['CRB'], c['IMR'], c['ICR'])
                             for c in cias) + '\n')
        sp = stack_pointers(meta, sr)
        if sp:                                           # 1.4.0 (ABTA G4): both stack pointers - user mode needs the SSP for interrupts
            f.write('@sp %x %x\n' % sp)
        dr = meta.get('drive') or {}
        if 'cylinder' in dr and 'offset' in dr:          # 1.0.53: the drive for a host with HOST_FLOPPY - cylinder, byte under the head, colour clocks to the next byte, motor, PRB
            f.write('@drive %d %d %d %d %x\n' % (dr['cylinder'], dr['offset'] // 8, dr.get('dsk_due', 55), 1 if dr.get('motor') else 0, dr.get('prb', 0xff)))
        for i, name in enumerate(('ciaa', 'ciab')):     # 1.7.5: the TOD counters (Tower Assault seeds its random numbers with CIA-B's)
            tod = (chips.get(name) or {}).get('tod')
            if tod and 'counter' in tod:
                f.write('@tod %d %06x %06x %06x %d %d\n' % (i, tod['counter'], tod.get('alarm', 0), tod.get('latch', 0),
                                                          1 if tod.get('frozen') else 0, 1 if tod.get('stopped') else 0))
        cop = chips.get('copper') or {}
        if all(isinstance(cop.get(k), int) for k in ('COPPC', 'COPINS1', 'COPINS2')):
            # 1.11.1 (ABTA G22): where the Copper stands - its instruction's address, the words of it fetched (a capture
            # made before 1.11.1 does not say: 4, the whole instruction - a WAIT that waits), the two words
            f.write('@copper %06x %d %04x %04x\n' % (cop['COPPC'] & 0xffffff, cop.get('COPPC+', 4), cop['COPINS1'] & 0xffff, cop['COPINS2'] & 0xffff))
        for line in audio_lines(meta):                   # 1.0.60: Paula's four channels where the original's stood
            f.write(line + '\n')
        lof = capture_lof(capture, meta)
        if lof is not None:                              # 1.5.3 (ABTA G8): the field - a game that left interlace in a short one plays on 312 lines
            f.write('@lof %d\n' % lof)
        if isinstance(meta['beam'].get('clock'), int):   # 1.5.3 (ABTA G8): the master clock - the E clock's phase
            f.write('@clock %d\n' % meta['beam']['clock'])
        inp = capture_inputs(capture, meta, inputs_pcs)
        if inp:                                          # 1.6.1 (ABTA G12): the input lines the original had taken at the stop
            f.write('@input %d %d\n' % inp)
    playing = audio_playing(meta)
    if not meta.get('audio'):
        import sys
        if playing:
            print('arek host state: channel %s is playing at the capture and the capture has no audio state - the host starts '
                  'with silent channels and without their DMA slots (capture with a build that has vamiga-audstate-899da5d.patch)'
                  % ', '.join(str(c) for c in playing), file=sys.stderr)
        else:   # 1.0.78 (SWIV KIT-GAP 11): even silent channels carry their period latch - something before the capture wrote
                # AUDxPER = 1 and the game enabled the DMA of three channels before writing their periods: 1 in the original,
                # 0 (= 65536) in the host, 1 700 frames later the VBL came 2 colour clocks apart and a seed read VHPOSR
            print('arek host state: the capture has no audio state - the host starts Paula\'s period latches (AUDxPER) at 0; '
                  'a game that enables a channel before writing its period runs it at 65536 there (capture with a build that '
                  'has vamiga-audstate-899da5d.patch, or add the @audio lines)', file=sys.stderr)
    return {'sr': sr, 'frame': meta['beam']['frame'], 'time': v * 227 + h, 'pc': meta['pc'], 'dir': os.path.abspath(out)}


def capture_inputs(capture, meta, pcs=None):
    """1.6.1 (ABTA KIT-GAP G12): ``(n, taken)`` - the lines of ``--inputs`` the emulator had taken when a ``trace run
    --capture-at`` stopped (cpu.json's inputs_taken; a capture from before 1.6.1: counted from that run's own trace,
    which the run wrote next to the capture folder). Every breakpoint hit inside the window takes a line, the stop
    address's too: ``pcs`` counts only these breakpoints' hits - the count of the run the host is compared with, when
    that run has no breakpoint at the stop address (Tower Assault: $C00ABC alone took the line in frames 8562 and 8587
    of a capture run, the comparison run without it was two lines behind). None for a capture without inputs."""
    import sys
    if not meta.get('inputs') or meta.get('capture_at') is None:
        return None
    path = meta.get('trace_path')
    if not path or not os.path.exists(path):
        path = os.path.join(os.path.dirname(os.path.abspath(capture)), meta.get('trace') or '')
    have = bool(meta.get('trace')) and os.path.isfile(path)
    from ..headless import trace
    win = tuple(meta.get('inputs_v') or (0, 99))
    if pcs:
        if not have:
            raise ValueError('--inputs-pc counts in the capture run\'s own trace and %s is not there' % path)
        got = trace.inputs_state(path, win, set(pcs))
    elif 'inputs_taken' in meta:
        got = (int(meta['inputs_taken']), bool(meta.get('inputs_frame_taken')))
    elif have:
        got = trace.inputs_state(path, win)
    else:
        return None
    if not got:
        return None
    stop = meta.get('capture_addr') if meta.get('capture_addr') is not None else meta.get('breakpoint')
    if not pcs and have and stop is not None:
        other = {r['pc'] for r in trace.records(path) if r['kind'] != 'VTW2'} - {stop}
        alone = trace.inputs_state(path, win, other) if other else None
        if alone and alone[0] != got[0]:
            print('arek host state: the stop address %06x took %d input line(s) alone (frames whose other breakpoints were not hit '
                  'on lines %d-%d); a comparison run without that breakpoint is at line %d - pass --inputs-pc with its breakpoints'
                  % (stop, got[0] - alone[0], win[0], win[1], alone[0]), file=sys.stderr)
    return got[0], 1 if got[1] else 0


def capture_lof(capture, meta):
    """1.5.3: the long-frame bit of the capture's field - cpu.json ``lof``, else ``LOF : n`` of ``? agnus beam`` in its
    capture.log; None when neither has it."""
    if meta.get('lof') is not None:
        return 1 if meta['lof'] else 0
    path = os.path.join(capture, 'capture.log')
    if not os.path.exists(path):
        return None
    import re
    with open(path, errors='replace') as f:
        text = f.read()
    m = re.search(r'\? agnus beam.*?\n\s*LOF\s*:\s*(\d)', text, re.S)
    return int(m.group(1)) if m else None


def stack_pointers(meta, sr):
    """(SSP, USP) of a capture, or None when it lacks the stored ones (a capture before 1.4.0). vAmiga's ``r cpu`` prints
    A7 (the active stack pointer) and the stored ISP and USP; the stored one of the active mode is stale, so the active
    mode's pointer is A7 and the other mode's is its stored value."""
    isp, usp, a7 = meta.get('isp'), meta.get('usp'), meta['a'][7]
    if isp is None or usp is None:
        return None
    return (a7, usp) if sr & 0x2000 else (isp, a7)


def audio_playing(meta):
    """The channels with a period event pending at the capture (``? agnus events``: CH0-CH3)."""
    text = ((meta.get('drive') or {}).get('text') or {}).get('agnus events', '')
    return [int(m.group(1)) for m in re.finditer(r'^CH([0-3])\s+CHX_', text, re.M)]


def audio_lines(meta):
    """state.txt's ``@audio`` lines from a capture's ``audio`` (bpstate.parse_audio; a build with
    vamiga-audstate-899da5d.patch): per channel ``@audio CH ON ST IP REQ PERFIN LC PTR LEN AUDLEN PER VOL VOLLATCH DAT OUT
    ENHI ENLO INTREQ2 REQ2`` - REQ, REQ2 and PERFIN in absolute colour clocks (-1 = none; frame x 71 051 + line x 227 +
    slot), the numbers from LC on in hex. REQ is the model's request time: the slot that serves a pending request, one
    line back (the emulator serves it in the channel's next slot $0D + 2 x CH). None without the audio state in the
    capture.

    1.0.64: the emulator holds a request in two places - ``audDR`` in Paula from the moment it is raised to the end of
    that line, then ``audxDR`` in Agnus until the slot. A capture between the two saw no ``audxDR`` and the request was
    lost (the build did not print ``audDR``): the channel played one word twice and its next slot was missing. With
    ``audDR`` alone REQ is the start of the capture's line (served in the next one); with both, REQ is Agnus's and
    REQ2 Paula's (a period below 114, a word shorter than a line)."""
    audio = meta.get('audio') or []
    if len(audio) != 4:
        return []
    ag = (meta.get('chips') or {}).get('agnus', {})
    frame, (v, h) = meta['beam']['frame'], meta['beam']['position']
    out = []
    for a in sorted(audio, key=lambda x: x['channel']):
        ch = a['channel']
        req = req2 = -1
        if a.get('audxDR'):
            slot = 0x0d + 2 * ch
            req = frame * 71051 + (v if h < slot else v + 1) * 227 + slot - 227
        if a.get('audDR'):
            now_line = frame * 71051 + v * 227
            if req < 0:
                req = now_line
            else:
                req2 = now_line
        # 1.5.3 (ABTA KIT-GAP G8): PERFIN is the emulator's master cycle since power-on; the host's absolute colour clock
        # counts frames of 71 051. Tower Assault has short frames (312 lines): taken as it was, PERFIN stood 1.6 million
        # colour clocks back, the period ran in another phase and channel 0's words came a line early in some lines -
        # the CPU waited in other slots and the VBL took another instruction. Now: the capture's moment on the host's
        # axis + PERFIN's distance from the capture's clock
        clock = a.get('clock') if isinstance(a.get('clock'), int) else meta['beam'].get('clock')
        if a.get('perfin') is None:
            perfin = -1
        elif isinstance(clock, int):
            perfin = frame * 71051 + v * 227 + h + (a['perfin'] // 8 - clock // 8)
        else:
            perfin = a['perfin'] // 8
        num = lambda key: ag.get(key, 0) if isinstance(ag.get(key, 0), int) else 0
        out.append('@audio %d %d %d %d %d %d %x %x %x %x %x %x %x %x %x %d %d %d %d' % (
            ch, 1 if a.get('AUDxON') else 0, a.get('State', 0), 1 if a.get('AUDxIP') else 0, req, perfin,
            num('AUD%dLC' % ch), num('AUD%dPT' % ch), a.get('audlenLatch', 0), a.get('audlen', 0), a.get('audperLatch', 0),
            a.get('audvol', 0), a.get('audvolLatch', 0), a.get('auddat', 0), a.get('buffer', 0),
            1 if a.get('enablePenhi') else 0, 1 if a.get('enablePenlo') else 0, 1 if a.get('intreq2') else 0, req2))
    return out


def pack(state_dir, out):
    """The state folder (``state``) as one file the engine loads (``engine_init``): ``AREKSTATE1`` + NUL, chip RAM
    (0x80000), slow RAM (0x80000, zeros without slow.bin), the custom registers (0x200), state.txt + NUL. Returns the size."""
    def part(name, size):
        path = os.path.join(state_dir, name)
        data = open(path, 'rb').read() if os.path.exists(path) else b''
        return data[:size].ljust(size, b'\0')
    with open(os.path.join(state_dir, 'state.txt'), 'rb') as f:
        txt = f.read()
    blob = STATE_MAGIC + part('chip.bin', 0x80000) + part('slow.bin', 0x80000) + part('creg.bin', 0x200) + txt + b'\0'
    with open(out, 'wb') as f:
        f.write(blob)
    return len(blob)


def save_pc_list(save_pcs):
    """``save_pcs`` (addresses as numbers or hex strings, or one string with commas) as a list of numbers."""
    out = []
    for x in ([save_pcs] if isinstance(save_pcs, (str, int)) else list(save_pcs or ())):
        for part in (str(x).split(',') if isinstance(x, str) else [x]):
            if isinstance(part, str):
                part = part.strip().lstrip('$')
                if not part:
                    continue
                part = int(part, 16)
            out.append(part & 0xffffff)
    return out


def _engine_flags(game, l3, entry, dynamic=False, ovl=None, src=None, includes=(), defines=(), save_pcs=()):
    """The compiler flags every engine build shares: include paths, the translation, the handlers, the project's files.
    ``save_pcs`` (1.17.0): the save points of engine_save - the state region on (AREK_STATE) and ENGINE_SAVE_PCS."""
    from .. import bus
    game = os.path.abspath(game)
    bus_dir = os.path.dirname(os.path.abspath(bus.__file__))
    f = ['-O2', '-I', HERE, '-I', bus_dir, '-I', os.path.dirname(game)]
    for inc in includes:
        f += ['-I', inc]
    f += ['-DGAME_SRC="%s"' % os.path.basename(game), '-DHOST_L3=%s' % l3, '-DHOST_ENTRY=%s' % entry]
    if dynamic:
        f.append('-DENGINE_DYNAMIC=1')
    if ovl:
        f += ['-I', os.path.dirname(os.path.abspath(ovl)), '-DOVL_SRC="%s"' % os.path.basename(ovl)]
    if src:
        f += ['-I', os.path.dirname(os.path.abspath(src)), '-DENGINE_SRC="%s"' % os.path.basename(src)]
    for d in defines:
        f.append('-D' + d)
    pcs = save_pc_list(save_pcs)
    if pcs:
        f += ['-DAREK_STATE=1', '-DENGINE_SAVE_PCS=' + ','.join('0x%xu' % pc for pc in pcs)]
    return f


def _engine_sources():
    from .. import bus
    bus_dir = os.path.dirname(os.path.abspath(bus.__file__))
    return [os.path.join(HERE, 'arek_host_engine.c'), os.path.join(bus_dir, 'arek_bus.c'), os.path.join(bus_dir, 'arek_bus_vamiga.c')]


# 1.2.0: native builds keep a * b + c as two roundings like wasm (which has no fused multiply-add): clang on arm64 would fuse
# them (-ffp-contract=on) and a native run could part from the page's (AmiBounce for iPhone, KIT-GAP 5)
NATIVE_FP = '-ffp-contract=off'


def lib_compiler(target=None):
    """The compiler command for ``arek host engine --lib``: ``xcrun -sdk iphoneos|iphonesimulator clang -target T`` for an
    Apple iOS target (``…-simulator`` = the simulator's SDK), ``clang -target T`` for another target, else the C compiler."""
    if target and '-apple-ios' in target:
        sdk = 'iphonesimulator' if target.endswith('-simulator') else 'iphoneos'
        return ['xcrun', '-sdk', sdk, 'clang', '-target', target]
    if target:
        return [shutil.which('clang') or 'clang', '-target', target]
    return [compiler() or 'cc']


def engine_lib_commands(out_dir, game, l3, entry, target=None, cc=None, dynamic=False, ovl=None, src=None, includes=(),
                        defines=(), extra=(), save_pcs=()):
    """The commands that build the engine as a static library for an app (ENGINE_LIB: the game in its own thread as
    ``--thread``, no main()): one compile per source into ``OUT/obj/`` and ``ar rcs OUT/libarek_engine.a``. ``target``:
    a clang target triple (``arm64-apple-ios17.0``, ``arm64-apple-ios17.0-simulator``, ``arm64-apple-macos13``), none = this
    machine; ``cc``: the compiler (a string, split on spaces) instead of the one the target picks. The header for the app
    (``arek_engine.h``) is written by ``engine_build``."""
    comp = cc.split() if cc else lib_compiler(target)
    flags = _engine_flags(game, l3, entry, dynamic, ovl, src, includes, defines, save_pcs)
    flags += ['-w', NATIVE_FP, '-pthread', '-DENGINE_LIB=1', '-DENGINE_THREAD=1'] + list(extra)
    obj = os.path.join(out_dir, 'obj')
    cmds, objs = [], []
    for s in _engine_sources():
        o = os.path.join(obj, os.path.splitext(os.path.basename(s))[0] + '.o')
        cmds.append(comp + flags + ['-c', s, '-o', o])
        objs.append(o)
    cmds.append([shutil.which('ar') or 'ar', 'rcs', os.path.join(out_dir, 'libarek_engine.a')] + objs)
    return cmds


def engine_header(out=None):
    """``arek_engine.h``: the C declarations of the engine's API (every ``API`` function of arek_host_engine.c, the
    names ENGINE_API exports to the page and the rest), for an app linking ``libarek_engine.a`` (a Swift bridging
    header). Returns the text; writes it to ``out`` when given."""
    with open(os.path.join(HERE, 'arek_host_engine.c')) as f:
        c = f.read()
    sigs = {}
    for m in re.finditer(r'^API ([^{;]+?)\s*\{', c, re.M):
        sig = ' '.join(m.group(1).split())
        sigs.setdefault(re.search(r'(\w+)\s*\(', sig).group(1), sig)
    missing = [n for n in ENGINE_API if n not in sigs]
    if missing:
        raise RuntimeError('API functions without a definition in arek_host_engine.c: ' + ', '.join(missing))
    lines = ['/* arek_engine.h - the API of libarek_engine.a (arek host engine --lib, amiga-re-kit): the game of a rebuild in its',
             ' * own thread, driven by the app as a page drives engine_mt.js - engine_init(packed state), engine_set_disk, engine_run',
             ' * (starts the thread), then per frame engine_allow(n) / engine_done() / engine_keys(bits 1 R 2 L 4 U 8 D 16 F) and the',
             ' * picture (engine_rgb, engine_pix), the sound ring (engine_aud_ring / engine_aud_written / engine_aud_read), the',
             ' * memory (engine_peek8 / engine_poke8). Generated from arek_host_engine.c. */',
             '#ifndef AREK_ENGINE_H', '#define AREK_ENGINE_H', '#include <stdint.h>', '#ifdef __cplusplus', 'extern "C" {', '#endif']
    lines += [sigs[n] + ';' for n in sorted(sigs)]
    lines += ['#ifdef __cplusplus', '}', '#endif', '#endif', '']
    text = '\n'.join(lines)
    if out:
        with open(out, 'w') as f:
            f.write(text)
    return text


STATE_OBJ = os.path.join('obj', 'arek_host_engine.o')      # 1.17.0: the engine's object of a WebAssembly build with save points
STATE_TAB = 'arek_state_tab.c'                              # ... and where its state region lies, written from that object


def engine_state_staged(native=False, thread=False, save_pcs=(), **_):
    """True for the build that is made in steps: WebAssembly, the game in its own thread, with save points."""
    return bool(save_pc_list(save_pcs)) and thread and not native


def engine_state_compile(out_dir, game, l3, entry, cc=None, dynamic=False, ovl=None, src=None, includes=(), defines=(),
                         extra=(), save_pcs=(), **_):
    """The first step of a WebAssembly build with save points: ``arek_host_engine.c`` alone into ``OUT/obj/arek_host_
    engine.o``. ``engine_build`` then writes ``OUT/arek_state_tab.c`` from the object (``wasm_state_region``) and runs
    ``engine_command``, which links the two."""
    cmd = [cc] if cc else ['emcc']
    cmd += _engine_flags(game, l3, entry, dynamic, ovl, src, includes, defines, save_pcs)
    cmd += ['-pthread', '-DENGINE_THREAD=1', '-w', '-c', _engine_sources()[0], '-o', os.path.join(out_dir, STATE_OBJ)]
    return cmd + list(extra)


def engine_command(out_dir, game, l3, entry, cc=None, native=False, dynamic=False, ovl=None, src=None, includes=(),
                   defines=(), export='ArekEngine', extra=(), thread=False, save_pcs=()):
    """The command that builds ``arek_host_engine.c`` with the translation ``game`` (a path; its folder is an include
    path), the level-3 handler ``l3`` and the entry routine ``entry``: with Emscripten (ASYNCIFY, ``OUT/engine.js`` +
    ``engine.wasm``, the API exported) or ``native=True`` with the C compiler (``OUT/arek_host_engine``). ``ovl``: the
    overlay modules file (OVL_SRC), ``src``: the project's externs file (ENGINE_SRC), ``dynamic``: ENGINE_DYNAMIC;
    ``thread``: the engine in its own thread (ENGINE_THREAD: pthreads and shared memory, no ASYNCIFY; the page needs
    COOP / COEP, `arek web serve --isolated`) - the wasm build is ``engine_mt.js`` + ``engine_mt.wasm``. ``save_pcs``
    (1.17.0): the addresses engine_save may take the state at (routine entries the game's main context passes); a
    WebAssembly build in a thread is then made in steps and this is its last one (``engine_state_compile``)."""
    cmd = [cc] if cc else [compiler() or 'cc'] if native else ['emcc']
    cmd += _engine_flags(game, l3, entry, dynamic, ovl, src, includes, defines, save_pcs)
    if thread:
        cmd += ['-pthread', '-DENGINE_THREAD=1']
    if engine_state_staged(native, thread, save_pcs):
        cmd += [os.path.join(out_dir, STATE_OBJ)] + _engine_sources()[1:] + [os.path.join(out_dir, STATE_TAB)]
    else:
        cmd += _engine_sources()
    if native:
        cmd += [NATIVE_FP, '-lm', '-o', os.path.join(out_dir, 'arek_host_engine' + ('_mt' if thread else ''))]
    elif thread:
        cmd += ['-w', '-o', os.path.join(out_dir, 'engine_mt.js'),
                '-s', 'MODULARIZE=1', '-s', 'EXPORT_NAME=%s' % export, '-s', 'ENVIRONMENT=web,worker,node',
                '-s', 'PTHREAD_POOL_SIZE=1', '-s', 'INITIAL_MEMORY=268435456', '-s', 'STACK_SIZE=1048576',
                '-s', 'DEFAULT_PTHREAD_STACK_SIZE=8388608',
                '-s', 'EXPORTED_FUNCTIONS=[%s]' % ','.join('"_%s"' % f for f in ENGINE_API + ('malloc', 'free')),
                '-s', 'EXPORTED_RUNTIME_METHODS=["HEAPU8","HEAP16","HEAP32","ccall"]']
    else:
        cmd += ['-w', '-DENGINE_ASYNC=1', '-o', os.path.join(out_dir, 'engine.js'),
                '-s', 'MODULARIZE=1', '-s', 'EXPORT_NAME=%s' % export, '-s', 'ENVIRONMENT=web,worker,node',
                '-s', 'ASYNCIFY=1', '-s', "ASYNCIFY_IMPORTS=['js_wait']", '-s', 'ASYNCIFY_IGNORE_INDIRECT=1',
                '-s', 'ASYNCIFY_STACK_SIZE=1048576', '-s', 'ALLOW_MEMORY_GROWTH=1', '-s', 'INITIAL_MEMORY=67108864',
                '-s', 'STACK_SIZE=1048576',
                '-s', 'EXPORTED_FUNCTIONS=[%s]' % ','.join('"_%s"' % f for f in ENGINE_API + ('malloc',)),
                '-s', 'EXPORTED_RUNTIME_METHODS=["HEAPU8","HEAP16","ccall"]']
    cmd += list(extra)
    return cmd


WASM_FUNCTION_LIMIT = 7654321           # V8 refuses a larger function body


class StateRegionError(RuntimeError):
    pass


def wasm_object_data(path):
    """What a WebAssembly OBJECT file says about its data: ``(segments, symbols)`` - the data segments as ``(size,
    name)`` and the data symbols defined in it as ``{name: (segment, offset, size)}`` (the linking section's segment
    info and symbol table)."""
    with open(path, 'rb') as f:
        b = f.read()
    if b[:4] != b'\0asm':
        raise StateRegionError('%s is not a WebAssembly file' % path)

    def leb(p):
        v = sh = 0
        while True:
            c = b[p]
            p += 1
            v |= (c & 0x7f) << sh
            sh += 7
            if not c & 0x80:
                return v, p

    def name(p):
        n, p = leb(p)
        return b[p:p + n].decode('utf-8', 'replace'), p + n
    sizes, names, syms = [], [], {}
    pos = 8
    while pos < len(b):
        sid = b[pos]
        size, pos = leb(pos + 1)
        end = pos + size
        if sid == 11:                                         # data: flags, [memory], [offset expression], the bytes
            n, p = leb(pos)
            for _ in range(n):
                flags, p = leb(p)
                if flags & 2:
                    _, p = leb(p)
                if not flags & 1:
                    while b[p] != 0x0b:                       # i32.const / i64.const / global.get + a number
                        _, p = leb(p + 1)
                    p += 1
                sz, p = leb(p)
                sizes.append(sz)
                p += sz
        elif sid == 0:
            nm, p = name(pos)
            if nm == 'linking':
                _, p = leb(p)                                 # version
                while p < end:
                    kind = b[p]
                    ln, p = leb(p + 1)
                    q, sub_end = p, p + ln
                    if kind == 5:                             # segment info: name, alignment, flags
                        n, q = leb(q)
                        for _ in range(n):
                            s, q = name(q)
                            _, q = leb(q)
                            _, q = leb(q)
                            names.append(s)
                    elif kind == 8:                           # symbol table
                        n, q = leb(q)
                        for _ in range(n):
                            sk = b[q]
                            fl, q = leb(q + 1)
                            if sk == 1:                       # data: name, then segment / offset / size when defined
                                s, q = name(q)
                                if not fl & 0x10:
                                    seg, q = leb(q)
                                    off, q = leb(q)
                                    sz, q = leb(q)
                                    syms[s] = (seg, off, sz)
                            elif sk == 3:                     # section
                                _, q = leb(q)
                            else:                             # function, global, tag, table: index, a name unless imported
                                _, q = leb(q)
                                if not fl & 0x10 or fl & 0x40:
                                    _, q = name(q)
                    p = sub_end
        pos = end
    return [(sizes[i], names[i] if i < len(names) else '') for i in range(len(sizes))], syms


STATE_INSIDE = ('MEM', 'H_FRAME', 'ARD_PIX')                 # variables that must be in the state region ...
STATE_OUTSIDE = ('AHD_IMG', 'G_DONE', 'E_SAVE_BUF')          # ... and that must not (arek_state.h: AREK_KEEP; the page's side)


def wasm_state_region(obj, anchor='AREK_ST_ANCHOR'):
    """Where the engine's state region (arek_state.h) lies in the object ``arek_host_engine.o`` of a WebAssembly build:
    ``{'offset': the anchor's place in its data segment, 'size': the segment's size, 'build': a hash of the object,
    'segment': its index}``. clang puts every variable defined under `#pragma clang section` of a WebAssembly object
    into ONE data segment, which the linker moves as a whole: the region in memory is [&anchor - offset, + size).
    StateRegionError when the object does not look like that (the anchor missing; a variable known to be state outside
    the segment, or one known not to be state inside it)."""
    import hashlib
    segs, syms = wasm_object_data(obj)
    if anchor not in syms:
        raise StateRegionError('%s: no %s - built without save points (-DAREK_STATE=1, ENGINE_SAVE_PCS)?' % (obj, anchor))
    seg, off, _ = syms[anchor]
    for nm in STATE_INSIDE:
        if nm in syms and syms[nm][0] != seg:
            raise StateRegionError("%s: %s is not in the state region's segment (%d, not %d): this compiler lays the region "
                                   'out differently - no engine_save in this build' % (obj, nm, syms[nm][0], seg))
    for nm in STATE_OUTSIDE:
        if nm in syms and syms[nm][0] == seg:
            raise StateRegionError("%s: %s lies in the state region's segment: this compiler does not keep the region "
                                   'apart - no engine_save in this build' % (obj, nm))
    with open(obj, 'rb') as f:
        build = hashlib.sha256(f.read()).hexdigest()[:16]
    return {'offset': off, 'size': segs[seg][0], 'build': build, 'segment': seg}


def write_state_tab(obj, out):
    """``arek_state_tab.c`` for the link of a WebAssembly engine with save points; returns ``wasm_state_region(obj)``."""
    r = wasm_state_region(obj)
    with open(out, 'w') as f:
        f.write("/* written by `arek host engine` from %s: where the engine's state region (arek_state.h) lies in that\n"
                " * object's data - the anchor's offset in its segment, the segment's size - and the object's hash */\n"
                'const unsigned AREK_ST_OFF = %uu, AREK_ST_SIZE = %uu;\n'
                'const unsigned long long AREK_ST_BUILD = 0x%sull;\n' % (os.path.basename(obj), r['offset'], r['size'], r['build']))
    return r


def wasm_largest_function(path):
    """The size in bytes of the largest function body of a wasm file (0 without a code section)."""
    with open(path, 'rb') as f:
        b = f.read()

    def leb(p):
        v = sh = 0
        while True:
            c = b[p]
            p += 1
            v |= (c & 0x7f) << sh
            sh += 7
            if not c & 0x80:
                return v, p
    pos = 8
    while pos < len(b):
        sid = b[pos]
        size, pos = leb(pos + 1)
        if sid == 10:
            n, p = leb(pos)
            big = 0
            for _ in range(n):
                sz, p = leb(p)
                big = max(big, sz)
                p += sz
                if p >= len(b):
                    break
            return big
        pos += size
    return 0


def engine_build(out_dir, *args, lib=False, target=None, **kw):
    """Run ``engine_command``; returns the command. Raises CalledProcessError when the compiler fails. A big translation
    can get hundreds of routines inlined into one wasm function above V8's limit (Xenon 2, 17 MB of C: 8.2 MB in one
    function, ``CompileError`` at instantiation): such a build is made again with ``-fno-inline-functions``. ``lib=True``
    (1.2.0): the commands of ``engine_lib_commands`` (``target``) and ``OUT/arek_engine.h``; returns the list of commands."""
    os.makedirs(out_dir, exist_ok=True)
    if lib:
        kw = {k: v for k, v in kw.items() if k not in ('native', 'thread', 'export')}
        cmds = engine_lib_commands(out_dir, *args, target=target, **kw)
        os.makedirs(os.path.join(out_dir, 'obj'), exist_ok=True)
        lib_path = os.path.join(out_dir, 'libarek_engine.a')
        if os.path.exists(lib_path):
            os.remove(lib_path)                       # ar rcs adds to an old archive: start clean
        for c in cmds:
            subprocess.run(c, check=True)
        engine_header(os.path.join(out_dir, 'arek_engine.h'))
        return cmds
    def run(kw):
        if engine_state_staged(**kw):                       # 1.17.0: the engine's object, where its state region lies, the link
            os.makedirs(os.path.join(out_dir, 'obj'), exist_ok=True)
            subprocess.run(engine_state_compile(out_dir, *args, **kw), check=True)
            write_state_tab(os.path.join(out_dir, STATE_OBJ), os.path.join(out_dir, STATE_TAB))
        cmd = engine_command(out_dir, *args, **kw)
        subprocess.run(cmd, check=True)
        return cmd
    cmd = run(kw)
    if cmd[0] == 'emcc' and '-fno-inline-functions' not in cmd:
        wasm = os.path.splitext(cmd[cmd.index('-o') + 1])[0] + '.wasm'
        big = wasm_largest_function(wasm) if os.path.exists(wasm) else 0
        if big > WASM_FUNCTION_LIMIT:
            print('a wasm function of %d bytes is above the browsers\' limit of %d: building again with -fno-inline-functions'
                  % (big, WASM_FUNCTION_LIMIT))
            cmd = run(dict(kw, extra=list(kw.get('extra', ())) + ['-fno-inline-functions']))
    return cmd
