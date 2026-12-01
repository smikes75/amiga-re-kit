"""1.5.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G6): the floating bus. Tower Assault reads $2A25E0 in some levels
(`move.w (a3),d0 / andi.w #63,d0 / cmp.w #59,d0`) - no memory answers there on an A500, and vAmiga gives the word last
on the bus ($0240 = the prefetched `andi`, or a DMA word such as $FFFF / $E7FF). `recomp --oob bus` reads the same: the
host works the word out from the bus model (the CPU's last bus cycle, a DMA transfer after it). Measured with a
synthetic disk (tests/data/floating_bus.s): 768 reads of $200000 across a frame with bitplanes, a sprite, audio and the
Copper, recorded on vAmiga."""
import os
import shutil
import struct
import subprocess
from collections import Counter

import pytest

from arek import bus, cli, host
from arek.m68k import decoder, recomp

DATA = os.path.join(os.path.dirname(__file__), 'data')
BASE, MEMSZ = 0x1000, 0x80000
PROBE, L3, TABLE = 0x40000, 0x3f000, 0x60000
SLED_ENDS = (0x401dc, 0x40202, 0x4022c, 0x40252, 0x4027a, 0x402a0, 0x402c8, 0x402f0)   # v0-v7 (nm of floating_bus.s)
BACK, DISPATCH = 0x40184, 0x40162                                                     # back, the jmp (a4)


def records(blob):
    return [struct.unpack('>HHHH', blob[8 * i:8 * i + 8]) for i in range(len(blob) // 8)]


def kind(w):
    t = w >> 12
    return ('bitplane' if t in (1, 2, 3, 4) else 'sprite' if t == 8 else 'audio' if t == 9
            else 'prefetch' if w >> 8 == 0x76 else 'write' if w == 0xbeef else 'other')


def test_the_modes_and_the_cli():
    src, _, _ = recomp.generate(bytes.fromhex('3039002800a84e75'), BASE, auto=[BASE], oob='bus')
    assert '#define OOB_ZERO 1' in src and '#define OOB_FLOAT 1' in src and 'oob_read_hook(a)' in src
    src, _, _ = recomp.generate(bytes.fromhex('3039002800a84e75'), BASE, auto=[BASE], oob='zero')
    assert '#define OOB_FLOAT 1' not in src
    with pytest.raises(ValueError):
        recomp.generate(bytes.fromhex('4e75'), BASE, auto=[BASE], oob='float')
    assert cli.build_parser().parse_args(['recomp', 'x.bin', '--base', '0x1000', '--oob', 'bus', '-o', 'x.c']).oob == 'bus'


def test_without_a_host_a_read_gives_the_last_data_word(tmp_path):
    """move.w #$1234,$100 ; move.w $2800a8,d0 ; move.b $2800a9,d1 ; swap d0 ; move.b d1,d0 ; rts - no host: the word the
    CPU last moved ($1234), a byte read its low byte ($34): D0 = $12340034."""
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        pytest.skip('no C compiler')
    prog = bytes.fromhex('33fc12340000 0100 3039002800a8 1239002800a9 4840 1001 4e75'.replace(' ', ''))
    src, _, _ = recomp.generate(prog, BASE, auto=[BASE], with_main=True, oob='bus')
    (tmp_path / 'r.c').write_text(src)
    subprocess.run([cc, '-O1', '-o', str(tmp_path / 'r'), str(tmp_path / 'r.c')], check=True)
    ram = bytearray(MEMSZ)
    ram[BASE:BASE + len(prog)] = prog
    (tmp_path / 'ram.bin').write_bytes(ram)
    (tmp_path / 'regs.txt').write_text(' '.join(['0'] * 15 + ['%x' % (MEMSZ - 0x100)]) + '\n0 0 0 0 0\nf_%06x\n' % BASE)
    r = subprocess.run([str(tmp_path / 'r'), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'), str(tmp_path / 'out.bin'),
                        str(tmp_path / 'log.txt')], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / 'log.txt').read_text().splitlines()[0] == '12340034'
    assert 'reads the floating bus' in r.stderr and 'oob 2' in (tmp_path / 'log.txt').read_text()


def test_the_vamiga_table_covers_every_source():
    """What the recorded 768 words are: the prefetched next opcode ($76xx), the word written just before ($BEEF), a
    bitplane, sprite or audio word that DMA moved between, a byte's low half and Copper words."""
    with open(os.path.join(DATA, 'floating_bus_vamiga.bin'), 'rb') as f:
        recs = records(f.read())
    assert len(recs) == 768
    c = Counter(kind(r[0]) for r in recs)
    assert c['bitplane'] > 300 and c['prefetch'] > 200 and c['write'] > 20 and c['sprite'] and c['audio']
    by_kind = {k: Counter(kind(r[0]) for r in recs if r[3] >> 8 == k) for k in range(8)}
    assert set(by_kind[3]) <= {'write', 'bitplane', 'sprite', 'audio'}            # after move.w d2,-(a1): its $BEEF or DMA
    assert by_kind[4]['other'] == 96                                               # move.b: the low byte only
    assert all(r[0] == 0x7611 or kind(r[0]) != 'prefetch' for r in recs if r[3] >> 8 == 1)   # abs.l: the word after it


def test_the_host_reads_what_vamiga_reads(tmp_path):
    """The probe translated with --oob bus on the host with the 68000's bus order (HOST_IPL_MODEL): all 768 records -
    the word and VHPOSR after it - equal to vAmiga's."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    with open(os.path.join(DATA, 'floating_bus.bin'), 'rb') as f:
        pay = f.read()
    with open(os.path.join(DATA, 'floating_bus_vamiga.bin'), 'rb') as f:
        want = records(f.read())
    img = bytearray(MEMSZ)
    img[PROBE:PROBE + len(pay)] = pay
    img[L3:L3 + 2] = bytes.fromhex('4e73')
    roots = [PROBE, L3, BACK] + [v - 2 * d for v in SLED_ENDS for d in range(16)]
    src, _, _ = recomp.generate(bytes(img), 0, auto=roots, timing=True, bus_table=True, oob='bus',
                                flow=decoder.Flow(dynamic={DISPATCH}))
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(img)
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 40000\nfe 0 0 0 0 5500\n100\n')
    host.pack(str(st), str(tmp_path / 'state.bin'))
    host.engine_build(str(tmp_path / 'n'), str(tmp_path / 'game.c'), 'f_%06x' % L3, 'f_%06x' % PROBE, native=True,
                      defines=['HOST_IPL_MODEL=1'])
    r = subprocess.run([str(tmp_path / 'n' / 'arek_host_engine'), str(tmp_path / 'state.bin'), '12', '--dump',
                        str(tmp_path / 'out.bin')], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    mem = (tmp_path / 'out.bin').read_bytes()
    end = struct.unpack('>I', mem[0x5fffc:0x60000])[0]
    got = records(mem[TABLE:end])
    assert len(got) == 768
    bad = [(i, g, w) for i, (g, w) in enumerate(zip(got, want)) if g != w]
    assert not bad, bad[:10]


def test_the_a500_map_mirrors_the_custom_chips_and_the_cias(tmp_path):
    """1.5.1 (Tower Assault reads $C8xx0C - JOY0DAT through the mirror - 70 000 times in level 20): past slow RAM up to
    $D7FFFF, at $D80000-$DBFFFF and $DE0000-$DFFFFF the custom chips answer, at $A00000-$BEFFFF the CIAs - as vAmiga
    (measured there: DMACONR through $C8, $D0, $D8, $DE, $DF0000 after a DMACON write through $C80096; $A0E001 = $BFE001,
    $A0D100 = $BFD100). move.w #$8200,$c80096 ; move.w $d00002,d0 ; swap d0 ; move.w $de0002,d0 ; rts - no stop, the
    DMACON write landed, both reads give DMACONR. With slow RAM in the translation (512 KB): its mirror starts at $C80000;
    a translation without --slow keeps $C00000-$D7FFFF outside (test_cover_oob: a missing --slow still stops)."""
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        pytest.skip('no C compiler')
    prog = bytes.fromhex('33fc820000c80096 303900d00002 4840 303900de0002 4e75'.replace(' ', ''))
    src, _, _ = recomp.generate(prog, BASE, auto=[BASE], with_main=True, slow=(0xc00000, 0x80000))
    assert '#define CIA(a) (((a) & 0xe00000u) == 0xa00000u)' in src and 'static inline int custom_mirror' in src
    (tmp_path / 'r.c').write_text(src)
    subprocess.run([cc, '-O1', '-o', str(tmp_path / 'r'), str(tmp_path / 'r.c')], check=True)
    ram = bytearray(MEMSZ)
    ram[BASE:BASE + len(prog)] = prog
    (tmp_path / 'ram.bin').write_bytes(ram)
    (tmp_path / 'regs.txt').write_text(' '.join(['0'] * 15 + ['%x' % (MEMSZ - 0x100)]) + '\n0 0 0 0 0\nf_%06x\n' % BASE)
    r = subprocess.run([str(tmp_path / 'r'), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'), str(tmp_path / 'out.bin'),
                        str(tmp_path / 'log.txt')], capture_output=True, text=True)
    assert r.returncode == 0 and 'outside' not in r.stderr, r.stderr
    d0 = int((tmp_path / 'log.txt').read_text().splitlines()[0], 16)
    assert d0 >> 16 == d0 & 0xffff and d0 & 0x0200, '%08x' % d0
