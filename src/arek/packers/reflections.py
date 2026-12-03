"""The Reflections packer (kit 1.9.0, Shadow of the Beast III's KIT-GAP G1): a backwards LZ with an optional
run-length pass, read from the game's own decruncher instruction by instruction (its module of 464 bytes: the
LZ loop at $08, the run-length pass at $14E) and checked against the emulator's RAM after the game unpacked.
The format has no magic; a block is recognised by unpacking it and by its stream being used up exactly.

Layout of a packed block (big endian, a whole number of longs)::

  long 0        packed length P of the whole block; bit 0 = a run-length pass follows the LZ
  longs         the bit stream, consumed from its END towards the block's start
  P - 12        the first bit long (its highest set bit is the end marker of its bits)
  P - 8         the length of the LZ output
  P - 4         the stream's long 0 (the decruncher puts it back over the length before it reads that far)

Bits leave a long from bit 0 up (``lsr.l #1,d3``); a long that runs empty is replaced by the one below it with
a marker bit shifted in at the top. Fields are built from their highest bit. The output is written from its
end. One round::

  n = bits(3) literals; n = 7: a bit 0 -> 7 + bits(4), a bit 1 -> bits(10), and 0 there -> bits(18)
  n times bits(8) -> out[--p];   stop when p reached the output's start
  t = bits(2):  0  length 2, distance of 8 bits
                1  length 3, a bit 1 -> distance of 8 bits, 0 -> 14 bits
                2  length 4, distance width W
                3  u = bits(2): 0, 1 -> length 5, 6;  2 -> length 7 + bits(2);  3 -> length bits(8);  width W
  W: a bit 0 -> 16; else a bit 1 -> 8, 0 -> 12
  length times out[--p] = out[p + distance]        (the source lies ABOVE the target)

The counters are 16-bit words run by ``dbf`` after a ``subq.w #1``: a literal count from the 18-bit field counts
modulo 65536 (0 and 65536 both give 65536 bytes) and a length of 0 from the 8-bit field copies 65536 bytes. The
decoder keeps both, a stream that leaves the output or reads above its end is refused.

The run-length pass works in place on the LZ output::

  bytes 0-2     n: the end of the run-length stream (24 bits; the stream is read from n downwards)
  n-1, n-2, n-3 the stream's bytes 0, 1, 2 - put back over n before anything else is read
  n-4 .. n-6    the length of the result (24 bits, the highest byte first as read)
  n-7 .. n-10   four marker bytes M1 M2 M3 M4
  below         the codes, read downwards, the result written from its end:
                M1, value, count   value (count + 1) times; a count of 2 is followed by a 16-bit count instead
                M2, value          value 3 times
                M3                 00 00
                M4                 FF FF
                any other byte     itself

**The run-length stream alone** (1.14.0, Shadow of the Beast III's KIT-GAP G15). The game's file loader calls the
run-length routine by itself for files that were never through the LZ stage (the maps of all five worlds, zone and
object lists, tiles and code modules inside PowerPacker files - 48 of its 79 files): such a file IS the buffer above,
bytes 0-2 = n at its start, and may hold 0-3 bytes behind n (the disk's rounding, PowerPacker's output). Nothing in
the file says which of the two it is - the game keeps that in its own catalogue - but the first long tells them
apart: a block's length, or the stream's end times 256. ``rle_info`` decodes such a file, ``info_auto`` takes
whichever form fits and is used up exactly.

``unpack`` returns the result; ``info`` what was measured on the way (lengths, whether both streams were used
up exactly). ``pack`` is a greedy test encoder (it exists so the decoder is round-trip tested without any game
data); the markers it picks are the four rarest byte values.
"""
import struct

MAX_OUTPUT = 16 * 1024 * 1024
MAX_LITERALS = 65536
MAX_LENGTH = 255
MAX_DISTANCE = 65535


class FormatError(ValueError):
    pass


def header(data, offset=0):
    """``{'packed', 'rle', 'lz'}`` read from the block's first and last longs (``lz``: the length of the LZ
    output), or None when they cannot belong to a block inside ``data``."""
    if offset < 0 or offset + 12 > len(data):
        return None
    first = struct.unpack_from('>I', data, offset)[0]
    packed = first & ~1
    if packed < 12 or packed % 4 or offset + packed > len(data):
        return None
    lz, = struct.unpack_from('>I', data, offset + packed - 8)
    if lz == 0:
        return None
    return {'packed': packed, 'rle': bool(first & 1), 'lz': lz}


CHUNK = 512                                    # stream bytes turned into bits at a time


def unpack_lz(data, offset=0, max_output=MAX_OUTPUT):
    """The LZ stage of the block at ``offset``: ``(output, bits left over)``."""
    h = header(data, offset)
    if h is None:
        raise FormatError('no Reflections block at offset 0x%x' % offset)
    size, packed = h['lz'], h['packed']
    if size > max_output:
        raise FormatError('LZ output of %d bytes is over the limit' % size)
    # the stream's longs with long 0 back in its place; the highest one is read first. A long gives its bits from
    # bit 0 up and the next long is the one below, so the bits come in the order of falling addresses, each byte
    # from bit 0 up
    stream = bytes(data[offset + packed - 4:offset + packed]) + bytes(data[offset + 4:offset + packed - 8])
    first = int.from_bytes(stream[-4:], 'big')
    if first == 0:
        raise FormatError('the first bit long is 0 (no end marker)')
    stream = stream[:-4]
    left = len(stream)                           # stream bytes not turned into bits yet
    k = first.bit_length() - 1
    s = format(first & ((1 << k) - 1), '0%db' % k)[::-1] if k else ''
    pos = 0
    out = bytearray(size)
    p = size

    def more(n):
        """Make ``n`` bits readable from position 0 of ``s``."""
        nonlocal s, pos, left
        s = s[pos:]
        pos = 0
        while len(s) < n:
            if left == 0:
                raise FormatError('the bit stream ran out')
            take = min(left, max(CHUNK, (n - len(s) + 7) // 8))
            left -= take
            s += format(int.from_bytes(stream[left:left + take], 'big'), '0%db' % (8 * take))[::-1]

    def bits(n):
        nonlocal pos
        if pos + n > len(s):
            more(n)
        pos += n
        return int(s[pos - n:pos], 2)

    while True:
        n = bits(3)
        if n == 7:
            if bits(1) == 0:
                n = 7 + bits(4)
            else:
                n = bits(10)
                if n == 0:
                    n = ((bits(18) - 1) & 0xffff) + 1          # subq.w #1 / dbf: a 16-bit counter
        if n:
            if n > p:
                raise FormatError('a literal run leaves the output')
            if pos + 8 * n > len(s):
                more(8 * n)
            for q in range(pos, pos + 8 * n, 8):
                p -= 1
                out[p] = int(s[q:q + 8], 2)
            pos += 8 * n
        if p <= 0:
            break
        t = bits(2)
        if t == 0:
            length, width = 2, 8
        elif t == 1:
            length, width = 3, (8 if bits(1) else 14)
        else:
            if t == 2:
                length = 4
            else:
                u = bits(2)
                length = bits(8) if u == 3 else bits(2) + 7 if u == 2 else u + 5
                length = ((length - 1) & 0xffff) + 1                # the same 16-bit counter
            width = 16 if bits(1) == 0 else 8 if bits(1) else 12
        dist = bits(width)
        if length > p or p - 1 + dist >= size:
            raise FormatError('a copy leaves the output')
        if dist == 0:
            raise FormatError('a copy with distance 0')
        for _ in range(length):
            p -= 1
            out[p] = out[p + dist]
    return bytes(out), len(s) - pos + 8 * left


def unpack_rle(lz, max_output=MAX_OUTPUT):
    """The run-length pass over an LZ output, in place as the original: ``(result, stream bytes left over)``."""
    buf = bytearray(lz)
    if len(buf) < 10:
        raise FormatError('too short for a run-length stream')
    n = int.from_bytes(buf[0:3], 'big')
    if not 10 <= n <= len(buf):
        raise FormatError('the run-length stream ends at %d of %d bytes' % (n, len(buf)))
    buf[0], buf[1], buf[2] = buf[n - 1], buf[n - 2], buf[n - 3]
    size = (buf[n - 4] << 16) | (buf[n - 5] << 8) | buf[n - 6]
    m1, m2, m3, m4 = buf[n - 7], buf[n - 8], buf[n - 9], buf[n - 10]
    if size > max_output:
        raise FormatError('run-length output of %d bytes is over the limit' % size)
    if size > len(buf):
        buf.extend(bytes(size - len(buf)))
    src = n - 10
    p = size

    def rd():
        nonlocal src
        src -= 1
        if src < 0:
            raise FormatError('the run-length stream ran out')
        return buf[src]

    while p > 0:
        v = rd()
        if v == m1:
            v = rd()
            count = rd()
            if count == 2:
                count = rd() << 8
                count |= rd()
            count += 1
        elif v == m2:
            v = rd()
            count = 3
        elif v == m3:
            v, count = 0, 2
        elif v == m4:
            v, count = 0xff, 2
        else:
            count = 1
        if count > p:
            raise FormatError('a run leaves the output')
        for _ in range(count):
            p -= 1
            buf[p] = v
    return bytes(buf[:size]), src


def info(data, offset=0, max_output=MAX_OUTPUT):
    """Unpack the block at ``offset`` and report it: ``packed``, ``rle``, ``lz`` (bytes after the LZ stage),
    ``unpacked``, ``end`` (the first offset behind the block), ``bits_left`` / ``bytes_left`` (what the two
    stages left unread), ``exact`` (both streams used up to their last bit and byte) and ``data``."""
    h = header(data, offset)
    if h is None:
        raise FormatError('no Reflections block at offset 0x%x' % offset)
    out, bits_left = unpack_lz(data, offset, max_output)
    rec = dict(h, end=offset + h['packed'], bits_left=bits_left, bytes_left=0)
    if h['rle']:
        out, rec['bytes_left'] = unpack_rle(out, max_output)
    rec.update(unpacked=len(out), exact=bits_left == 0 and rec['bytes_left'] == 0, data=out)
    return rec


def unpack(data, offset=0, max_output=MAX_OUTPUT):
    """Decode the block at ``offset`` of ``data`` (bytes behind the block are ignored). Raises FormatError on any
    inconsistency; whether the streams were used up exactly is in ``info``."""
    return info(data, offset, max_output)['data']


RLE_SLACK = 3                                  # bytes a file may hold behind its run-length stream


def rle_header(data, offset=0):
    """``{'packed', 'unpacked'}`` of a run-length stream that stands alone at ``offset`` (1.14.0): its end from the
    first three bytes, the result's length from the three bytes below the stream's own first three. None when they
    cannot belong to a stream inside ``data``."""
    if offset < 0 or offset + 10 > len(data):
        return None
    n = int.from_bytes(data[offset:offset + 3], 'big')
    if n < 10 or offset + n > len(data):
        return None
    size = (data[offset + n - 4] << 16) | (data[offset + n - 5] << 8) | data[offset + n - 6]
    if size == 0:
        return None
    return {'packed': n, 'unpacked': size}


def rle_fits(data, offset=0):
    """Whether the run-length stream that stands alone at ``offset`` would be used up exactly: a walk over its codes
    that writes nothing (a regular expression over the stream in its reading order - the scan's quick test of an
    offset before the real decode). It reads the stream as the file holds it: a stream whose result overwrites codes
    not read yet (``unpack_rle`` decodes in place, as the original) is judged as if it did not."""
    import re
    h = rle_header(data, offset)
    if h is None:
        return False
    n, p = h['packed'], h['unpacked']
    buf = bytearray(data[offset:offset + n])
    buf[0], buf[1], buf[2] = buf[n - 1], buf[n - 2], buf[n - 3]
    m1, m2, m3, m4 = buf[n - 7], buf[n - 8], buf[n - 9], buf[n - 10]
    s = bytes(buf[:n - 10])[::-1]                            # the codes in the order they are read
    e = [re.escape(bytes([m])) for m in (m1, m2, m3, m4)]
    pat = re.compile(e[0] + b'.(?:\\x02..|[^\\x02])|' + e[1] + b'.|' + e[2] + b'|' + e[3] + b'|[^' + b''.join(e) + b']+', re.S)
    pos = 0
    for mt in pat.finditer(s):
        if mt.start() != pos or p <= 0:                      # a code cut off by the stream's end; codes behind a full result
            return False
        tok = mt.group()
        b = tok[0]
        if b == m1:
            if len(tok) < 3:                                 # equal markers: the first one's meaning wins, and its code is cut off
                return False
            p -= (tok[3] << 8 | tok[4]) + 1 if len(tok) == 5 else tok[2] + 1
        else:
            p -= 3 if b == m2 else 2 if b in (m3, m4) else len(tok)
        if p < 0:
            return False
        pos = mt.end()
    return pos == len(s) and p == 0


def rle_info(data, offset=0, max_output=MAX_OUTPUT):
    """Decode the run-length stream that stands alone at ``offset`` (a file that never went through the LZ stage)
    and report it like ``info``: ``packed`` (the stream's length n), ``lz`` None, ``rle`` True, ``unpacked``, ``end``
    (the first offset behind the stream), ``bytes_left``, ``exact`` (the stream used up to its last byte) and
    ``data``. Bytes behind the stream are ignored."""
    h = rle_header(data, offset)
    if h is None:
        raise FormatError('no run-length stream at offset 0x%x' % offset)
    n = h['packed']
    out, left = unpack_rle(bytes(data[offset:offset + n]), max_output)
    return {'packed': n, 'rle': True, 'lz': None, 'end': offset + n, 'bits_left': 0, 'bytes_left': left,
            'unpacked': len(out), 'exact': left == 0, 'data': out}


def info_auto(data, offset=0, max_output=MAX_OUTPUT):
    """The block at ``offset`` in whichever of the two forms fits: the LZ block (``info``) when its header fits and
    both streams are used up exactly, else the run-length stream alone (``rle_info``) when it is used up exactly;
    when neither is exact, the LZ block's result (or its error) as ``info`` gives it."""
    lz = err = None
    if header(data, offset) is not None:
        try:
            lz = info(data, offset, max_output)
        except FormatError as e:
            err = e
        if lz is not None and lz['exact']:
            return lz
    if rle_header(data, offset) is not None:
        try:
            r = rle_info(data, offset, max_output)
        except FormatError:
            r = None
        if r is not None and r['exact']:
            return r
    if lz is not None:
        return lz
    if err is not None:
        raise err
    raise FormatError('no Reflections block at offset 0x%x' % offset)


# ----------------------------------------------------------------- test encoder
def _lz_fields(data):
    """Greedy LZ over the data as the decoder writes it (from the end): a list of (value, width) fields."""
    r = bytes(data)[::-1]
    n = len(r)
    fields = []
    lits = []
    last = {}

    def flush():
        c = len(lits)
        if c > MAX_LITERALS:
            raise ValueError('a literal run of %d bytes does not fit the format' % c)
        if c < 7:
            fields.append((c, 3))
        elif c < 23:
            fields.extend(((7, 3), (0, 1), (c - 7, 4)))
        elif c < 1024:
            fields.extend(((7, 3), (1, 1), (c, 10)))
        else:
            fields.extend(((7, 3), (1, 1), (0, 10), (c & 0x3ffff, 18)))
        fields.extend((b, 8) for b in lits)
        del lits[:]

    def width(dist):
        if dist < 256:
            fields.extend(((1, 1), (1, 1)))
            return 8
        if dist < 4096:
            fields.extend(((1, 1), (0, 1)))
            return 12
        fields.append((0, 1))
        return 16

    i = 0
    while i < n:
        best_len = best_dist = 0
        key = r[i:i + 2]
        for j in last.get(key, ())[::-1][:16]:
            dist = i - j
            if dist > MAX_DISTANCE:
                break
            ln = 2
            while ln < MAX_LENGTH and i + ln < n and r[i + ln] == r[i + ln - dist]:
                ln += 1
            if ln > best_len and (ln > 3 or dist < 256 or (ln == 3 and dist < 16384)):
                best_len, best_dist = ln, dist
        if best_len:
            flush()
            ln, dist = best_len, best_dist
            if ln == 2:
                fields.extend(((0, 2), (dist, 8)))
            elif ln == 3:
                fields.append((1, 2))
                if dist < 256:
                    fields.extend(((1, 1), (dist, 8)))
                else:
                    fields.extend(((0, 1), (dist, 14)))
            else:
                if ln == 4:
                    fields.append((2, 2))
                elif ln < 7:
                    fields.extend(((3, 2), (ln - 5, 2)))
                elif ln < 11:
                    fields.extend(((3, 2), (2, 2), (ln - 7, 2)))
                else:
                    fields.extend(((3, 2), (3, 2), (ln, 8)))
                w = width(dist)
                fields.append((dist, w))
            step = ln
        else:
            lits.append(r[i])
            step = 1
        for k in range(i, i + step):
            if k + 1 < n:
                last.setdefault(r[k:k + 2], []).append(k)
        i += step
    flush()                                              # the decoder ends on a literal count (0 after a copy)
    return fields


def pack_fields(fields, size, rle=False):
    """A block from (value, width) fields in the decoder's reading order and the LZ output's length (the tests
    build hand-made streams with it)."""
    s = ''.join(format(v, '0%db' % w) for v, w in fields)
    k = len(s) % 32
    longs = [int(s[:k][::-1] or '0', 2) | (1 << k)]
    for q in range(k, len(s), 32):
        longs.append(int(s[q:q + 32][::-1], 2))
    longs.reverse()                                      # file order: the last long read first
    packed = 4 * len(longs) + 8
    return struct.pack('>%dI' % (len(longs) + 2), packed | (1 if rle else 0), *(longs[1:] + [size, longs[0]]))


def pack_rle(data):
    """The run-length stream of ``data`` as the LZ stage has to deliver it (test encoder)."""
    data = bytes(data)
    if len(data) >= 1 << 24:
        raise ValueError('too long for a 24-bit length')
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    m1, m2, m3, m4 = sorted(range(256), key=lambda b: (counts[b], b))[:4]
    read = [len(data) >> 16, (len(data) >> 8) & 255, len(data) & 255, m1, m2, m3, m4]   # in reading order
    i = len(data)
    while i > 0:
        v = data[i - 1]
        run = 1
        while run < 65536 and i - run > 0 and data[i - run - 1] == v:
            run += 1
        if run == 2 and v == 0 and m3 not in (m1, m2):
            read.append(m3)
        elif run == 2 and v == 0xff and m4 not in (m1, m2, m3):
            read.append(m4)
        elif run == 3 and v not in (m1, m2, m3, m4):
            read.extend((m2, v))
        elif run == 3:
            read.extend((m1, v, 0, m1, v, 1))
            # a count of 2 means "a 16-bit count follows": three of a marker value go as 1 + 2
        elif run > 3:
            c = run - 1
            read.extend((m1, v, c) if c < 256 else (m1, v, 2, c >> 8, c & 255))
        elif v in (m1, m2, m3, m4):
            run = 1
            read.extend((m1, v, 0))
        else:
            run = 1
            read.append(v)
        i -= run
    body = bytes(read[::-1])
    n = len(body) + 3
    if n >= 1 << 24:
        raise ValueError('too long for a 24-bit length')
    return bytes((n >> 16, (n >> 8) & 255, n & 255)) + body[3:] + bytes((body[2], body[1], body[0]))


def pack(data, rle=False):
    """Test encoder: greedy LZ (and the run-length pass before it with ``rle``). The result unpacks to ``data``
    with both streams used up exactly, or ValueError says why this data does not fit the format (a literal run
    over 65536 bytes; a run-length stream that cannot be decoded in place)."""
    data = bytes(data)
    if not data:
        raise ValueError('nothing to pack')
    stage = pack_rle(data) if rle else data
    if rle and unpack_rle(stage) != (data, 0):
        raise ValueError('the run-length stream of this data cannot be decoded in place')
    return pack_fields(_lz_fields(stage), len(stage), rle)
