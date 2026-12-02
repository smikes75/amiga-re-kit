"""1.7.1 - 1.7.4 (Alien Breed: Tower Assault, ABTA KIT-GAPS G13 - G17).

G13: a read of unmapped memory sees the DMA of its own slot. Moira reads one colour clock into the bus cycle (sync(2),
then the access); Agnus has run that slot by then. V31, frame 8915: the prefetch in slot 108, the read at 110 - BPL5's
word fetched there ($199E); the host took slot 109's (BPL3, $0000) and the object tables went apart. With 4 lowres planes
(tests/data/floating_bus.s) a read never starts in a bitplane's slot; floating_bus5.s has 5.

G14: an audio interrupt request comes at the Paula model's time (vAmiga: AUDxIR + DMA_CYCLES(1)), not at the instruction
boundary where the host ran Paula up to now - the level-4 handler came an instruction late (V50, frame 8930: after a
jsr, +16 colour clocks). tests/data/aud_irq.s: AUD3 blocks of 3 words at period 123, a main loop of mixed instructions;
the handler stores VHPOSR and the stacked PC: all 512 vAmiga records (43 before)."""
import os
import struct
import subprocess

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import decoder, recomp

DATA = os.path.join(os.path.dirname(__file__), 'data')


def test_a_read_in_a_bitplanes_slot_gives_that_slots_word(tmp_path):
    """floating_bus5.bin on the host: 767 of vAmiga's 768 words (with the slot before the read's: 650). The one left,
    record 147, reads on the frame's last line: vAmiga $0000, the host the prefetched word - open."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    PROBE, L3, TABLE = 0x40000, 0x3f000, 0x60000
    SLED_ENDS = (0x401dc, 0x40202, 0x4022c, 0x40252, 0x4027a, 0x402a0, 0x402c8, 0x402f0)
    BACK, DISPATCH = 0x40184, 0x40162
    rec = lambda b: [struct.unpack('>HHHH', b[8 * i:8 * i + 8]) for i in range(len(b) // 8)]
    with open(os.path.join(DATA, 'floating_bus5.bin'), 'rb') as f:
        pay = f.read()
    with open(os.path.join(DATA, 'floating_bus5_vamiga.bin'), 'rb') as f:
        want = rec(f.read())
    assert sum(1 for w in want if w[0] >> 12 == 5) > 100                      # plane 5's words: reads in its slot
    img = bytearray(0x80000)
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
    got = rec(mem[TABLE:struct.unpack('>I', mem[0x5fffc:0x60000])[0]])
    assert len(got) == 768
    assert [i for i, (g, w) in enumerate(zip(got, want)) if g != w] == [147]


def test_the_audio_request_comes_at_its_time(tmp_path):
    if not bus.compiler():
        pytest.skip('no C compiler')
    ENTRY, L3, L4 = 0x40078, 0x40092, 0x400aa
    with open(os.path.join(DATA, 'aud_irq.bin'), 'rb') as f:
        pay = f.read()
    ram = bytearray(0x80000)
    ram[0x40000:0x40000 + len(pay)] = pay
    for at, v in ((0x6c, L3), (0x70, L4), (0x80, 0x4000a), (0x5fff8, 0x60000)):
        ram[at:at + 4] = struct.pack('>I', v)
    ram[0x5fff6:0x5fff8] = struct.pack('>H', 850)                              # the VERTB count at the enable
    st = tmp_path / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    for off, v in ((0x9a, 0x4420), (0xd0, 0x0005), (0xd4, 3), (0xd6, 123)):   # INTENA AUD3 VERTB; AUD3LC $50000, LEN 3, PER 123
        creg[off:off + 2] = struct.pack('>H', v)
    (st / 'creg.bin').write_bytes(creg)
    # the registers of vAmiga's capture at "enable" (frame 1055, line 0, h 87): D4 and D6 set mulu's time
    (st / 'state.txt').write_text('ffff 8000ffff 1 0 0 0 ffffffff 0\n400aa 400f2 ffffffff fe86ee 1558 c014b6 dff000 7e000\n'
                                  '2004 87 0 40078\nfe 2 0 0 0 5500\n1055\n@lof 1\n'
                                  '@audio 3 0 0 0 -1 -1 50000 0 3 0 7b 0 0 0 0 0 0 0 -1\n')
    src, _, _ = recomp.generate(bytes(ram), 0, auto=[ENTRY, L3, L4], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    HOST, BUS = os.path.dirname(host.__file__), os.path.dirname(bus.__file__)
    exe = tmp_path / 'ht'
    subprocess.run([bus.compiler(), '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"',
                    '-DTICK_PC=0x40078u', '-DHOST_L3_PC=0x40092u', '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_040078',
                    '-DHOST_L3=f_040092', '-DHOST_L4=f_0400aa', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '8', '--range', '60000:1000'], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    table = [x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == L3][-1]['ranges'][0x60000]
    rec = lambda b: [struct.unpack('>HHI', b[8 * i:8 * i + 8]) for i in range(512)]
    with open(os.path.join(DATA, 'aud_irq_vamiga.bin'), 'rb') as f:
        want = rec(f.read())
    got = rec(bytes(table))
    assert all(w[2] for w in want)
    assert [i for i, (g, w) in enumerate(zip(got, want)) if g != w] == []


def test_a_write_to_unmapped_memory_takes_no_slot(tmp_path):
    """1.7.2 (ABTA KIT-GAP G15): vAmiga's poke of MemSrc::NONE only puts the word on the bus, and clr's read before
    its write is a peek of the same address: neither asks Agnus for a slot. The host took slots for both and waited -
    Tower Assault V33, frame 9158: clr.b (a1) with A1 = $8078D0A7 in a line with 5 lowres planes, 8 colour clocks
    instead of 6, and the run apart a frame later. tests/data/oob_write.s: clr.b / clr.w / clr.l / move.b / move.w /
    move.l / st / clr.b (a3)+ of $200000 at 128 places of such lines - VHPOSR after each as vAmiga's (23 of 768 before)."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    PROBE, L3, TABLE = 0x40000, 0x3f000, 0x60000
    SLED_ENDS = (0x401dc, 0x40202, 0x40228, 0x4024e, 0x40274, 0x4029a, 0x402c0, 0x402e6)
    BACK, DISPATCH = 0x40184, 0x40162
    rec = lambda b: [struct.unpack('>HHHH', b[8 * i:8 * i + 8]) for i in range(len(b) // 8)]
    with open(os.path.join(DATA, 'oob_write.bin'), 'rb') as f:
        pay = f.read()
    with open(os.path.join(DATA, 'oob_write_vamiga.bin'), 'rb') as f:
        want = rec(f.read())
    img = bytearray(0x80000)
    img[PROBE:PROBE + len(pay)] = pay
    img[L3:L3 + 2] = bytes.fromhex('4e73')
    roots = [PROBE, L3, BACK] + [v - 2 * d for v in SLED_ENDS for d in range(16)]
    src, _, _ = recomp.generate(bytes(img), 0, auto=roots, timing=True, bus_table=True, oob='bus',
                                flow=decoder.Flow(dynamic={DISPATCH}))
    assert 'oob_write_hook(a)' in src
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
    got = rec(mem[TABLE:struct.unpack('>I', mem[0x5fffc:0x60000])[0]])
    assert len(got) == 768 and len({w[3] >> 8 for w in want}) == 8
    assert [i for i, (g, w) in enumerate(zip(got, want)) if g != w] == []


def test_the_copper_fetches_its_list_as_the_cpu_left_it(tmp_path):
    """1.7.3 (ABTA KIT-GAP G16): the CPU rewrites a WAIT of the Copper's list after the frame's start, before the
    Copper fetches it. vAmiga's Copper reads the new word; the host's bus model had worked the frame out from the list
    at its start (Tower Assault V29, frame 9489: the split's WAIT 83 -> 81, the Copper's MOVEs two lines late, the CPU
    44 colour clocks behind by line 197). tests/data/cop_ram.s: WAIT 30, WAIT X, MOVE INTREQ SET|COPER - X rewritten on
    line 10 of every frame; COPER's entry (VHPOSR) in all 129 vAmiga records (none before: the previous frame's X)."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    ENTRY, L3 = 0x40060, 0x4009a
    with open(os.path.join(DATA, 'cop_ram.bin'), 'rb') as f:
        pay = f.read()
    ram = bytearray(0x80000)
    ram[0x40000:0x40000 + len(pay)] = pay
    for at, v in ((0x6c, L3), (0x80, 0x4000a), (0x5fff8, 0x60000)):
        ram[at:at + 4] = struct.pack('>I', v)
    ram[0x5fff6:0x5fff8] = struct.pack('>H', 850)
    st = tmp_path / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    for off, v in ((0x80, 0x0004), (0x82, 0x0100), (0x9a, 0x4030)):       # COP1LC = the list; INTENA COPER VERTB
        creg[off:off + 2] = struct.pack('>H', v)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text('ffff 8000ffff 1 0 0 0 ffffffff 0\n40100 40104 ffffffff fe86ee 1558 c014b6 dff000 7e000\n'
                                  '2004 104 0 40060\nfe 2 0 0 0 5500\n1055\n@lof 1\n')
    src, _, _ = recomp.generate(bytes(ram), 0, auto=[ENTRY, L3], timing=True, bus_table=True)
    assert 'chip_write_hook(a)' in src
    (tmp_path / 'game.c').write_text(src)
    HOST, BUS = os.path.dirname(host.__file__), os.path.dirname(bus.__file__)
    exe = tmp_path / 'ht'
    subprocess.run([bus.compiler(), '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"',
                    '-DTICK_PC=0x40060u', '-DHOST_L3_PC=0x4009au', '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_040060',
                    '-DHOST_L3=f_04009a', os.path.join(HOST, 'arek_host_trace.c'), os.path.join(BUS, 'arek_bus.c'),
                    os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '135', '--range', '60000:320'], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    table = bytes([x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == L3][-1]['ranges'][0x60000])
    with open(os.path.join(DATA, 'cop_ram_vamiga.bin'), 'rb') as f:
        want_b = f.read()
    rec = lambda b, n: [struct.unpack('>HH', b[4 * i:4 * i + 4]) for i in range(n)]
    want = rec(want_b, len(want_b) // 4)
    got = rec(table, len(want))
    assert len(want) == 129 and len({w[0] >> 8 for w in want}) > 30          # X moves from frame to frame
    assert [i for i, (g, w) in enumerate(zip(got, want)) if g != w] == []


def test_clr_and_st_read_a_write_only_register_first(tmp_path):
    """1.7.4 (ABTA KIT-GAP G17): clr and Scc read their operand before they write it (Moira: readOp, prefetch,
    writeOp). A write-only custom register read takes the word on the bus (peekCustomFaulty16); Tower Assault's sound
    handler clears AUD3VOL with clr.w: vAmiga writes $33FC (the prefetched next opcode) and 0 four colour clocks later,
    the host wrote one 0 - 75 frames of the set's sound apart. tests/data/clr_wo.s on vAmiga (one per line): clr.w,
    clr.b, st of AUD0VOL, clr.w COLOR00 - $303C (the prefetched move.w #imm,d0), then 0 / 0 / $FFFF / 0, 4 later."""
    if not bus.compiler():
        pytest.skip('no C compiler')
    with open(os.path.join(DATA, 'clr_wo.bin'), 'rb') as f:
        pay = f.read()
    img = bytearray(0x80000)
    img[0x40000:0x40000 + len(pay)] = pay
    K = (0x4004c, 0x40058, 0x40064, 0x40070)                                 # k0-k3 behind the jump table
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x4000a] + list(K), timing=True, bus_table=True,
                                flow=decoder.Flow(dynamic={0x40040}))
    assert 'rmw_read16(0xdff0a8u);' in src and 'rmw_read8(0xdff0a9u);' in src and 'rmw_read8(0xdff0a8u);' in src
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(img)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7e000\n2700 0 0 4000a\nfe 0 0 0 0 5500\n100\n')
    HOST, BUS = os.path.dirname(host.__file__), os.path.dirname(bus.__file__)
    exe = tmp_path / 'ht'
    subprocess.run([bus.compiler(), '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"',
                    '-DTICK_PC=0x4007au', '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_04000a', '-DHOST_L3=host_ack_audio',
                    os.path.join(HOST, 'arek_host_trace.c'), os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'),
                    '-lm', '-o', str(exe)], check=True)
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '2', '--reglog', str(tmp_path / 'reg.bin'), '--reglog-regs',
                        '0a8,180'], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    rows = [(bv >> 16, bv & 0xffff, rv >> 16, rv & 0xffff, pc) for f, bv, rv, pc in
            struct.iter_unpack('<4I', (tmp_path / 'reg.bin').read_bytes())][4:36]
    pairs = {(a[4], a[2], a[3], b[3], (b[0] - a[0]) * 227 + b[1] - a[1]) for a, b in zip(rows[0::2], rows[1::2])}
    assert pairs == {(K[0], 0xa8, 0x303c, 0, 4), (K[1], 0xa8, 0x303c, 0, 4), (K[2], 0xa8, 0x303c, 0xffff, 4),
                     (K[3], 0x180, 0x303c, 0, 4)}, pairs
