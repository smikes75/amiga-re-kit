"""Capture CPU registers, beam position and RAM at a breakpoint.

This is the measuring instrument of the whole method: run the original in
the headless vAmiga, stop at an address (the N-th time it is hit), dump the
registers, Agnus clock and chip RAM (plus optional extra regions). Two such
captures - before and after a routine - give the exact effect of that routine
on memory, which is what a recompiled or re-implemented version is compared
against (``arek.contract``).

Requires the patched VAHeadless (``patches/vamiga-headless-<commit>.patch``): the
``VAHL_ONSTOP`` environment variable names a RetroShell script that runs when
the emulator stops on a breakpoint.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from . import config, shot

# chips whose registers ``r <chip>`` prints at the stop (cpu.json "chips"); the CIAs when the build answers ``r ciaa``
CHIPS = ('agnus', 'copper', 'denise', 'paula', 'blitter', 'ciaa', 'ciab')

# custom register offsets of the values ``r <chip>`` prints: (chip, name, offset, 'w' word | 'l' long | 'w8' list of
# words 8 apart | 'l4' list of longs 4 apart | 'l16' list of longs 16 apart | 'w16' list of words 16 apart)
CREG_MAP = (
    ('agnus', 'DMACON', 0x096, 'w'), ('agnus', 'DDFSTRT', 0x092, 'w'), ('agnus', 'DDFSTOP', 0x094, 'w'),
    ('agnus', 'DIWSTRT', 0x08e, 'w'), ('agnus', 'DIWSTOP', 0x090, 'w'), ('agnus', 'BPL1MOD', 0x108, 'w'), ('agnus', 'BPL2MOD', 0x10a, 'w'),
    ('agnus', 'BPL%dPT', 0x0e0, 'l4'), ('agnus', 'SPR%dPT', 0x120, 'l4'), ('agnus', 'AUD%dLC', 0x0a0, 'l16'),
    ('copper', 'COP1LC', 0x080, 'l'), ('copper', 'COP1LC#2', 0x084, 'l'), ('copper', 'COP2LC', 0x084, 'l'),
    ('denise', 'BPLCON0', 0x100, 'w'), ('denise', 'BPLCON1', 0x102, 'w'), ('denise', 'BPLCON2', 0x104, 'w'),
    ('agnus', 'BPLCON0', 0x100, 'w'), ('denise', 'SPRxPOS', 0x140, 'w8'), ('denise', 'SPRxCTL', 0x142, 'w8'),
    ('paula', 'INTENA', 0x09a, 'w'), ('paula', 'INTREQ', 0x09c, 'w'), ('paula', 'ADKCON', 0x09e, 'w'), ('paula', 'POTGO', 0x034, 'w'),
    ('paula', 'AUD%dLEN', 0x0a4, 'w16'), ('paula', 'AUD%dPER', 0x0a6, 'w16'), ('paula', 'AUD%dVOL', 0x0a8, 'w16'),
    ('blitter', 'BLTCON0', 0x040, 'w'), ('blitter', 'BLTCON1', 0x042, 'w'), ('blitter', 'BLTAFWM', 0x044, 'w'), ('blitter', 'BLTALWM', 0x046, 'w'),
    ('blitter', 'BLTCPT', 0x048, 'l'), ('blitter', 'BLTBPT', 0x04c, 'l'), ('blitter', 'BLTAPT', 0x050, 'l'), ('blitter', 'BLTDPT', 0x054, 'l'),
    ('blitter', 'BLTCMOD', 0x060, 'w'), ('blitter', 'BLTBMOD', 0x062, 'w'), ('blitter', 'BLTAMOD', 0x064, 'w'), ('blitter', 'BLTDMOD', 0x066, 'w'),
)


def chip_regs(chips):
    """The custom registers $DFF000-$DFF1FE as 512 bytes (256 big-endian words) from cpu.json ``chips``: the
    emulator's view at the stop, write-only registers included, for a host of the translation or the recomp
    driver (``$AREK_CREG``). What the build does not print stays 0 (colours, BPLCON3, ...); denise's BPLCON0
    wins over agnus's; BLTSIZE is rebuilt from BLTSIZEH/BLTSIZEW when both are printed."""
    reg = [0] * 0x100

    def put(off, v):
        reg[off >> 1] = int(v) & 0xffff

    def put32(off, v):
        put(off, int(v) >> 16)
        put(off + 2, int(v))

    for chip, name, off, kind in reversed(CREG_MAP):            # earlier rows win: write them last
        d = chips.get(chip, {})
        if kind in ('w', 'l'):
            if name in d and not isinstance(d[name], (list, bool)):
                (put if kind == 'w' else put32)(off, d[name])
        elif kind in ('w8',):
            vals = d.get(name)
            if isinstance(vals, list):
                for i, v in enumerate(vals[:8]):
                    put(off + 8 * i, v)
        else:                                                    # 'l4', 'l16', 'w16': NAME%d
            step = {'l4': 4, 'l16': 16, 'w16': 16}[kind]
            for i in range(8):
                v = d.get(name % i)
                if v is not None and not isinstance(v, (list, bool)):
                    (put32 if kind.startswith('l') else put)(off + step * i, v)
    bl = chips.get('blitter', {})
    if 'BLTSIZEH' in bl and 'BLTSIZEW' in bl:
        put(0x058, (int(bl['BLTSIZEH']) << 6) | (int(bl['BLTSIZEW']) & 0x3f))
    return b''.join(int(v).to_bytes(2, 'big') for v in reg)


# 1.13.6 (Shadow of the Beast III, KIT-GAP G14): write-only registers the emulator's `r <chip>` does not print. A capture
# takes them off a register log of its run (VAHL_REGLOG with VAHL_REGLOG_REGS): the last write before the stop is the
# register's word; no write since power-on: 0. (offset, chip, name) - CREG_MAP puts them into creg.bin.
LOGGED_REGS = ((0x108, 'agnus', 'BPL1MOD'), (0x10a, 'agnus', 'BPL2MOD'))
REGLOG_DEFAULT = '096,09a,09c,09e,0a0-0de'              # what VAHL_REGLOG records without VAHL_REGLOG_REGS


def reglog_set(spec):
    """The register offsets of a ``VAHL_REGLOG_REGS`` text (hex offsets, ranges inclusive); None: the default set."""
    out = set()
    for part in (spec or REGLOG_DEFAULT).split(','):
        a, _, b = part.strip().partition('-')
        if not a:
            continue
        lo = int(a, 16) & 0x1fe
        out.update(range(lo, (int(b, 16) & 0x1fe if b else lo) + 2, 2))
    return out


def logged_regs_env(conf, own_path, reglog=None, reglog_regs=None):
    """The environment that makes the run log LOGGED_REGS: into the user's register log (its set of registers
    widened - ``logged_regs_fill`` takes them out again) or into ``own_path``. {} when the build does not know
    VAHL_REGLOG_REGS (the registers then stay as the dump gives them)."""
    vahl = conf.get('VAHL')
    if not vahl or not os.path.isfile(vahl) or b'VAHL_REGLOG_REGS' not in Path(vahl).read_bytes():
        return {}
    want = ','.join('%03x' % off for off, _, _ in LOGGED_REGS)
    if reglog:
        return {'VAHL_REGLOG_REGS': (reglog_regs or REGLOG_DEFAULT) + ',' + want}
    return {'VAHL_REGLOG': own_path, 'VAHL_REGLOG_REGS': want}


def logged_regs_fill(st, path, own, reglog_regs=None):
    """Put LOGGED_REGS into the stop's ``chips`` from the register log at ``path`` (16-byte records: frame, beam,
    register << 16 | value, pc) - a name the dump printed keeps the dump's value. ``own``: the log was made for this
    only and is removed; else the records of registers the user did not ask for are taken out of it. Returns the
    names filled."""
    data = Path(path).read_bytes() if os.path.exists(path) else b''     # no file: no write to any of them (opened at the first)
    data = data[:len(data) - len(data) % 16]
    mine = {off for off, _, _ in LOGGED_REGS}
    last, keep, asked = {}, [], reglog_set(reglog_regs)
    for k in range(0, len(data), 16):
        rv = int.from_bytes(data[k + 8:k + 12], 'little')
        if rv >> 16 in mine:
            last[rv >> 16] = rv & 0xffff
        if own or rv >> 16 in asked:
            keep.append(data[k:k + 16])
    filled = []
    for off, chip, name in LOGGED_REGS:
        d = st.setdefault('chips', {}).setdefault(chip, {})
        if name not in d:
            d[name] = last.get(off, 0)
            filled.append(name)
    if own:
        if os.path.exists(path):
            os.unlink(path)
    elif os.path.exists(path) and len(keep) * 16 != len(data):
        Path(path).write_bytes(b''.join(keep))
    return filled


def state(conf, events, addr, npass, t_end, t_set=0, ram_len=524288, keep=None,
          setup=(), after_break=(), ram_regions=(), screenshot=False, adf=None, timeout=900):
    """Run to breakpoint ``addr`` (skipping ``npass`` hits) and capture.

    Returns ``(state_dict or None, log_text)``. ``state_dict`` has ``d``,
    ``a``, ``pc``, ``ccr``, ``beam``, ``ram`` (bytes from 0), ``regions``.
    """
    adf = shot.check_disk(conf, adf or conf.get('ADF1'))
    config.require(conf, 'ROM', 'VAHL')
    tmp = keep or tempfile.mkdtemp(prefix='arek-bp')
    os.makedirs(tmp, exist_ok=True)
    onstop, dump, regions = stop_script(tmp, '%x_%d' % (addr, npass), ram_len, ram_regions, screenshot)
    ev = list(events) + [(t_set, 'debugger'),
                         (t_set, 'break at $%x %d' % (addr, npass)),
                         (t_set, 'commander')]
    ev += [(t_set, command) for command in after_break]
    script = shot.build_script(conf, adf, ev, t_end, os.path.join(tmp, 'unused.png'), setup)
    Path(tmp, 'capture_%x_%d.retrosh' % (addr, npass)).write_text(script)
    own = os.path.join(tmp, 'regs_%x_%d.vrl' % (addr, npass))
    if os.path.exists(own):
        os.unlink(own)
    logged = logged_regs_env(conf, own)
    out = shot.run_script(conf, script, capture=True, env=dict(logged, VAHL_ONSTOP=onstop), timeout=timeout)
    if not os.path.exists(dump):
        return None, out
    st = parse_stop(out, dump, regions)
    if logged:
        st['regs_logged'] = logged_regs_fill(st, own, True)   # 1.13.6: BPL1MOD / BPL2MOD off the run's register log
    return st, out


def stop_script(tmp, tag, ram_len=524288, ram_regions=(), screenshot=False):
    """The RetroShell script a stop runs (``VAHL_ONSTOP``): the registers, the chips, the CIAs, the drive, then the RAM
    dumps into ``tmp``. Returns (script path, chip RAM dump path, regions)."""
    dump = os.path.join(tmp, 'ram_%s.bin' % tag)
    onstop = os.path.join(tmp, 'onstop_%s.retrosh' % tag)
    lines = ['try debugger', 'r cpu', '? agnus', '? agnus beam']
    lines += ['try r %s' % chip for chip in CHIPS]
    lines += ['try ? ciaa', 'try ? ciab']                # 1.0.50: asleep or not, and since when (cia_regs)
    lines += ['try ? ciaa tod', 'try ? ciab tod']        # 1.7.5: the 24-bit TOD counters (parse_cia_tod)
    lines += ['try ? df0', 'try ? paula dc', 'try ? agnus events']   # 1.0.53: the drive's head and the disk controller (parse_drive)
    lines += ['try ? paula channels']                    # 1.0.60: the four audio state machines (parse_audio; a build with vamiga-audstate-899da5d.patch)
    lines += ['commander', 'mem save bin %s 0 %d' % (dump, ram_len)]
    regions = []
    for base, length in ram_regions:
        filename = os.path.join(tmp, 'ram_%s_%x.bin' % (tag, base))
        lines.append('mem save bin %s $%x %d' % (filename, base, length))
        regions.append({'base': base, 'length': length, 'file': filename})
    lines.append('screenshot save ' + os.path.join(tmp, 'stable.png') if screenshot else 'shutdown')
    Path(onstop).write_text('\n'.join(lines) + '\n')
    if os.path.exists(dump):
        os.unlink(dump)
    return onstop, dump, regions


def stop_output(out):
    """The part of a run's output the stop script printed: from its `r cpu` on (the script's first dump, and no other
    command of a run asks for it). 1.13.6 (Shadow of the Beast III, KIT-GAP G12): the output before it holds the beam
    of every `--at-frames` stamp, and the first of them went into cpu.json as the stop's."""
    at = [m.start() for m in re.finditer(r'^[ \t]*r cpu[ \t]*$', out, re.M)]
    return out[at[-1]:] if at else out


def parse_stop(out, dump, regions):
    """The state a stop script printed and dumped (``stop_script``)."""
    out = stop_output(out)
    st = parse_regs(out)
    st['beam'] = parse_beam(out)
    st['chips'] = parse_chips(out)
    for name, sl in parse_cia_sleep(out).items():
        st['chips'].setdefault(name, {}).update(sl)
    for name, tod in parse_cia_tod(out).items():
        st['chips'].setdefault(name, {})['tod'] = tod
    st['drive'] = parse_drive(out)
    audio = parse_audio(out)
    if audio:
        st['audio'] = audio
    st['ram'] = Path(dump).read_bytes()
    st['regions'] = regions
    return st


def parse_regs(out):
    """D0-D7, A0-A7, PC, CCR, SR and (1.4.0) the stored ISP / USP from ``r cpu`` (vAmiga 5.0 format)::

        D0 - D3 : 0x00000001 0x00000027 ...
        Flags   : ttSm-<0>---Xnzvc      (upper case = set)
    """
    st = {'d': [None] * 8, 'a': [None] * 8, 'pc': None, 'ccr': None}
    for kind in ('D', 'A'):
        for m in re.finditer(kind + r'(\d) - ' + kind + r'(\d)\s*:\s*((?:0x[0-9A-Fa-f]{8}\s*)+)', out):
            vals = re.findall(r'0x([0-9A-Fa-f]{8})', m.group(3))
            for i, v in enumerate(vals):
                st['d' if kind == 'D' else 'a'][int(m.group(1)) + i] = int(v, 16)
    m = re.search(r'(?<![A-Z])PC\s*:\s*0x([0-9A-Fa-f]{8})', out)
    if m:
        st['pc'] = int(m.group(1), 16)
    for name in ('ISP', 'USP'):                                  # 1.4.0 (ABTA G4): the stored stack pointers (A7 is the active one)
        m = re.search(r'(?<![A-Z])%s\s*:\s*0x([0-9A-Fa-f]{8})' % name, out)
        if m:
            st[name.lower()] = int(m.group(1), 16)
    m = re.search(r'Flags\s*:\s*(\S+)', out)
    if m:
        f = m.group(1)[-5:]
        st['ccr'] = {k.lower(): int(c.isupper()) for k, c in zip('XNZVC', f)}
    m = re.search(r'Flags\s*:\s*([tT])([tT])([sS])([mM])-<(\d)>---([xX])([nN])([zZ])([vV])([cC])', out)
    if m:                                                        # the whole status register: trace, supervisor, IPL, CCR
        g = m.groups()
        st['sr'] = ((g[0].isupper() << 15) | (g[1].isupper() << 14) | (g[2].isupper() << 13) | (g[3].isupper() << 12)
                    | (int(g[4]) << 8) | sum(c.isupper() << (4 - i) for i, c in enumerate(g[5:])))
    return st


_VALUE = re.compile(r'(\w+)\s*:\s*((?:0x[0-9A-Fa-f]+\s*)+|yes|no|-?\d+)(?=\s|$)')


def cia_regs(chip, clock=None):
    """A CIA of cpu.json ``chips`` (``ciaa`` / ``ciab``) by register: TA TB (counters), LA LB (latches), PRA PRB, DDRA
    DDRB, PA PB (the port pins), CRA CRB, ICR, IMR (the interrupt mask), SDR. vAmiga's ``r ciaa`` prints two values a
    line under one label ("Counter A : .. B : ..") and parse_chips keeps them as A, B, A#2, B#2 ... in the order of
    the lines, the two interrupt registers as reg, reg#2 - this names them. None when the build printed no CIA.

    1.0.50 (SWIV KIT-GAPS 5): a CIA nobody touches SLEEPS in vAmiga and ``r ciab`` prints its counters as they were when
    it fell asleep (a read by the CPU works them out: CIA::spypeek, counter - idleSince()). With ``clock`` (the stop's
    master clock, cpu.json beam.clock) and the capture's ``sleeping`` / ``sleep_cycle`` (``? ciab``) a running timer
    that counts E clocks gets the cycles it slept taken off (40 master cycles each). SWIV: printed $D7F, at the stop
    $646 - the level-6 interrupts came 9270 colour clocks late."""
    if not chip or not all(isinstance(chip.get(k), int) for k in ('A', 'B', 'A#6', 'B#6', 'reg', 'reg#2')):
        return None
    out = {}
    for n, (ka, kb) in enumerate((('TA', 'TB'), ('LA', 'LB'), ('PRA', 'PRB'), ('DDRA', 'DDRB'), ('PA', 'PB'), ('CRA', 'CRB'))):
        sfx = '' if n == 0 else '#%d' % (n + 1)
        out[ka], out[kb] = chip['A' + sfx], chip['B' + sfx]
    out['ICR'], out['IMR'] = chip['reg'], chip['reg#2']
    if isinstance(chip.get('SDR'), int):
        out['SDR'] = chip['SDR']
    if chip.get('sleeping') and clock is not None and isinstance(chip.get('sleep_cycle'), int) and clock >= chip['sleep_cycle']:
        idle = (clock - chip['sleep_cycle']) // 40
        if out['CRA'] & 1 and not out['CRA'] & 0x20:
            out['TA'] = (out['TA'] - idle) & 0xffff
        if out['CRB'] & 1 and not out['CRB'] & 0x60:
            out['TB'] = (out['TB'] - idle) & 0xffff
    return out


def parse_drive(out):
    """``? df0``, ``? paula dc`` and ``? agnus events`` of the stop script: what a host with HOST_FLOPPY needs to start
    its drive where the original's stood - {"cylinder", "head", "offset" (bits from the track's start), "motor",
    "prb", "dc_state", "dsk_due" (colour clocks from the stop to the next byte under the head), "text": the raw
    sections}. Empty when the build printed none."""
    sect, cur = {}, None
    for line in out.splitlines():
        s = line.strip()
        m = re.fullmatch(r'(?:try )?\? (df0|paula dc|agnus events)', s)
        if m:
            cur = m.group(1)
            sect[cur] = []
            continue
        if cur is None:
            continue
        if re.match(r'(try |r |\? |commander|mem |screenshot|shutdown)', s):
            cur = None
            continue
        sect[cur].append(line.rstrip())
    res = {}
    df0 = '\n'.join(sect.get('df0', []))
    m = re.search(r'Drive head\s*:\s*(\d+):(\d+):(\d+)', df0)
    if m:
        res.update(cylinder=int(m.group(1)), head=int(m.group(2)), offset=int(m.group(3)))
    m = re.search(r'\bprb\s*:\s*0x([0-9a-fA-F]+)', df0)
    if m:
        res['prb'] = int(m.group(1), 16)
    m = re.search(r'getMotor\(\)\s*:\s*(\w+)', df0)
    if m:
        res['motor'] = m.group(1).lower() in ('yes', 'true', '1')
    m = re.search(r'state\s*:\s*(\w+)', '\n'.join(sect.get('paula dc', [])))
    if m:
        res['dc_state'] = m.group(1)
    for line in sect.get('agnus events', []):
        if re.search(r'\bDSK\b|DSK_ROTATE', line):
            m = re.search(r'due in (\d+) DMA cycles', line)
            if m:
                res['dsk_due'] = int(m.group(1))             # colour clocks from the stop to the next byte under the head
    if sect:
        res['text'] = {k: '\n'.join(v) for k, v in sect.items()}
    return res


def parse_audio(out):
    """``? paula channels`` of the stop script (a build with vamiga-audstate-899da5d.patch): Paula's four audio state
    machines as a list of dicts - state, AUDxIP, AUDxON, audlenLatch, audlen, audperLatch, audper, audvolLatch, audvol,
    auddat, buffer, intreq2, enablePenhi, enablePenlo, audxDR, audxDSR (Agnus's DMA request flags), audDR (1.0.64: Paula's
    own - a request raised in the capture's line, handed to Agnus at the line's end), perfin (the master
    cycle of the next period event, None = none) and clock. Empty with a build that does not print them: a rebuild
    started from such a capture has silent channels until the game starts them again."""
    chans, cur, on = [], None, False
    for line in out.splitlines():
        s = line.strip()
        if re.fullmatch(r'(?:try )?\? paula channels', s):
            on = True
            continue
        if not on:
            continue
        if re.match(r'(try |r |\? |commander|mem |screenshot|shutdown)', s):
            break
        m = re.match(r'([A-Za-z0-9 ]+?)\s*:\s*(\S+)$', s)
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2)
        if key == 'State machine':
            cur = {'channel': int(val)}
            chans.append(cur)
            continue
        if cur is None:
            continue
        if val.lower() in ('yes', 'no', 'true', 'false'):
            cur[key] = val.lower() in ('yes', 'true')
        elif val == 'never':
            cur[key] = None
        else:
            try:
                cur[key] = int(val, 0)
            except ValueError:
                cur[key] = val
    return chans if len(chans) == 4 and all('audlen' in c for c in chans) else []


def parse_cia_sleep(out):
    """``? ciaa`` / ``? ciab`` of the stop script: {"ciab": {"sleeping": True, "sleep_cycle": master cycle}}."""
    res, cur = {}, None
    for line in out.splitlines():
        s = line.strip()
        m = re.fullmatch(r'(?:try )?\? (cia[ab])', s)
        if m:
            cur = m.group(1)
            res[cur] = {}
            continue
        if cur is None:
            continue
        if re.match(r'(try |r |\? |commander|mem |screenshot|shutdown)', s):
            cur = None
            continue
        m = re.match(r'Sleeping\s*:\s*(\w+)', s)
        if m:
            res[cur]['sleeping'] = m.group(1).lower() in ('yes', 'true', '1')
        m = re.match(r'Sleep cycle\s*:\s*(-?\d+)', s)
        if m:
            res[cur]['sleep_cycle'] = int(m.group(1))
    return {k: v for k, v in res.items() if v}



def parse_cia_tod(out):
    """``? ciaa tod`` / ``? ciab tod`` of the stop script (1.7.5): {"ciab": {"counter": 0x1a2b3c, "alarm": ..., "latch":
    ..., "frozen": False, "stopped": False}} - vAmiga prints hi:mid:lo in hex."""
    res, cur = {}, None
    hx = r'(?:0x)?([0-9a-fA-F]+)'
    for line in out.splitlines():
        s = line.strip()
        m = re.fullmatch(r'(?:try )?\? (cia[ab]) tod', s)
        if m:
            cur = m.group(1)
            res[cur] = {}
            continue
        if cur is None:
            continue
        if re.match(r'(try |r |\? |commander|mem |screenshot|shutdown)', s):
            cur = None
            continue
        m = re.match(r'(Counter|Alarm|Latch)\s*:\s*%s:%s:%s' % (hx, hx, hx), s)
        if m:
            res[cur][m.group(1).lower()] = int(m.group(2), 16) << 16 | int(m.group(3), 16) << 8 | int(m.group(4), 16)
        m = re.match(r'(Frozen|Stopped)\s*:\s*(\w+)', s)
        if m:
            res[cur][m.group(1).lower()] = m.group(2).lower() in ('yes', 'true', '1')
    return {k: v for k, v in res.items() if 'counter' in v}


def parse_chips(out):
    """Custom chip registers from ``r agnus|copper|denise|paula|blitter`` (vAmiga 5.0b2)::

        DMACON : 0x0200            -> {"agnus": {"DMACON": 512, ...}}
        BPL0PT : 0x0  BPL1PT : 0x0 (two per line), SPRxPOS : 0x0 0x0 ... (a list), USEA : no (bool)

    vAmiga 5.0b2 labels two lines COP1LC (the second is presumably COP2LC) and two BPL6PT;
    a repeated name is stored as NAME#2. These are the emulator's view of the registers,
    including write-only ones."""
    chips, cur = {}, None
    for line in out.splitlines():
        s = line.strip()
        m = re.fullmatch(r'(?:try )?r (\w+)', s)
        if m:
            cur = m.group(1) if m.group(1) in CHIPS else None
            if cur:
                chips[cur] = {}
            continue
        if cur is None:
            continue
        if re.match(r'(try |r |\? |commander|mem |screenshot|shutdown)', s):
            cur = None
            continue
        m = re.match(r'COPPC\s*:\s*0x[0-9a-fA-F]+\s*\(\s*\+(\d+)\s*\)', s)
        if m:                                             # 1.11.1: the words of its instruction the Copper has fetched (0, 2 or 4)
            chips[cur]['COPPC+'] = int(m.group(1))
        for name, val in _VALUE.findall(s):
            val = val.strip()
            if val in ('yes', 'no'):
                v = val == 'yes'
            elif val.startswith('0x'):
                nums = [int(x, 16) for x in val.split()]
                v = nums[0] if len(nums) == 1 else nums
            else:
                v = int(val)
            key, k = name, 2
            while key in chips[cur]:
                key, k = '%s#%d' % (name, k), k + 1
            chips[cur][key] = v
    return chips


def parse_beam(out):
    patterns = {'clock': r'Clock\s*:\s*(\d+)',
                'frame': r'Frame\s*:\s*(\d+) \((?:PAL|NTSC)\)',
                'position': r'Position\s*:\s*\((\d+),(\d+)\)'}
    result = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, out)
        if not match:
            raise ValueError('Missing Agnus field: ' + key)
        result[key] = [int(v) for v in match.groups()] if key == 'position' else int(match[1])
    return result


def capture(conf, folder, addr, npass, t_end, events=(), t_set=0, ram_len=524288,
            regions=(), setup=(), adf=None, timeout=900, screenshot=False):
    """``state`` + write ``cpu.json``, ``capture.log`` and the RAM dumps into
    a fresh ``folder``. ``screenshot``: also the picture at the stop (``stable.raw`` /
    ``stable.png``, the last frame Denise finished) for ``arek render --compare``.
    Returns the metadata dict."""
    folder = Path(folder).resolve()
    if folder.exists():
        raise FileExistsError('choose a new output directory for each capture: %s' % folder)
    folder.mkdir(parents=True)
    st, log = state(conf, list(events), addr, npass, t_end, t_set=t_set, ram_len=ram_len,
                    keep=str(folder), ram_regions=regions, setup=setup, adf=adf,
                    timeout=timeout, screenshot=screenshot)
    (folder / 'capture.log').write_text(log)
    if st is None or st['pc'] != addr:
        raise RuntimeError('breakpoint not captured; see %s' % (folder / 'capture.log'))
    return write_capture(folder, st, conf, adf, 'ram_%x_%d.bin' % (addr, npass), screenshot,
                         events=list(events), breakpoint=addr, skip=npass, set_at=t_set, end=t_end)


def write_capture(folder, st, conf, adf, ram_file, screenshot=False, **extra):
    """``cpu.json`` and ``creg.bin`` of a capture folder from the state a stop gave (``parse_stop``)."""
    folder = Path(folder)
    meta = {k: v for k, v in st.items() if k != 'ram'}
    adf = adf or conf.get('ADF1')
    meta.update(machine=config.machine(conf)[0], **extra)
    meta.update(ram_base=0, ram_bytes=len(st['ram']), ram_file=ram_file,
                ram_sha256=hashlib.sha256(st['ram']).hexdigest(),
                assets={k: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                        for k, p in (('VAHL', conf['VAHL']), ('ROM', conf['ROM']), ('ADF', adf))})
    for region in meta['regions']:
        p = Path(region['file'])
        region['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
        region['file'] = p.name
    raw = folder / 'stable.raw'
    if screenshot and raw.exists():
        shot.raw_to_png(str(raw), str(folder / 'stable.png'))
        meta['screenshot'] = {'raw': raw.name, 'png': 'stable.png',
                              'sha256': hashlib.sha256(raw.read_bytes()).hexdigest()}
    (folder / 'creg.bin').write_bytes(chip_regs(st.get('chips', {})))      # the custom registers for a host / $AREK_CREG
    meta['creg_file'] = 'creg.bin'
    (folder / 'cpu.json').write_text(json.dumps(meta, indent=2) + '\n')
    return meta
