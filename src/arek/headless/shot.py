"""Scripted screenshots through the headless vAmiga (``VAHeadless``).

Builds a RetroShell script, runs the binary, converts the raw RGB24 frame
(716 x 285) to PNG. Times are emulator seconds from power-on, nothing is
assumed about the game. ``events`` is ``[(t_seconds, 'retroshell command')]``
- joystick / key presses that drive the game to the state you want to see.
RetroShell spells them ``joystick2 press 1`` / ``joystick2 unpress 1`` (port in the
name, button number), ``joystick2 pull left|right|up|down`` / ``joystick2 release x|y``,
``mouse1 press left|right``, ``mouse1 move dx=DX dy=DY`` (1.0.22: the counters by whole steps, negative = left / up;
key=value because RetroShell reads a bare ``-3`` as a flag),
``keyboard press KEYCODE`` (docs/HEADLESS.md).

Why ``denise set FRAME_SKIPPING 0``: in warp mode Denise swaps buffers only
every 17th frame, so the screenshot would lag the RAM state by up to 16
frames. With it off the texture is the last rendered frame.
"""
import os
import re
import subprocess
import tempfile
from pathlib import Path

from . import config

RAW_W, RAW_H = 716, 285


class HeadlessError(RuntimeError):
    pass


_SPACED = re.compile(r'^(joystick|mouse)\s+\d')
_NAMED_BUTTON = re.compile(r'^joystick\d\s+(press|unpress)\s+\D')
_MOUSE_MOVE = re.compile(r'^mouse\d\s+move\s+(.*)$')
_MOUSE_MOVE_OK = re.compile(r'^dx=-?\d+\s+dy=-?\d+$')
_INSERT = re.compile(r'^\s*(df[0-3])\s+insert(?:\s+(.*?))?\s*$')


def _is_eadf(path):
    """1.16.0 (Shadow of the Beast III, KIT-GAP G16): an extended ADF (UAE-1ADF: tracks as sectors or as raw MFM) - the
    emulator reads it by itself, whatever the file is called; its size is no ADF's."""
    try:
        with open(path, 'rb') as f:
            return f.read(8) == b'UAE-1ADF'
    except OSError:
        return False


def _disk_size_ok(path):
    return not path.lower().endswith('.adf') or os.path.getsize(path) in (901120, 1802240) or _is_eadf(path)


def insert_event(cmd):
    """``dfN insert PATH`` as RetroShell takes it, or None for another command. 1.3.0 (ABTA KIT-GAP G2): RetroShell
    groups only double quotes - an unquoted path with spaces, single quotes or backslashes stop the script ("Too many
    arguments"), a missing file says only "Unsupported file type", and the emulator resolves a relative path on its own
    (it saved a relative screenshot into /tmp, 1.2.1). The path is checked before the run and handed on absolute in
    double quotes; the spellings tried
    are the text as given, without one pair of quotes (" or '), and without backslash escapes."""
    m = _INSERT.match(cmd)
    if not m:
        return None
    arg = (m.group(2) or '').strip()
    tried = [arg]
    if len(arg) >= 2 and arg[0] == arg[-1] and arg[0] in '"\'':
        tried.append(arg[1:-1])
    tried.append(re.sub(r'\\(.)', r'\1', tried[-1]))
    for t in tried:
        if t and os.path.isfile(t):
            path = os.path.abspath(t)
            if '"' in path:
                raise HeadlessError('%r: RetroShell cannot take a path with a double quote in it - use a link' % cmd)
            if not _disk_size_ok(path):
                raise HeadlessError('%r: %s has %d bytes; an ADF has 901120 (DD) or 1802240 (HD), an extended ADF '
                                    'starts with UAE-1ADF' % (cmd, path, os.path.getsize(path)))
            return '%s insert "%s"' % (m.group(1), path)
    raise HeadlessError('%r: no such disk image %s (RetroShell would say only "Unsupported file type" or "Too many '
                        'arguments" and stop the script)' % (cmd, tried[-1] or '(no path)'))


def check_event(cmd):
    """Refuse input spellings RetroShell rejects (the script would stop at that line)."""
    c = cmd.strip()
    if _SPACED.match(c):
        raise HeadlessError('%r: RetroShell writes the port into the name, e.g. "joystick2 press 1", '
                            '"mouse1 press left"' % cmd)
    if _NAMED_BUTTON.match(c):
        raise HeadlessError('%r: a joystick button is a number, e.g. "joystick2 press 1"' % cmd)
    m = _MOUSE_MOVE.match(cmd)
    if m and not _MOUSE_MOVE_OK.match(m.group(1).strip()):
        raise HeadlessError('%r: mouse movement is "mouse1 move dx=5 dy=-3" (key=value: RetroShell reads a bare -3 as a flag; kit 1.0.22, vamiga-mouse-899da5d.patch)' % cmd)
    ins = insert_event(cmd)
    if ins:
        return ins                                    # 1.3.0: absolute, in double quotes, the file checked
    return cmd


def check_disk(conf, adf):
    """The disk image must exist before the emulator is started (it only says
    "Unsupported file type")."""
    if not adf:
        raise config.ConfigError('no ADF (set ADF1 in local.conf)')
    if not os.path.isfile(adf):
        raise config.ConfigError('ADF does not exist: %s (relative paths in local.conf resolve against '
                                 'the directory of the conf file)' % adf)
    size = os.path.getsize(adf)
    if not _disk_size_ok(adf):
        raise config.ConfigError('%s has %d bytes; an ADF has 901120 (DD) or 1802240 (HD), an extended ADF starts '
                                 'with UAE-1ADF - the emulator would say only "Unsupported file type"' % (adf, size))
    return adf


AT_STAMP = 'try ? agnus beam'      # 1.8.0: the beam before a second's events (build_script stamp=True, at_frames)


def at_frames(log):
    """The beam at every stamp of a script built with ``stamp=True``, in the script's order: [(frame, line, clock)].
    The commands behind a ``wait`` run when the emulator next takes its command queue - in line 0 of a frame."""
    return [(int(f), int(v), int(h)) for f, v, h in
            re.findall(re.escape(AT_STAMP) + r'[ \t]*\n.*?Frame : (\d+).*?Position : \((\d+),(\d+)\)', log, re.S)]


def build_script(conf, adf, events, t_shot, out_png, setup=(), stamp=False):
    """``stamp`` (1.8.0, ABTA KIT-GAP G19): before the events of every second the script asks the debugger for the beam
    (AT_STAMP; from the Commander through `debugger` ... `commander`) - at_frames() reads the frames off the log. A
    ``wait`` counts seconds of the master clock from where the commands before it ran, so the frame of second T is not
    T times a frame rate (short and long fields, a frame's rest lost at every wait)."""
    lines = config.machine(conf)[1] + [                 # 1.0.96: a kit profile adds its lines (A500_OCS_512K: no slow memory)
        'amiga set WARP_MODE ALWAYS',
        'denise set FRAME_SKIPPING 0',
    ]
    lines += list(setup)
    lines.append('regression run "%s"' % adf)
    now = 0
    # 1.0.43: RetroShell waits in whole seconds ('wait %d' cut 2.5 to 2: the event came early, the run ended early, and
    # nothing said so; 'wait N frames' is not exact either, docs/HEADLESS.md). A time with a fraction is refused.
    for t in [t for t, _ in events] + [t_shot]:
        if t != int(t):
            raise HeadlessError('time %s: the emulator script waits in whole seconds - give a whole second (an event inside a '
                                'second is placed by a breakpoint or by a line of the inputs file, docs/HEADLESS.md)' % t)
    console, last = 'commander', None
    for t, cmd in sorted(events, key=lambda e: e[0]):
        if t > t_shot:
            break
        if t > now:
            lines.append('wait %d' % (t - now))
            now = t
        if stamp and t != last:
            lines += ['debugger', AT_STAMP, 'commander'] if console == 'commander' else [AT_STAMP]
            last = t
        lines.append(check_event(cmd))
        if cmd.strip().lower() in ('debugger', 'commander'):
            console = cmd.strip().lower()
    if t_shot > now:
        lines.append('wait %d' % (t_shot - now))
    lines.append('screenshot save %s' % out_png)
    return '\n'.join(lines) + '\n'


def run_env(env=None):
    """The environment of an emulator run: the caller's, WITHOUT any VAHL_* variable it happens to export (1.0.39: a
    VAHL_INPUTS or VAHL_TRACE left over from a manual experiment silently changed every later measurement), plus
    the run's own ``env``."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith('VAHL_')}, **(env or {})}


def run_script(conf, text, capture=False, env=None, timeout=600, log_path=None):
    """Run a RetroShell script; ``timeout`` in seconds of wall time (HeadlessError when exceeded). 1.0.39: the
    emulator's exit status is checked (HeadlessError with the end of its output), its output is always collected
    and, with ``log_path``, written there also when the run fails or times out."""
    config.require(conf, 'VAHL')
    fd, path = tempfile.mkstemp(prefix='arek', suffix='.retrosh')
    with os.fdopen(fd, 'w') as f:
        f.write(text)

    def keep(out):
        text = (out or b'').decode('utf-8', 'replace')
        if log_path:
            with open(log_path, 'w') as f:
                f.write(text)
        return text
    try:
        args = [conf['VAHL']] + (['-v'] if capture else []) + [path]
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=run_env(env))
        log = keep(p.stdout)
        if p.returncode:
            raise HeadlessError('VAHeadless ended with status %d: %s%s\n%s' % (
                p.returncode, conf['VAHL'], ' (log: %s)' % log_path if log_path else '', log[-600:].strip()))
        return log if capture else ''
    except subprocess.TimeoutExpired as e:
        keep(e.stdout)
        raise HeadlessError('VAHeadless did not finish within %d s: %s (a build that hangs, or a '
                            'script waiting for input; see docs/HEADLESS.md%s)'
                            % (timeout, conf['VAHL'], '; log: %s' % log_path if log_path else '')) from None
    finally:
        os.unlink(path)


def write_png(path, width, height, rgb):
    """RGB24 bytes -> PNG with the standard library (no Pillow needed)."""
    import struct
    import zlib

    def chunk(kind, body):
        return (struct.pack('>I', len(body)) + kind + body
                + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff))
    stride = width * 3
    rows = b''.join(b'\0' + rgb[y * stride:(y + 1) * stride] for y in range(height))
    Path(path).write_bytes(b'\x89PNG\r\n\x1a\n'
                           + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                           + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))
    return path


def raw_to_png(raw, png):
    d = Path(raw).read_bytes()
    if len(d) != RAW_W * RAW_H * 3:
        raise HeadlessError('unexpected raw frame size %s: %d' % (raw, len(d)))
    return write_png(png, RAW_W, RAW_H, d)


def shot(conf, prefix, t, events=(), adf=None, setup=(), timeout=600):
    """Run the machine to second ``t`` and return the PNG path."""
    adf = check_disk(conf, adf or conf.get('ADF1'))
    config.require(conf, 'ROM', 'VAHL')
    prefix = os.path.abspath(prefix)
    os.makedirs(os.path.dirname(prefix), exist_ok=True)
    png = '%s_t%d.png' % (prefix, t)
    raw = '%s_t%d.raw' % (prefix, t)
    if os.path.exists(raw):
        os.unlink(raw)
    run_script(conf, build_script(conf, adf, list(events), t, png, setup), timeout=timeout)
    if not os.path.exists(raw):
        raise HeadlessError('VAHeadless produced no %s (check VAHL/ROM/ADF, run with -v)' % raw)
    return raw_to_png(raw, png)
