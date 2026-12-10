"""1.10.0: an area blit's D words reach memory when the blitter writes them. The runtime works a blit out at the BLTSIZE
write; the host took the result as written at once, so memory held a whole blit where the original had written a part:
Tower Assault's VBL handler entered in the middle of a glyph (3 of its 11 rows written, the host's record had 11), a
read of the target behind BLTSIZE. The host keeps the words back and stores them at the slots where the bus model's
blitter writes D. Synthetic programs only."""
import os
import struct
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import recomp

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)
BLITTER = 25                                         # AREK_BUS_BLITTER in the host's map of the bus
WORDS = 128

SETUP = ('4df900dff000'          # 1000 lea $dff000,a6
         '3d7c82400096'          # 1006 move.w #$8240,$96(a6)        DMACON: DMAEN, BLTEN
         '2d7cffffffff0044'      # 100c move.l #$ffffffff,$44(a6)    BLTAFWM / BLTALWM
         '3d7cffff0074'          # 1014 move.w #$ffff,$74(a6)        BLTADAT
         '3d7c01f00040'          # 101a move.w #$01f0,$40(a6)        BLTCON0: D only, D = A
         '3d7c00000042'          # 1020 move.w #0,$42(a6)            BLTCON1
         '2d7c000040000054'      # 1026 move.l #$4000,$54(a6)        BLTDPT
         '3d7c00000066'          # 102e move.w #0,$66(a6)            BLTDMOD
         '43f900005000'          # 1034 lea $5000,a1
         '701f'                  # 103a moveq #31,d0
         '3d7c04080058')         # 103c move.w #$0408,$58(a6)        BLTSIZE: 16 rows of 8 words - the blit starts
LOOP = ('32f9000040fe'           # 1042 move.w $40fe,(a1)+           the target's last word, read by the CPU   <- the record's pc
        '51c8fff8'               # 1048 dbf d0,$1042
        '60fe')                  # 104c bra.s *
TICK = 0x1042
SECOND = ('2d7c000041000054'     # 1042 move.l #$4100,$54(a6)        a second blit before the first is through
          '3d7c04080058'         # 104a move.w #$0408,$58(a6)
          '4e71'                 # 1050 nop                          <- the record's pc
          '4e71'                 # 1052 nop
          '60fe')                # 1054 bra.s *


def build(tmp_path, code, tick, extra=''):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(code) // 2] = bytes.fromhex(code)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    assert 'BLIT_WR(dpt, d)' in src and 'BLIT_END();' in src
    (tmp_path / 'game.c').write_text(src + extra)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x%xu' % tick,
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (100 * 227 + 50))
    return exe, st


def run(exe, st, tmp_path, name, env=None, ranges=('4000:100', '4100:100', '5000:40')):
    out = tmp_path / (name + '.vtr')
    r = subprocess.run([str(exe), str(st), str(out), '1', '--own', str(tmp_path / (name + '.own')), '--range'] + list(ranges),
                       capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
    assert r.returncode == 0, r.stderr
    own = (tmp_path / (name + '.own')).read_bytes()
    return list(trace.records(str(out))), own[len(own) % 227:]          # the map behind the dump's frame number


def written(rec, at=0x4000):
    return sum(1 for k in range(0, 2 * WORDS, 2) if rec['ranges'][at][k:k + 2] == b'\xff\xff')


def test_a_blits_words_reach_memory_at_the_blitters_slots(tmp_path):
    exe, st = build(tmp_path, SETUP + LOOP, TICK)
    recs, own = run(exe, st, tmp_path, 'a')
    recs = [r for r in recs if r['pc'] == TICK]
    assert len(recs) == 32
    counts = [written(r) for r in recs]
    # the record behind BLTSIZE: nothing written yet (two start slots, then the first round whose D write is locked);
    # then more with every pass of the loop, in the order of the blit; the whole blit some passes later
    assert counts[0] == 0 and counts[-1] == WORDS and counts == sorted(counts) and len(set(counts)) > 6, counts
    for r, n in zip(recs, counts):
        assert r['ranges'][0x4000] == b'\xff\xff' * n + bytes(2 * (WORDS - n))       # ascending: the first n words
    # a D-only blit uses the bus for its D writes alone: the words in memory at a record are the blitter's slots before
    # the record's colour clock
    slots = [k for k in range(len(own)) if own[k] == BLITTER]
    assert len(slots) == WORDS
    for r, n in zip(recs, counts):
        now = r['v'] * 227 + r['h']
        assert n == sum(1 for s in slots if s < now), (r['v'], r['h'], n, slots[:8])
    # the CPU's read of the target's last word in every pass: the old word until the blitter wrote it
    log = recs[-1]['ranges'][0x5000]
    reads = [struct.unpack('>H', log[k:k + 2])[0] for k in range(0, 62, 2)]
    first = counts.index(WORDS)                            # the first record with the whole blit: the read behind it sees it
    assert reads[:first - 1] == [0] * (first - 1) and reads[first:] == [0xffff] * (31 - first), (reads, counts)
    # HOST_BLIT_NOW=1: the whole blit at the BLTSIZE write, as up to 1.9.1 - the same slots, the same times
    recs2, own2 = run(exe, st, tmp_path, 'b', {'HOST_BLIT_NOW': '1'})
    recs2 = [r for r in recs2 if r['pc'] == TICK]
    assert [written(r) for r in recs2] == [WORDS] * 32
    assert own2 == own and [(r['v'], r['h']) for r in recs2] == [(r['v'], r['h']) for r in recs]


def test_a_new_bltsize_writes_what_the_blit_before_has_left(tmp_path):
    exe, st = build(tmp_path, SETUP + SECOND, 0x1050)
    recs, _ = run(exe, st, tmp_path, 'c')
    rec = [r for r in recs if r['pc'] == 0x1050][0]
    assert written(rec, 0x4000) == WORDS                   # the first blit: whole, at the second BLTSIZE
    assert written(rec, 0x4100) < WORDS                    # the second: on its way


PICTURE = ('4df900dff000'        # 1000 lea $dff000,a6
           '3d7c83c00096'        # 1006 move.w #$83c0,$96(a6)        DMACON: DMAEN, BPLEN, COPEN, BLTEN
           '2d7cffffffff0044'    # 100c move.l #$ffffffff,$44(a6)
           '3d7cffff0074'        # 1014 move.w #$ffff,$74(a6)        BLTADAT
           '3d7c01f00040'        # 101a move.w #$01f0,$40(a6)        D only, D = A
           '3d7c00000042'        # 1020 move.w #0,$42(a6)
           '2d7c000100000054'    # 1026 move.l #$10000,$54(a6)       BLTDPT: the bitplane
           '3d7c00000066'        # 102e move.w #0,$66(a6)
           '0c2e00640006'        # 1034 cmpi.b #100,$6(a6)           wait for line 100
           '66f8'                # 103a bne.s $1034
           '3d7c32140058'        # 103c move.w #$3214,$58(a6)        BLTSIZE: 200 rows of 20 words - the whole picture
           '60fe')               # 1042 bra.s *


def test_the_beam_keeps_the_words_it_fetched_before_the_blitter_wrote_them(tmp_path):
    """One bitplane of 320 x 200, empty; a blit fills it from the top, started when the beam is in line 100. The rows the
    beam has passed stay empty in this frame, the blit runs after the beam (several rows a line) and overtakes it: in
    that line the words fetched before the blitter's store are still empty, the ones behind are filled - a line that
    begins dark and ends bright, at a word's edge. Before 1.10.0 the whole blit was in memory at the BLTSIZE write:
    bright from the line behind it on."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(PICTURE) // 2] = bytes.fromhex(PICTURE)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1200u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    ram[0x3000:0x3030] = bytes.fromhex('00e00001' '00e20000' '01001200' '01020000' '01080000' '008e2c81' '00902cc1'
                                       '00920038' '009400d0' '01800000' '01820fff' 'fffffffe')
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    creg[0x96:0x98] = struct.pack('>H', 0x0280)                           # DMAEN | COPEN
    creg[0x80:0x84] = struct.pack('>HH', 0, 0x3000)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (312 * 227 + 100))

    def picture(name, env=None):
        r = subprocess.run([str(exe), str(st), str(tmp_path / (name + '.vtr')), '2', '--shots', str(tmp_path / name), '101:101'],
                           capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
        assert r.returncode == 0, r.stderr
        d = (tmp_path / (name + '_000101.raw')).read_bytes()
        assert len(d) == 716 * 285 * 3
        return [[d[(y * 716 + x) * 3] > 128 for x in range(716)] for y in range(285)]      # bright = the filled plane

    pic = picture('t')
    full = pic[200]
    x0, x1 = full.index(True), 715 - full[::-1].index(True)
    assert x1 - x0 + 1 == 640 and all(full[x0:x1 + 1])                    # a filled row: 320 lowres pixels
    lit = [y for y in range(285) if any(pic[y])]
    first = lit[0]
    assert lit == list(range(first, lit[-1] + 1)) and lit[-1] - 18 + 1 == 200          # rows 18 .. 217 of the picture: lines 44 .. 243
    assert first + 26 > 110, first                                        # the blit overtook the beam some lines behind line 100
    row = pic[first]
    xs = row.index(True)
    assert x0 < xs < x1 and (xs - x0) % 32 == 0, (first, xs, x0)          # the line of the overtaking: dark words, then bright ones
    assert all(row[xs:x1 + 1]) and not any(row[:xs])
    assert all(all(pic[y][x0:x1 + 1]) for y in range(first + 1, lit[-1] + 1))
    # the whole blit at once: bright from the line behind the BLTSIZE write, no line with both
    now = picture('n', {'HOST_BLIT_NOW': '1'})
    lit2 = [y for y in range(285) if any(now[y])]
    assert 100 - 26 <= lit2[0] <= 102 - 26 and lit2[0] < first
    assert all(all(now[y][x0:x1 + 1]) for y in lit2)


ACROSS = ('4df900dff000'         # 1000 lea $dff000,a6
          '3d7c%s0096'           # 1006 move.w #DMA,$96(a6)          DMAEN, BPLEN, COPEN, BLTEN (and BLTPRI)
          '2d7cffffffff0044'     # 100c move.l #$ffffffff,$44(a6)
          '3d7c0fff0040'         # 1014 move.w #$0fff,$40(a6)        BLTCON0: A, B, C and D, D = 1 - four bus cycles a word
          '3d7c00000042'         # 101a move.w #0,$42(a6)
          '2d7c0002000000' '50'  # 1020 move.l #$20000,$50(a6)       BLTAPT
          '2d7c0002000000' '4c'  # 1028 move.l #$20000,$4c(a6)       BLTBPT
          '2d7c0002000000' '48'  # 1030 move.l #$20000,$48(a6)       BLTCPT
          '2d7c0001000000' '54'  # 1038 move.l #$10000,$54(a6)       BLTDPT: 150 rows above the picture's first
          '0c2e00ff0006'         # 1040 cmpi.b #$ff,$6(a6)           line 255 ...
          '66f8'                 # 1046 bne.s $1040
          '0c2e00310006'         # 1048 cmpi.b #$31,$6(a6)           ... then line 305
          '66f8'                 # 104e bne.s $1048
          '3d7c57940058')        # 1050 move.w #$5794,$58(a6)        BLTSIZE: 350 rows of 20 words - into the next frame
SHIFTS = ('723f'                 # 1056 moveq #63,d1
          'e3a8'                 # 1058 lsl.l d1,d0                  134 clocks without a bus cycle
          '60fc')                # 105a bra.s $1058
POLL = ('082e00060002'           # 1056 btst #6,$2(a6)               DMACONR: BBUSY
        '66f8'                   # 105c bne.s $1056
        '60fe')                  # 105e bra.s *


def _across(tmp_path, name, code, env=None):
    """The picture of the frame behind the one a blit started in on line 305: one bitplane whose first row is the blit's
    row 150, so the blit - 350 rows from its row 0 - reaches the picture while the beam is already in it."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    d = tmp_path / name
    d.mkdir()
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(code) // 2] = bytes.fromhex(code)
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    (d / 'game.c').write_text(src)
    exe = d / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(d), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1200u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = d / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    first = 0x10000 + 150 * 40                                            # the picture's first row: the blit's row 150
    ram[0x3000:0x3030] = bytes.fromhex('00e0%04x' % (first >> 16) + '00e2%04x' % (first & 0xffff) + '01001200' '01020000' '01080000'
                                       '008e2c81' '00902cc1' '00920038' '009400d0' '01800000' '01820fff' 'fffffffe')
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    creg[0x96:0x98] = struct.pack('>H', 0x0280)                           # DMAEN | COPEN
    creg[0x80:0x84] = struct.pack('>HH', 0, 0x3000)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (312 * 227 + 100))
    r = subprocess.run([str(exe), str(st), str(d / 'a.vtr'), '3', '--shots', str(d / 's'), '101:102'],
                       capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
    assert r.returncode == 0, r.stderr
    rows = []
    for fr in (101, 102):
        raw = (d / ('s_%06d.raw' % fr)).read_bytes()
        assert len(raw) == 716 * 285 * 3
        lit = [sum(1 for x in range(716) if raw[(y * 716 + x) * 3] > 128) for y in range(285)]
        rows.append([(y - 18, n) for y, n in enumerate(lit) if n])       # (the picture's row - line 44 is row 0, bright pixels)
    return rows


def _with_the_beam(after):
    """The blit reached the picture's first row when the beam was some rows into it: those rows are dark, the row of the
    overtaking is bright from a word's edge on, every row below is bright as a whole."""
    assert after and 2 < after[0][0] < 40, after[:3]
    assert [r for r, _ in after] == list(range(after[0][0], 200))
    assert 0 < after[0][1] < 640 and after[0][1] % 32 == 0, after[0]
    assert all(n == 640 for _, n in after[1:])


def test_a_blit_across_the_frames_end_is_drawn_with_the_beam(tmp_path):
    """1.20.2 (Turrican II, the grid of a level's end): the blit's D words between the CPU's last bus cycle and the frame's
    end were stored by the bus model's roll - after the display had begun the next frame - with their lines of the old
    frame (312): the display drew the whole new frame at that moment and nothing the blit (or the CPU) did in that
    frame was in its picture - here an empty picture, the blit reaches its first row only in that frame. The CPU
    shifts for 134 clocks a turn, so words fall between its last bus cycle and the frame's end (three nops set the
    loop's phase: without them its last bus cycle is behind the blit's last word of the frame and 1.20.1 drew it right)."""
    code = ACROSS % '83c0' + '4e71' * 3 + SHIFTS
    before, after = _across(tmp_path, 'a', code)
    assert before == []                                                    # the blit starts below the picture
    _with_the_beam(after)
    assert after[0][0] == 7
    # the whole blit at its BLTSIZE: every row
    _, now = _across(tmp_path, 'n', code, {'HOST_BLIT_NOW': '1'})
    assert now == [(r, 640) for r in range(200)]


def test_a_dmaconr_read_carried_over_the_frames_end_leaves_the_blits_words(tmp_path):
    """1.20.2: the same blit with BLTPRI, the CPU polling BBUSY behind it - its read finds no slot before the frame's end
    and BBUSY is taken from a copy of the model that plays the roll and the carry (1.0.73). The copy kept the host's
    blit_wr (1.10.0): playing it stored every word the blit had left at that read (6 512 here, slots up to line 125 of
    the next frame), so that frame began with the whole blit in memory - every row bright. The copy tells nobody now:
    the words come at their slots."""
    before, after = _across(tmp_path, 'p', ACROSS % '87c0' + POLL)
    assert before == []
    _with_the_beam(after)
    assert after[0][0] == 3


HOOK = r"""
#include "arek_bus_glue.h"
#include "arek_host.h"
static void t_hook(uint32_t off, uint32_t v) {      /* a project's hook on register writes: at a BLTSIZE, the first blit's target */
    (void)v; if (off != 0x058) return;
    int n = 0; for (uint32_t a = 0x4000; a < 0x4100; a += 2) n += MEM[a] == 0xff && MEM[a + 1] == 0xff;
    fprintf(stderr, "hook %d\n", n);
}
__attribute__((constructor)) static void t_init(void) { h_wr_cb = t_hook; }
"""


def test_a_write_hook_at_bltsize_sees_what_the_blit_before_has_left(tmp_path):
    """1.13.0: the words an unfinished blit has left are stored before the hooks of the next BLTSIZE write run (they were
    stored behind them): a hook that looks at memory there - the scene recorder takes the word under an object - sees
    the blit before whole."""
    exe, st = build(tmp_path, SETUP + SECOND, 0x1050, extra=HOOK)
    p = subprocess.run([str(exe), str(st), str(tmp_path / 'h.vtr'), '2'], capture_output=True, text=True)
    seen = [int(x.split()[1]) for x in p.stderr.splitlines() if x.startswith('hook ')]
    assert seen[:2] == [0, WORDS], (seen, p.stderr[-400:])
