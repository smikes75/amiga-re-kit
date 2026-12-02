"""1.7.5 (Alien Breed: Tower Assault, the rest of ABTA KIT-GAP G7 - the boot from the disks). Measured on the game's boot
against vAmiga, instruction by instruction from the loader's entry: the loader at $C000A2 timed by the rows of the game's
code that the main image holds at the same addresses; the next frame mapped with DMA still off; the display's Copper
running without COPEN and not taking COP1LC / COPJMP1 from the CPU (a field toggled that vAmiga kept); CIA-B's TOD
counter (the game's random seed) not there and $BFD802 not decoded; a drive selected one colour clock late; the head
not put at the track's start when a disk goes in. Synthetic programs only."""
import os
import random
import struct
import subprocess

import pytest

from arek import bus, host
from arek.headless import bpstate, trace
from arek.m68k import recomp
from arek.m68k.decoder import Flow

from test_recomp_semantics import run

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)


def test_a_modules_instruction_takes_its_own_row_where_the_main_image_has_code(tmp_path):
    """The main image holds code at $2000 too (the game's own routine there: move.w $4000.l,d0 - three words); the module
    the area loads now runs moveq #2,d0 there (one word). The host looks the row up by the pc: before 1.7.5 the main
    table's row won (three accesses for a moveq - Tower Assault's loader at $C000A2, 16 colour clocks late)."""
    from arek.m68k.decoder import decode
    from arek.m68k.timing import bus_table_entry
    mod_b = bytes.fromhex('7002' '4e75')
    main = bytearray(bytes.fromhex('21fc' + mod_b.hex() + '2000'      # move.l #$70024e75,$2000.w - the module goes in
                                   '4eb82000' '4e75'))                   # jsr $2000.w ; rts
    main += bytes(0x1000 - len(main)) + bytes.fromhex('303900004000' '4e75')          # $2000 in the main image
    flow = Flow(overlays=[(0x2000, 0x100, 4)])
    lib, _, _ = recomp.generate(mod_b, 0x2000, auto=[0x2000], timing=True, bus_table=True,
                                flow=Flow(prefix=('ovB_', 0x2000, 0x2100), lib=True, module=(0x2000, 4)))
    assert '#define TICK(pc, n) (BUS_UNIT = bus_row_ovB_,' in lib and lib.rstrip().endswith('#endif')
    hook = ('\nvoid tick_hook(M68 *m, uint32_t pc, uint32_t clocks) { (void)m; (void)clocks; const uint8_t *r = bus_tab_row(pc);'
            ' if (pc == 0x2000u) { MEM[0x4010] = r ? r[0] : 0xee; MEM[0x4011] = (uint8_t)(BUS_ROW_VAR != BUS_VAR); } }\n')
    *_, mem = run(tmp_path, main.hex(), {}, auto=(0x1000, 0x2000), flow=flow, timing=True, bus_table=True,
                  pre_c='#define TICK_HOOK 1\n', extra_c='\n' + lib + hook)
    assert bus_table_entry(decode(mod_b, 0x2000, 0x2000))[0] == 1
    assert tuple(mem[0x4010:0x4012]) == (1, 1)                         # the module's row and its pattern tables


DISPLAY = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define MEMSZ 0x80000u
static uint8_t MEM[MEMSZ];
static uint16_t CREG[0x100];
#define ARD_DMACON_KNOWN 1
#include "arek_display.h"
static void w16(uint32_t a, uint16_t v) { MEM[a] = (uint8_t)(v >> 8); MEM[a + 1] = (uint8_t)v; }
static uint32_t list(uint32_t a, const uint16_t *w, int n) { for (int i = 0; i < n; i++) w16(a + 2 * (uint32_t)i, w[i]); return a; }
int main(void) {
    static const uint16_t A[] = { 0x180, 0x00f, 0x100, 0x0204, 0xc807, 0xfffe, 0x180, 0x0f00, 0xffff, 0xfffe };
    static const uint16_t B[] = { 0x180, 0x0f0, 0x100, 0x0200, 0xffff, 0xfffe };
    list(0x1000, A, 10); list(0x2000, B, 6);
    ard_reset();
    ard_write(0x080, 0); ard_write(0x082, 0x1000);
    /* frame 1: Copper DMA off from the start, the CPU writes COP1LC = B on line 100 and switches COPEN on */
    CREG[0x96 >> 1] = 0x0200; ard_frame_start(); ard_until(100);
    printf("%04x ", ARD_R[0x180 >> 1]);
    ard_write(0x080, 0); ard_write(0x082, 0x2000); CREG[0x96 >> 1] = 0x0280; ard_until(ARD_LINES);
    printf("%04x %04x %04x ", ARD_R[0x180 >> 1], ARD_R[0x100 >> 1], ARD_PIX[150][100]);
    /* frame 2: list A from the start; COP1LC = A again; on line 100 the CPU strobes COPJMP2 (COP2LC = B) */
    ard_write(0x080, 0); ard_write(0x082, 0x1000); ard_write(0x084, 0); ard_write(0x086, 0x2000);
    ard_frame_start(); ard_until(100);
    printf("%04x ", ARD_R[0x180 >> 1]);
    ard_copjmp(1, 100L * ARD_CCKS + 20); ard_until(ARD_LINES);
    printf("%04x %04x\n", ARD_R[0x180 >> 1], ARD_PIX[250][100]);
    return 0;
}
'''


def test_the_display_copper_follows_copen_cop1lc_and_a_cpu_copjmp(tmp_path):
    """vAmiga: without Copper DMA the Copper stands (no bus); a COP1LC write while it has not fetched in the frame moves
    its pc at once (Copper::pokeCOP1LC, !activeInThisFrame) - Tower Assault's game start on line 310: COP1LC, then
    DMACON $83D0, and the new list's BPLCON0 without LACE lands in that frame (the field stays short). A COPJMP by the
    CPU restarts it at the strobe. Before 1.7.5 the renderer's Copper ran list A all frame and ignored the CPU's jump."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    (tmp_path / 'd.c').write_text(DISPLAY)
    exe = tmp_path / 'd'
    subprocess.run([cc, '-O1', '-w', '-I', HOST, '-o', str(exe), str(tmp_path / 'd.c'), '-lm'], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()
    assert out[:4] == ['0000', '00f0', '0200', '00f0']                  # nothing before COPEN, then list B (not A)
    assert out[4] == '000f' and out[5:] == ['00f0', '00f0']             # frame 2: A until the strobe, then B


GAME = (
    '4df900dff000'              # 1000 lea $dff000,a6
    '203900bfd802'              # 1006 move.l $bfd802,d0       CIA-B TOD low, twice, with $FF beside it (vAmiga peekCIA16)
    '23c000004000'              # 100c move.l d0,$4000
    '1039 00bfe801'.replace(' ', '') +  # 1012 move.b $bfe801,d0  CIA-A TOD low
    '13c000004004'              # 1018 move.b d0,$4004
    '30390000 4010'.replace(' ', '') +  # 101e move.w $4010,d0   wait: VBL count
    'b0790000 4010'.replace(' ', '') +  # 1024 cmp.w $4010,d0
    '67f8'                      # 102a beq.s 1024
    '0c7900030000 4010'.replace(' ', '') +  # 102c cmpi.w #3,$4010
    '66ea'                      # 1034 bne.s 101e
    '203900bfd802'              # 1036 move.l $bfd802,d0       three frames later
    '23c000004006'              # 103c move.l d0,$4006
    '1039 00bfe801'.replace(' ', '') +  # 1042 move.b $bfe801,d0
    '13c00000400a'              # 1048 move.b d0,$400a
    '4e71'                      # 104e nop                     the tick: once (a loop through it wrote a record a pass - 16 GB)
    '52b84020' '60fa'           # 1050 addq.l #1,$4020 ; bra.s 1050
)
L3 = '33fc002000dff09c' '527900004010' '4e73'      # move.w #$20,$dff09c ; addq.w #1,$4010 ; rte


def test_the_cia_tod_counters_and_a_word_read(tmp_path):
    """CIA-B's TOD counts every line (vAmiga DAS_TICK, clock 102), CIA-A's once a frame (line 5, clock 84); a state
    carries both ("@tod", from the capture's `? ciaX tod`). move.l $BFD802,d0 is two word accesses: CIA-B's register 8
    on the high byte, $FF on the low one (A12 high: no CIA-A) - Tower Assault's random seed. Before 1.7.5 the host knew
    only $BFDx00 and $BFEx01 and no TOD: $FFFFFFFF and four unknown accesses."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(GAME) // 2] = bytes.fromhex(GAME)
    img[0x1100:0x1100 + len(L3) // 2] = bytes.fromhex(L3)
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x104eu',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001100', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    creg[0x9a:0x9c] = struct.pack('>H', 0x4020)
    (st / 'creg.bin').write_bytes(creg)
    base = '0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2000 0 0 1000\nfe 0 0 0 0 5500\n100\n'
    (st / 'state.txt').write_text(base + '@tod 0 0002e2 000000 000000 0 0\n@tod 1 000154 000000 000000 0 0\n')
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '6', '--full'], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / 'o.vtr').stat().st_size < 8 << 20                             # one record
    mem = [x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == 0x104e][0]['ranges'][0]
    a, b = struct.unpack('>I', mem[0x4000:0x4004])[0], struct.unpack('>I', mem[0x4006:0x400a])[0]
    assert a & 0x00ff00ff == 0x00ff00ff and b & 0x00ff00ff == 0x00ff00ff             # the low bytes: no CIA there
    lo1, lo2 = a >> 24, b >> 24
    assert a >> 24 == (a >> 8) & 0xff and 0x54 <= lo1 < 0x54 + 3                      # the state's count, a line or two on
    assert (lo2 - lo1) & 0xff in {n & 0xff for n in range(3 * 312 - 2, 3 * 313 + 3)}    # three frames of lines (mod 256)
    assert mem[0x4004] == 0xe2 and mem[0x400a] == 0xe5                                  # CIA-A: one a frame (line 5)
    assert 'io_unknown 0' in r.stderr
    (st / 'state.txt').write_text(base)                                                 # no TOD in the state: $FF as before
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'p.vtr'), '6', '--full'], capture_output=True, text=True, timeout=60)
    mem = [x for x in trace.records(str(tmp_path / 'p.vtr')) if x['pc'] == 0x104e][0]['ranges'][0]
    assert mem[0x4000:0x4004] == b'\xff' * 4 and 'io_unknown 0' not in r.stderr


TOD_LOG = '''try ? ciaa tod

State:

                 Counter : 0x00:0x02:0xe2
                   Alarm : 0x00:0x00:0x00
                   Latch : 0x00:0x02:0xe1
                  Frozen : no
                 Stopped : no

try ? ciab tod

State:

                 Counter : 0x00:0x01:0x54
                   Alarm : 0x12:0x34:0x56
                   Latch : 0x00:0x00:0x00
                  Frozen : yes
                 Stopped : no

commander
'''


def test_the_capture_keeps_the_tod_counters_and_the_state_writes_them(tmp_path):
    import json
    tod = bpstate.parse_cia_tod(TOD_LOG)
    assert tod['ciaa'] == {'counter': 0x2e2, 'alarm': 0, 'latch': 0x2e1, 'frozen': False, 'stopped': False}
    assert tod['ciab']['counter'] == 0x154 and tod['ciab']['alarm'] == 0x123456 and tod['ciab']['frozen'] is True
    assert 'try ? ciab tod' in open(bpstate.stop_script(str(tmp_path), 't')[0]).read()
    cap = tmp_path / 'cap'
    cap.mkdir()
    (cap / 'ram.bin').write_bytes(bytes(4096))
    meta = {'d': [0] * 8, 'a': [0] * 7 + [0x7f000], 'pc': 0x1000, 'sr': 0x2000, 'ram_file': 'ram.bin',
            'chips': {'ciaa': {'tod': tod['ciaa']}, 'ciab': {'tod': tod['ciab']}}, 'beam': {'frame': 9, 'position': [1, 2]}}
    (cap / 'cpu.json').write_text(json.dumps(meta))
    host.state(str(cap), str(tmp_path / 'st'))
    lines = (tmp_path / 'st' / 'state.txt').read_text().splitlines()
    assert '@tod 0 0002e2 000000 0002e1 0 0' in lines and '@tod 1 000154 123456 000000 1 0' in lines


SWAP = (
    '4df900dff000'              # 1000 lea $dff000,a6
    '41f900bfd100'              # 1006 lea $bfd100,a0
    '10bc007f' '10bc0077'       # 100c, 1010: motor on, DF0 selected
    '0839000500bfe001' '66f6'   # 1014 btst #5,$bfe001 ; bne.s 1014   /RDY
    '3d7c4489007e' '3d7c9500009e' '3d7c82100096'   # DSKSYNC, ADKCON, DMACON
    '4e71'                      # 102a nop                     --hook swap_disk:before - a new image in DF0
    '2d7c000200000020'          # 102c move.l #$20000,$20(a6)
    '3d7c0002009c'              # 1034 move.w #2,$9c(a6)
    '3d7c87000024' '3d7c87000024'   # 103a, 1040: read $700 words
    '082e0001001f' '67f8'       # 1046 btst #1,$1f(a6) ; beq.s 1046
    '3d7c40000024'              # 104e move.w #$4000,$24(a6)
    '4e71'                      # 1054 nop                     the tick
    '52b84010' '60fa'           # 1056 addq.l #1,$4010 ; bra.s 1056
)


def test_a_disk_change_puts_the_head_at_the_tracks_start(tmp_path):
    """vAmiga's DCH_INSERT sets the head's offset to 0 ("remove indeterminism"): the read right after the change meets
    sector 0's sync first. The host kept the old disk's rotation - Tower Assault's first read of disk 2 began with
    another sector (frame 4120 of the boot)."""
    from test_host_floppy import _sectors
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    rnd = random.Random(9)
    one = bytes(rnd.randrange(256) for _ in range(901120))
    two = bytes(rnd.randrange(256) for _ in range(901120))
    (tmp_path / 'one.adf').write_bytes(one)
    (tmp_path / 'two.adf').write_bytes(two)
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(SWAP) // 2] = bytes.fromhex(SWAP)
    img[0x1100:0x1102] = bytes.fromhex('4e73')
    flow = recomp.flow_from_specs(bytes(img), 0, hook=['102a=swap_disk:before'])
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1100], timing=True, bus_table=True, flow=flow)
    (tmp_path / 'game.c').write_text(src)
    (tmp_path / 'drv.c').write_text('#include "arek_host_trace.c"\n'
                                    'void swap_disk(M68 *m) { (void)m; ahd_set_file(0, getenv("DISK2")); }\n')
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1054u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_FLOPPY=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001100', str(tmp_path / 'drv.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 0 0 1000\nfe 0 0 0 0 5500\n100\n@drive 0 5000 43 0 ff\n')
    env = dict(os.environ, HOST_ADF0=str(tmp_path / 'one.adf'), DISK2=str(tmp_path / 'two.adf'))
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '40', '--full'], capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stderr
    recs = [x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == 0x1054]
    assert len(recs) == 1, (len(recs), r.stderr[-300:])
    got = _sectors(recs[0]['ranges'][0][0x20000:0x20000 + 0x700 * 2])
    assert list(got)[0] == 0, list(got)                                  # the track's first sector (byte 5000 of the old disk before)
    for s, (_, data) in got.items():
        assert data == two[s * 512:(s + 1) * 512], s


def test_a_pc_relative_operand_takes_no_data_cycle_of_the_pattern(tmp_path):
    """1.7.7 (Tower Assault, `move.w $c19454(pc),$96(a6)` = DMACON, frame 4504): Moira reads a PC-relative operand as
    program stream and the bus pattern holds it as a prefetch; the translation read it as data and took the pattern's
    data cycle - the write's - so the write came behind the final prefetches (vAmiga slot 224, the host slot 0 of the
    next line; audio channel 3 started on another line). Two writes on a free bus: move.w #$111,COLOR00 then
    move.w $1100(pc),COLOR01 - the colour clocks between them follow from the two patterns."""
    from arek.m68k import buspat
    from arek.m68k.decoder import decode
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    code = bytes.fromhex('33fc011100dff180' '33fa00f600dff182' '60fe')    # $1100 - $100a = $f6
    img = bytearray(0x2000)
    img[0x1000:0x1000 + len(code)] = code
    img[0x1100:0x1102] = bytes.fromhex('0222')
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    one, two = (buspat.variants(decode(bytes(img), 0, a))[0]['items'] for a in (0x1000, 0x1008))
    assert two == ['p', 'p', 'p', 'd', 'p', 'p'] and one.count('d') == 1 and all(x in ('p', 'd') for x in one)
    want = 2 * ((len(one) - one.index('d') - 1) + two.index('d') + 1)       # a bus cycle = 2 colour clocks
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    assert 'rd16_pc(0x1100u)' in src
    (tmp_path / 'game.c').write_text(src)
    exe = tmp_path / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1200u',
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
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '1', '--reglog', str(tmp_path / 'reg.bin'), '--reglog-regs', '180-182'],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    recs = trace.read_reglog(str(tmp_path / 'reg.bin'))
    assert [(x['reg'], x['value'], x['v']) for x in recs] == [(0x180, 0x111, 100), (0x182, 0x222, 100)], recs
    assert recs[1]['h'] - recs[0]['h'] == want == 10, (recs, want)        # before 1.7.7: 14 (the write behind both prefetches)
