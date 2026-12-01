"""1.7.0 (Alien Breed: Tower Assault, ABTA KIT-GAPS G11 and G12).

G11: an interrupt still pending at a handler's rte is taken at once - Moira's next execute() checks the IRQ before the
instruction at the stacked PC. Tower Assault's VBL handler raises COPER itself (INTREQ $8010); the host took it after one
more instruction of the main loop (6-9 colour clocks late, another instruction interrupted). Probe
(tests/data/irq_after_rte.s): the VBL handler raises COPER, reads VHPOSR, acks VERTB, rte; the COPER handler stores
VHPOSR at its entry and both stacked PCs. vAmiga: 71 colour clocks from the read to the entry in all 341 records, the
same PC.

G12: the state carries where the emulator's VAHL_INPUTS stood at a --capture-at stop (`@input N T`)."""
import json
import os
import struct
import subprocess
from collections import Counter

import pytest

from arek import bus, host
from arek.headless import trace
from arek.m68k import recomp

DATA = os.path.join(os.path.dirname(__file__), 'data')
SUPER, L3, TABLE = 0x4000a, 0x40052, 0x60000


def records(blob):
    out = []
    for i in range(len(blob) // 12):
        e, r, pc2, pc1 = struct.unpack('>HHII', blob[12 * i:12 * i + 12])
        if not pc1:
            break
        out.append((e, r, pc2, pc1))
    return out


def latency(e, r):
    return ((e >> 8) - (r >> 8)) * 227 + (e & 0xff) - (r & 0xff)


def test_vamiga_takes_the_pending_level_at_the_rte():
    with open(os.path.join(DATA, 'irq_after_rte_vamiga.bin'), 'rb') as f:
        recs = records(f.read())[2:]
    assert len(recs) > 300
    assert Counter(latency(e, r) for e, r, a, b in recs) == Counter({71: len(recs)})
    assert all(a == b for e, r, a, b in recs)


def test_the_host_takes_it_there_too(tmp_path):
    if not bus.compiler():
        pytest.skip('no C compiler')
    with open(os.path.join(DATA, 'irq_after_rte.bin'), 'rb') as f:
        pay = f.read()
    img = bytearray(0x80000)
    img[0x40000:0x40000 + len(pay)] = pay
    src, _, _ = recomp.generate(bytes(img), 0, auto=[SUPER, L3], timing=True, bus_table=True)
    (tmp_path / 'game.c').write_text(src)
    st = tmp_path / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(img)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    (st / 'creg.bin').write_bytes(bytes(512))
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7e000\n2700 0 0 4000a\nfe 0 0 0 0 5500\n100\n')
    HOST, BUS = os.path.dirname(host.__file__), os.path.dirname(bus.__file__)
    exe = tmp_path / 'ht'           # the trace driver: the probe's main loop is no wait loop the engine could hand a frame over in
    subprocess.run([bus.compiler(), '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp_path), '-DGAME_SRC="game.c"', '-DTICK_PC=0x40044u',
                    '-DHOST_L3_PC=0x40052u', '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_04000a', '-DHOST_L3=f_040052',
                    os.path.join(HOST, 'arek_host_trace.c'), os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'),
                    '-lm', '-o', str(exe)], check=True)
    r = subprocess.run([str(exe), str(st), str(tmp_path / 'o.vtr'), '60', '--range', '60000:1000'], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr
    last = [x for x in trace.records(str(tmp_path / 'o.vtr')) if x['pc'] == L3][-1]
    recs = records(last['ranges'][TABLE])[2:]
    assert len(recs) > 40
    assert Counter(latency(e, r) for e, r, a, b in recs) == Counter({71: len(recs)})   # before 1.7.0: 73-100
    assert all(a == b for e, r, a, b in recs)                                           # before: never the same PC


def test_the_input_count_at_a_capture_and_by_the_comparison_runs_breakpoints():
    """A capture run with breakpoints $C008CA (VBL), $C00ACE (tick) and the stop address $C00ABC: frame 12's VBL came on
    line 120 and $C00ABC alone took the line there. The run had taken 4 lines, its stop's frame 14 one of them; a run
    without $C00ABC 3 (Tower Assault V11: $C00ABC alone in frames 8562 and 8587 - the comparison run two lines behind)."""
    rec = lambda pc, f, v: {'kind': 'VTR2', 'pc': pc, 'frame': f, 'v': v}
    recs = [rec(0xc008ca, 11, 0), rec(0xc00abc, 11, 57), rec(0xc00ace, 11, 58), rec(0xc00abc, 12, 10), rec(0xc008ca, 12, 120),
            rec(0xc008ca, 13, 0), rec(0xc008ca, 14, 1), rec(0xc00abc, 14, 66)]
    assert trace.inputs_state(recs) == (4, True)
    assert trace.inputs_state(recs, pcs={0xc008ca, 0xc00ace}) == (3, True)
    assert trace.inputs_state(recs[:-2] + [rec(0xc00abc, 14, 166)], pcs={0xc008ca}) == (2, False)
    assert trace.inputs_state([]) is None


def test_the_state_writes_the_input_line(tmp_path, capsys):
    cap = tmp_path / 'cap'
    cap.mkdir()
    (cap / 'ram.bin').write_bytes(bytes(4096))
    meta = {'d': [0] * 8, 'a': [0] * 7 + [0x7f000], 'pc': 0xc00abc, 'sr': 0x2000, 'ram_file': 'ram.bin', 'chips': {},
            'beam': {'frame': 14, 'position': [66, 121]}, 'inputs': 'in.txt', 'capture_at': 14, 'trace': 'c.vtr',
            'breakpoint': 0xc00abc}
    (cap / 'cpu.json').write_text(json.dumps(dict(meta, inputs_taken=4, inputs_frame_taken=True)))
    host.state(str(cap), str(tmp_path / 'st'))
    assert '@input 4 1' in (tmp_path / 'st' / 'state.txt').read_text().splitlines()
    (cap / 'cpu.json').write_text(json.dumps(meta))                     # before 1.7.0: no count, no trace next to it
    host.state(str(cap), str(tmp_path / 'st2'))
    assert not any(x.startswith('@input') for x in (tmp_path / 'st2' / 'state.txt').read_text().splitlines())
    with pytest.raises(ValueError):
        host.state(str(cap), str(tmp_path / 'st3'), inputs_pcs=[0xc008ca])
