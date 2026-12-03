"""1.0.53: drive DF0 and the disk controller (arek_host_floppy.h, -DHOST_FLOPPY=1) - a game that reads the disk with its
own loader. Synthetic: a random disk image, a loader of forty instructions."""
import os
import random
import struct
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import recomp

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)

LOADER = (
    '4df900dff000'              # 1000 lea $dff000,a6
    '41f900bfd100'              # 1006 lea $bfd100,a0          CIA-B PRB
    '10bc007f'                  # 100c move.b #$7f,(a0)        /MTR low
    '10bc0077'                  # 1010 move.b #$77,(a0)        /SEL0 low: the motor is latched on
    '0839000500bfe001'          # 1014 btst #5,$bfe001         /RDY?
    '66f6'                      # 101c bne.s 1014
    '3d7c4489007e'              # 101e move.w #$4489,$7e(a6)   DSKSYNC
    '3d7c9500009e'              # 1024 move.w #$9500,$9e(a6)   ADKCON: SET MFMPREC WORDSYNC FAST
    '3d7c82100096'              # 102a move.w #$8210,$96(a6)   DMACON: SET DMAEN DSKEN
    '2d7c000100000020'          # 1030 move.l #$10000,$20(a6)  DSKPT
    '3d7c0002009c'              # 1038 move.w #2,$9c(a6)       INTREQ: clear DSKBLK
    '3d7c40000024'              # 103e move.w #$4000,$24(a6)   DSKLEN: off
    '3d7c87000024'              # 1044 move.w #$8700,$24(a6)
    '3d7c87000024'              # 104a move.w #$8700,$24(a6)   twice: the read starts ($700 words)
    '082e0001001f'              # 1050 btst #1,$1f(a6)         INTREQR: DSKBLK?
    '67f8'                      # 1056 beq.s 1050
    '3d7c40000024'              # 1058 move.w #$4000,$24(a6)
    '4e71'                      # 105e nop                     the tick: once
    '52b84010' '60fa'           # 1060 addq.l #1,$4010; bra.s 1060
)


def _mfm_long(buf, at):
    odd, even = struct.unpack('>II', buf[at:at + 8])
    return ((odd & 0x55555555) << 1) | (even & 0x55555555)


def _sectors(buf):
    """{sector: 512 bytes} of the AmigaDOS sectors whole in a buffer of MFM words (after a sync word each)."""
    out, i = {}, 0
    while i + 1088 <= len(buf):
        if buf[i:i + 2] != b'\x44\x89':
            i += 2
            continue
        while buf[i:i + 2] == b'\x44\x89':
            i += 2
        if i + 1080 > len(buf):
            break
        info = _mfm_long(buf, i)
        data = bytearray(512)
        for k in range(0, 512, 4):
            o = struct.unpack('>I', buf[i + 56 + k:i + 60 + k])[0]
            e = struct.unpack('>I', buf[i + 56 + 512 + k:i + 60 + 512 + k])[0]
            data[k:k + 4] = struct.pack('>I', ((o & 0x55555555) << 1) | (e & 0x55555555))
        out[(info >> 8) & 0xff] = (info, bytes(data))
        i += 1080
    return out


def _loader_run(tmp_path, cc, **env_more):
    """The loader on a disk of random bytes: (the disk, the record at the loader's end)."""
    rnd = random.Random(7)
    adf = bytes(rnd.randrange(256) for _ in range(901120))
    (tmp_path / 'disk.adf').write_bytes(adf)
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(LOADER) // 2] = bytes.fromhex(LOADER)
    img[0x1100:0x1102] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x105eu', '-DHOST_IPL_MODEL=1',
                    '-DHOST_FLOPPY=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001100', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    out = tmp_path / 'o.vtr'
    env = dict(os.environ, HOST_ADF0=str(tmp_path / 'disk.adf'), **env_more)
    r = subprocess.run([str(exe), str(st), str(out), '40', '--full'], capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stderr
    recs = [x for x in trace.records(str(out)) if x['pc'] == 0x105e]
    assert len(recs) == 1, (len(recs), r.stderr[-300:])
    return adf, recs[0]


def test_a_loader_reads_a_track_through_the_controller(tmp_path):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    adf, rec = _loader_run(tmp_path, cc)
    t = (rec['frame'] - 100) * 313 * 227 + rec['v'] * 227 + rec['h']                # colour clocks from the start
    spin = 380e-3 * 28e6 / 8                                                         # the motor: 380 ms
    words = 0x700 * 56 * 2                                                           # $700 words: a byte every 56 colour clocks (vAmiga serves a byte in the colour clock after its 442 master cycles)
    assert spin < t < spin + 12668 * 56 + words + 3000, (t, spin, words)             # at most one turn to the first sync
    buf = rec['ranges'][0][0x10000:0x10000 + 0x700 * 2]
    got = _sectors(buf)
    assert len(got) >= 2, sorted(got)                                                # $E00 bytes hold two or three sectors whole
    for s, (info, data) in got.items():
        assert info >> 24 == 0xff and (info >> 16) & 0xff == 0 and info & 0xff == 11 - s, hex(info)      # track 0, sectors to the gap
        assert data == adf[s * 512:(s + 1) * 512], s
    assert rec['ranges'][0][0x10000 + 0x700 * 2:0x10000 + 0x700 * 2 + 8] == bytes(8)                     # not a word more


def test_fast_loading_gives_the_same_sectors_without_the_drives_time(tmp_path):
    """Kit 1.18.0 (the user's decision of 2026-12-03: loading need not keep the original's time). HOST_FASTLOAD=1 /
    engine_fast_load(1): the motor is at speed at once and the read gets its words at once, through the drive's own
    state machine - the sync word, whole sectors of the track, not a word more; the block's end comes a few hundred
    colour clocks behind the DSKLEN write, where the loader's poll of INTREQR finds it."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    adf, rec = _loader_run(tmp_path, cc, HOST_FASTLOAD='1')
    t = (rec['frame'] - 100) * 313 * 227 + rec['v'] * 227 + rec['h']
    assert 300 < t < 1500, t                                                         # 380 ms of spin-up alone are 1 330 000
    buf = rec['ranges'][0][0x10000:0x10000 + 0x700 * 2]
    got = _sectors(buf)
    assert len(got) >= 2, sorted(got)
    for s, (info, data) in got.items():
        assert info >> 24 == 0xff and (info >> 16) & 0xff == 0 and info & 0xff == 11 - s, hex(info)
        assert data == adf[s * 512:(s + 1) * 512], s
    assert rec['ranges'][0][0x10000 + 0x700 * 2:0x10000 + 0x700 * 2 + 8] == bytes(8)
    assert buf[-8:] != bytes(8)                                                      # the last words came by the drive's clock


SWAP = (LOADER[:LOADER.index('4e71' '52b84010')]          # the first read of track 0 into $10000, as above, up to $105e
        + '4e71'                    # 105e nop                     --hook swap_disk:before - a new image in DF0
        + '13f900bfe00100004020'    # 1060 move.b $bfe001,$4020    /CHNG after the change
        + '2d7c000200000020'        # 106a move.l #$20000,$20(a6)  DSKPT
        + '3d7c0002009c'            # 1072 move.w #2,$9c(a6)
        + '3d7c87000024' '3d7c87000024'   # 1078, 107e: the second read of the same track
        + '082e0001001f' '67f8'     # 1084 btst #1,$1f(a6); beq.s 1084
        + '3d7c40000024'            # 108c move.w #$4000,$24(a6)
        + '4e71'                    # 1092 nop                     the tick
        + '52b84010' '60fa')        # 1094 addq.l #1,$4010; bra.s 1094


def test_a_disk_changed_while_the_game_runs_is_read_at_once_and_raises_chng(tmp_path):
    """1.4.0 (Tower Assault, ABTA KIT-GAP G5): after "INSERT DISK 2" the game reads the disk's identity on track 0; the
    model kept the encoded track of the first disk until the head moved, and knew no /CHNG - the prompt came back for
    ever. A new image in DF0 (ahd_set, engine_set_disk(0, ...)) is a disk change: the next read gives the new disk's
    bytes and /CHNG is low until a step."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    rnd = random.Random(8)
    one = bytes(rnd.randrange(256) for _ in range(901120))
    two = bytes(rnd.randrange(256) for _ in range(11 * 512)) + one[11 * 512:]      # another track 0
    (tmp_path / 'one.adf').write_bytes(one)
    (tmp_path / 'two.adf').write_bytes(two)
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(SWAP) // 2] = bytes.fromhex(SWAP)
    img[0x1100:0x1102] = bytes.fromhex('4e73')
    flow = recomp.flow_from_specs(bytes(img), 0, hook=['105e=swap_disk:before'])
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True, flow=flow)
    (tmp_path / 'game.c').write_text(src)
    (tmp_path / 'drv.c').write_text('#include "arek_host_trace.c"\n'
                                    'void swap_disk(M68 *m) { (void)m; ahd_set_file(0, getenv("DISK2")); }\n')
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1092u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_FLOPPY=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001100', str(tmp_path / 'drv.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    out = tmp_path / 'o.vtr'
    env = dict(os.environ, HOST_ADF0=str(tmp_path / 'one.adf'), DISK2=str(tmp_path / 'two.adf'))
    r = subprocess.run([str(exe), str(st), str(out), '60', '--full'], capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stderr
    recs = [x for x in trace.records(str(out)) if x['pc'] == 0x1092]
    assert len(recs) == 1, (len(recs), r.stderr[-300:])
    mem = recs[0]['ranges'][0]
    first, second = _sectors(mem[0x10000:0x10000 + 0x700 * 2]), _sectors(mem[0x20000:0x20000 + 0x700 * 2])
    assert len(first) >= 2 and len(second) >= 2, (sorted(first), sorted(second))
    for s, (_, data) in first.items():
        assert data == one[s * 512:(s + 1) * 512], s                  # the disk the run started with: no change
    for s, (_, data) in second.items():
        assert data == two[s * 512:(s + 1) * 512], s                  # before 1.4.0: the first disk's track again
    assert mem[0x4020] & 0x04 == 0                                    # /CHNG low: the disk was changed, no step since


def test_engine_fast_load_and_what_engine_loading_says(tmp_path):
    """The engine's side of fast loading (1.18.0): `--fast-load` is engine_fast_load(1) from the first frame; the `disk`
    line gives the words read, the frames since the last one (engine_disk_idle) and engine_loading(). This loader never
    switches the motor off: bit 0 stays, and only bit 2 (a word in the last 50 frames) tells a read from a prompt."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    rnd = random.Random(7)
    adf = bytes(rnd.randrange(256) for _ in range(901120))
    (tmp_path / 'disk.adf').write_bytes(adf)
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(LOADER) // 2] = bytes.fromhex(LOADER)
    img[0x1100:0x1102] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    host.pack(str(st), str(tmp_path / 'state.bin'))
    out = tmp_path / 'n'
    host.engine_build(str(out), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', native=True, thread=True,   # a thread: this loader's last loop never waits
                      defines=['HOST_FLOPPY=1', 'HOST_IPL_MODEL=1'])

    def run(frames, *opts):
        dump = tmp_path / 'chip.bin'
        r = subprocess.run([str(out / 'arek_host_engine_mt'), str(tmp_path / 'state.bin'), str(frames), '--disk', '0', str(tmp_path / 'disk.adf'),
                            '--keys', 'none', '--dump', str(dump)] + list(opts), capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        line = [ln.split() for ln in r.stdout.splitlines() if ln.startswith('disk ')][0]
        chip = dump.read_bytes()
        return {line[i]: line[i + 1] for i in range(1, len(line) - 1, 2)}, chip[0x10000:0x10000 + 0x700 * 2], struct.unpack('>I', chip[0x4010:0x4014])[0]

    slow, buf_s, ticks_s = run(40, '--disk-sum')
    assert slow['words'] == str(0x700) and int(slow['loading']) == 5 and int(slow['idle']) < 20   # the motor, and a word a moment ago
    late, _, _ = run(120, '--disk-sum')
    assert int(late['loading']) == 1 and int(late['idle']) > 80                                  # the motor alone: no loading
    fast, buf_f, ticks_f = run(40, '--fast-load')
    assert fast['words'] == str(0x700) and int(fast['idle']) >= 39 and ticks_f > ticks_s + 79000   # read in the first frame; the game is further by the spin-up's 19 frames at least (4 172 loops a frame)
    for buf in (buf_s, buf_f):
        got = _sectors(buf)
        assert len(got) >= 2
        for s, (info, data) in got.items():
            assert data == adf[s * 512:(s + 1) * 512], s
    assert 'engine_fast_load' in host.ENGINE_API and 'engine_loading' in host.ENGINE_API and 'engine_disk_idle' in host.ENGINE_API
