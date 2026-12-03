"""Extended ADF (``UAE-1ADF``): a disk image that keeps tracks as the drive's head reads them.

An ADF holds 11 decoded AmigaDOS sectors a track; a disk whose tracks are not AmigaDOS sectors (a game's own track
format, a copy protection) cannot be an ADF. The extended ADF of UAE keeps every track either as such sector data
(type 0) or as its raw MFM bits (type 1) with their number - what an original game disk is preserved as when no IPF
is at hand (kit 1.16.0, Shadow of the Beast III's KIT-GAP G16: the Psygnosis original, one sync word a track and a
block of the whole track behind it).

Layout (big endian)::

  0   8   "UAE-1ADF"
  8   2   reserved
  10  2   number of tracks N (track = cylinder * 2 + head; 160-168)
  12  12N one entry a track: 2 reserved, 2 type (0 sectors, 1 raw MFM), 4 bytes stored, 4 bits used
  ...     the tracks' data, one after the other, each as many bytes as its entry says are stored

A type 0 track is 5 632 bytes of sector data (45 056 bits used) whatever number of bytes is stored for it; a type 1
track is ``ceil(bits / 8)`` bytes of MFM, the first bit the highest of the first byte.

The reference emulator reads the format by itself (vAmiga 5.0b2: its EADFFile); the host of a translation reads it
in ``arek_host_floppy.h``. This module names what is in an image, slices it, and builds one from an ADF - the MFM of
a standard track as vAmiga's AmigaEncoder and the host's floppy model make it - for tests and for comparing an
original's track with a crack's.
"""
import hashlib
import struct

from . import adf

MAGIC = b'UAE-1ADF'
TRACK_MFM = 12668                 # MFM bytes of a standard DD track as the emulator and the host encode it
SECTOR_MFM = 1088


class EADFError(ValueError):
    pass


def is_eadf(data):
    return bytes(data[:8]) == MAGIC


def tracks(data):
    """One dict a track: ``track, type, stored`` (bytes in the file), ``bits`` (used), ``offset`` (of its data in the
    file). EADFError when the header does not fit the file."""
    if not is_eadf(data):
        raise EADFError('not an extended ADF (no UAE-1ADF header)')
    if len(data) < 12:
        raise EADFError('extended ADF: the header is cut off')
    n = struct.unpack_from('>H', data, 10)[0]
    at = 12 + 12 * n
    if at > len(data):
        raise EADFError('extended ADF: %d tracks do not fit %d bytes' % (n, len(data)))
    out = []
    for t in range(n):
        typ, stored, bits = struct.unpack_from('>2xHII', data, 12 + 12 * t)
        if at + stored > len(data):
            raise EADFError('extended ADF: track %d (%d bytes at %d) runs past the file\'s end (%d bytes)' % (t, stored, at, len(data)))
        if bits > stored * 8:
            raise EADFError('extended ADF: track %d uses %d bits of %d bytes stored' % (t, bits, stored))
        out.append({'track': t, 'type': typ, 'stored': stored, 'bits': bits, 'offset': at})
        at += stored
    return out


def track(data, n):
    """The bytes of track ``n`` that are used: 5 632 bytes of sectors (type 0) or ``ceil(bits / 8)`` bytes of MFM."""
    ts = tracks(data)
    if not 0 <= n < len(ts):
        raise EADFError('track out of range: %d (the image has %d)' % (n, len(ts)))
    t = ts[n]
    return bytes(data[t['offset']:t['offset'] + (t['bits'] + 7) // 8])


def sync_count(mfm, bits=None, sync=0x4489):
    """How often the 16-bit sync word stands in a track's MFM, at any bit position, the track taken as a ring."""
    mfm = bytes(mfm)
    bits = len(mfm) * 8 if bits is None else bits
    if bits < 16:
        return 0
    v = int.from_bytes(mfm, 'big') >> (len(mfm) * 8 - bits)       # the used bits as one number
    ring = (v << 16) | (v >> (bits - 16))                         # ... followed by its own first 16
    n, total = 0, bits + 16
    for i in range(bits):
        if (ring >> (total - 16 - i)) & 0xffff == sync:
            n += 1
    return n


def info(data, name=''):
    """The inventory of an image: size, sha256, the tracks by type and length, the tracks that are not standard."""
    ts = tracks(data)
    kinds = {}
    for t in ts:
        key = ('sectors' if t['type'] == 0 else 'mfm' if t['type'] == 1 else 'type %d' % t['type'], t['bits'])
        kinds.setdefault(key, []).append(t['track'])
    return {'name': name, 'format': 'UAE-1ADF', 'size': len(data), 'sha256': hashlib.sha256(bytes(data)).hexdigest(),
            'tracks': len(ts), 'sector_tracks': sum(1 for t in ts if t['type'] == 0), 'mfm_tracks': sum(1 for t in ts if t['type'] == 1),
            'lengths': [{'type': k[0], 'bits': k[1], 'tracks': len(v), 'first': v[0], 'last': v[-1]} for k, v in sorted(kinds.items(), key=lambda kv: kv[1][0])],
            'other_types': sorted({t['type'] for t in ts if t['type'] not in (0, 1)})}


def format_info(rec):
    L = ['%s: extended ADF (UAE-1ADF), %d bytes, sha256 %s' % (rec['name'] or 'image', rec['size'], rec['sha256'][:12]),
         '%d tracks: %d of AmigaDOS sectors (type 0), %d of raw MFM (type 1)' % (rec['tracks'], rec['sector_tracks'], rec['mfm_tracks'])]
    for g in rec['lengths']:
        L.append('  %-7s %6d bits (%5d bytes)  %3d tracks, %d-%d' % (g['type'], g['bits'], (g['bits'] + 7) // 8, g['tracks'], g['first'], g['last']))
    if rec['other_types']:
        L.append('  track types the kit does not know: %s' % rec['other_types'])
    return '\n'.join(L)


# ----------------------------------------------------------------- a standard track's MFM (vAmiga's AmigaEncoder)
def _oddeven(src):
    return bytes((b >> 1) & 0x55 for b in src) + bytes(b & 0x55 for b in src)


def encode_track(sectors, n):
    """The 12 668 MFM bytes of standard track ``n`` from its 5 632 bytes of sectors: 11 sectors of 1 088 bytes (4 x $AA
    as written - $00 data with its clock bits, $4489 $4489, the info long, 16 bytes of label, the two checksums, the
    data - every long as its odd then its even bits) and $AA up to the track's length, the clock bits set. The same
    bytes as ``hfl_encode`` in arek_host_floppy.h."""
    sectors = bytes(sectors)
    if len(sectors) != adf.TRACK_BYTES:
        raise EADFError('a standard track is %d bytes of sectors, not %d' % (adf.TRACK_BYTES, len(sectors)))
    t = bytearray(b'\xaa' * TRACK_MFM)

    def clock(v, prev):
        v &= 0x55
        inv = ((v << 1) & 0xff) | (v >> 1) | ((prev << 7) & 0xff)
        return v | (inv ^ 0xaa)

    def bit(pos):
        pos %= 8 * TRACK_MFM
        return (t[pos >> 3] >> (7 - (pos & 7))) & 1

    for s in range(11):
        it = bytearray(SECTOR_MFM)
        it[0:8] = b'\xaa\xaa\xaa\xaa\x44\x89\x44\x89'
        it[8:16] = _oddeven(bytes((0xff, n, s, 11 - s)))
        it[16:48] = b'\xaa' * 32
        it[64:1088] = _oddeven(sectors[s * 512:(s + 1) * 512])
        bc = bytearray(4)
        for i in range(8, 48, 4):
            for k in range(4):
                bc[k] ^= it[i + k]
        it[48:56] = _oddeven(bc)
        dc = bytearray(4)
        for i in range(64, 1088, 4):
            for k in range(4):
                dc[k] ^= it[i + k]
        it[56:64] = _oddeven(dc)
        for i in range(8, 1088):
            it[i] = clock(it[i], it[i - 1])
        t[s * SECTOR_MFM:(s + 1) * SECTOR_MFM] = it
        for e in range(2):                                # the clock bit at the sector's two borders
            o = (8 * SECTOR_MFM * (s + e)) % (8 * TRACK_MFM)
            v = 0 if (bit(o - 1) or bit(o + 1)) else 1
            t[o >> 3] = (t[o >> 3] & ~(0x80 >> (o & 7)) & 0xff) | ((0x80 >> (o & 7)) if v else 0)
    return bytes(t)


def build(track_list):
    """An image from ``[(type, data, bits)]`` a track: type 0 with 5 632 bytes of sectors (bits ignored: 45 056), type 1
    with MFM bytes and the number of bits used (None: all of them)."""
    head = bytearray(MAGIC + struct.pack('>HH', 0, len(track_list)))
    body = bytearray()
    for typ, data, bits in track_list:
        data = bytes(data)
        if typ == 0:
            if len(data) != adf.TRACK_BYTES:
                raise EADFError('a type 0 track is %d bytes of sectors' % adf.TRACK_BYTES)
            bits = 8 * adf.TRACK_BYTES
        elif bits is None:
            bits = 8 * len(data)
        if bits > 8 * len(data):
            raise EADFError('%d bits do not fit %d bytes' % (bits, len(data)))
        head += struct.pack('>HHII', 0, typ, len(data), bits)
        body += data
    return bytes(head + body)


def wrap(image, raw=lambda n: n > 0):
    """An ADF as an extended ADF that reads the same: the tracks ``raw(n)`` is true for as type 1 with the MFM of
    their sectors (``encode_track``), the others as type 0. Default: track 0 as sectors, the rest as MFM."""
    adf.check_size(image)
    out = []
    for n in range(adf.TRACKS):
        sec = adf.track(image, n)
        out.append((1, encode_track(sec, n), None) if raw(n) else (0, sec, None))
    return build(out)
