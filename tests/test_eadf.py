"""1.16.0 (Shadow of the Beast III, KIT-GAP G16): extended ADF (UAE-1ADF) - tracks as AmigaDOS sectors or as the raw MFM the
head reads. The Python side (arek.eadf: what an image holds, a standard track's MFM, an ADF wrapped into the format) and the
host's floppy model reading such an image: a wrapped disk reads byte for byte and clock for clock like the plain one, a
track of a game's own format (one sync word, a block, a length of its own) comes as it is stored. Synthetic data only."""
import os
import random
import struct
import subprocess

import pytest

from arek import adf, bus, eadf, host
from arek.headless import shot, trace
from arek.m68k import recomp

from test_host_floppy import LOADER, _sectors

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)


def mfm_valid(rnd, n, prev=0x89):
    """n bytes that are valid MFM (random data bits with their clock bits): the sync word cannot stand in them."""
    out = bytearray()
    for _ in range(n):
        v = rnd.randrange(256) & 0x55
        inv = ((v << 1) & 0xff) | (v >> 1) | ((prev << 7) & 0xff)
        prev = v | (inv ^ 0xaa)
        out.append(prev)
    return bytes(out)


def test_what_an_image_holds(tmp_path, capsys):
    rnd = random.Random(16)
    image = bytes(rnd.randrange(256) for _ in range(adf.SIZE))
    raw5 = b'\xaa' * 100 + b'\x44\x89' + mfm_valid(rnd, 8000)
    tl = [(0, adf.track(image, 0), None), (1, eadf.encode_track(adf.track(image, 1), 1), None), (1, raw5, 8 * len(raw5) - 3), (1, bytes(12668), 0)]
    img = eadf.build(tl)
    assert img[:12] == b'UAE-1ADF' + struct.pack('>HH', 0, 4) and eadf.is_eadf(img) and not eadf.is_eadf(image)
    ts = eadf.tracks(img)
    assert [(t['type'], t['stored'], t['bits']) for t in ts] == [(0, 5632, 45056), (1, 12668, 101344), (1, 8102, 64813), (1, 12668, 0)]
    assert ts[0]['offset'] == 12 + 48 and ts[1]['offset'] == ts[0]['offset'] + 5632 and len(img) == ts[3]['offset'] + 12668
    assert eadf.track(img, 0) == adf.track(image, 0) and eadf.track(img, 2) == raw5 and eadf.track(img, 3) == b''
    rec = eadf.info(img, 'x.adf')
    assert (rec['tracks'], rec['sector_tracks'], rec['mfm_tracks'], rec['other_types']) == (4, 1, 3, [])
    assert [(g['type'], g['bits'], g['tracks']) for g in rec['lengths']] == [('sectors', 45056, 1), ('mfm', 101344, 1), ('mfm', 64813, 1), ('mfm', 0, 1)]
    assert 'UAE-1ADF' in eadf.format_info(rec) and '1 of AmigaDOS sectors (type 0), 3 of raw MFM (type 1)' in eadf.format_info(rec)
    # a standard track's MFM: 11 sectors, two sync words each, nowhere else; the one of a game's own format has one
    assert eadf.sync_count(eadf.track(img, 1)) == 22 and eadf.sync_count(raw5, 64813) == 1 and eadf.sync_count(b'\x44\x89') == 1
    assert eadf.sync_count(b'\x89' + bytes(10) + b'\x44') == 1               # across the ring's end
    for bad, why in ((b'UAE-1ADF' + bytes(3), 'cut off'), (b'UAE-1ADF' + struct.pack('>HH', 0, 200), 'do not fit'),
                     (img[:-1], 'runs past'), (b'DOS\x00' + bytes(100), 'not an extended ADF')):
        with pytest.raises(eadf.EADFError, match=why):
            eadf.tracks(bad)
    with pytest.raises(eadf.EADFError, match='do not fit'):
        eadf.build([(1, bytes(4), 40)])
    with pytest.raises(eadf.EADFError, match='out of range'):
        eadf.track(img, 4)
    # an ADF wrapped: 160 tracks, the first as sectors, the rest as their MFM
    w = eadf.wrap(image)
    wt = eadf.tracks(w)
    assert len(wt) == 160 and [t['type'] for t in wt[:3]] == [0, 1, 1] and all(t['bits'] == 101344 for t in wt[1:])
    assert eadf.track(w, 0) == adf.track(image, 0) and eadf.track(w, 159) == eadf.encode_track(adf.track(image, 159), 159)
    assert len(eadf.wrap(image, raw=lambda n: False)) == 12 + 12 * 160 + adf.SIZE
    # the commands: the emulator's disk check lets the file through, arek adf names it
    p = tmp_path / 'orig.adf'
    p.write_bytes(img)
    assert shot.check_disk({}, str(p)) == str(p) and shot.insert_event('df0 insert %s' % p) == 'df0 insert "%s"' % p
    q = tmp_path / 'short.adf'
    q.write_bytes(bytes(1000))
    with pytest.raises(Exception, match='UAE-1ADF'):
        shot.check_disk({}, str(q))
    from arek import cli
    assert cli.main(['adf', 'info', str(p)]) in (0, None)
    assert '4 tracks: 1 of AmigaDOS sectors (type 0), 3 of raw MFM (type 1)' in capsys.readouterr().out
    assert cli.main(['adf', 'track', str(p), '-n', '2', '-o', str(tmp_path / 't2.bin')]) in (0, None)
    assert (tmp_path / 't2.bin').read_bytes() == raw5 and 'raw MFM, 64813 bits' in capsys.readouterr().err
    with pytest.raises(SystemExit, match='extended ADF'):
        cli.main(['adf', 'map', str(p)])


@pytest.fixture(scope='module')
def loader(tmp_path_factory):
    """The loader of test_host_floppy (motor on, wait for /RDY, read $700 words of track 0 behind the sync word into $10000)
    as a host; run(image) -> (colour clocks to the tick, the $E00 bytes read, the 8 bytes behind them)."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path_factory.mktemp('eadf')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(LOADER) // 2] = bytes.fromhex(LOADER)
    img[0x1100:0x1102] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True)
    (d / 'game.c').write_text(src)
    exe = d / 'host_trace'
    subprocess.run([cc, '-O1', '-I', BUS, '-I', HOST, '-I', str(d), '-DGAME_SRC="game.c"', '-DTICK_PC=0x105eu', '-DHOST_IPL_MODEL=1',
                    '-DHOST_FLOPPY=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001100', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = d / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    count = [0]

    def run(image):
        count[0] += 1
        disk, out = d / ('disk%d.adf' % count[0]), d / ('o%d.vtr' % count[0])
        disk.write_bytes(image)
        r = subprocess.run([str(exe), str(st), str(out), '40', '--full'], capture_output=True, text=True, timeout=120, env=dict(os.environ, HOST_ADF0=str(disk)))
        assert r.returncode == 0, r.stderr
        recs = [x for x in trace.records(str(out)) if x['pc'] == 0x105e]
        assert len(recs) == 1, (len(recs), r.stderr[-300:])
        rec = recs[0]
        return ((rec['frame'] - 100) * 313 * 227 + rec['v'] * 227 + rec['h'], rec['ranges'][0][0x10000:0x10000 + 0xe00], rec['ranges'][0][0x10e00:0x10e08])
    return run


def test_a_wrapped_disk_reads_like_the_plain_one(loader):
    """Track 0 as sectors (type 0) and as the MFM of its sectors (type 1): the host's read of it - the bytes and the colour
    clock it ends in - is the plain ADF's. The second also says that arek.eadf.encode_track is hfl_encode."""
    rnd = random.Random(7)
    image = bytes(rnd.randrange(256) for _ in range(adf.SIZE))
    plain = loader(image)
    got = _sectors(plain[1])
    assert len(got) >= 2 and all(data == image[s * 512:(s + 1) * 512] for s, (info, data) in got.items())
    assert loader(eadf.wrap(image)) == plain                             # track 0 as sectors
    assert loader(eadf.wrap(image, raw=lambda n: True)) == plain         # track 0 as raw MFM
    assert plain[2] == bytes(8)


def test_a_track_of_a_games_own_format_is_read_as_it_is_stored(loader):
    """One sync word a track and a block behind it, the track shorter than a standard one and the block running over
    its end: the words behind the sync come as stored, round the track's own length."""
    rnd = random.Random(16)
    image = bytes(rnd.randrange(256) for _ in range(adf.SIZE))
    length, at = 9000, 6400                                              # the sync word 2 600 bytes before the track's end, $E00 are read
    body = mfm_valid(rnd, length)
    trk = bytearray(body)
    trk[at:at + 2] = b'\x44\x89'
    trk[at - 2:at] = b'\xaa\xaa'
    assert eadf.sync_count(bytes(trk)) == 1
    tl = [(1, bytes(trk), None)] + [(0, adf.track(image, n), None) for n in range(1, 160)]
    t, buf, tail = loader(eadf.build(tl))
    ring = bytes(trk[at + 2:]) + bytes(trk)
    assert buf == ring[:0xe00] and tail == bytes(8), (buf[:16].hex(), ring[:16].hex())
    # the same block on a standard-length track and on a longer one: the same words; the turn is as long as the track
    for ln in (12668, 15000):
        trk2 = bytearray(mfm_valid(rnd, ln))
        trk2[at - 2:at + 2] = b'\xaa\xaa\x44\x89'
        t2, buf2, _ = loader(eadf.build([(1, bytes(trk2), None)] + tl[1:]))
        assert buf2 == (bytes(trk2[at + 2:]) + bytes(trk2))[:0xe00]
    # bits that do not fill the last byte (3 short): the byte's low bits are the track's first ones, the next turn starts at
    # bit 0 again (measured on the emulator)
    _, buf3, _ = loader(eadf.build([(1, bytes(trk), 8 * length - 3)] + tl[1:]))
    last = (trk[length - 1] & 0xf8) | (trk[0] >> 5)                     # 5 bits of its own, 3 of the track's start
    want = bytearray(ring[:0xe00])
    want[length - at - 3] = last
    assert buf3 == bytes(want) and last != trk[length - 1]
    # a track of 16 000 bytes or more is not read (the emulator takes such an image for an HD disk and refuses it)
    long_trk = bytearray(mfm_valid(rnd, 16000))
    long_trk[at - 2:at + 2] = b'\xaa\xaa\x44\x89'
    with pytest.raises(AssertionError):
        loader(eadf.build([(1, bytes(long_trk), None)] + tl[1:]))
    # a track the image holds no bit of reads as zeros: no sync word ever comes, the loader never ends its read
    with pytest.raises(AssertionError):
        loader(eadf.build([(1, bytes(12668), 0)] + tl[1:]))


AHD_MAIN = r"""
#include <stdint.h>
#include <stdio.h>
static uint8_t MEM[0x10000];
typedef struct { uint32_t d[8], a[8]; } M68;
static void wr8_raw(uint32_t a, uint8_t v) { MEM[a & 0xffff] = v; }
static uint8_t rd8_raw(uint32_t a) { return MEM[a & 0xffff]; }
#include "arek_host_disk.h"
int main(int argc, char **argv) {
    (void)argc; ahd_set_file(0, argv[1]);
    long sec = atol(argv[2]); int n = atoi(argv[3]), ok = ahd_read(0, sec, n, 0x100);
    printf("%d %ld ", ok, AHD_FAIL); for (int i = 0; i < n * 512; i++) printf("%02x", MEM[0x100 + i]); printf("\n");
    return 0;
}
"""


def test_sector_reads_of_an_extended_adf(tmp_path):
    """ahd_read (a game's read routine replaced by an extern): the sectors of an extended ADF's sector tracks are read as
    an ADF's; a read that touches a track of raw MFM fails whole - there are no sectors to give."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    (tmp_path / 'ahd.c').write_text(AHD_MAIN)
    exe = tmp_path / 'ahd'
    subprocess.run([cc, '-O1', '-w', '-I', HOST, str(tmp_path / 'ahd.c'), '-o', str(exe)], check=True)
    rnd = random.Random(3)
    image = bytes(rnd.randrange(256) for _ in range(adf.SIZE))

    def read(img, sec, n):
        p = tmp_path / 'd.adf'
        p.write_bytes(img)
        ok, fail, data = subprocess.run([str(exe), str(p), str(sec), str(n)], capture_output=True, text=True, check=True).stdout.split(' ')
        return int(ok), int(fail), bytes.fromhex(data.strip())
    want = image[5 * 512:8 * 512]
    assert read(image, 5, 3) == (1, 0, want)
    mixed = eadf.wrap(image)                                             # track 0 sectors, the rest raw MFM
    assert read(mixed, 5, 3) == (1, 0, want)
    assert read(mixed, 10, 2) == (0, 1, bytes(1024))                     # sector 11 lies on a raw track: nothing is copied
    sectors = eadf.wrap(image, raw=lambda n: False)
    assert read(sectors, 10, 3) == (1, 0, image[10 * 512:13 * 512])      # across two sector tracks
    assert read(sectors, 1759, 1) == (1, 0, image[-512:]) and read(sectors, 1759, 2)[:2] == (0, 1) and read(image, 1759, 2)[:2] == (0, 1)
