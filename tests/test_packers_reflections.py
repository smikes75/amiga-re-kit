"""1.9.0 (Shadow of the Beast III, KIT-GAP G1): the Reflections packer - a backwards LZ with an optional run-length
pass done in place. Synthetic data only: the streams are built field by field here, the round trips use the
module's test encoder."""
import struct

import pytest

from arek.packers import reflections as rf
from arek.packers import scan

LIT = lambda *bs: [(b, 8) for b in bs]                              # noqa: E731


def lz(fields, size, rle=False):
    return rf.unpack_lz(rf.pack_fields(fields, size, rle))


def test_literals_are_written_from_the_end_and_the_block_layout():
    blk = rf.pack_fields([(3, 3)] + LIT(0x41, 0x42, 0x43), 3)
    # 27 bits: one long. Field bits leave the long from bit 0 up, the end marker sits above the last one
    assert len(blk) == 12 and struct.unpack('>3I', blk) == (12, 3, int(('011' + '01000001' + '01000010' + '01000011')[::-1], 2) | 1 << 27)
    assert rf.header(blk) == {'packed': 12, 'rle': False, 'lz': 3}
    assert rf.unpack_lz(blk) == (b'CBA', 0)
    assert rf.unpack(blk) == b'CBA' and rf.unpack(b'\x00\x00' + blk + b'behind', 2) == b'CBA'
    # 64 bits (count 7 by the 4-bit field, 7 literals): the first long holds the end marker alone, long 0 of the
    # stream sits at the block's end and the length takes its place
    blk = rf.pack_fields([(7, 3), (0, 1), (0, 4)] + LIT(*range(1, 8)), 7)
    longs = struct.unpack('>5I', blk)
    assert longs[0] == 20 and longs[2] == 1 and longs[3] == 7
    assert rf.unpack_lz(blk) == (bytes(range(7, 0, -1)), 0)
    r = rf.info(blk)
    assert r['exact'] and r['end'] == 20 and r['unpacked'] == 7 and r['lz'] == 7 and not r['rle'] and r['data'] == bytes(range(7, 0, -1))


def test_every_literal_count_field():
    for n, fields in ((0, [(0, 3)]), (6, [(6, 3)]), (7, [(7, 3), (0, 1), (0, 4)]), (22, [(7, 3), (0, 1), (15, 4)]),
                      (23, [(7, 3), (1, 1), (23, 10)]), (1023, [(7, 3), (1, 1), (1023, 10)]),
                      (1024, [(7, 3), (1, 1), (0, 10), (1024, 18)]), (5, [(7, 3), (1, 1), (5, 10)])):
        data = bytes((i * 7 + n) & 255 for i in range(n + 1))
        # one literal first (so that a count of 0 has something before it), a copy of length 2 would end the block
        # too early: the counted run is the block's last
        if n == 0:
            out, left = lz([(1, 3)] + LIT(data[0]) + [(0, 2), (1, 8)] + fields, 3)
            assert out == bytes([data[0]]) * 3 and left == 0
            continue
        out, left = lz(fields + LIT(*data[:n]), n)
        assert out == data[:n][::-1] and left == 0, n


def test_the_18_bit_count_is_a_16_bit_counter():
    # subq.w #1,d5 / dbf d5: the count's low word, 0 standing for 65536
    data = bytes((i * 31 + (i >> 8)) & 255 for i in range(65536))
    head = [(7, 3), (1, 1), (0, 10)]
    for value in (0x10000, 0, 0x20000):
        out, left = lz(head + [(value, 18)] + LIT(*data), 65536)
        assert out == data[::-1] and left == 0, hex(value)
    assert lz(head + [(0x10001, 18)] + LIT(0x41), 1) == (b'A', 0)
    assert lz(head + [(0x30002, 18)] + LIT(0x41, 0x42), 2) == (b'BA', 0)


def test_every_copy_code():
    w8, w12, w16 = [(1, 1), (1, 1)], [(1, 1), (0, 1)], [(0, 1)]
    seed = bytes(range(0x30, 0x40))                                  # 16 literals written first: the output's end
    cases = [([(0, 2), (5, 8)], 2, 5),                                # length 2, 8 bits
             ([(1, 2), (1, 1), (9, 8)], 3, 9),                        # length 3, 8 bits
             ([(1, 2), (0, 1), (16, 14)], 3, 16),                     # length 3, 14 bits
             ([(2, 2)] + w8 + [(3, 8)], 4, 3),                        # length 4 and the three widths
             ([(2, 2)] + w12 + [(12, 12)], 4, 12),
             ([(2, 2)] + w16 + [(16, 16)], 4, 16),
             ([(3, 2), (0, 2)] + w8 + [(1, 8)], 5, 1),                # lengths 5, 6
             ([(3, 2), (1, 2)] + w12 + [(2, 12)], 6, 2),
             ([(3, 2), (2, 2), (0, 2)] + w16 + [(7, 16)], 7, 7),      # lengths 7 .. 10
             ([(3, 2), (2, 2), (3, 2)] + w8 + [(4, 8)], 10, 4),
             ([(3, 2), (3, 2), (11, 8)] + w8 + [(16, 8)], 11, 16),    # the 8-bit length
             ([(3, 2), (3, 2), (200, 8)] + w12 + [(3, 12)], 200, 3),
             ([(3, 2), (3, 2), (1, 8)] + w8 + [(2, 8)], 1, 2)]
    for fields, length, dist in cases:
        size = 16 + length
        out, left = lz([(7, 3), (0, 1), (9, 4)] + LIT(*seed) + fields + [(0, 3)], size)
        ref = bytearray(size)
        ref[length:] = seed[::-1]
        for p in range(length - 1, -1, -1):                           # the source lies `dist` above the target
            ref[p] = ref[p + dist]
        assert out == bytes(ref) and left == 0, (length, dist)
    # a copy that overlaps itself repeats the bytes above it; literals go on behind a copy
    out, left = lz([(2, 3)] + LIT(0x41, 0x42) + [(3, 2), (1, 2)] + w8 + [(2, 8)] + [(1, 3)] + LIT(0x5a), 9)
    assert out == b'ZBABABABA' and left == 0
    # dbf with a length of 0 from the 8-bit field: 65536 bytes
    out, left = lz([(1, 3)] + LIT(0x41) + [(3, 2), (3, 2), (0, 8)] + w8 + [(1, 8)] + [(0, 3)], 65537)
    assert out == b'A' * 65537 and left == 0


@pytest.mark.parametrize('rle', [False, True])
def test_round_trip(rnd, rle):
    cases = {'one': b'x', 'two': b'ab', 'zeros': bytes(5000), 'ff': b'\xff' * 700, 'abc': b'abc' * 900,
             'mixed': (rnd(100) + bytes(40) + b'hello world ' * 60 + rnd(500) + b'\xff' * 2 + rnd(7) + bytes(2) + rnd(3)
                       + b'\x55' * 3 + rnd(300) + b'\x77' * 70000 + rnd(20)),
             'long': rnd(30) + rnd(8) * 3000, 'far': bytes(600) + rnd(5000) + b'needle-needle' + rnd(20000) + b'needle-needle' + bytes(900),
             'run first': bytes(9) + b'text' * 30, 'two zeros first': bytes(2) + b'text' * 30, 'ff first': b'\xff\xff' + b'text' * 30,
             'three first': b'AAA' + b'text' * 30, 'every byte': bytes(2000) + bytes(range(256)) * 3}
    for name, d in cases.items():
        p = rf.pack(d, rle)
        r = rf.info(b'\x01\x02' + p + b'image bytes behind', 2)
        assert r['data'] == d and r['exact'] and r['end'] == 2 + len(p) and r['rle'] == rle, name
        assert struct.unpack('>I', p[:4])[0] == len(p) | rle, name
    assert len(rf.pack(bytes(3000))) < 100 and len(rf.pack(b'abc' * 500)) < 100
    assert len(rf.pack(bytes(60000), True)) < len(rf.pack(bytes(60000)))
    with pytest.raises(ValueError, match='nothing to pack'):
        rf.pack(b'')


@pytest.mark.parametrize('n', list(range(1, 40)) + [63, 64, 65, 255, 256, 257])
def test_round_trip_of_every_small_length(rnd, n):
    d = rnd(n)
    r = rf.info(rf.pack(d))
    assert r['data'] == d and r['exact']
    d = bytes([n & 255]) * n
    assert rf.unpack(rf.pack(d)) == d
    assert rf.unpack(rf.pack(d, True)) == d


def rle_buffer(read):
    """The LZ output of a run-length stream given in its READING order (the length and the markers first)."""
    body = bytes(read[::-1])
    n = len(body) + 3
    return bytes((n >> 16, (n >> 8) & 255, n & 255)) + body[3:] + bytes((body[2], body[1], body[0]))


M1, M2, M3, M4 = 0xf1, 0xf2, 0xf3, 0xf4


def test_run_length_pass_codes():
    # the result from its end: 300 x 40 (16-bit count), 30, FF FF, 00 00, 3 x 20, 5 x 10
    read = [0, 1, 0x39, M1, M2, M3, M4, M1, 0x40, 2, 0x01, 0x2b, 0x30, M4, M3, M2, 0x20, M1, 0x10, 4]
    want = b'\x10' * 5 + b'\x20' * 3 + b'\x00\x00\xff\xff\x30' + b'\x40' * 300
    buf = rle_buffer(read)
    # the code of the result's first bytes is the stream's first three bytes: they sit at the stream's end and the
    # stream's end (24 bits) takes their place
    assert buf[:3] == bytes((0, 0, len(buf))) and buf[-3:] == bytes((M1, 0x10, 4))
    assert rf.unpack_rle(buf) == (want, 0)
    assert rf.unpack_rle(buf + b'\x99' * 500) == (want, 0)            # an LZ output longer than the stream
    # counts 0, 1, 3 and 255: 1, 2, 4 and 256 times; a marker value itself goes as a run of one
    read = [0, 1, 0x08, M1, M2, M3, M4, M1, M1, 0, M1, 0x77, 1, M1, M2, 0, M1, 0x66, 3, M1, 0x55, 255]
    assert rf.unpack_rle(rle_buffer(read)) == (b'\x55' * 256 + b'\x66' * 4 + bytes([M2]) + b'\x77\x77' + bytes([M1]), 0)
    # equal markers: the first one's meaning wins (the order of the original's compares)
    out, left = rf.unpack_rle(rle_buffer([0, 0, 24, 0x80, 0x80, 0x80, 0x81, 0x81, 0x80, 0x09, 0, 0x80, 0x33, 20]))
    assert (out, left) == (b'\x33' * 21 + b'\x09\xff\xff', 0)
    with pytest.raises(rf.FormatError, match='a run leaves the output'):
        rf.unpack_rle(rle_buffer([0, 0, 40, M1, M2, M3, M4, M1, 0x20, 37, M2, 0x21]))    # 38 bytes, then 3 into 2
    with pytest.raises(rf.FormatError, match='ran out'):
        rf.unpack_rle(rle_buffer([0, 0, 9, M1, M2, M3, M4, 0x20, 0x21]))
    with pytest.raises(rf.FormatError, match='ends at'):
        rf.unpack_rle(b'\x00\x00\x09' + bytes(20))
    with pytest.raises(rf.FormatError, match='ends at'):
        rf.unpack_rle(b'\x00\x01\x00' + bytes(20))
    with pytest.raises(rf.FormatError, match='too short'):
        rf.unpack_rle(bytes(9))
    with pytest.raises(rf.FormatError, match='over the limit'):
        rf.unpack_rle(rle_buffer([0xff, 0xff, 0xff, M1, M2, M3, M4, 1, 2, 3]), max_output=1 << 20)


def test_run_length_pass_is_done_in_place():
    # four runs of one byte, three stream bytes each, for a result of four bytes: the first byte written lands on
    # the third code's count before it is read - the original reads the new value (1: two bytes) and so does the kit
    read = [0, 0, 4, M1, M2, M3, M4, M1, 0x01, 0, M1, 0xbb, 0, M1, 0xcc, 0, M1, 0xdd, 0]
    assert rf.unpack_rle(rle_buffer(read)) == (b'\xcc\xcc\xbb\x01', 3)
    # the test encoder refuses data whose stream cannot be decoded in place
    with pytest.raises(ValueError, match='in place'):
        rf.pack(bytes(range(256)), True)
    assert rf.unpack(rf.pack(bytes(range(256)))) == bytes(range(256))


def test_rejects_bad_blocks(rnd, monkeypatch):
    d = rnd(40) + b'reflections' * 30 + rnd(40)
    p = rf.pack(d)
    assert rf.header(b'') is None and rf.header(bytes(64)) is None
    assert rf.header(p[:-4]) is None                                     # the block's length reaches behind the data
    assert rf.header(struct.pack('>3I', 14, 5, 1)) is None               # not a whole number of longs
    assert rf.header(struct.pack('>3I', 12, 0, 1)) is None               # an output of 0 bytes
    assert rf.header(struct.pack('>2I', 8, 1)) is None
    for call in (rf.unpack, rf.unpack_lz, rf.info):
        with pytest.raises(rf.FormatError, match='no Reflections block'):
            call(p[:-4])
    with pytest.raises(rf.FormatError, match='over the limit'):
        rf.unpack(p, max_output=len(d) - 1)
    with pytest.raises(rf.FormatError, match='no end marker'):
        rf.unpack(p[:-12] + bytes(4) + p[-8:])
    bad = bytearray(p)
    bad[-8:-4] = struct.pack('>I', len(d) + 1)                           # one byte more than the stream gives
    with pytest.raises(rf.FormatError):
        rf.unpack(bytes(bad))
    w8 = [(1, 1), (1, 1)]
    with pytest.raises(rf.FormatError, match='ran out'):
        lz([(3, 3)] + LIT(1, 2), 3)
    with pytest.raises(rf.FormatError, match='ran out'):
        lz([(1, 3)] + LIT(1), 2)                                         # the output is not full and nothing follows
    with pytest.raises(rf.FormatError, match='literal run leaves'):
        lz([(3, 3)] + LIT(1, 2, 3), 2)
    with pytest.raises(rf.FormatError, match='copy leaves'):
        lz([(2, 3)] + LIT(1, 2) + [(2, 2)] + w8 + [(1, 8)] + [(0, 3)], 5)   # 4 bytes into the 3 that are left
    with pytest.raises(rf.FormatError, match='copy leaves'):
        lz([(2, 3)] + LIT(1, 2) + [(0, 2), (3, 8)] + [(0, 3)], 4)          # the source above the output's end
    with pytest.raises(rf.FormatError, match='distance 0'):
        lz([(2, 3)] + LIT(1, 2) + [(0, 2), (0, 8)] + [(0, 3)], 4)
    # bits left over are measured, not an error: the caller decides (scan takes exact blocks only)
    blk = rf.pack_fields([(2, 3)] + LIT(1, 2) + [(0, 32), (0, 5)], 2)
    r = rf.info(blk)
    assert r['data'] == b'\x02\x01' and r['bits_left'] == 37 and not r['exact']
    monkeypatch.setattr(rf, 'MAX_LITERALS', 100)
    with pytest.raises(ValueError, match='literal run of 200 bytes'):
        rf.pack(bytes(range(200)))


def test_length_fields_do_not_drive_the_work(rnd):
    # a header that claims a megabyte with a stream of a few bits fails at once (scan tries many offsets)
    blk = rf.pack_fields([(1, 3)] + LIT(1), 1 << 20)
    with pytest.raises(rf.FormatError, match='ran out'):
        rf.unpack(blk)
    with pytest.raises(rf.FormatError, match='over the limit'):
        rf.unpack(rf.pack_fields([(1, 3)] + LIT(1), 1 << 30))


def test_scan_finds_exact_blocks_only(rnd):
    d1 = rnd(60) + b'shadow' * 80 + bytes(300) + rnd(60)
    d2 = bytes(40) + b'beast ' * 50 + b'\xff' * 500
    b1, b2 = rf.pack(d1), rf.pack(d2, True)
    damaged = bytearray(b1)
    damaged[-8:-4] = struct.pack('>I', len(d1) + 1)
    loose = rf.pack_fields(rf._lz_fields(d1) + [(0, 32)], len(d1))        # unpacks, a long is left unread
    assert rf.info(loose)['data'] == d1 and not rf.info(loose)['exact']
    img = rnd(1000) + b1 + rnd(999) + b'\x00' + bytes(damaged) + rnd(64) + loose + rnd(130) + b2 + rnd(500)
    at1 = 1000
    at2 = at1 + len(b1) + 1000 + len(damaged) + 64 + len(loose) + 130
    hits = scan.reflections_blocks(img)
    assert hits == [{'offset': at1, 'packed': len(b1), 'lz': len(d1), 'rle': False, 'unpacked': len(d1), 'end': at1 + len(b1), 'verified': True},
                    {'offset': at2, 'packed': len(b2), 'lz': rf.info(b2)['lz'], 'rle': True, 'unpacked': len(d2), 'end': at2 + len(b2), 'verified': True}]
    rep = scan.scan(img)
    assert rep['reflections'] == hits
    txt = scan.format_report(rep)
    assert 'reflections blocks (full unpack ok, both streams used up exactly): 2' in txt
    assert '%08x  packed %6d -> unpacked %6d  end %08x  LZ\n' % (at1, len(b1), len(d1), at1 + len(b1)) in txt
    assert 'LZ %d + run-length pass' % rf.info(b2)['lz'] in txt
    # nothing found: the report keeps its earlier shape
    quiet = scan.scan(rnd(5000) + bytes(3000) + struct.pack('>8I', 12, 16, 20, 24, 1, 2, 3, 4) * 40)
    assert quiet['reflections'] == [] and 'reflections' not in scan.format_report(quiet)
    # a block at an odd offset is found with align 1 only
    assert scan.reflections_blocks(b'\x07' + b1) == [] and scan.reflections_blocks(b'\x07' + b1, align=1)[0]['offset'] == 1
    assert scan.reflections_blocks(rf.pack(b'tiny')) == []                # under 16 bytes: not reported
    assert scan.reflections_blocks(b'') == [] and scan.reflections_blocks(bytes(11)) == []


def test_cli_and_mcp(tmp_path, rnd, capsys):
    from arek import cli, mcp_server
    d = b'level' * 400 + rnd(300) + bytes(700)
    blk = rf.pack(d, True)
    img = tmp_path / 'img.bin'
    img.write_bytes(bytes(100) + blk + rnd(50))
    out = tmp_path / 'out.bin'
    assert cli.main(['refl', str(img), '-o', str(out), '--offset', '100']) in (0, None)
    assert out.read_bytes() == d
    err = capsys.readouterr().err
    assert 'Reflections: block %d bytes -> %d bytes (LZ %d, then the run-length pass), both streams used up exactly' % (
        len(blk), len(d), rf.info(blk)['lz']) in err
    loose = tmp_path / 'loose.bin'
    loose.write_bytes(rf.pack_fields(rf._lz_fields(d) + [(0, 32)], len(d)))
    assert cli.main(['refl', str(loose), '-o', str(out)]) in (0, None)
    err = capsys.readouterr().err
    assert out.read_bytes() == d and 'WARNING: 32 bits and 0 run-length bytes left unread' in err and '(LZ %d)' % len(d) in err
    assert cli.main(['scan', str(img)]) in (0, None)
    assert '%08x  packed %6d -> unpacked %6d' % (100, len(blk), len(d)) in capsys.readouterr().out
    r = mcp_server.unpack(str(img), str(tmp_path / 'o2.bin'), 'auto', '100')
    assert r == {'out': str(tmp_path / 'o2.bin'), 'bytes': len(d), 'checksum_ok': True, 'kind': 'reflections',
                 'packed': len(blk), 'lz': rf.info(blk)['lz'], 'rle': True, 'end': 100 + len(blk)}
    assert (tmp_path / 'o2.bin').read_bytes() == d
    for kind in ('reflections', 'refl'):
        r = mcp_server.unpack(str(loose), str(tmp_path / 'o3.bin'), kind)
        assert r['kind'] == 'reflections' and r['checksum_ok'] is False and (tmp_path / 'o3.bin').read_bytes() == d
    assert mcp_server.scan_packed(str(img))['reflections'][0]['offset'] == 100
    # auto keeps its earlier answers: a Bytekiller block stays a Bytekiller block, bytes that are nothing fail as before
    from arek.packers import bytekiller
    bk = tmp_path / 'bk.bin'
    bk.write_bytes(bytekiller.pack_b_literal(d[:300]))
    r = mcp_server.unpack(str(bk), str(tmp_path / 'o4.bin'), 'auto')
    assert r['kind'] == 'bytekiller_b' and (tmp_path / 'o4.bin').read_bytes() == d[:300]
    junk = tmp_path / 'junk.bin'
    junk.write_bytes(rnd(64))
    with pytest.raises(ValueError):
        mcp_server.unpack(str(junk), str(tmp_path / 'o5.bin'), 'auto')


# ----------------------------------------------------------------- 1.14.0: the run-length stream alone (SOTB3 KIT-GAP G15)
# the example of the game's agent: markers F1 F2 F3 F4, result 11 00 00 22 22 22 FF FF
ALONE = bytes.fromhex('00000ff2f4f4f3f2f108000022f311')
ALONE_OUT = bytes.fromhex('1100002222 22ffff'.replace(' ', ''))


def test_a_run_length_stream_that_stands_alone(rnd):
    """Shadow of the Beast III's loader calls the run-length routine by itself for 48 of the game's 79 files (maps,
    zone lists, tiles and code inside PowerPacker files): the file is the run-length buffer, its first three bytes
    the stream's end, and 0-3 bytes may follow the stream. The decoder is the LZ block's second stage."""
    assert rf.rle_header(ALONE) == {'packed': 15, 'unpacked': 8} and rf.header(ALONE) is None
    want = {'packed': 15, 'rle': True, 'lz': None, 'end': 15, 'bits_left': 0, 'bytes_left': 0, 'unpacked': 8, 'exact': True, 'data': ALONE_OUT}
    assert rf.rle_info(ALONE) == want and rf.info_auto(ALONE) == want
    for pad in (1, 2, 3, 40):                                          # bytes behind the stream are not the stream's
        assert rf.rle_info(ALONE + rnd(pad)) == want
    assert rf.rle_info(rnd(7) + ALONE + rnd(9), 7) == dict(want, end=22)
    # the test encoder's run-length stream is this very form
    for d in (b'map ' * 300 + bytes(900) + b'\xff' * 70000 + rnd(200), bytes(5312), rnd(40) + b'\x07' * 3 + b'\x00\x00\xff\xff'):
        blk = rf.pack_rle(d)
        r = rf.rle_info(blk)
        assert r['data'] == d and r['exact'] and r['packed'] == len(blk) == r['end'] and rf.rle_fits(blk)
        assert rf.info_auto(blk + b'\x00') == r
    # the two forms tell themselves apart: an LZ block stays an LZ block
    d = b'beast' * 200 + rnd(100)
    for rle in (False, True):
        blk = rf.pack(d, rle)
        assert rf.info_auto(blk) == rf.info(blk) and rf.info_auto(blk)['lz'] is not None
    loose = rf.pack_fields(rf._lz_fields(d) + [(0, 32)], len(d))          # an LZ block that is not exact: as info gives it
    assert rf.info_auto(loose) == rf.info(loose) and not rf.info_auto(loose)['exact']
    # a stream with a code left unread is decoded and told so; by itself it is not taken for a block
    read = [0, 0, 2, M1, M2, M3, M4, M3, 0x55]
    left = rle_buffer(read)
    r = rf.rle_info(left)
    assert (r['data'], r['bytes_left'], r['exact']) == (b'\x00\x00', 1, False) and not rf.rle_fits(left)
    with pytest.raises(rf.FormatError, match='no Reflections block'):
        rf.info_auto(left)
    for bad in (b'', bytes(9), bytes(40), b'\x00\x00\x09' + bytes(20), b'\x00\x01\x00' + bytes(20), rnd(64)):
        assert rf.rle_header(bad) is None and not rf.rle_fits(bad)
        with pytest.raises(rf.FormatError, match='no run-length stream'):
            rf.rle_info(bad)
    with pytest.raises(rf.FormatError):
        rf.info_auto(rnd(64))


def test_the_quick_walk_agrees_with_the_decoder(rnd):
    """``rle_fits`` (a walk over the codes that writes nothing, the scan's test of an offset) against the decoder on
    valid streams, on the same with one bit turned, and on streams with equal or tiny markers."""
    import random
    r = random.Random(15)
    n = exact = 0
    for k in range(1500):
        if k % 2:
            d = bytes(r.choice([0, 0, 0xff, 0xff, 7, 7, 7, r.randrange(256)]) for _ in range(r.randrange(1, 300)))
            buf = bytearray(rf.pack_rle(d))
            if k % 4 == 3 and len(buf) > 12:
                buf[r.randrange(3, len(buf))] ^= 1 << r.randrange(8)
            buf = bytes(buf)
        else:
            m = [r.randrange(4) for _ in range(4)] if k % 3 == 0 else [M1, M2, M3, M4]
            size = r.randrange(1, 400)
            buf = rle_buffer([size >> 16, (size >> 8) & 255, size & 255] + m
                             + [r.choice(m + [2, 2, 0, 1, 255] + [r.randrange(256)] * 6) for _ in range(r.randrange(1, 60))])
        try:
            out, left = rf.unpack_rle(buf)
            ok = left == 0
        except rf.FormatError:
            ok = False
        if ok:                                                         # a stream that is exact always passes the walk
            assert rf.rle_fits(buf), buf.hex()
            exact += 1
        n += rf.rle_fits(buf) == ok
    assert exact > 500 and n >= 1495                                   # the walk may pass a stream whose result overwrites unread codes
    # that case: decoded in place the first result byte lands on a count not read yet (see the in-place test above)
    read = [0, 0, 4, M1, M2, M3, M4, M1, 0x01, 0, M1, 0xbb, 0, M1, 0xcc, 0, M1, 0xdd, 0]
    assert rf.rle_fits(rle_buffer(read)) and rf.unpack_rle(rle_buffer(read))[1] == 3


def test_scan_finds_a_file_that_is_one_run_length_stream(rnd):
    d = b'zone' * 100 + bytes(600) + rnd(80) + b'\xff' * 400
    blk = rf.pack_rle(d)
    hit = {'offset': 0, 'packed': len(blk), 'unpacked': len(d), 'end': len(blk), 'verified': True}
    for pad in range(4):                                               # the disk's rounding, PowerPacker's output
        assert scan.reflections_rle_blocks(blk + bytes(pad)) == [hit]
    assert scan.reflections_rle_blocks(blk + bytes(4)) == []           # more behind it: not a file that is one stream ...
    assert scan.reflections_rle_blocks(blk + bytes(4), deep=True) == [hit]     # ... a stream in a larger image, with deep
    img = rnd(1000) + blk + rnd(777)
    assert scan.reflections_rle_blocks(img) == []
    assert scan.reflections_rle_blocks(img, deep=True) == [dict(hit, offset=1000, end=1000 + len(blk))]
    assert scan.reflections_rle_blocks(b'\x07' + blk, deep=True) == [] and scan.reflections_rle_blocks(b'\x07' + blk, align=1, deep=True)[0]['offset'] == 1
    assert scan.reflections_rle_blocks(rf.pack_rle(b'tiny')) == []     # under 16 bytes: not reported
    damaged = bytearray(blk)
    damaged[len(blk) - 6] ^= 1                                         # the result's length: one more byte than the codes give
    assert scan.reflections_rle_blocks(bytes(damaged)) == [] and scan.reflections_rle_blocks(bytes(damaged), deep=True) == []
    assert scan.reflections_rle_blocks(b'') == [] and scan.reflections_rle_blocks(bytes(9)) == [] and scan.reflections_rle_blocks(rnd(5000), deep=True) == []
    rep = scan.scan(blk + b'\x00')
    assert rep['reflections_rle'] == [hit] and rep['reflections'] == []
    txt = scan.format_report(rep)
    assert 'reflections run-length streams (no LZ stage; full unpack ok, the stream used up exactly): 1' in txt
    assert '%08x  packed %6d -> unpacked %6d  end %08x' % (0, len(blk), len(d), len(blk)) in txt
    quiet = scan.scan(rnd(5000) + bytes(3000))                         # nothing found: the report keeps its earlier shape
    assert quiet['reflections_rle'] == [] and 'run-length streams' not in scan.format_report(quiet)
    lz = rf.pack(d, True)                                              # an LZ block is not reported as a stream, and the other way round
    assert scan.scan(lz)['reflections_rle'] == [] and len(scan.scan(lz)['reflections']) == 1
    assert scan.scan(img, deep=True)['reflections_rle'][0]['offset'] == 1000


def test_cli_and_mcp_take_the_stream_alone(tmp_path, rnd, capsys):
    from arek import cli, mcp_server
    d = b'world' * 300 + bytes(500) + rnd(120)
    blk = rf.pack_rle(d)
    f = tmp_path / 'f20'
    f.write_bytes(blk + b'\x00\x00')
    out = tmp_path / 'out.bin'
    for extra in ([], ['--rle']):
        assert cli.main(['refl', str(f), '-o', str(out)] + extra) in (0, None)
        assert out.read_bytes() == d
        assert 'Reflections: run-length stream %d bytes -> %d bytes (no LZ stage), the stream used up exactly' % (len(blk), len(d)) in capsys.readouterr().err
    img = tmp_path / 'img.bin'
    img.write_bytes(rnd(64) + blk + rnd(10))
    assert cli.main(['refl', str(img), '-o', str(out), '--offset', '64']) in (0, None) and out.read_bytes() == d
    capsys.readouterr()
    left = tmp_path / 'left.bin'
    left.write_bytes(rle_buffer([0, 0, 2, M1, M2, M3, M4, M3, 0x55]))
    assert cli.main(['refl', str(left), '-o', str(out), '--rle']) in (0, None)
    assert out.read_bytes() == b'\x00\x00' and 'WARNING: 1 run-length bytes left unread' in capsys.readouterr().err
    assert cli.main(['scan', str(f)]) in (0, None)
    assert 'reflections run-length streams' in capsys.readouterr().out
    r = mcp_server.unpack(str(f), str(tmp_path / 'o2.bin'), 'auto')
    assert r == {'out': str(tmp_path / 'o2.bin'), 'bytes': len(d), 'checksum_ok': True, 'kind': 'reflections_rle',
                 'packed': len(blk), 'lz': None, 'rle': True, 'end': len(blk)}
    assert (tmp_path / 'o2.bin').read_bytes() == d
    for kind in ('reflections', 'refl', 'reflections_rle'):
        r = mcp_server.unpack(str(img), str(tmp_path / 'o3.bin'), kind, '64')
        assert r['kind'] == 'reflections_rle' and r['end'] == 64 + len(blk) and (tmp_path / 'o3.bin').read_bytes() == d
    lz = tmp_path / 'lz.bin'
    lz.write_bytes(rf.pack(d, True))
    assert mcp_server.unpack(str(lz), str(tmp_path / 'o4.bin'), 'reflections')['kind'] == 'reflections'
    with pytest.raises(ValueError, match='no run-length stream'):
        mcp_server.unpack(str(lz), str(tmp_path / 'o5.bin'), 'reflections_rle')
    assert mcp_server.scan_packed(str(f))['reflections_rle'][0]['unpacked'] == len(d)
