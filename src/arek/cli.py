"""``arek`` command line: one entry point for every tool in the kit.

    arek adf info|map|regions|track|sector  IMAGE ...
    arek adf ls|cat|extract  IMAGE [-p PATH] [-o OUT] [--lenient]   (AmigaDOS OFS/FFS)
    arek scan        FILE [--deep]
    arek pp20        FILE -o OUT
    arek bytekiller  FILE -o OUT [--format b|bk|a|tail] [--offset N] [--end N] [--code auto|b|c]
    arek refl        FILE -o OUT [--offset N] [--rle]
    arek t2          FILE -o OUT
    arek atn         FILE -o OUT [--offset N]
    arek hunk        info|load|split  FILE ... [--chip FILE2]
    arek dis         FILE --base B [--lo --hi | --walk START] [--syms J] [--dcw] [--cycles]
    arek walk        FILE --base B --start S [--lo --hi] [--inline R:SPEC]
    arek hwscan      FILE --base B --roots A.. [--abase An=ADDR] [--chip SIZE] [--inline R:SPEC] [--json]
    arek audit       PROFILE.json [--root DIR]
    arek xref        PROG.txt [--syms J] [--callers A] [--callees LO HI] [--range LO HI]
    arek recomp      FILE --base B [--func S:E[:ENTRY]] [--auto A] [--stub An:D:NAME] -o OUT.c
    arek copper      FILE [--base B]
    arek shot        PREFIX T.. [--at T CMD] [--adf N]
    arek bpstate     --address A --end T --out DIR [--pass N] [--at T CMD] [--region B:L]
    arek trace       run OUT --arm T --end T --break A.. [--watch A..] [--range S:L..] [--at T CMD]
    arek trace       show TRACE [--field NAME=ADDR:FMT ..] [--every N] [--json]
    arek trace       regs REGLOG [--reg NAME..] | audio AUDLOG | pack IN OUT | bus BUSLOG [--frame F]
                     (run: --poke F<frame>:ADDR=HEX | PC:ADDR=HEX|@FILE  writes into the machine and goes on)
    arek trace       compare ORIGINAL REBUILD [--range S:L..] [--ignore S:L..] [--shift N | --best-shift N] [--regs]
                     (run: --inputs FILE --reglog F --audlog F --skip N --from-frame F)
    arek diff        DIR_A DIR_B [--range LO HI]
    arek render      CAPTURE [--ram F --cop A] [--png OUT] [--compare RAW]
    arek selftest    inputs|display|bus|audio|mouse [--vahl BINARY]   (needs only the Kickstart ROM)
    arek kb          search QUERY [--game G] [--kind K] | get ID | add FILE --source S | check | promote INBOX_PATH | stats
                     (the private knowledge base of the rebuilds: AREK_KB or --kb FOLDER)
    arek profile     PROFILE [--by clocks|calls|bytes] [--top N] [--frame F]
    arek cover       RUN.cov [RUN2.cov ...] OUT.cover.json [--top N]  (recomp --cover: what the runs never executed)
    arek host        copy DIR | state CAPTURE OUT [--trace T.vtr]   (the host of a translation, docs/HOST.md)
    arek bus         copy DIR                                        (the bus model per DMA slot: C sources for a rebuild)
    arek fuzz        --seed N --frames N [--hold 3:22] [--start N] [--out FILE]   (random input for both sides)
    arek parity      SUITE.json [--json] [--no-run]                   (scenarios: state, picture, sound)
    arek web         copy DIR [--force] | demo [--port N] | test URL [--quick]   (display contract)
    arek web         seal FILE... --set D1.adf[,D2.adf] [--payload FILE] [--label TEXT] [--gzip] --out DIR   (derived code, opened by the disk or by the game's content)
    arek web         check DIR                                          (a presentation bundle: no game data, derived = sealed)
    arek init        [DIR]

All addresses accept ``0x`` or ``$`` hex, or decimal; the flow specs of ``recomp``
(``--func``, ``--jtab`` ... ``--inline``) are hex with ``0x`` optional. No command needs a game to run
the kit's own tests; the ones that drive the emulator need ``local.conf``.
"""
import argparse
import json
import shlex
import os
import sys
from pathlib import Path


def A(s):
    """A number or address: 0x... or $... hex, otherwise decimal."""
    s = s.strip()
    try:
        return int(s[1:], 16) if s.startswith('$') else int(s, 0)
    except ValueError:
        raise argparse.ArgumentTypeError('%r: write hex as 0x%s or $%s' % (s, s, s)) from None


def _hex(s):
    return int(s.strip().lstrip('$'), 16)


def AH(s):
    """An address where flow specs next to it are bare hex: decimal still works, but a bare
    number that also reads as hex gets a warning."""
    v = A(s)
    if v > 9 and s.strip().isdigit():
        print('arek: %s read as decimal (0x%x); write 0x%s for hex' % (s, v, s), file=sys.stderr)
    return v



def adf_of(conf, which):
    """--adf: a number N -> conf ADFN (the images named in local.conf), anything else -> a path as given (1.0.6)."""
    which = str(which)
    return conf.get('ADF%s' % which) if which.isdigit() else which

def rd(p):
    return Path(p).read_bytes()


def wr(p, b):
    Path(p).write_bytes(b)
    print('%s: %d bytes' % (p, len(b)))


# ----------------------------------------------------------------- adf
def cmd_adf(a):
    from . import adf
    if a.what == 'build':                                 # 1.0.74: a bootable disk from one memory image
        if not a.payload or a.load is None:
            sys.exit('arek adf build OUT.adf --payload FILE --load ADDR [--entry ADDR] [--stack ADDR] [--memtop ADDR]')
        num = lambda s: None if s is None else int(str(s).lstrip('$'), 16) if str(s).startswith('$') else int(str(s), 0)
        try:
            img = adf.build_boot(rd(a.payload), num(a.load), num(a.entry), num(a.stack), num(a.memtop))
        except adf.ADFError as e:
            sys.exit('arek ' + str(e))
        wr(a.image, img)
        n = len(rd(a.payload))
        print('%s: boot block + %d bytes (%d sectors) from disk offset 1024 -> $%x, entry $%x' %
              (a.image, n, (n + 511) // 512, num(a.load), num(a.entry) if a.entry is not None else num(a.load)))
        return
    data = rd(a.image)
    from . import eadf
    if eadf.is_eadf(data):                                # 1.16.0 (SOTB3 KIT-GAP G16): an extended ADF - tracks as sectors or raw MFM
        try:
            if a.what == 'info':
                rec = eadf.info(data, Path(a.image).name)
                print(json.dumps(rec, indent=2) if getattr(a, 'json', False) else eadf.format_info(rec))
            elif a.what == 'track':
                wr(a.out, eadf.track(data, a.n))
                t = eadf.tracks(data)[a.n]
                print('track %d: %s, %d bits' % (a.n, 'AmigaDOS sectors' if t['type'] == 0 else 'raw MFM' if t['type'] == 1 else 'type %d' % t['type'], t['bits']), file=sys.stderr)
            else:
                sys.exit('arek adf %s: %s is an extended ADF (UAE-1ADF) - its tracks are not all AmigaDOS sectors; '
                         '`arek adf info` lists them, `arek adf track N -o FILE` gives one as it is stored' % (a.what, a.image))
        except eadf.EADFError as e:
            sys.exit('arek adf: ' + str(e))
        return
    if a.what == 'info':
        print(json.dumps(adf.inventory(data, Path(a.image).name), indent=2))
    elif a.what == 'map':
        adf.check_size(data)
        print(adf.ascii_map(data))
        print('legend: . empty  - sparse  c code/data  d dense  # packed (per 512 B sector, 2 tracks per line)')
    elif a.what == 'regions':
        for r in adf.regions(data):
            print('%07x-%07x  trk %3d-%3d  %-9s  %5.2f bits  (%d sectors)' %
                  (r['start'], r['end'], r['track_start'], r['track_end'], r['class'], r['entropy'], r['n']))
    elif a.what == 'track':
        wr(a.out, adf.track(data, a.n))
    elif a.what == 'sector':
        wr(a.out, adf.sector(data, a.n))
    elif a.what == 'ls':
        from . import amigados
        print(amigados.format_listing(data, amigados.listing(data, strict=not a.lenient)))
    elif a.what == 'cat':
        from . import amigados
        if not a.path:
            sys.exit('arek adf cat: -p PATH is required')
        e = amigados.find(data, a.path, strict=not a.lenient)
        if e is None:
            sys.exit('no such file: ' + a.path)
        warn = []
        wr(a.out, amigados.read_file(data, e, strict=not a.lenient, warnings=warn))
        for w in warn:
            print('warning: %s: %s' % (e['path'], w), file=sys.stderr)
    elif a.what == 'extract':
        from . import amigados
        root = Path(a.out if a.out != 'out.bin' else 'files').resolve()
        root.mkdir(parents=True, exist_ok=True)
        for e in amigados.walk(data, strict=not a.lenient):
            if e['type'] != 'file':
                continue
            # names come from the image: confine every destination to ``root``
            parts = e['path'].split('/')
            if any(x in ('', '.', '..') or set(x) & set('\\:\0') for x in parts):
                print('skipping unsafe name %r (header block %d)' % (e['path'], e['block']), file=sys.stderr)
                continue
            dst = root.joinpath(*parts)
            if not dst.resolve().is_relative_to(root):
                print('skipping %r: outside the output directory' % e['path'], file=sys.stderr)
                continue
            warn = []
            body = amigados.read_file(data, e, strict=not a.lenient, warnings=warn)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(body)
            print('%7d  %s%s' % (len(body), dst, ('  WARNING: ' + '; '.join(warn)) if warn else ''))


# ----------------------------------------------------------------- packers
def cmd_scan(a):
    from .packers import scan
    rep = scan.scan(rd(a.file), deep=a.deep)
    print(json.dumps(rep, indent=2) if a.json else scan.format_report(rep))


def cmd_pp20(a):
    from .packers import pp20
    wr(a.out, pp20.unpack(rd(a.file)))


def cmd_bytekiller(a):
    from .packers import bytekiller
    data = rd(a.file)
    fmt = a.format
    if fmt == 'auto':                             # 1.0.4: B (8-byte header) or BK (the classic 12-byte header)
        fmt = bytekiller.detect(data, a.offset) or 'b'
    if fmt == 'tail':                             # 1.0.43 (Xenon 2 KIT-GAP 17): the parameters at the END of the block
        if a.code == 'auto':                      # 1.0.44: two code tables share this layout; the one that uses the stream up exactly
            out, code = bytekiller.unpack_tail_any(data, a.offset, a.end)
            ok = True
            print('code table %s' % code, file=sys.stderr)
        else:
            out, ok = bytekiller.unpack_tail(data, a.offset, a.end, a.code)
        if not ok:
            print('warning: the bit stream was not used up exactly at the block\'s start (wrong --offset / --end, or another variant)', file=sys.stderr)
    elif fmt == 'a':
        out, ok = bytekiller.unpack_a(data, a.offset)
    else:
        out, ok = (bytekiller.unpack_bk if fmt == 'bk' else bytekiller.unpack_b)(data, a.offset)
        if not ok:
            print('warning: checksum mismatch (format %s; try --format %s)' % (fmt, 'b' if fmt == 'bk' else 'bk'), file=sys.stderr)
    print('format %s: %d bytes' % (fmt, len(out)), file=sys.stderr)
    wr(a.out, out)


def cmd_t2(a):
    from .packers import turrican2
    wr(a.out, turrican2.unpack_t2(rd(a.file)))


def cmd_atn(a):
    from .packers import atomik
    data = rd(a.file)[a.offset:]
    out = atomik.unpack(data)
    if a.fn is cmd_imp or data[:4] == b'IMP!':
        h = atomik.header(data)
        print('%s: block %d bytes (stream %d) -> %d bytes, the stream used up exactly'
              % (data[:4].decode(), h['length'], h['packed'], len(out)), file=sys.stderr)
    wr(a.out, out)


def cmd_imp(a):
    """1.3.0 (ABTA KIT-GAP G1): the Imploder (IMP!) - the same format and decoder as ATN!."""
    return cmd_atn(a)


def cmd_refl(a):
    """1.9.0 (Shadow of the Beast III, KIT-GAP G1): the Reflections packer - backwards LZ and a run-length pass.
    1.14.0 (KIT-GAP G15): a file that is the run-length stream alone - the game's loader calls that routine by itself."""
    from .packers import reflections
    data = rd(a.file)
    r = reflections.rle_info(data, a.offset) if a.rle else reflections.info_auto(data, a.offset)
    if r['lz'] is None:                           # 1.14.0 (KIT-GAP G15): the run-length stream alone, no LZ stage
        print('Reflections: run-length stream %d bytes -> %d bytes (no LZ stage), %s' % (
            r['packed'], r['unpacked'], 'the stream used up exactly' if r['exact'] else
            'WARNING: %d run-length bytes left unread (wrong --offset, or not such a stream)' % r['bytes_left']), file=sys.stderr)
        wr(a.out, r['data'])
        return
    print('Reflections: block %d bytes -> %d bytes (LZ %d%s), %s' % (
        r['packed'], r['unpacked'], r['lz'], ', then the run-length pass' if r['rle'] else '',
        'both streams used up exactly' if r['exact'] else
        'WARNING: %d bits and %d run-length bytes left unread (wrong --offset, or another variant)'
        % (r['bits_left'], r['bytes_left'])), file=sys.stderr)
    wr(a.out, r['data'])


def cmd_rnc(a):
    from .packers import rnc
    data = rd(a.file)
    h = rnc.info(data, a.offset)
    out = rnc.unpack(data, a.offset)
    print('RNC method %d: %d packed -> %d bytes, both CRCs verified' % (h['method'], h['packed'], len(out)), file=sys.stderr)
    wr(a.out, out)


# ----------------------------------------------------------------- hunk
def cmd_hunk(a):
    from . import hunk
    data = rd(a.file)
    if a.what == 'info':
        print(json.dumps(hunk.info(data), indent=2))
    elif a.what == 'split':
        if not a.chip or len(a.base) != 2:
            raise ValueError('hunk split needs --chip FILE and --base SLOW_BASE CHIP_BASE')
        for i, (b, body) in enumerate(hunk.split(data, rd(a.chip), a.base[0], a.base[1], a.n_slow)):
            wr('%s_%d_%06x.bin' % (a.out, i, b), body)
    else:
        bases = a.base if len(a.base) > 1 else a.base[0]
        for i, (b, body) in enumerate(hunk.load(data, bases)):
            p = '%s_%d_%06x.bin' % (a.out, i, b)
            wr(p, body)


# ----------------------------------------------------------------- 68k
def _syms(path):
    from .m68k import xref
    return xref.load_syms(path) if path else {}


def cmd_dis(a):
    from .m68k import disasm
    data = rd(a.file)
    syms = _syms(a.syms)
    if a.walk is not None:
        rows, fr = disasm.listing_walk(data, a.base, a.walk, a.lo or a.base, a.hi or a.base + len(data),
                                       cycles=a.cycles, flow=_inline_flow(a))
        print(disasm.format_listing(rows, syms))
        for addr, why in fr:
            print('; frontier %06x: %s' % (addr, why))
    else:
        rows = disasm.listing(data, a.base, a.lo or a.base, a.hi or a.base + len(data), a.limit, dcw=a.dcw,
                              cycles=a.cycles)
        print(disasm.format_listing(rows, syms))


def _inline_flow(a):
    """decoder.Flow with only the --inline descriptions (dis --walk, walk, hwscan)."""
    from .m68k import recomp
    return recomp.flow_from_specs(b'', 0, inline=a.inline or [])


def cmd_walk(a):
    from .m68k import decoder
    data = rd(a.file)
    lo, hi = a.lo or a.base, a.hi or a.base + len(data)
    tree = decoder.call_tree(data, a.base, [a.start], lo, hi, _inline_flow(a))
    for e, (ins, calls, bad, ind) in sorted(tree.items()):
        print('routine %06x: %d instructions, calls %s' % (e, len(ins), ', '.join('%06x' % c for c in sorted(calls))))
        for addr, why in bad:
            print('  undecodable @%06x: %s' % (addr, why))
        for addr, why in ind:
            print('  indirect    @%06x: %s' % (addr, why))


def cmd_hwscan(a):
    from .m68k import hwscan
    data = rd(a.file)
    lo, hi = a.lo or a.base, a.hi or a.base + len(data)
    abase = {}
    for s in a.abase or []:
        reg, val = s.split('=')
        abase[int(reg.lower().lstrip('a'))] = A(val)
    routines = hwscan.scan(data, a.base, a.roots, lo, hi, abase=abase, chip=a.chip, flow=_inline_flow(a))
    ok = hwscan.closure(routines)
    rep = hwscan.report(routines, ok, per_frame=a.per_frame or ())
    print(json.dumps(rep, indent=2) if a.json else hwscan.format_report(rep))


def cmd_audit(a):
    from .m68k import audit
    profile = json.loads(Path(a.profile).read_text())
    print(json.dumps(audit.audit(profile, a.root), indent=2))


def cmd_xref(a):
    from .m68k import xref
    x = xref.Xref.from_file(a.prog, a.syms)
    if a.callers is not None:
        for c in x.callers(a.callers):
            print('%06x' % c)
    elif a.callees:
        for src, t in x.callees_in(a.callees[0], a.callees[1]):
            print('%06x -> %06x %s' % (src, t, x.nm(t)))
    elif a.range:
        for line in xref.disrange(Path(a.prog).read_text(), a.range[0], a.range[1]):
            print(line)
    else:
        print(x.summary(a.top))


def cmd_roots(a):
    from .m68k import roots
    data = rd(a.file)
    kinds = tuple(a.kinds or roots.KINDS)
    r = roots.scan(data, a.base, a.lo, a.hi, min_slots=a.min_slots, min_run=a.min_run, kinds=kinds, min_ofs=a.min_ofs, min_table=a.min_table)
    print(roots.format_roots(r))
    if a.json:
        with open(a.json, 'w') as f:
            json.dump({'%x' % k: sorted(v) for k, v in sorted(r.items())}, f, indent=1)
    if 'ofs' in kinds:                                   # 1.0.86: which offset tables, so a project can check them
        lo = a.base if a.lo is None else a.lo
        hi = a.base + len(data) if a.hi is None else a.hi
        for t in roots.offset_tables(data, a.base, lo, hi, min_ofs=a.min_ofs):
            print('offset table %06x: base %06x, %d-byte entries, offset at +%d, x%d, added at %06x: %d targets'
                  % (t['table'], t['base'], t['stride'], t['field'], t['scale'], t['site'], len(t['targets'])), file=sys.stderr)
    print('%d roots (%s)' % (len(r), ', '.join('%s %d' % (k, sum(1 for v in r.values() if k in v)) for k in roots.KINDS)), file=sys.stderr)


def cmd_difftest(a):
    from .m68k import difftest
    return difftest.main(a)


def cmd_recomp(a):
    from .m68k import recomp
    data = rd(a.file)
    for s in a.stub or []:
        recomp.add_stub(s)
    funcs = [recomp.parse_func_spec(s) for s in a.func or []]
    hook, operand, declare = list(a.hook or []), list(a.operand or []), list(a.declare or [])
    for f in a.flow_file or []:                                  # 1.0.84: the changes by address from a file
        h, o, d = recomp.flow_file(f)
        hook, operand, declare = hook + h, operand + o, declare + d
    flow = recomp.flow_from_specs(data, a.base, a.jtab or [], a.indirect or [], a.stop or [],
                                  a.exitat or [], a.extern or [], a.ret or [], a.prefix, a.lib,
                                  a.inline or [], a.overlay or [], a.dynamic or [], a.overlay_module, a.smc or [], a.live or [],
                                  hook, operand, declare)
    impl = None
    if a.stub_impl:
        impl = 'notes' if a.stub_impl == 'notes' else Path(a.stub_impl).read_text()
    if a.refusals and os.path.exists(a.refusals):
        os.unlink(a.refusals)
    cover = {} if a.cover else None
    auto = list(a.auto or [])
    for f in a.auto_file or []:
        for line in Path(f).read_text().splitlines():
            tok = line.split('#')[0].split()
            if tok:
                auto.append(int(tok[0], 16))
    report, imms = {}, ([] if a.immediates else None)
    try:
        src, stats, entries = recomp.generate(
            data, a.base, funcs, auto, a.lo or a.base, a.hi, with_main=a.main, flow=flow,
            stub_impl=impl, timing=a.timing, memsz=a.memsz,
            slow=tuple(_hex(x) for x in a.slow.split(':')) if a.slow else None, profile=a.profile,
            cover=cover, oob=a.oob, cover_in_tick=a.cover_in_tick, bus_table=a.bus_table,
            auto_soft=a.auto_soft, report=report, resume=a.resume, immediates=imms)
    except recomp.Unsupported as e:
        if a.refusals:
            Path(a.refusals).write_text(json.dumps(recomp.refusal_json(e), indent=1) + '\n')
        if len(e.frontiers) > 1:
            print('arek recomp: %d frontiers%s' % (len(e.frontiers), ' (all in %s)' % a.refusals if a.refusals
                                                   else '; --refusals FILE lists them as JSON'), file=sys.stderr)
        raise
    Path(a.out).write_text(src)
    if imms is not None:                                         # 1.0.84: the constants arek edges shifts
        Path(a.immediates).write_text(json.dumps(imms, indent=0) + '\n')
    for root, why in report.get('dropped', []):
        print('arek recomp: root %06x dropped (leads into data: %s)' % (root, why), file=sys.stderr)
    inr = report.get('in_roots', [])
    if inr:                                    # 1.19.0
        print('arek recomp: %d root(s) of --auto are targets of an --indirect SITE:in (%s%s): each is a routine of its own with a copy of '
              'the site\'s routine - take them out of the roots unless something else calls them'
              % (len(inr), ' '.join('%06x' % e for e, _ in inr[:8]), ' ...' if len(inr) > 8 else ''), file=sys.stderr)
    if cover is not None:
        Path(a.out + '.cover.json').write_text(json.dumps(cover) + '\n')
    print('%s: %d entries (%s), %d instruction kinds, %d instructions' %
          (a.out, len(entries), ', '.join('%06x' % e for e in entries), len(stats), sum(stats.values())))
    if a.stats:
        for k, v in sorted(stats.items(), key=lambda kv: -kv[1]):
            print('  %-10s %d' % (k, v))



def cmd_copper(a):
    from . import copper
    print(copper.format_listing(copper.disassemble(rd(a.file), a.base, a.limit)))


# ----------------------------------------------------------------- headless
def _conf(a):
    from .headless import config
    return config.load(a.conf)


def cmd_shot(a):
    from .headless import shot
    conf = _conf(a)
    events = [(int(t), cmd) for t, cmd in a.at or []]
    adf = adf_of(conf, a.adf)
    for t in a.times:
        print(shot.shot(conf, a.prefix, t, events, adf, timeout=a.timeout))


def cmd_bpstate(a):
    from .headless import bpstate
    conf = _conf(a)
    events = [(int(t), cmd) for t, cmd in a.at or []]
    regions = [tuple(A(x) for x in r.split(':')) for r in a.region or []]
    meta = bpstate.capture(conf, a.out, a.address, a.npass, a.end, events=events,
                           t_set=a.set_at, ram_len=a.ram_len, regions=regions,
                           adf=adf_of(conf, a.adf), timeout=a.timeout, screenshot=a.screenshot)
    print('%s/cpu.json  pc=%06x  frame=%s' % (a.out, meta['pc'], meta['beam']['frame']))


def cmd_diff(a):
    from . import contract
    x, y = contract.load(a.a), contract.load(a.b)
    ranges = [tuple(a.range)] if a.range else None
    for name in contract.same_assets(x, y):
        print('warning: the captures were made with a different %s (cpu.json assets)' % name, file=sys.stderr)
    runs = contract.compare(x['ram'], y['ram'], ranges)
    print(contract.format_runs(runs))
    regs = contract.diff_regs(x, y)
    if regs:
        print('registers: ' + ', '.join('%s %08x->%08x' % (k, v[0], v[1]) for k, v in sorted(regs.items())))
    return 1 if runs or regs else 0                     # 1.0.39: a difference is an exit status


def cmd_kb(a):
    from . import kb
    if a.what == 'check':
        r = kb.check(a.kb)
        for p, why in r['problems']:
            print('%s: %s' % (p, why))
        print('%d records, %d proposals in the inbox, %d problems' % (r['records'], r['inbox'], len(r['problems'])))
        return 1 if r['problems'] else 0
    if a.what == 'add':
        if not a.target or not a.source:
            raise ValueError('arek kb add FILE --source SLUG')
        print(kb.add(open(a.target, encoding='utf-8').read(), a.source, a.kb))
        return 0
    if a.what == 'promote':
        print(kb.promote(a.target, a.kb))
        return 0
    recs = kb.load(a.kb, inbox=a.inbox)
    if a.what == 'stats':
        print(json.dumps(kb.stats(recs), indent=1))
    elif a.what == 'get':
        r = kb.get(recs, a.target)
        print('# %s  (%s)\n' % (r['path'], r.get('status')) + kb.render(r))
    else:
        q = ' '.join([a.target or ''] + (a.rest or []))
        hits = kb.search(recs, q, game=a.game, kind=a.kind, status=a.status, limit=a.limit)
        if a.json:
            print(json.dumps(hits, indent=1))
        for h in ([] if a.json else hits):
            print('%5.1f  %-40s %-9s %-10s %s\n       %s\n' % (h['score'], h['id'], h['kind'], h['status'], h['title'], h['snippet'][:180]))
        if not hits and not a.json:
            print('nothing found')
    return 0


def cmd_init(a):
    from .headless import config
    root = Path(a.dir)
    root.mkdir(parents=True, exist_ok=True)
    for d in ('roms', 'disks', 'bin', 'build'):
        (root / d).mkdir(exist_ok=True)
    conf = root / 'local.conf'
    if not conf.exists():
        conf.write_text(config.TEMPLATE)
    gi = root / '.gitignore'
    if not gi.exists():
        gi.write_text(GITIGNORE)
    print('project skeleton in %s - edit local.conf (ROM, ADF1, VAHL)' % root)


GITIGNORE = '''# never commit copyrighted material (both cases: git can be case-sensitive)
*.adf
*.ADF
*.adz
*.ADZ
*.dms
*.DMS
*.ipf
*.IPF
*.rom
*.ROM
roms/
disks/
bin/
build/
local.conf
.venv/
'''


def cmd_render(a):
    from . import display
    from .headless import shot
    folder = Path(a.capture) if a.capture else None
    meta = json.loads((folder / 'cpu.json').read_text()) if folder and (folder / 'cpu.json').exists() else {}
    ram_path = a.ram or (folder / meta['ram_file'] if 'ram_file' in meta else None)
    if ram_path is None and folder:
        found = sorted(folder.glob('ram_*_*.bin'))
        ram_path = next((p for p in found if p.name.count('_') == 2), None)
    if ram_path is None:
        raise ValueError('no chip RAM: give a bpstate capture folder or --ram FILE')
    frame = display.render(rd(ram_path), a.cop, chips=meta.get('chips'))
    rgb = display.to_screenshot(frame, display.plain_rgb if a.plain else display.vamiga_rgb)
    out = a.png or (str(folder / 'render.png') if folder else 'render.png')
    shot.write_png(out, display.SHOT_W, display.SHOT_H, rgb)
    print('%s: %d copper writes' % (out, len(frame.writes)))
    ref = a.compare or (folder / 'stable.raw' if folder and (folder / 'stable.raw').exists() else None)
    if ref:
        d = display.diff(rgb, rd(ref))
        print('against %s: %d of %d pixels differ%s' % (ref, d['pixels'], d['total'],
                                                       ', box %s, rows %d' % (d['box'], len(d['rows'])) if d['pixels'] else ''))
        if d['pixels'] and a.fail:
            raise RuntimeError('the render differs from the screenshot')


def cmd_bus(a):
    from . import bus
    if a.what == 'copy':
        for f in bus.copy(a.target):
            print(f)
        return
    if a.what == 'diff':
        from .headless import trace
        if not a.own or a.frame0 is None:
            raise ValueError('arek bus diff BUSLOG OWN.bin --frame0 F [--lines N]')
        log = trace.read_buslog(a.target)
        rows = bus.own_compare(log, bus.own_frames(a.own, a.frame0, lines=a.lines), lines=a.lines)
        print(bus.format_own_compare(rows))
        return
    raise ValueError('arek bus copy DIR | diff BUSLOG OWN.bin --frame0 F')


def cmd_verify(a):
    from .m68k import verify
    from .headless import trace
    if a.what != 'calls':
        raise ValueError('arek verify calls TRACE DRIVER IMAGE --base B')
    image = rd(a.image)
    res = verify.calls(trace.records(a.trace), a.driver, image, a.base, a.vbl, a.max)
    print(verify.format_calls(res))
    if a.json:
        verify.write_json(res, a.json)


def cmd_host(a):
    from . import host
    if a.what == 'copy':
        for f in host.copy(a.target):
            print(f)
        return
    if a.what == 'state':
        if not a.out:
            raise ValueError('arek host state CAPTURE OUT [--trace T.vtr]')
        r = host.state(a.target, a.out, trace=a.trace, inputs_pcs=a.inputs_pc)
        print('%s: sr %04x frame %d time %d pc %06x' % (r['dir'], r['sr'], r['frame'], r['time'], r['pc']))
        return
    if a.what == 'pack':
        if not a.out:
            raise ValueError('arek host pack STATE_DIR OUT.bin')
        print('%s: %d bytes' % (a.out, host.pack(a.target, a.out)))
        return
    if a.what == 'boot':
        from . import hostboot
        if not (a.out and a.reads and a.disk):
            raise ValueError('arek host boot STATE_OR_CAPTURE OUT --reads FIRSTREAD.log [...] --disk DF0.adf [--disk DF1.adf]')
        p = hostboot.boot(a.target, a.out, a.reads, a.disk, min_copy=a.min_copy, slow_base=int(a.slow_base, 16))
        if a.json:
            print(json.dumps({k: v for k, v in p.items() if k not in ('residue', 'low')} | {
                'residue': [{'to': '%06x' % r['to'], 'len': len(r['bytes']), 'kinds': r['kinds']} for r in p['residue']]}, indent=1))
        else:
            print(hostboot.format_report(p))
            print('wrote %s/state and %s/arek_boot.h' % (a.out, a.out))
        return
    if a.what == 'engine':
        if not (a.game and a.l3 and a.entry):
            raise ValueError('arek host engine OUT_DIR --game game.c --l3 f_xxxxxx --entry f_xxxxxx [--native | --lib [--target T]] [--dynamic] [--ovl F] [--src F] [--save-pc ADDR] [--run]')
        if a.target_triple and not a.lib:
            raise ValueError('--target is for --lib (a static library for an app)')
        if a.lib:
            kw = dict(cc=a.cc, dynamic=a.dynamic, ovl=a.ovl, src=a.src, includes=a.include or (), defines=a.define or (), extra=a.extra or (),
                      save_pcs=a.save_pc or ())
            if a.run:
                cmds = host.engine_build(a.target, a.game, a.l3, a.entry, lib=True, target=a.target_triple, **kw)
                print('built: %s + %s' % (os.path.join(a.target, 'libarek_engine.a'), os.path.join(a.target, 'arek_engine.h')))
            else:
                cmds = host.engine_lib_commands(a.target, a.game, a.l3, a.entry, target=a.target_triple, **kw)
            for cmd in cmds:
                print(' '.join(shlex.quote(x) for x in cmd))
            return
        kw = dict(cc=a.cc, native=a.native, dynamic=a.dynamic, ovl=a.ovl, src=a.src, includes=a.include or (), defines=a.define or (),
                  export=a.export, extra=a.extra or (), thread=a.thread, save_pcs=a.save_pc or ())
        if a.save_pc and not a.native and not a.thread:
            print('note: --save-pc needs the game in its own thread (--thread, --native or --lib): the coroutine build has no engine_save')
        if a.run:
            cmd = host.engine_build(a.target, a.game, a.l3, a.entry, **kw)
            print('built: ' + os.path.join(a.target, ('arek_host_engine_mt' if a.thread else 'arek_host_engine') if a.native else ('engine_mt.js' if a.thread else 'engine.js')))
            if host.engine_state_staged(**kw):
                r = host.wasm_state_region(os.path.join(a.target, host.STATE_OBJ))
                print('state region: %d bytes (a saved state is that and the registers); build %s' % (r['size'], r['build']))
        else:
            cmd = host.engine_command(a.target, a.game, a.l3, a.entry, **kw)
            if host.engine_state_staged(**kw):          # 1.17.0: made in steps - the object, where its state lies (--run writes it), the link
                print(' '.join(shlex.quote(x) for x in host.engine_state_compile(a.target, a.game, a.l3, a.entry, **kw)))
                print('# %s: written by --run from the object (where the state region lies in it)' % os.path.join(a.target, host.STATE_TAB))
        print(' '.join(shlex.quote(x) for x in cmd))
        return
    raise ValueError('arek host copy DIR | state CAPTURE OUT | pack STATE OUT.bin | boot STATE OUT --reads LOG --disk ADF | engine OUT_DIR --game ... --l3 ... --entry ...')


def cmd_cover(a):
    from .m68k import cover
    files = list(a.file)
    sidecar = a.sidecar or next((f for f in files if f.endswith('.json')), None)
    if not sidecar:
        raise ValueError('arek cover RUN.cov [RUN2.cov ...] OUT.cover.json')
    dumps = [f for f in files if f != sidecar]
    r = cover.report(cover.read(dumps), sidecar, a.top)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(cover.format_report(r))


def cmd_discover(a):
    from . import discover
    res = discover.run(a.config, only=a.scenario, rounds=a.rounds, build_first=not a.no_build,
                       log=(lambda *x: None) if a.json else print)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for r in res:
            print('%s: %s, %d run(s); roots %s; module roots %s; modules %s' % (
                r['name'], r['status'], r.get('rounds', 0), ' '.join(r.get('roots', [])) or '-',
                ' '.join(r.get('module_roots', [])) or '-', ' '.join(r.get('modules', [])) or '-'))
    return 0 if res and all(r['status'] == 'clean' for r in res) else 1


def cmd_edges(a):
    from . import edges
    pr = edges.Project(a.config)
    rep = pr.scan(log=(lambda *x: None) if a.json else print, only=a.only, shift=a.shift, list_only=a.list)
    print(json.dumps(rep, indent=1) if a.json else edges.format_report(rep))
    return 0


def cmd_fuzz(a):
    from . import fuzz
    lo, _, hi = a.hold.partition(':')
    lines = fuzz.inputs(a.seed, a.frames, (int(lo), int(hi or lo)), a.start, a.rest, keys=a.keys)
    if a.out:
        fuzz.write(a.out, lines)
        print('%s: %d frames, seed %d' % (a.out, len(lines), a.seed))
    else:
        print('\n'.join(lines))


def cmd_scene(a):
    """1.22.0: arek scene analyse PREFIX - the layers, objects, colours and camera cells of a run (host_trace --displog)."""
    from . import identity, scene
    say = None if a.quiet else (lambda t: print('.. ' + t, file=sys.stderr, flush=True))
    r = scene.analyse(a.prefix, trace=a.trace, memory=not a.no_memory, progress=say)
    r['kit'] = identity()['version']
    text = json.dumps(r, indent=1) if a.json else scene.format_report(r)
    if a.out:
        with open(a.out, 'w') as f:
            f.write(text + '\n')
        print(a.out)
    else:
        print(text)
    if a.adapter:
        with open(a.adapter, 'w') as f:
            f.write(scene.adapter_js(r, r['kit']))
        print(a.adapter, file=sys.stderr if not a.out else sys.stdout)
    return 0


def cmd_parity(a):
    from . import parity
    rows = parity.suite(a.suite, a.base, not a.no_run)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        print(parity.format_suite(rows))
    # 1.0.39: a scenario that compared nothing, lacks a side or ends early is exit 1; --fail: any difference is
    return 0 if parity.suite_ok(rows, strict=a.fail) else 1


def cmd_shots(a):
    from . import parity
    r = parity.compare_shots(a.orig, a.rebuild, a.tolerance, a.shift, a.align)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(parity.format_shots(r, a.all))
    return 0 if r['complete'] else 1


def cmd_profile(a):
    from .m68k import profile
    rows = profile.read(a.file)
    out = profile.summary(rows, a.by, a.top, a.frame)
    if a.json:
        print(json.dumps(out, indent=1))
    else:
        print(profile.format_summary(out, a.by))


def cmd_web(a):
    import hashlib
    import shutil
    web = Path(__file__).parent / 'web'
    if a.what == 'copy':
        from . import web as webmod
        dest = str(Path(a.target or '.'))
        if a.check:                         # 1.0.41: what the folder holds against this kit - nothing is written
            rows = webmod.status(dest)
            for name, state, note in rows:
                print('%-22s %-9s %s' % (name, state, note))
            man = webmod.manifest(dest)
            print('(%s; this kit: %s)' % ('copied by kit %s' % man.get('kit') if man else 'no wb-kit.json: copied before kit 1.0.41', __import__('arek').__version__))
            return 1 if any(state in ('stale', 'modified', 'missing') for _, state, _ in rows) else 0
        r = webmod.copy(dest, force=a.force)
        for out, sha in r['copied']:
            print('%s  sha256 %s' % (out, sha))
        print('(wb-obraz %s; %s)' % (_wb_version(web), os.path.join(dest, webmod.MANIFEST)))
        if r['replaced_unknown']:
            print('replaced a kit file that was not this kit\'s (an older kit\'s or an edited one - no wb-kit.json to tell): %s' % ', '.join(r['replaced_unknown']))
        if r['own_bar']:                    # the page's own Workbench bar (the games wrote it before the kit had one): fine
            print("kept the page's own Workbench bar (--force replaces it with the kit's): %s" % ', '.join(str(k) for k in r['own_bar']))
        if r['edited']:
            print('kept, a kit file EDITED since it was copied (--force overwrites): %s' % ', '.join(r['edited']))
        if r['kept']:
            print('kept, not a kit file (--force overwrites): %s' % ', '.join(str(k) for k in r['kept']))
        if r['kept'] or r['edited']:
            return 1
    elif a.what == 'check':
        from . import seal
        if not a.target:
            raise ValueError('web check DIR (a presentation bundle)')
        r = seal.check_bundle(a.target)
        print('%s: %d files, %.2f MB, sealed: %s' % (a.target, r['files'], r['bytes'] / 1e6, ', '.join(r['sealed']) or 'nothing'))
        for rel, n in r['big']:
            print('large: %s (%.1f MB)' % (rel, n / 1e6))
        for p in r['problems']:
            print('PROBLEM: ' + p)
        if r['problems']:
            raise RuntimeError('%d problems' % len(r['problems']))
    elif a.what == 'seal':
        from . import seal
        files = [f for f in [a.target] + (a.rest or []) if f]
        if not files or not (a.set or a.payload) or not a.out:
            raise ValueError('web seal FILE... --set DISK.adf[,DISK2.adf] [--set ...] [--payload FILE ...] --out DIR [--root DIR]')
        root = Path(a.root or '.')
        plain = {str(Path(f).resolve().relative_to(root.resolve())): rd(f) for f in files}
        sets = [[rd(p) for p in spec.split(',')] for spec in a.set or []]
        payloads = [rd(f) for f in a.payload or []]
        manifest, blobs = seal.seal(plain, sets, labels=a.label or [], compress=a.gzip,
                                    payloads=payloads, payload_labels=a.payload_label or [])
        path = seal.write_dir(a.out, manifest, blobs)
        keys = ['disks ' + ','.join(d[:12] for d in k['disks']) if 'disks' in k else 'payload ' + k['payload'][:12] for k in manifest['keys']]
        print('%s: %d files sealed for %d disk sets and %d payloads (%s)' % (path, len(blobs), len(sets), len(payloads), '; '.join(keys)))
    elif a.what == 'payload':
        from . import web as webmod
        from .headless import config
        if not a.atn or not a.out:
            raise ValueError('web payload --atn DISK:OFFSET... --out PAYLOAD.bin [--content content.json] [--conf local.conf]')
        conf = config.load(a.conf) if os.path.exists(a.conf) else {}
        payload, content = webmod.payload_atn([webmod.parse_block(x) for x in a.atn], conf)
        with open(a.out, 'wb') as f:
            f.write(payload)
        if a.content:
            with open(a.content, 'w') as f:
                json.dump(content, f, indent=1)
        print('%s: %d bytes, %d files%s' % (a.out, len(payload), len(content['files']), ' -> ' + a.content if a.content else ''))
    elif a.what == 'strip':
        from . import web as webmod
        if not a.target or not a.rest:
            raise ValueError('web strip IN OUT --drop TAG [--drop TAG2]')
        with open(a.target, encoding='utf-8') as f:
            text = f.read()
        out = webmod.strip(text, tuple(a.drop or ('FULL',)))
        with open(a.rest[0], 'w', encoding='utf-8') as f:
            f.write(out)
        print('%s: %d -> %d lines (without %s)' % (a.rest[0], text.count('\n') + 1, out.count('\n') + 1, ', '.join(a.drop or ('FULL',))))
    elif a.what == 'longrun':
        from . import web as webmod
        if not a.target:
            raise ValueError('web longrun URL [--minutes M] [--interval S] [--sample S]')
        for row in webmod.longrun(a.target, a.minutes, a.interval, a.sample):
            print(webmod.format_longrun(row), flush=True)
    elif a.what == 'replay':
        from . import webreplay
        if not a.target:
            raise ValueError('web replay URL [--hz 50,60,120,144] [--frames N] [--route mask:frames,...] [--json]')
        hz = tuple(float(h) for h in a.hz.split(',')) if a.hz else webreplay.HZ_DEFAULT   # 1.23.0: any rate (59.94)
        res = webreplay.run(a.target, hz, a.frames, a.route, log=(lambda *x: None) if a.json else print)
        if a.json:
            print(json.dumps(res, indent=1))
        return 0 if res['equal'] else 1
    elif a.what == 'fidelity':                           # 1.23.0: the game's speed and the page's own drawing (module J)
        from . import webfidelity
        if not a.target:
            raise ValueError('web fidelity URL [--only pace|picture] [--schedules 30,59.94,vrr,...] [--seconds S] [--fps F] [--frames N] '
                             '[--every N] [--skip N] [--route mask:frames,...] [--out DIR] [--json]')
        res = webfidelity.run(a.target, a.only, a.schedules, 10.0 if a.seconds is None else a.seconds, a.fps, a.frames, a.every, a.route, a.out,
                              (open(a.init[1:]).read() if a.init and a.init.startswith('@') else a.init), a.seed,
                              'webkit' if a.browser == 'webkit' else 'chromium', log=(lambda *x: None) if a.json else print, skip=a.skip)
        if a.json:
            print(json.dumps(res, indent=1))
        return 0 if res['passed'] else 1
    elif a.what == 'smooth':
        from . import websmooth
        if a.samples:                                    # 1.0.78: samples made without a browser (wb-pagesim.js)
            res = {}
            for f in a.samples:
                with open(f) as fh:
                    res[f] = websmooth.judge_samples(json.load(fh), axis=a.axis, interp=False if a.no_interp else None, basis=a.basis)
                if not a.json:
                    print(websmooth.format_samples(f, res[f]))
            if a.json:
                print(json.dumps(res, indent=1))
            return 0 if all(r['passed'] for r in res.values()) else 1
        if not a.target:
            raise ValueError('web smooth URL [--seconds S] [--browser chromium|webkit|all] [--stalls N] [--stall-ms M] [--json]')
        browsers = websmooth.BROWSERS if a.browser == 'all' else (a.browser,)
        res = websmooth.run(a.target, 30.0 if a.seconds is None else a.seconds, browsers, a.stalls, a.stall_ms, log=(lambda *x: None) if a.json else print, gpu=a.gpu,
                            interp=False if a.no_interp else None, axis=a.axis, keys_move=a.keys_move, game_latency=a.game_latency,
                            headed=a.headed, channel=a.channel, init=(open(a.init[1:]).read() if a.init and a.init.startswith('@') else a.init), basis=a.basis)
        if a.json:
            print(json.dumps(res, indent=1))
        return 0 if all(r.get('passed') for r in res.values() if 'error' not in r) and any('error' not in r for r in res.values()) else 1
    elif a.what == 'serve':
        from . import web as webmod
        from .headless import config
        conf = config.load(a.conf) if os.path.exists(a.conf) else {}
        srv = webmod.serve(a.target or '.', a.port, conf, isolated=a.isolated)
        print('http://127.0.0.1:%d/  (%s; disks of %s at %s%s; Ctrl+C to stop)' % (a.port, a.target or '.', a.conf, ', '.join(sorted(srv.disks)) or 'none',
                                                                                  '; COOP/COEP' if a.isolated else ''), flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    elif a.what == 'demo':
        import functools
        import http.server
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web))
        from .web import Server
        srv = Server(('127.0.0.1', a.port), handler)
        print('http://127.0.0.1:%d/demo.html  (wb-obraz %s; Ctrl+C to stop)' % (a.port, _wb_version(web)), flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        from . import webtest
        if not a.target:
            raise ValueError('web test URL (a page with window.wbObrazTest; arek web demo serves one)')
        try:
            r = webtest.run(a.target, quick=a.quick)
        except ImportError as e:
            raise RuntimeError('web test needs playwright: pip install amiga-re-kit[web] && python -m playwright install chromium') from e
        for f in r['fails'][:30]:
            print('FAIL', f)
        print('%d checks, %d failures' % (r['checks'], len(r['fails'])))
        if r['fails']:
            raise RuntimeError('the page does not follow the display contract')


def _wb_version(web):
    import re
    m = re.search(r"VERSION = '([\d.]+)'", (web / 'wb-obraz.js').read_text())
    return m.group(1) if m else '?'


def cmd_selftest(a):
    from .headless import config, selftest
    conf = config.load(a.conf)
    if a.vahl:
        conf['VAHL'] = os.path.abspath(a.vahl)
    if a.what == 'bus':
        r = selftest.bus(conf, frames=min(a.frames, 120), timeout=a.timeout)
        print('%s: bus model against the bus log of %d frames: fixed DMA slots %d agree / %d disagree; '
              'blits %d, %d end on the same slot, blitter slots %d agree / %d disagree' % (
                  conf['VAHL'], r['frames'], r['fixed_ok'], r['fixed_bad'], r['blits'], r['exact'], r['slots_ok'], r['slots_bad']))
        if r['fixed_bad'] or r['slots_bad'] or r['exact'] != r['blits'] or not r['blits']:
            raise RuntimeError('the bus model and this emulator disagree (files in %s)' % r['dir'])
        return
    if a.what == 'audio':
        r = selftest.audio(conf, frames=min(a.frames, 120), timeout=a.timeout)
        print('%s: Paula model against the logs of %d frames (from frame %d of the window): audio DMA slots %d agree / %d disagree; samples %s' % (
            conf['VAHL'], r['frames'], r['from'] if 'from' in r else 0, r['agree'], r['disagree'],
            ', '.join('ch%d %d/%d exact %d' % (ch, v['model'], v['log'], v['exact']) for ch, v in sorted(r['samples'].items()))))
        q = r.get('irq')
        if q:
            print('interrupt requests: %d detected by the program, %d in the model, %d detections explained (at most %d CCK after the request)%s%s' % (
                q['detected'], q['model'], q['matched'], q['max_delay'],
                '; unexplained detections: %s' % q['unmatched'] if q['unmatched'] else '', '; requests not seen: %s' % q['orphans'] if q['orphans'] else ''))
        # a few detections lag more than the window at the program's own write bursts (line 100 of a setup frame)
        if r['disagree'] or not r['agree'] or (q and q['late'] + q['missing'] > max(2, q['detected'] // 200)):
            raise RuntimeError('the Paula model and this emulator disagree (files in %s)' % r['dir'])
        return
    if a.what == 'display':
        r = selftest.display(conf, timeout=a.timeout, c=a.c)
        print('%s: %s against the screenshot: %d of %d pixels differ' % (conf['VAHL'], 'arek_display.h (C)' if a.c else 'arek.display', r['pixels'], r['total']))
        if r['pixels']:
            raise RuntimeError('the display model and this emulator disagree (files in %s)' % r['dir'])
        return
    if a.what == 'mouse':
        r = selftest.mouse(conf, timeout=a.timeout)
        print('%s: mouse1 move dx=5 dy=-3 -> JOY0DAT %04x to %04x in %d frames: %s' % (conf['VAHL'], r['before'], r['after'], r['frames'], 'exact' if r['ok'] else 'WRONG (moved %s)' % (r['moved'],)))
        if not r['ok']:
            raise RuntimeError('RetroShell mouse1 move is not in this build (vamiga-mouse-899da5d.patch; files in %s)' % r['dir'])
        return
    r = selftest.inputs(conf, frames=a.frames, timeout=a.timeout, mouse=not a.no_mouse,
                        inputs_v=[int(x) for x in a.inputs_v.split(':')] if a.inputs_v else None)
    print('%s: inputs %d/%d frames exact%s; mouse %d/%d%s' % (conf['VAHL'], r['match'], r['frames'],
                                               '' if not r['mismatch'] else ', first wrong: %s' % (r['mismatch'][:3],),
                                               r['mouse_match'], r['frames'], '' if not r['mouse_mismatch'] else ', first wrong: %s' % (r['mouse_mismatch'][:3],)))
    if r['mismatch'] or r['mouse_mismatch'] or not r['frames']:
        raise RuntimeError('VAHL_INPUTS is not frame exact with this build (files in %s; --no-mouse for a build without vamiga-mouse-899da5d.patch)' % r['dir'])


def cmd_trace(a):
    from .headless import trace
    if a.what == 'run':
        from .headless import config
        if a.arm is None or a.end is None or not (a.brk or a.watch or a.buslog or a.reglog or a.audlog or a.shots):
            raise ValueError('trace run needs --arm, --end and --break/--watch (or only --buslog/--reglog/--audlog/--shots)')
        conf = config.load(a.conf)
        ranges = [trace.parse_range(r) for r in a.ranges]
        events = [(float(t), cmd) for t, cmd in a.at]
        n = trace.capture(conf, a.file, events, a.arm, a.end, a.brk, a.watch, ranges or None,
                          timeout=a.timeout, inputs=a.inputs, reglog=a.reglog, audlog=a.audlog,
                          skip=a.skip, from_frame=a.from_frame, buslog=a.buslog,
                          bus_frames=[int(x) for x in a.bus_frames.split(':')] if a.bus_frames else None,
                          reglog_regs=a.reglog_regs, shots=a.shots,
                          shot_frames=a.shot_frames or None, pokes=a.poke,
                          inputs_v=[int(x) for x in a.inputs_v.split(':')] if a.inputs_v else None,
                          capture_at=a.capture_at, capture_dir=a.capture_dir, capture_addr=a.capture_addr,
                          capture_regions=[(int(b, 0), int(n, 0)) for b, n in (r.split(':') for r in a.capture_region)],
                          at_frames=a.at_frames)
        if a.at_frames:
            for r in trace.at_frames_of(a.file):
                print('at %g s: frame %d (line %d, clock %d): %s' % (r['t'], r['frame'], r['v'], r['h'], '; '.join(r['commands'])))
        if a.capture_at is not None:
            print('%s: the state at the stop (cpu.json, creg.bin, RAM) - arek host state %s OUT' % (a.capture_dir, a.capture_dir))
        if a.shots:
            print('%d pictures: %s_<frame>.png' % (len(trace.shot_files(a.shots)), a.shots))
        print('%s: %d records' % (a.file, n))
        return
    if a.what == 'bus':
        log = trace.read_buslog(a.file)
        if a.json:
            print(json.dumps({'summary': trace.bus_summary(log), 'waits': log['waits'], 'blits': log['blits']}, indent=1))
            return
        if a.frame is not None:
            for (frame, v), owners in sorted(log['lines'].items()):
                if frame == a.frame:
                    print('%3d %s' % (v, trace.bus_line(owners)))
            return
        for frame, row in trace.bus_summary(log).items():
            slots = ', '.join('%s %d' % kv for kv in sorted(row['slots'].items(), key=lambda kv: -kv[1]))
            print('frame %d: %d lines; %s; CPU waited %d times, %d slots; %d blits'
                  % (frame, row['lines'], slots, row['cpu_waits'], row['cpu_wait_slots'], row['blits']))
        return
    if a.what == 'inputs-frame':                  # 1.0.46: where the original took line 0 of --inputs (for host_trace --inputs-first)
        f = trace.inputs_first_frame(a.file, [int(x) for x in a.inputs_v.split(':')] if a.inputs_v else (0, 99))
        if f is None:
            print('no breakpoint hit inside the input window: the original applied no input line', file=sys.stderr)
            return 1
        print(f)
        return
    if a.what == 'inputs-index':                  # 1.6.0 (ABTA G10): the lines the original took before a frame (host_trace --inputs-index)
        if a.frame is None:
            raise ValueError('trace inputs-index ORIG.vtr --frame F')
        print(trace.inputs_index(a.file, a.frame, [int(x) for x in a.inputs_v.split(':')] if a.inputs_v else (0, 99)))
        return
    if a.what == 'pack':
        if not a.other:
            raise ValueError('trace pack IN OUT')
        n, before, after = trace.pack(a.file, a.other)
        print('%s: %d records, %d -> %d bytes' % (a.other, n, before, after))
        return
    if a.what == 'compare':
        from . import parity
        if not a.other:
            raise ValueError('trace compare ORIGINAL REBUILD')
        ta, tb = list(trace.records(a.file)), list(trace.records(a.other))
        rng = [trace.parse_range(r)[:2] for r in a.ranges] or None
        ign = [trace.parse_range(r)[:2] for r in a.ignore]
        if a.best_shift:
            for s, eq, n in parity.best_shift(ta, tb, range(-a.best_shift, a.best_shift + 1), rng, ign):
                print('shift %+d: %d of %d pairs equal' % (s, eq, n))
            return
        r = parity.compare(ta, tb, rng, ign, a.shift, a.regs, a.limit)
        if a.json:
            print(json.dumps(r, indent=1, default=str))
        else:
            print(parity.format_compare(r))
        if a.fail and not r['complete']:           # 1.0.39: no pairs, a rebuild that ends early or nothing to compare fail too
            raise RuntimeError('the traces differ' if r['first'] else 'the comparison is not complete (see above)')
        return 0 if r['pairs'] and not r['empty'] else 1
    if a.what == 'targets':
        from .headless import tracetools
        if not a.other:
            raise ValueError('trace targets TRACE IMAGE --base B [--only SITE...] [--out OUT.json]')
        t = tracetools.indirect_targets(trace.records(a.file), rd(a.other), a.base, set(a.only) if a.only else None)
        print(tracetools.format_targets(t))
        if a.out:
            with open(a.out, 'w') as f:
                json.dump({'%x' % s: sorted('%x' % x for x in c) for s, c in t.items()}, f, indent=1)
        return
    if a.what == 'pcs':
        from .headless import tracetools
        if not a.other:
            raise ValueError('trace pcs ORIG.vtr HOST_PC.txt [--tick PC] [--from-frame F] [--image IMG --base B]')
        r = tracetools.pc_compare(trace.records(a.file), tracetools.read_pclog(a.other), a.tick, a.from_frame or 0, a.lines, drift_limit=a.limit)
        print(tracetools.format_pc_compare(r, rd(a.image) if a.image else None, a.base))
        return
    if a.what == 'filter':
        from .headless import tracetools
        if not a.other or not a.pc:
            raise ValueError('trace filter IN.vtr OUT.vtr --pc PC... [--skip N]')
        print('%s: %d records' % (a.other, tracetools.filter_pcs(a.file, a.other, set(a.pc), a.skip or 0)))
        return
    if a.what == 'pairdiff':
        from .headless import tracetools
        if not a.other:
            raise ValueError('trace pairdiff ORIG.vtr HOST.vtr [--from-frame F] [--ignore START:LEN] [--limit N]')
        ign = [trace.parse_range(r)[:2] for r in a.ignore]
        print(tracetools.format_pair_diff(tracetools.pair_diff(list(trace.records(a.file)), list(trace.records(a.other)), a.from_frame or 0, ign, a.limit)))
        return
    if a.what == 'regs':
        rows = [r for r in trace.read_reglog(a.file) if not a.reg or r['name'] in a.reg]
        if a.json:
            print(json.dumps(rows, indent=1))
        else:
            for r in rows:
                print('frame %6d  beam %3d,%3d  %-8s %04x  pc %06x%s' % (
                    r['frame'], r['v'], r['h'], r['name'], r['value'], r['pc'], '  (DMA)' if r['agnus'] else ''))
        return
    if a.what == 'audio':
        per = {}
        for frame, v, h, sample, ch in trace.read_audlog(a.file):
            c = per.setdefault(ch, [0, None, None])
            c[0] += 1
            c[1] = frame if c[1] is None else c[1]
            c[2] = frame
        for ch in sorted(per):
            n, f0, f1 = per[ch]
            print('channel %d: %d samples, frames %d-%d' % (ch, n, f0, f1))
        return
    fields = {}
    for f in a.field:
        name, spec = f.split('=', 1)
        addr, _, fmt = spec.partition(':')
        fields[name] = (A(addr), fmt or 'H')
    rows = trace.summary(a.file, fields)[::max(1, a.every)]
    print(json.dumps(rows, indent=1) if a.json else trace.format_summary(rows, list(fields)))


# ----------------------------------------------------------------- parser
def build_parser():
    p = argparse.ArgumentParser(prog='arek', description='Amiga reverse-engineering kit')
    from . import identity
    ident = identity()
    p.add_argument('--version', action='version', version='arek %s (decoder %s, recomp %s)' % (
        ident['version'], ident['decoder_sha256'][:12], ident['recomp_sha256'][:12]))
    sp = p.add_subparsers(dest='cmd', required=True)

    s = sp.add_parser('docs', help="the kit's documents (the canon, the method, the bus, the host): list, print one or its path")
    s.add_argument('name', nargs='?', help='a document (WB-PLYNULOST, METHOD, BUS, ...; case and .md optional); none: the list')
    s.add_argument('--path', action='store_true', help='print the file path instead of the text')
    s.set_defaults(fn=cmd_docs)

    s = sp.add_parser('adf', help='disk image: info, entropy map, regions, slicing; build = a bootable disk from one memory image')
    s.add_argument('what', choices=['info', 'map', 'regions', 'track', 'sector', 'ls', 'cat', 'extract', 'build'])
    s.add_argument('image')
    s.add_argument('--payload', help='build: the memory image the disk loads (one absolute binary)')
    s.add_argument('--load', help='build: the address the image belongs at (chip RAM, $400 or above)')
    s.add_argument('--entry', help='build: where to jump (default: the load address)')
    s.add_argument('--stack', help='build: a7 at the entry (default: the load address; the memory\'s end when it is below $1000)')
    s.add_argument('--memtop', default='0x80000', help='build: the end of the chip RAM the image must fit in (default $80000 = 512 KB)')
    s.add_argument('-n', type=int, default=0, help='track / sector number')
    s.add_argument('-o', '--out', default='out.bin', help='output file (cat) or directory (extract)')
    s.add_argument('-p', '--path', help='file path inside the AmigaDOS volume (cat)')
    s.add_argument('--lenient', action='store_true', help='report checksum / header problems instead of failing')
    s.set_defaults(fn=cmd_adf)

    s = sp.add_parser('scan', help='find packed blocks and packer signatures')
    s.add_argument('file')
    s.add_argument('--deep', action='store_true', help='also try Bytekiller format A (slow) and, 1.14.0, a Reflections run-length stream at every offset')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_scan)

    s = sp.add_parser('pp20', help='unpack a PowerPacker 2.0 file')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.set_defaults(fn=cmd_pp20)

    s = sp.add_parser('bytekiller', help='unpack a Bytekiller block (B: 8-byte header, BK: the classic 12-byte header, A: SWIV; auto = B or BK by checksum)')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.add_argument('--format', choices=['auto', 'b', 'bk', 'a', 'tail'], default='auto',
                   help='tail: the unpacked length and the first bit word are the LAST two longs of the block (a crunched executable: '
                        'give --offset and --end of the block; there is no checksum, the result says whether the stream was used up exactly)')
    s.add_argument('--offset', type=A, default=0)
    s.add_argument('--end', type=A, help='tail: the offset behind the block (default: the end of the file)')
    s.add_argument('--code', choices=['auto', 'b', 'c'], default='auto',
                   help='tail: the code table - b the classic Bytekiller one, c counted literal runs (1.0.44); auto = the one '
                        'that decodes the block and uses its bit stream up exactly (an error when none or both do)')
    s.set_defaults(fn=cmd_bytekiller)

    s = sp.add_parser('t2', help='unpack a Turrican II three-stage file')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.set_defaults(fn=cmd_t2)

    s = sp.add_parser('atn', help='unpack an Atomik (ATN!) block (an IMP! block too: the same format)')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.add_argument('--offset', type=A, default=0, help='block offset inside an image')
    s.set_defaults(fn=cmd_atn)

    s = sp.add_parser('imp', help='unpack an Imploder (IMP!) block - the ATN! format under another magic (1.3.0)')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.add_argument('--offset', type=A, default=0, help='block offset inside an image')
    s.set_defaults(fn=cmd_imp)

    s = sp.add_parser('rnc', help='unpack a Rob Northen Compression block (RNC method 1 / ProPack; CRCs verified)')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.add_argument('--offset', type=A, default=0, help='block offset inside an image')
    s.set_defaults(fn=cmd_rnc)

    s = sp.add_parser('refl', help='unpack a block of the Reflections packer (backwards LZ + run-length pass, no magic; 1.9.0), '
                                   'or a file that is its run-length stream alone (1.14.0; taken by itself when the LZ form does not fit)')
    s.add_argument('file')
    s.add_argument('-o', '--out', required=True)
    s.add_argument('--offset', type=A, default=0, help='block offset inside an image')
    s.add_argument('--rle', action='store_true', help='1.14.0: the run-length stream alone (do not try the LZ form)')
    s.set_defaults(fn=cmd_refl)

    s = sp.add_parser('hunk', help='HUNK executables: info, relocate+dump, or two streams (split)')
    s.add_argument('what', choices=['info', 'load', 'split'])
    s.add_argument('file')
    s.add_argument('--base', type=A, nargs='*', default=[0],
                   help='load: one base (contiguous) or one per hunk; split: SLOW_BASE CHIP_BASE')
    s.add_argument('--chip', help='split: the file with the records of the remaining hunks')
    s.add_argument('--n-slow', type=int, default=2, help='split: hunks whose records are in FILE')
    s.add_argument('-o', '--out', default='hunk')
    s.set_defaults(fn=cmd_hunk)

    s = sp.add_parser('dis', help='disassemble (linear range or flow walk)')
    s.add_argument('file')
    s.add_argument('--base', type=A, required=True)
    s.add_argument('--lo', type=A)
    s.add_argument('--hi', type=A)
    s.add_argument('--walk', type=A, help='entry address: list only reachable code')
    s.add_argument('--dcw', action='store_true', help='linear: write undecodable words as dc.w (reassemblable)')
    s.add_argument('--cycles', action='store_true', help='append the 68000 clock count of each instruction')
    s.add_argument('--limit', type=int)
    s.add_argument('--syms')
    s.add_argument('--inline', nargs='*', metavar='ROUTINE[,..]:until=HHHH|words=N|longs=N|string',
                   help='the routine reads data stored after its call and returns behind it (hex)')
    s.set_defaults(fn=cmd_dis)

    s = sp.add_parser('walk', help='call tree + frontiers from an entry')
    s.add_argument('file')
    s.add_argument('--base', type=A, required=True)
    s.add_argument('--start', type=A, required=True)
    s.add_argument('--lo', type=A)
    s.add_argument('--hi', type=A)
    s.add_argument('--inline', nargs='*', metavar='ROUTINE[,..]:until=HHHH|words=N|longs=N|string',
                   help='the routine reads data stored after its call and returns behind it (hex)')
    s.set_defaults(fn=cmd_walk)

    s = sp.add_parser('hwscan', help='which routines touch hardware vs pure RAM')
    s.add_argument('file')
    s.add_argument('--base', type=A, required=True)
    s.add_argument('--roots', type=A, nargs='+', required=True)
    s.add_argument('--lo', type=A)
    s.add_argument('--hi', type=A)
    s.add_argument('--abase', nargs='*', metavar='An=ADDR', help='known address-register bases at entry')
    s.add_argument('--per-frame', type=A, nargs='*', help='per-frame routines to tag')
    s.add_argument('--chip', type=A, default=0x200000, help='chip RAM size of the machine (default 2 MB); addresses between it and 2 MB count as other')
    s.add_argument('--json', action='store_true')
    s.add_argument('--inline', nargs='*', metavar='ROUTINE[,..]:until=HHHH|words=N|longs=N|string',
                   help='the routine reads data stored after its call and returns behind it (hex)')
    s.set_defaults(fn=cmd_hwscan)

    s = sp.add_parser('audit', help='profile-driven inventory + reachability (JSON)')
    s.add_argument('profile')
    s.add_argument('--root', default='.')
    s.set_defaults(fn=cmd_audit)

    s = sp.add_parser('xref', help='cross references from an objdump listing')
    s.add_argument('prog')
    s.add_argument('--syms')
    s.add_argument('--callers', type=A)
    s.add_argument('--callees', type=A, nargs=2, metavar=('LO', 'HI'), help='what the code in [LO,HI) calls or points at')
    s.add_argument('--range', type=A, nargs=2)
    s.add_argument('--top', type=int, default=40)
    s.set_defaults(fn=cmd_xref)

    s = sp.add_parser('difftest', help='the translation against Moira, the 68000 of vAmiga, opcode by opcode (needs its source), or a recorded corpus')
    s.add_argument('--moira', metavar='DIR', help='the vAmiga source or its Moira folder')
    s.add_argument('--corpus', metavar='FILE', help='replay a recorded file instead: a C compiler is enough')
    s.add_argument('--seed', type=int, default=1)
    s.add_argument('--states', type=int, default=3, help='valid states kept per opcode')
    s.add_argument('--kind', nargs='*', help='only these instruction kinds')
    s.add_argument('--jobs', type=int)
    s.add_argument('--work', help='a folder to work in (default: a new temporary one)')
    s.add_argument('--record', metavar='FILE', help='write a sample with the results of Moira')
    s.add_argument('--record-limit', type=int, default=4000)
    s.add_argument('--bus-patterns', metavar='FILE', help="measure every instruction's bus pattern on Moira and write the table (the kit's own: src/arek/m68k/buspat.json)")
    s.add_argument('--json', metavar='FILE')
    s.add_argument('-v', '--verbose', action='store_true')
    s.set_defaults(fn=cmd_difftest)
    s = sp.add_parser('recomp', help='68k -> C static recompilation',
                      description='--base/--lo/--hi/--auto take 0x or $ hex (or decimal, like every '
                                  'address option); --func and the flow specs (--jtab ... --inline) '
                                  'are hex, 0x optional. DISP in --stub is decimal.')
    s.add_argument('file')
    s.add_argument('--base', type=AH, required=True)
    s.add_argument('--func', nargs='*', metavar='START:END[:ENTRY]')
    s.add_argument('--auto', type=AH, nargs='*', metavar='ENTRY')
    s.add_argument('--auto-file', nargs='*', metavar='FILE', help='more --auto entries, one hex address per line (arek roots)')
    s.add_argument('--resume', action='store_true', help='for a game whose tasks switch stacks (rte or rts into another task): '
                   'every instruction is a target of call_addr, a jump onto another stack goes on through TASK_RUN')
    s.add_argument('--auto-soft', action='store_true', help='an --auto root that leads into data is dropped with a note '
                   'instead of refusing the translation (static roots from arek roots)')
    s.add_argument('--stub', nargs='*', metavar='An:DISP:NAME')
    s.add_argument('--lo', type=AH)
    s.add_argument('--hi', type=AH)
    s.add_argument('--jtab', nargs='*', metavar='SITE[,..]:TABLE:COUNT:STRIDE:bra|ptr[:AN|an]',
                   help='jsr/jmp (d8,An,Dn) into a table of bra.w slots or pointers; AN = the value of An at the jump, '
                        'an = An known only at run time (slot = (An - TABLE + Dn) / STRIDE)')
    s.add_argument('--indirect', nargs='*', metavar='SITE[:in]=T1,T2,LO-HI',
                   help='possible targets of jsr/jmp (An), or of a jmp abs the program rewrites; LO-HI = every instruction that '
                        'starts in the range; SITE:in (1.19.0, a jmp) = the targets are places inside the site\'s own routine - '
                        'one function with a switch of gotos (an interpreter\'s dispatch)')
    s.add_argument('--hook', nargs='*', action='extend', metavar='ADDR=NAME[:KIND]',
                   help='1.0.81: the project\'s C at the instruction at ADDR, kept by its address instead of a patch of the '
                        'generated text: KIND before (default) / after: void NAME(M68 *m) around it, instead: its body '
                        'replaced, skip: int NAME(M68 *m) before it skips it when nonzero; an address inside the translation '
                        'that is not an instruction\'s start fails the translation; repeatable')
    s.add_argument('--operand', nargs='*', action='extend', metavar='ADDR=EXPR',
                   help='1.0.81: the immediate or register source operand of the instruction at ADDR read as the C '
                        'expression EXPR (the project\'s variable or function), masked to the size; repeatable')
    s.add_argument('--flow-file', nargs='*', action='extend', metavar='FILE',
                   help='1.0.84: changes by address from a file, one a line: operand ADDR=EXPR, hook ADDR=NAME[:KIND], '
                        'declare TEXT (# comments); added to --operand / --hook / --declare')
    s.add_argument('--immediates', metavar='FILE',
                   help='1.0.84: write every translated instruction whose source operand is a constant as JSON '
                        '(addr, text, mn, size, imm, simm) - what arek edges shifts')
    s.add_argument('--declare', nargs='*', action='extend', metavar='TEXT',
                   help='1.0.81: C declarations put before the functions (what --operand EXPR uses); repeatable')
    s.add_argument('--live', nargs='*', action='extend', metavar='ADDR',
                   help='the instruction at ADDR has an immediate operand the program rewrites (move.w #n,... of a trainer): '
                        'it is read from RAM when the instruction runs; an instruction without an immediate: its absolute '
                        'address (lea $1234.w,a0; 1.11.0); repeatable')
    s.add_argument('--smc', nargs='*', action='extend', metavar='ADDR=WORDS[,WORDS]',
                   help='the instruction at ADDR is rewritten by the program (a trainer): its other contents as hex words from ADDR '
                        '(the opcode word will do); the translation holds each and takes the one in RAM when the place runs; repeatable')
    s.add_argument('--stop', nargs='*', metavar='ADDR', help='never translate (a branch into data)')
    s.add_argument('--exitat', nargs='*', metavar='ADDR', help='calling it ends the run (exit_point)')
    s.add_argument('--extern', nargs='*', action='extend', metavar='ADDR=NAME', help='replace a routine by C NAME(M68 *m); repeatable')
    s.add_argument('--ret', nargs='*', metavar='ADDR', help='translation returns here (a loop body as a function)')
    s.add_argument('--prefix', metavar='NAME:LO:HI', help='functions in [LO, HI) are f_NAME<addr> (overlay module)')
    s.add_argument('--lib', action='store_true', help='functions only, sharing the runtime of another translation')
    s.add_argument('--overlay', nargs='*', metavar='BASE:SIZE[:KEY][+ADDR:LEN]',
                   help='an area code is loaded into at run time: calls there go to the module whose first '
                        'KEY bytes (default 256) hash the same (overlay_call); +ADDR:LEN (1.12.0, up to 4): the '
                        'fingerprint goes on over LEN bytes (decimal) at ADDR - modules that begin alike')
    s.add_argument('--overlay-module', metavar='BASE[:KEY][+ADDR:LEN]',
                   help='this translation (--lib --prefix) is an overlay module; registers under its fingerprint '
                        '(its area\'s windows are taken from --overlay; +ADDR:LEN here only without it)')
    s.add_argument('--dynamic', nargs='*', metavar='SITE',
                   help='jsr/jmp (An) resolved at run time by address over all entries (call_addr)')
    s.add_argument('--stub-impl', metavar='FILE|notes', help='C bodies of the stubs, or "notes" for empty ones')
    s.add_argument('--timing', action='store_true', help='count 68000 clocks per instruction (TICK / CYCLES)')
    s.add_argument('--profile', action='store_true', help='per routine: calls, clocks, written bytes and pages '
                   '(prof_dump; the driver writes $AREK_PROFILE)')
    s.add_argument('--inline', nargs='*', metavar='ROUTINE[,..]:until=HHHH|words=N|longs=N|string',
                   help='the routine reads data stored after its call and returns behind it (hex)')
    s.add_argument('--main', action='store_true', help='append the verification driver main()')
    s.add_argument('--refusals', metavar='FILE', help='on a refusal write every frontier here as JSON '
                   '(routine, site, kind, insn, operand, target, why); removed when the run succeeds')
    s.add_argument('--cover', action='store_true', help='one bit per translated instruction, set when it runs '
                   '(cov_dump / $AREK_COVER); also writes OUT.cover.json for arek cover')
    s.add_argument('--cover-in-tick', action='store_true', help='with --timing: the coverage mark rides in TICK, '
                   'the instruction bodies stay as without --cover')
    s.add_argument('--bus-table', action='store_true', help='the bus table (words, extra accesses, flags per translated instruction, in segments) for the bus model '
                   '(bus/arek_bus_glue.h, build with -DTICK_HOOK -DBUS_HOOK)')
    s.add_argument('--oob', choices=['stop', 'zero', 'bus'], default='stop',
                   help="an access outside the modelled RAM: stop (exit 3), zero (reads 0, writes dropped, 'oob N' reported) "
                        "or bus (1.5.0: as zero, a read gives the word last on the bus - the floating bus, docs/HOST.md)")
    s.add_argument('--memsz', type=AH, help='chip RAM bytes from 0 (default 0x80000)')
    s.add_argument('--slow', metavar='BASE:SIZE', help='slow RAM, hex, e.g. c00000:80000; the driver '
                   'takes SLOW.bin SLOWOUT.bin as arguments 5 and 6')
    s.add_argument('--stats', action='store_true')
    s.add_argument('-o', '--out', required=True)
    s.set_defaults(fn=cmd_recomp)

    s = sp.add_parser('copper', help='disassemble a copper list')
    s.add_argument('file')
    s.add_argument('--base', type=A, default=0)
    s.add_argument('--limit', type=int, default=4096)
    s.set_defaults(fn=cmd_copper)

    s = sp.add_parser('shot', help='screenshot(s) from the headless emulator')
    s.add_argument('prefix')
    s.add_argument('times', nargs='+', type=int)
    s.add_argument('--at', nargs=2, action='append', metavar=('T', 'CMD'))
    s.add_argument('--adf', default='1', help='which disk: a number N = ADFN of local.conf (default 1), or a path to an image (1.0.6)')
    s.add_argument('--conf', default='local.conf')
    s.add_argument('--timeout', type=int, default=600, help='seconds of wall time before giving up')
    s.set_defaults(fn=cmd_shot)

    s = sp.add_parser('bpstate', help='capture CPU + RAM at a breakpoint')
    s.add_argument('--address', type=A, required=True)
    s.add_argument('--pass', dest='npass', type=int, default=0)
    s.add_argument('--set-at', type=int, default=0)
    s.add_argument('--end', type=int, required=True)
    s.add_argument('--at', nargs=2, action='append', metavar=('T', 'CMD'))
    s.add_argument('--ram-len', type=A, default=524288)
    s.add_argument('--region', action='append', metavar='BASE:LENGTH')
    s.add_argument('--adf', default='1', help='which disk: a number N = ADFN of local.conf (default 1), or a path to an image (1.0.6)')
    s.add_argument('--conf', default='local.conf')
    s.add_argument('--timeout', type=int, default=900, help='seconds of wall time before giving up')
    s.add_argument('--screenshot', action='store_true', help='also the picture at the stop (stable.raw/png)')
    s.add_argument('--out', required=True)
    s.set_defaults(fn=cmd_bpstate)

    s = sp.add_parser('diff', help='compare two captures')
    s.add_argument('a')
    s.add_argument('b')
    s.add_argument('--range', type=A, nargs=2)
    s.set_defaults(fn=cmd_diff)

    s = sp.add_parser('trace', help='continuous trace of the original (patched VAHeadless)')
    s.add_argument('what', choices=['run', 'show', 'regs', 'audio', 'compare', 'pack', 'bus', 'targets', 'pcs', 'filter', 'pairdiff', 'inputs-frame',
                                    'inputs-index'])
    s.add_argument('file', help='trace file (written by run, read by show); regs: a reglog, audio: an audlog')
    s.add_argument('other', nargs='?', help='compare/pairdiff: the rebuild trace; pack/filter: the output file; targets: the code image; pcs: the host\'s --pclog file')
    s.add_argument('--base', type=A, default=0, help='targets/pcs: address of the image')
    s.add_argument('--only', type=A, nargs='*', help='targets: only these sites')
    s.add_argument('--out', help='targets: write {site: [targets]} here as JSON')
    s.add_argument('--tick', type=A, help='pcs: start both sides at the first pass of this pc')
    s.add_argument('--image', help='pcs: the code image, to show the instruction before each drift')
    s.add_argument('--lines', type=int, default=313, help='pcs: lines per frame (313)')
    s.add_argument('--pc', type=A, nargs='*', help='filter: the pcs to keep')
    s.add_argument('--ignore', nargs='*', default=[], metavar='START:LEN', help='compare: hex spans to skip')
    s.add_argument('--shift', type=int, default=0, help='compare: record k against record k+SHIFT of the rebuild')
    s.add_argument('--best-shift', type=int, metavar='N', help='compare: try shifts -N..N, report equal pairs')
    s.add_argument('--regs', action='store_true', help='compare: also D0-D7, A0-A7, SR')
    s.add_argument('--limit', type=int, default=20)
    s.add_argument('--fail', action='store_true', help='compare: exit 1 when the traces differ')
    s.add_argument('--arm', type=float, help='second at which breakpoints/watchpoints are set')
    s.add_argument('--end', type=float, help='second at which the run stops')
    s.add_argument('--break', dest='brk', type=A, nargs='*', default=[])
    s.add_argument('--watch', type=A, nargs='*', default=[])
    s.add_argument('--range', dest='ranges', nargs='*', default=[], metavar='START:LEN[h]',
                   help='hex; LENh = only an FNV-1a 64 hash of the range; without it VTR1 = chip RAM. '
                        'compare: only these spans')
    s.add_argument('--inputs', help='run: input per frame (lines of R L U D F S, B / C mouse buttons, m<dx>:<dy> mouse steps), applied at the first '
                   'breakpoint hit of each frame in the VBL - frame exact')
    s.add_argument('--reglog', help='run: write DMACON/INTENA/INTREQ/ADKCON/AUDx writes here')
    s.add_argument('--audlog', help='run: write every Paula output sample here')
    s.add_argument('--skip', type=int, help='run: no records for the first N hits')
    s.add_argument('--from-frame', type=int, help='run: no records before this frame')
    s.add_argument('--reg', nargs='*', help='regs: only these registers, e.g. DMACON AUD0VOL')
    s.add_argument('--at-frames', action='store_true', help='run: the frame every --at second\'s commands ran in, printed and '
                   'written to FILE.at.json (a rebuild applies the same events - a disk change - in those frames)')
    s.add_argument('--buslog', help='run: chip bus use per line, CPU waits and blits here (buslog patch)')
    s.add_argument('--bus-frames', metavar='FIRST:LAST', help='run: frames the bus log covers (default all)')
    s.add_argument('--frame', type=int, help='bus: the slot map of this frame, one line per raster line; inputs-index: the state\'s frame')
    s.add_argument('--reglog-regs', metavar='SPEC', help='run: registers --reglog records, hex, e.g. 0e0-0f6,08e,090,180-1be')
    s.add_argument('--shots', metavar='PREFIX', help='run: the picture of every frame in --shot-frames (PREFIX_<frame>.png)')
    s.add_argument('--shot-frames', metavar='FIRST:LAST[:STEP][,N,...]', help='run: frames --shots covers; 1.0.36: several windows or single '
                   'frames, e.g. 100:104,900,1500:1502 (needs vamiga-frames-899da5d.patch); 1.1.0: 1000:5000:50 every 50th frame')
    s.add_argument('--capture-at', type=int, metavar='FRAME', help='run (1.0.55): stop at the first breakpoint hit in this frame or later and '
                   'dump the machine into --capture-dir as arek bpstate does - a state and a trace of ONE run (its inputs, its frame numbers); '
                   'needs a build with vamiga-stop-899da5d.patch')
    s.add_argument('--capture-dir', metavar='DIR', help='run: the new folder for --capture-at (cpu.json, creg.bin, the RAM)')
    s.add_argument('--capture-addr', type=lambda x: int(x, 0), metavar='ADDR', help='run: stop only at this breakpoint (default: the first hit of any)')
    s.add_argument('--capture-region', action='append', default=[], metavar='BASE:LEN', help='run: one more RAM region for the capture (e.g. 0xc00000:0x80000)')
    s.add_argument('--inputs-v', metavar='LO:HI', help='run: the lines whose first breakpoint hit in a frame takes its --inputs line '
                   '(default 0:99, the VBL); a game without a VBL handler gives its own, e.g. 290:312 (1.0.36, vamiga-frames-899da5d.patch)')
    s.add_argument('--poke', nargs='*', metavar='F<frame>|PC:ADDR=HEX|@FILE',
                   help='run: write into the machine when frame F begins (decimal) or at the first breakpoint hit '
                        'at PC (hex, give it with --break), then go on; e.g. F8600:c00ffc=0002, c01b06:c00faa=@world.bin')
    s.add_argument('--at', nargs=2, action='append', default=[], metavar=('T', 'CMD'), help='input event')
    s.add_argument('--field', nargs='*', default=[], metavar='NAME=ADDR:FMT', help='show: value to read, e.g. px=0xc0599e:h')
    s.add_argument('--every', type=int, default=1)
    s.add_argument('--json', action='store_true')
    s.add_argument('--conf', default='local.conf')
    s.add_argument('--timeout', type=int, default=1200, help='run: seconds of wall time before giving up')
    s.set_defaults(fn=cmd_trace)

    s = sp.add_parser('render', help='the frame chip RAM shows (Copper, bitplanes, sprites) as PNG, vs a screenshot')
    s.add_argument('capture', nargs='?', help='a bpstate folder (cpu.json chips, RAM, stable.raw)')
    s.add_argument('--ram', help='chip RAM dump instead of the capture folder')
    s.add_argument('--cop', type=A, help='Copper list (default: COP1LC from cpu.json)')
    s.add_argument('--png', help='output (default: CAPTURE/render.png)')
    s.add_argument('--compare', help='RGB24 716x285 screenshot (default: CAPTURE/stable.raw)')
    s.add_argument('--plain', action='store_true', help='colours as nibble x 17 instead of the vAmiga monitor')
    s.add_argument('--fail', action='store_true', help='exit 1 when the render differs from the screenshot')
    s.set_defaults(fn=cmd_render)

    s = sp.add_parser('bus', help='the bus model per DMA slot (C sources for a rebuild); diff: a host\'s slot maps against a bus log')
    s.add_argument('what', choices=['copy', 'diff'])
    s.add_argument('target', help='copy: destination folder; diff: the bus log (VAHL_BUSLOG)')
    s.add_argument('own', nargs='?', help='diff: the maps a host wrote with --own')
    s.add_argument('--frame0', type=int, help='diff: the frame number of the host\'s first map')
    s.add_argument('--lines', type=int, default=313, help='diff: lines per frame (313)')
    s.set_defaults(fn=cmd_bus)
    s = sp.add_parser('verify', help='translated routines against the original call by call (docs/HOST.md)')
    s.add_argument('what', choices=['calls'])
    s.add_argument('trace', help='a trace with breakpoints on jsr abs.l sites and the addresses after them')
    s.add_argument('driver', help='the recomp --main driver of the translation')
    s.add_argument('image', help='the code image the trace was taken on')
    s.add_argument('--base', type=A, default=0, help='address of the image')
    s.add_argument('--vbl', type=A, help='the interrupt handler: pairs it fell into are left out')
    s.add_argument('--max', type=int, default=3, help='calls per routine (3)')
    s.add_argument('--json', help='write the results here')
    s.set_defaults(fn=cmd_verify)
    s = sp.add_parser('roots', help='static roots for a whole-game translation: bra.w slot tables, pointer tables, lea/pea table bases, move.l #code, offset tables the code adds to a base (docs/METHOD.md)')
    s.add_argument('file')
    s.add_argument('--base', type=AH, required=True)
    s.add_argument('--lo', type=AH, help='code range start (default: the image)')
    s.add_argument('--hi', type=AH, help='code range end')
    s.add_argument('--min-slots', type=int, default=4, help='bra.w slots in a row that make a table (4)')
    s.add_argument('--min-run', type=int, default=1, help='code pointers in a row that count (1: single pointers too)')
    s.add_argument('--min-ofs', type=int, default=4, help='offsets in a row that make an offset table (4)')
    s.add_argument('--min-table', type=int, default=3, help='1.0.99: a root inside a run of at least this many bra.w slots brings the whole run (3; 0 = off)')
    s.add_argument('--kinds', nargs='*', choices=['slots', 'ptr', 'lea', 'imm', 'ofs'], help='which kinds (default all)')
    s.add_argument('--json', help='write {address: [kinds]} here')
    s.set_defaults(fn=cmd_roots)
    s = sp.add_parser('host', help='the host of a translation (C sources: time, interrupts, CIAs, Paula, picture) and its state')
    s.add_argument('what', choices=['copy', 'state', 'pack', 'boot', 'engine'])
    s.add_argument('target', help='copy: destination folder; state: a bpstate capture folder; pack: the state folder; '
                   'boot: the state (or capture) at the main program\'s entry; engine: the output folder')
    s.add_argument('out', nargs='?', help='state: the state folder to write; pack: the file to write; boot: the folder for state/ and arek_boot.h')
    s.add_argument('--reads', nargs='+', help='boot: AREK_FIRSTREAD logs of runs from that state (a translation built with -DAREK_FIRSTREAD); their union')
    s.add_argument('--disk', action='append', help='boot: a disk image in drive order (repeatable)')
    s.add_argument('--min-copy', type=int, default=16, help='boot: the shortest stretch taken from a disk (bytes)')
    s.add_argument('--slow-base', default='c00000', help='boot: where slow RAM starts (hex)')
    s.add_argument('--json', action='store_true', help='boot: the plan as JSON')
    s.add_argument('--trace', help='state: a trace armed at the same stop (its record 0 gives SR when cpu.json has none)')
    s.add_argument('--inputs-pc', type=A, nargs='+', help='state (1.6.1): count the input lines the original had taken (@input) by '
                   'these breakpoints only - the run the host is compared with, when it has no breakpoint at the capture address')
    s.add_argument('--game', help='engine: the translation (arek recomp --timing --bus-table, no --main)')
    s.add_argument('--l3', help='engine: the translated level-3 handler (HOST_L3)')
    s.add_argument('--entry', help='engine: the translated routine the run starts in (HOST_ENTRY)')
    s.add_argument('--native', action='store_true', help='engine: build with the C compiler (the check line) instead of Emscripten')
    s.add_argument('--lib', action='store_true', help='engine: a static library for an app (OUT/libarek_engine.a + arek_engine.h; the game in its own thread, no main)')
    s.add_argument('--target', dest='target_triple', help='engine --lib: the clang target, e.g. arm64-apple-ios17.0, arm64-apple-ios17.0-simulator (default: this machine)')
    s.add_argument('--dynamic', action='store_true', help='engine: go on at the popped return address when the entry returns (ENGINE_DYNAMIC)')
    s.add_argument('--thread', action='store_true', help='engine: the game in its own thread over shared memory (pthreads, no ASYNCIFY; the page needs COOP/COEP)')
    s.add_argument('--ovl', help='engine: the overlay modules file (OVL_SRC)')
    s.add_argument('--src', help='engine: the project file with its extern routines and hooks (ENGINE_SRC)')
    s.add_argument('--include', action='append', help='engine: an include folder (repeatable)')
    s.add_argument('--define', action='append', help='engine: a NAME=VALUE for the compiler (repeatable)')
    s.add_argument('--save-pc', action='append', metavar='ADDR',
                   help='engine: a save point of engine_save / engine_load (hex; repeatable or with commas) - the entry of a translated '
                        'routine the game\'s main context passes, e.g. the head of its main loop (clang; --thread, --native or --lib)')
    s.add_argument('--cc', help='engine: the compiler (emcc / cc)')
    s.add_argument('--export', default='ArekEngine', help='engine: the module factory name (EXPORT_NAME)')
    s.add_argument('--extra', action='append', help='engine: an extra compiler argument (repeatable)')
    s.add_argument('--run', action='store_true', help='engine: run the command')
    s.set_defaults(fn=cmd_host)
    s = sp.add_parser('cover', help='coverage of a translation run (recomp --cover): what never ran')
    s.add_argument('file', nargs='+', help='dumps the runtime wrote (AREK_COVER or cov_dump; several = their union) '
                   'and OUT.cover.json written by recomp --cover')
    s.add_argument('--sidecar', help='OUT.cover.json when it does not end in .json')
    s.add_argument('--top', type=int, default=20, help='least covered routines to list (0 = all)')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_cover)
    s = sp.add_parser('discover', help='run a translation built with -DAREK_DISCOVER through the game\'s scenarios until every one '
                      'runs clean: each unknown routine or overlay module goes where the project\'s build reads it (arek.discover)')
    s.add_argument('config', help='DISCOVER.json (build, run, roots, modules, code, areas, scenarios)')
    s.add_argument('--scenario', nargs='*', help='only these scenarios')
    s.add_argument('--rounds', type=int, help='runs per scenario (default the config\'s, 40)')
    s.add_argument('--no-build', action='store_true', help='do not build before the first run')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_discover)
    s = sp.add_parser('edges', help='1.0.84: which constants decide where the game\'s screen ends - every constant of the code in a '
                      'range shifted in turn in one build (knobs), the scenario run per candidate, the outcome and metrics against '
                      'the baseline (arek.edges)')
    s.add_argument('config', help='EDGES.json (build, run, flow, immediates, values, mn, exclude, shift, outcome, metrics, scenario)')
    s.add_argument('--shift', type=int, help='added to every candidate in its run (default the config\'s, 64)')
    s.add_argument('--only', nargs='*', metavar='ADDR', help='only these candidates (hex)')
    s.add_argument('--list', action='store_true', help='only build once and list the candidates')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_edges)
    s = sp.add_parser('fuzz', help='random joystick input (R L U D F S per frame) for the emulator and a rebuild alike')
    s.add_argument('--seed', type=int, required=True)
    s.add_argument('--frames', type=int, required=True)
    s.add_argument('--hold', default='3:22', help='frames a press lasts, min:max (default 3:22)')
    s.add_argument('--start', type=int, default=0, help='frames of nothing at the start')
    s.add_argument('--rest', type=float, default=0.25, help='share of spans with nothing held')
    s.add_argument('--keys', default='RLUDFS', help='keys allowed')
    s.add_argument('--out', help='write the file (default: print)')
    s.set_defaults(fn=cmd_fuzz)
    s = sp.add_parser('scene', help="the structure of a game's picture from one run of its host: layers, objects, colours, camera cells (docs/SCENE-ANALYSE.md)")
    s.add_argument('what', choices=['analyse'])
    s.add_argument('prefix', help='the display log PREFIX (PREFIX.dl + PREFIX.px) of host_trace ... --displog PREFIX')
    s.add_argument('--trace', help='the trace of the same run with the whole RAM per frame (host_trace OUT.vtr ... --range 0:80000[,c00000:80000]); '
                   'default PREFIX.vtr when it exists')
    s.add_argument('--no-memory', action='store_true', help='do not look for memory cells')
    s.add_argument('--json', action='store_true', help='the report as JSON')
    s.add_argument('--out', help='write the report here instead of printing it')
    s.add_argument('--adapter', help="also write a draft of the page's scene adapter here (JavaScript: window, camera cells, layers)")
    s.add_argument('--quiet', action='store_true', help='no progress lines on stderr')
    s.set_defaults(fn=cmd_scene)
    s = sp.add_parser('parity', help='a suite of scenarios against the original: state, picture, sound per tick')
    s.add_argument('suite', help='SUITE.json (see arek.parity.suite)')
    s.add_argument('--base', default='.', help='paths in the suite are relative to this folder')
    s.add_argument('--no-run', action='store_true', help="do not run a scenario's make command for a missing original trace")
    s.add_argument('--fail', action='store_true', help='exit 1 unless every scenario is complete and equal (without it: exit 1 only when a scenario has a PROBLEM - a side missing, nothing compared, a rebuild that ends early)')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_parity)
    s = sp.add_parser('shots', help='the pictures of two runs (PREFIX_<frame>.raw, RGB24) paired by frame, with a screen-shake alignment')
    s.add_argument('orig', help='the original\'s prefix (arek trace run --shots)')
    s.add_argument('rebuild', help='the rebuild\'s prefix (host_trace --shots)')
    s.add_argument('--align', type=int, default=0, help='try shifts up to N pixels per pair and take the best (a shake)')
    s.add_argument('--tolerance', type=int, default=0, help='a channel difference up to this is equal')
    s.add_argument('--shift', type=int, default=0, help='rebuild frame = original frame + N')
    s.add_argument('--all', action='store_true', help='list every pair, not only the differing ones')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_shots)
    s = sp.add_parser('profile', help='routine profile of a translation run (recomp --profile): what to rewrite first')
    s.add_argument('file', help='the profile the runtime wrote (AREK_PROFILE or prof_dump)')
    s.add_argument('--by', choices=['clocks', 'calls', 'bytes'], default='clocks')
    s.add_argument('--top', type=int, default=20)
    s.add_argument('--frame', type=int, help='one frame of a per-frame dump')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_profile)

    s = sp.add_parser('web', help='display contract: reference wb-obraz.js, demo page, Chromium tests (WB-OBRAZ-CRT.md)')
    s.add_argument('what', choices=['copy', 'demo', 'test', 'seal', 'check', 'payload', 'serve', 'strip', 'longrun', 'smooth', 'replay', 'fidelity'])
    s.add_argument('target', nargs='?', help='copy: destination folder (writes wb-obraz.js, wb-seal.js, wb-nastaveni.js, '
                   'wb-zvuk.js, wb-atn.js, wb-bytekiller.js, wb-content.js, wb-touch.js, wb-takt.js, wb-zvuk-out.js, wb-zvuk-worklet.js, wb-scene.js, wb-scenerec.js, wb-kresba.js, wb-pad.js, wb-pagesim.js, wb-datadisk.js, wb-mixer.js); serve: the bundle folder (default .); demo: nothing - it serves the package\'s demo.html on http://127.0.0.1:PORT/demo.html '
                   '(the file itself is arek/web/demo.html in the installed package); test: URL of a page with window.wbObrazTest; '
                   'seal: the first file; check: a presentation bundle folder; strip: the source file; longrun / smooth / replay / fidelity: the URL of a page with globalThis.WBLONGRUN')
    s.add_argument('rest', nargs='*', help='seal: more files; strip: the output file')
    s.add_argument('--drop', action='append', metavar='TAG', help='strip: a variant to cut out (lines //@TAG or <!--@TAG-->, blocks //@TAG{ ... //@}TAG or '
                   '<!--@TAG{--> ... <!--@}TAG-->); repeat for every variant to drop, in one pass (the markers vanish); default FULL')
    s.add_argument('--isolated', action='store_true', help='serve: send the COOP / COEP headers (cross-origin isolation)')
    s.add_argument('--minutes', type=float, default=3.0, help='longrun: how long to play (default 3)')
    s.add_argument('--interval', type=float, default=30.0, help='longrun: seconds between samples (default 30)')
    s.add_argument('--sample', type=float, default=3.0, help='longrun: seconds of frames per sample (default 3)')
    s.add_argument('--seconds', type=float, help='smooth: seconds of scrolling to sample (default 30); fidelity: seconds of every schedule (default 10)')
    s.add_argument('--browser', choices=['chromium', 'webkit', 'all'], default='all', help='smooth: which browsers (default all installed)')
    s.add_argument('--stalls', type=int, default=10, help='smooth: artificial stalls of the main thread (default 10)')
    s.add_argument('--stall-ms', type=int, default=150, help='smooth: length of a stall (default 150 ms)')
    s.add_argument('--gpu', action='store_true', help='smooth: Chromium on the GPU (macOS: ANGLE on Metal) instead of headless SwiftShader')
    s.add_argument('--headed', action='store_true', help='smooth: a window, not headless (with --channel chrome: the real Chrome; not throttled behind other windows)')
    s.add_argument('--channel', help='smooth: an installed browser for Chromium, e.g. chrome')
    s.add_argument('--init', help='smooth / fidelity: a script run in the page before its own (JS text, or @FILE) - e.g. a click on the page\'s mode button')
    s.add_argument('--hz', help='replay: the display rates to replay at, any numbers (default 50,60,120,144)')
    s.add_argument('--frames', type=int, default=300, help='replay: game frames to compute at every rate; fidelity: game frames whose pictures are compared (default 300)')
    s.add_argument('--route', help='replay / fidelity: inputs by game frame as mask:frames pairs, e.g. 1:120,2:60,0:120 (the page\'s key bits)')
    s.add_argument('--only', choices=['pace', 'picture'], help='fidelity: one part only - pace (the game\'s speed) or picture (the page\'s own drawing against the Original)')
    s.add_argument('--schedules', help='fidelity: the display schedules of the pace - rates in Hz and vrr, hitch, switch, real '
                   '(default 30,50,59.94,60,75,100,120,144,165,240,vrr,hitch,switch,real)')
    s.add_argument('--fps', type=float, help='fidelity: the game\'s own rate (default: the page\'s WBLONGRUN.fps, else 50)')
    s.add_argument('--every', type=int, default=1, help='fidelity: compare the pictures of every N-th game frame (default 1)')
    s.add_argument('--seed', type=int, default=1, help='fidelity: the seed of the schedules vrr and hitch (default 1)')
    s.add_argument('--skip', type=int, default=0, metavar='N', help='fidelity: game frames played before every measure - past a title or a loading (default 0)')
    s.add_argument('--axis', choices=['x', 'y'], help='smooth: the camera axis that is judged (default: the page\'s WBLONGRUN.axis, else x)')
    s.add_argument('--basis', choices=['marks', 'frames'], help="smooth: how a step is brought to one display frame - marks: by the browser's "
                   "requestAnimationFrame marks, frames: by the count of display frames (default: the one on which the camera is more even, both reported)")
    s.add_argument('--keys-move', choices=['camera', 'player'], help='smooth: what the keys move - player: key latency judged on player() '
                   '(default: the page\'s WBLONGRUN.keysMove, else camera)')
    s.add_argument('--game-latency', type=float, metavar='MS', help="smooth: the original's own key -> screen delay (the median over its "
                   "phases, measured in the engine); the limit applies to what the page adds (default: the page's WBLONGRUN.gameLatency)")
    s.add_argument('--no-interp', action='store_true', help="smooth: the page draws the game's frames without interpolation (an original "
                   "mode): the camera's and the objects' jitter and the missing passes are reported, not judged (else WBLONGRUN.interp())")
    s.add_argument('--samples', action='append', metavar='FILE.json', help='smooth: judge samples made without a browser (wb-pagesim.js run() '
                   'written as JSON, or a list [[ts, cam, objs, missing, ahead], ...]) with the browser\'s measure, no URL; repeat for more files')
    s.add_argument('--json', action='store_true', help='smooth: the metrics as JSON')
    s.add_argument('--set', action='append', metavar='DISK.adf[,DISK2.adf]',
                   help='seal: a disk set that opens the files (repeat for other versions)')
    s.add_argument('--out', help='seal: output folder (seal.json + FILE.sealed); fidelity: a folder for the worst frame as pictures')
    s.add_argument('--root', help='seal: paths in seal.json are relative to this folder (default .)')
    s.add_argument('--label', action='append', metavar='TEXT', help='seal: a name for each --set, in order')
    s.add_argument('--payload', action='append', metavar='FILE',
                   help="seal: the game's content as the page's loader builds it (unpacked files in a fixed order); "
                        'every disk version that yields the same bytes opens the files (repeat for other contents)')
    s.add_argument('--payload-label', action='append', metavar='TEXT', help='seal: a name for each --payload, in order')
    s.add_argument('--gzip', action='store_true', help='seal: gzip the files before sealing (wb-seal.js inflates)')
    s.add_argument('--port', type=int, default=8920, help='demo: port of the local server (Ctrl+C stops it)')
    s.add_argument('--quick', action='store_true', help='test: fewer combinations')
    s.add_argument('--force', action='store_true', help='copy: overwrite a file under a kit name that is not from the kit, or a kit file edited since it was copied')
    s.add_argument('--check', action='store_true', help='copy: write nothing - say per file whether the folder holds this kit\'s (current), an older kit\'s (stale), an edited one (modified) or the page\'s own; exit 1 unless all are current or own')
    s.add_argument('--atn', nargs='*', metavar='DISK:OFFSET', help='payload: ATN! blocks in order (DISK = path or a local.conf key, e.g. ADF1:0x57800)')
    s.add_argument('--content', help='payload: write content.json (sizes and hashes, no game data) here for wb-content.js')
    s.add_argument('--conf', default='local.conf', help='payload/serve: the local.conf with the disks')
    s.set_defaults(fn=cmd_web)

    s = sp.add_parser('selftest', help='check a VAHeadless build on a synthetic disk: inputs frame by frame, display model, bus model, Paula model')
    s.add_argument('what', choices=['inputs', 'display', 'bus', 'audio', 'mouse'])
    s.add_argument('--c', action='store_true', help='display: the C renderer (arek_display.h) instead of arek.display')
    s.add_argument('--no-mouse', action='store_true', help='inputs: skip the mouse tokens (a build without vamiga-mouse-899da5d.patch)')
    s.add_argument('--inputs-v', metavar='LO:HI', help='inputs: the input line window of the run (1.0.36): 0:312 must match, 200:312 must not (the test\'s handler runs in the VBL)')
    s.add_argument('--conf', default='local.conf', help='needs ROM (and VAHL unless --vahl)')
    s.add_argument('--vahl', help='the binary to test instead of VAHL from the conf')
    s.add_argument('--frames', type=int, default=240)
    s.add_argument('--timeout', type=int, default=300)
    s.set_defaults(fn=cmd_selftest)

    s = sp.add_parser('kb', help='the private knowledge base of the rebuilds: search by the symptom, get a record, propose one, check it')
    s.add_argument('what', choices=['search', 'get', 'add', 'check', 'promote', 'stats'])
    s.add_argument('target', nargs='?', help='search: the query (the words of the log you see); get: the id; add: the file; promote: inbox/<source>/<id>.md')
    s.add_argument('rest', nargs='*', help='search: more query words')
    s.add_argument('--kb', help='the base folder (default $AREK_KB)')
    s.add_argument('--game', help='search: only records of this game (or engine)')
    s.add_argument('--kind', choices=['symptom', 'fact', 'procedure', 'game'])
    s.add_argument('--status', choices=['open', 'fixed', 'verified', 'hypothesis', 'superseded'])
    s.add_argument('--limit', type=int, default=8)
    s.add_argument('--inbox', action='store_true', help='search / get / stats: include the proposals not yet reviewed')
    s.add_argument('--source', help='add: the slug of the game or session proposing it')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_kb)

    s = sp.add_parser('init', help='create a project skeleton with local.conf')
    s.add_argument('dir', nargs='?', default='.')
    s.set_defaults(fn=cmd_init)
    return p


def docs_dir():
    """The kit's documents: arek/docs in an installed kit (the wheel carries docs/*.md), docs/ of a source checkout."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.path.join(here, 'docs'), os.path.join(here, os.pardir, os.pardir, 'docs')):
        if os.path.isdir(d) and any(f.endswith('.md') for f in os.listdir(d)):
            return os.path.normpath(d)
    return None


def cmd_docs(a):
    d = docs_dir()
    if not d:
        raise ValueError("the kit's documents are not installed (kit < 0.8.5): https://github.com/smikes75/amiga-re-kit/tree/main/docs")
    names = sorted(f[:-3] for f in os.listdir(d) if f.endswith('.md'))
    if not a.name:
        for n in names:
            with open(os.path.join(d, n + '.md'), encoding='utf-8') as f:
                title = next((l.strip('# \n') for l in f if l.startswith('#')), '')
            print('%-16s %s' % (n, title))
        print('(%s)' % d)
        return 0
    want = a.name[:-3] if a.name.lower().endswith('.md') else a.name
    hit = [n for n in names if n.lower() == want.lower()]
    if not hit:
        raise ValueError('no document %s; there are: %s' % (a.name, ', '.join(names)))
    p = os.path.join(d, hit[0] + '.md')
    if a.path:
        print(p)
    else:
        with open(p, encoding='utf-8') as f:
            sys.stdout.write(f.read())
    return 0


def main(argv=None):
    from .m68k.decoder import Unsupported
    a = build_parser().parse_args(argv)
    try:
        rc = a.fn(a)
        sys.stdout.flush()                       # 1.1.0 (JUMP-amiga): a pipe closed early is caught here, not at the interpreter's last flush
    except Unsupported as e:
        print('arek %s: refused: %s' % (a.cmd, e), file=sys.stderr)
        return 2
    except (ValueError, RuntimeError, FileNotFoundError, FileExistsError) as e:
        print('arek: %s' % e, file=sys.stderr)
        return 1
    except BrokenPipeError:                      # arek ... | head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    return rc if isinstance(rc, int) else 0      # a command's own exit code (web copy kept a file, web check failed)


if __name__ == '__main__':
    raise SystemExit(main())
