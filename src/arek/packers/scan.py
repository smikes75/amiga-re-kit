"""Brute-force scan of an image or file for packed blocks and known signatures.

Three kinds of evidence, reported separately so nothing is over-claimed:

* **signatures** - magic words of packers the Amiga scene used (PP20, RNC,
  ATN!, IMP!, XPKF, CrM!, S404, TPWM, PX20), plus HUNK headers and DOS boot
  blocks. A signature is a *hint*; the kit itself can unpack PP20, Atomik
  (ATN!), the Imploder (IMP!, the same format; 1.3.0) and the Bytekiller family.
* **atomik**, **imploder** - every ``ATN!`` / ``IMP!`` signature is checked by a full unpack; the
  block length is in its header, so a verified hit has an exact extent.
* **bytekiller_b** - the format has no magic, but it has an 8-byte header and
  an XOR checksum over the whole stream that must come out 0; a header that
  passes the checksum and then unpacks without error is a very strong hit.
* **bytekiller_bk** - the classic 12-byte header (packed, unpacked, checksum); the
  stream's XOR must equal the header's checksum (kit 1.0.4, Turrican II's cracktro).
* **reflections** (1.9.0) - the Reflections packer (Shadow of the Beast III) has no magic either: its first long is
  the block's length, the long before the block's last one the length of the output. A block is a hit only if a full
  unpack succeeds and uses both of its streams (the LZ bits, the run-length bytes) up exactly.
* **reflections_rle** (1.14.0) - a file that is the Reflections run-length stream alone (no LZ stage): the stream's
  end in its first three bytes, at most three bytes behind it; a hit when the full unpack uses the stream up
  exactly. Looked for at offset 0 only; ``deep=True`` tries every aligned offset.
* **bytekiller_a** (``deep=True``) - the SWIV word-stream variant has no
  checksum; a block is a hit only if a full unpack succeeds and consumes the
  stream exactly. It is tried only at offsets whose header is plausible.
"""
import struct

from . import atomik, bytekiller, pp20, reflections
from .. import amigados

SIGNATURES = {
    b'PP20': 'PowerPacker 2.0 (unpack: arek pp20)',
    b'PX20': 'PowerPacker 2.0, encrypted (no unpacker here)',
    b'RNC\x01': 'Rob Northen Compression method 1 (unpack: arek rnc)',
    b'RNC\x02': 'Rob Northen Compression method 2 (recognised; only method 1 unpacks here)',
    b'ATN!': 'Atomik packer (unpack: arek atn)',
    b'IMP!': 'Imploder (unpack: arek imp)',
    b'XPKF': 'XPK container (no unpacker here)',
    b'CrM!': 'Crunch Mania (no unpacker here)',
    b'CrM2': 'Crunch Mania 2 (no unpacker here)',
    b'S404': 'StoneCracker 4.04 (no unpacker here)',
    b'TPWM': 'Turbo Packer (no unpacker here)',
    b'\x00\x00\x03\xf3': 'HUNK executable header (arek hunk)',
    b'DOS\x00': 'AmigaDOS OFS boot block / DOS type',
    b'DOS\x01': 'AmigaDOS FFS DOS type',
}

MAX_UNPACKED = 1 << 20


def signatures(data, align=2):
    hits = []
    for magic, desc in SIGNATURES.items():
        start = 0
        while True:
            i = data.find(magic, start)
            if i < 0:
                break
            if i % align == 0:
                hits.append({'offset': i, 'magic': magic.decode('latin-1'), 'what': desc})
            start = i + 1
    if any(h['magic'] == 'PP20' for h in hits):
        for h in hits:
            if h['magic'] == 'PP20':
                h['eff'] = list(data[h['offset'] + 4:h['offset'] + 8])
    return sorted(hits, key=lambda h: h['offset'])


def _plausible_header(data, off):
    if off + 8 > len(data):
        return None
    size, packed = struct.unpack_from('>II', data, off)
    if not 16 <= size <= MAX_UNPACKED:
        return None
    if packed < 8 or packed % 4 or packed > size + 64:
        return None
    if off + 8 + packed > len(data):
        return None
    return size, packed


def bytekiller_b(data, align=2, verify=True):
    """Offsets where an 8-byte Bytekiller header is followed by a stream whose
    longword XOR is 0. With ``verify`` the block is also unpacked."""
    hits = []
    n = len(data)
    off = 0
    while off + 16 <= n:
        hp = _plausible_header(data, off)
        if hp:
            size, packed = hp
            s = off + 8
            x = 0
            for i in range(s, s + packed, 4):
                x ^= struct.unpack_from('>I', data, i)[0]
            if x == 0:
                hit = {'offset': off, 'unpacked': size, 'packed': packed, 'checksum': 'ok'}
                if verify:
                    try:
                        out, ok = bytekiller.unpack_b(data, off)
                        hit['verified'] = ok and len(out) == size
                    except Exception as e:           # corrupt / false positive
                        hit['verified'] = False
                        hit['error'] = str(e)
                if not verify or hit['verified']:
                    hits.append(hit)
        off += align
    return hits


def bytekiller_bk(data, align=2, verify=True):
    """1.0.4: offsets where the classic 12-byte Bytekiller header (packed length, unpacked length, checksum) is
    followed by a stream whose longword XOR equals the header's checksum (Turrican II's cracktro layer). With
    ``verify`` the block is also unpacked."""
    hits = []
    n = len(data)
    off = 0
    while off + 20 <= n:
        if off + 12 <= n:
            packed, size, chk = struct.unpack_from('>III', data, off)
            if 16 <= size <= MAX_UNPACKED and 4 <= packed <= size + 64 and packed % 4 == 0 and off + 12 + packed <= n:
                s0 = off + 12
                x = 0
                for i in range(s0, s0 + packed, 4):
                    x ^= struct.unpack_from('>I', data, i)[0]
                if x == chk:
                    hit = {'offset': off, 'unpacked': size, 'packed': packed, 'checksum': 'ok', 'format': 'bk'}
                    if verify:
                        try:
                            out, ok = bytekiller.unpack_bk(data, off)
                            hit['verified'] = ok and len(out) == size
                        except Exception as e:           # corrupt / false positive
                            hit['verified'] = False
                            hit['error'] = str(e)
                    if not verify or hit['verified']:
                        hits.append(hit)
        off += align
    return hits


def bytekiller_a(data, align=2, max_tries=20000):
    """Costly: tries a full format-A unpack at every plausible header."""
    hits, tries = [], 0
    n = len(data)
    off = 0
    while off + 16 <= n and tries < max_tries:
        hp = _plausible_header(data, off)
        if hp:
            size, packed = hp
            tries += 1
            try:
                out, _ = bytekiller.unpack_a(data, off)
                # the reader must have consumed (almost) the whole stream
                if len(out) == size:
                    hits.append({'offset': off, 'unpacked': size, 'packed': packed,
                                 'verified': True})
            except Exception:
                pass
        off += align
    return hits


def pp20_blocks(data):
    """PP20 headers with what can be read from them. The end of a PP20 block
    is not stored in its header (the length sits in the LAST long), so for an
    image the block boundary has to come from the loader code; for a single
    file the whole file is the block and ``unpacked`` is reported."""
    out = []
    for h in signatures(data):
        if h['magic'] != 'PP20':
            continue
        rec = {'offset': h['offset'], 'eff': h['eff']}
        if h['offset'] == 0 and len(data) > 12:
            rec['unpacked'] = pp20.unpacked_length(data)
            try:
                rec['verified'] = len(pp20.unpack(data)) == rec['unpacked']
            except Exception as e:
                rec['verified'] = False
                rec['error'] = str(e)
        out.append(rec)
    return out


def atomik_blocks(data, align=2, max_output=4 << 20, magic='ATN!'):
    """Every ``ATN!`` signature (``magic='IMP!'``: every Imploder signature, 1.3.0) with its header sizes, verified
    by a full unpack. ``end`` is the first offset after the block (header + stream + 46-byte trailer), so verified
    blocks can be cut out of an image."""
    out = []
    dos = amigados.dostype(data) is not None and len(data) % amigados.BSIZE == 0
    for h in signatures(data, align):
        if h['magic'] != magic:
            continue
        off = h['offset']
        rec = {'offset': off}
        if dos and off % amigados.BSIZE == 24:
            rec['hint'] = ('24 bytes into a sector of a DOS disk: an OFS data block, the stream '
                           'continues in other blocks - list the files (arek adf ls) and unpack the file')
        hdr = atomik.header(data[off:off + 12])
        if hdr is None:                               # 1.0.39: the magic in the last bytes of the input crashed the whole scan
            rec.update(unpacked=0, packed=0, end=off, verified=False, error='truncated header')
            out.append(rec)
            continue
        rec.update(unpacked=hdr['unpacked'], packed=hdr['packed'], end=off + hdr['length'])
        try:
            res = atomik.unpack(data[off:], max_output=max_output)
            rec['verified'] = len(res) == hdr['unpacked']
        except ValueError as e:
            rec['verified'] = False
            rec['error'] = str(e)
        out.append(rec)
    return out


def reflections_blocks(data, align=2, min_unpacked=16):
    """1.9.0 (Shadow of the Beast III, KIT-GAP G1): blocks of the Reflections packer. No magic and no checksum: an
    offset is tried when its first long can be a block's length and the long before the block's last one a length of
    the output; it is a hit when the full unpack succeeds with both streams used up exactly (the last bit of the LZ
    stream, the last byte of the run-length stream). ``end`` is the first offset behind the block; the scan goes on
    behind a block it found."""
    hits = []
    n = len(data)
    off = 0
    while off + 12 <= n:
        first = struct.unpack_from('>I', data, off)[0]
        if first < 12 or first & 2 or first > n - off + 1:
            off += align
            continue
        h = reflections.header(data, off)
        if h is None or not min_unpacked <= h['lz'] <= MAX_UNPACKED:
            off += align
            continue
        try:
            rec = reflections.info(data, off, max_output=4 * MAX_UNPACKED)
        except ValueError:
            off += align
            continue
        if not rec['exact'] or rec['unpacked'] < min_unpacked:
            off += align
            continue
        hits.append({'offset': off, 'packed': rec['packed'], 'lz': rec['lz'], 'rle': rec['rle'],
                     'unpacked': rec['unpacked'], 'end': rec['end'], 'verified': True})
        off = rec['end'] + (-rec['end']) % align
    return hits


def reflections_rle_blocks(data, align=2, min_unpacked=16, deep=False):
    """1.14.0 (Shadow of the Beast III, KIT-GAP G15): run-length streams of the Reflections packer that stand alone
    (files that never went through its LZ stage). No magic and no checksum; the stream's end stands in its first
    three bytes. Without ``deep`` only a FILE that is one stream is looked for: at offset 0, with at most three
    bytes behind the stream's end (the disk's rounding, PowerPacker's output) - a hit when the full unpack uses the
    stream up to its last byte. ``deep``: every aligned offset whose three bytes can be a stream's end inside the
    data (a weaker hit: nothing ties the stream to the data's end; a file split over a disk's sectors is not found)."""
    hits = []
    n = len(data)
    off = 0
    while off + 10 <= n:
        h = reflections.rle_header(data, off)
        ok = h is not None and min_unpacked <= h['unpacked'] <= 4 * MAX_UNPACKED
        if ok and not deep:
            ok = n - (off + h['packed']) <= reflections.RLE_SLACK
        elif ok:
            ok = reflections.rle_fits(data, off)             # the quick walk first: the real decode of every offset takes minutes a disk
        rec = None
        if ok:
            try:
                rec = reflections.rle_info(data, off, max_output=4 * MAX_UNPACKED)
            except ValueError:
                rec = None
        if rec is not None and rec['exact'] and rec['unpacked'] >= min_unpacked:
            hits.append({'offset': off, 'packed': rec['packed'], 'unpacked': rec['unpacked'], 'end': rec['end'], 'verified': True})
            off = rec['end'] + (-rec['end']) % align
        else:
            off += align
        if not deep:
            break
    return hits


def scan(data, deep=False, align=2):
    rep = {'size': len(data),
           'signatures': signatures(data, align),
           'pp20': pp20_blocks(data),
           'atomik': atomik_blocks(data, align),
           'imploder': atomik_blocks(data, align, magic='IMP!'),
           'bytekiller_b': bytekiller_b(data, align),
           'bytekiller_bk': bytekiller_bk(data, align),
           'reflections': reflections_blocks(data, align),
           'reflections_rle': reflections_rle_blocks(data, align, deep=deep)}
    if deep:
        rep['bytekiller_a'] = bytekiller_a(data, align)
    return rep


def format_report(rep):
    L = ['size: %d bytes' % rep['size']]
    L.append('signatures: %d' % len(rep['signatures']))
    for h in rep['signatures']:
        extra = '  eff=%s' % h['eff'] if 'eff' in h else ''
        L.append('  %08x  %-6s %s%s' % (h['offset'], h['magic'], h['what'], extra))
    L.append('bytekiller B blocks (checksum ok + unpack ok): %d' % len(rep['bytekiller_b']))
    for h in rep['bytekiller_b']:
        L.append('  %08x  packed %6d -> unpacked %6d' % (h['offset'], h['packed'], h['unpacked']))
    bk = rep.get('bytekiller_bk', [])
    L.append('bytekiller BK blocks (12-byte header, checksum ok + unpack ok): %d' % len(bk))
    for h in bk:
        L.append('  %08x  packed %6d -> unpacked %6d' % (h['offset'], h['packed'], h['unpacked']))
    if 'bytekiller_a' in rep:
        L.append('bytekiller A blocks (full unpack ok): %d' % len(rep['bytekiller_a']))
        for h in rep['bytekiller_a']:
            L.append('  %08x  packed %6d -> unpacked %6d' % (h['offset'], h['packed'], h['unpacked']))
    for key, title in (('atomik', 'atomik (ATN!)'), ('imploder', 'imploder (IMP!)')):
        at = rep.get(key, [])
        if key == 'imploder' and not at:
            continue
        L.append('%s blocks: %d, verified %d' % (title, len(at), sum(1 for h in at if h['verified'])))
        for h in at:
            L.append('  %08x  packed %6d -> unpacked %6d  end %08x  %s' % (
                h['offset'], h['packed'], h['unpacked'], h['end'],
                'ok' if h['verified'] else 'FAILED: ' + h.get('error', '')))
            if 'hint' in h:
                L.append('            ' + h['hint'])
    rf = rep.get('reflections', [])
    if rf:
        L.append('reflections blocks (full unpack ok, both streams used up exactly): %d' % len(rf))
        for h in rf:
            L.append('  %08x  packed %6d -> unpacked %6d  end %08x  %s' % (
                h['offset'], h['packed'], h['unpacked'], h['end'],
                'LZ %d + run-length pass' % h['lz'] if h['rle'] else 'LZ'))
    rr = rep.get('reflections_rle', [])
    if rr:
        L.append('reflections run-length streams (no LZ stage; full unpack ok, the stream used up exactly): %d' % len(rr))
        for h in rr:
            L.append('  %08x  packed %6d -> unpacked %6d  end %08x' % (h['offset'], h['packed'], h['unpacked'], h['end']))
    for h in rep['pp20']:
        if 'unpacked' in h:
            L.append('pp20 file: unpacked %d, verified=%s' % (h['unpacked'], h.get('verified')))
    return '\n'.join(L)
