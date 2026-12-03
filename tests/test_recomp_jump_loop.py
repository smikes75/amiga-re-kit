"""1.13.1 (Shadow of the Beast III, KIT-GAP G7): a chain of `jmp (An)` resolved at run time. The game's unpacker reads its
bits as a coroutine - `lea back(pc),a4 ; jmp (a5)` and back with `jmp (a4)` - and the translation made
`call_addr(m, m->a[5]); return;` of each jump: flat only where the C compiler turns the call into a jump (clang -O2 for
a native host does; WebAssembly does not - the browser's stack overflowed five seconds into a world). The routines'
entries run the chain in a loop now. Compiled here without optimisation and without sibling calls, on a small stack.
Synthetic programs only."""
import os
import shutil
import subprocess

import pytest

from arek.m68k import recomp
from arek.m68k.decoder import Flow

BASE = 0x1000
HOPS = 200000
# $1000 bsr.s $1008 ; moveq #9,d2 ; rts ; nop
# $1008 lea $CO.l,a5 ; move.l #HOPS,d7 ; moveq #0,d0
# $1016 lea $101c(pc),a4 ; $101a jmp (a5)
# $101c subq.l #1,d7 ; bne.s $1016 ; rts
# $CO   addq.l #1,d0 ; jmp (a4)                      - the coroutine: at $1100 in the image, or a module at $2000
DRIVER = '6106' '7409' '4e75' '4e71' '4bf9%08x' '2e3c%08x' '7000' '49fa0004' '4ed5' '5387' '66f6' '4e75'
CO = '5280' '4ed4'


def image(co_at, with_co=True):
    b = bytearray(0x110)
    d = bytes.fromhex(DRIVER % (co_at, HOPS))
    b[:len(d)] = d
    if with_co:
        b[0x100:0x104] = bytes.fromhex(CO)
    return bytes(b)


def build_and_run(tmp_path, src, ram_init, opt=('-O0', '-fno-optimize-sibling-calls'), stack_kb=256):
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        pytest.skip('no C compiler')
    c, exe = tmp_path / 'r.c', tmp_path / 'r'
    c.write_text(src)
    subprocess.run([cc, *opt, '-w', '-o', str(exe), str(c)], check=True)
    ram = bytearray(0x80000)
    for at, b in ram_init.items():
        ram[at:at + len(b)] = b
    (tmp_path / 'ram.bin').write_bytes(ram)
    (tmp_path / 'regs.txt').write_text(' '.join(['0'] * 15 + ['%x' % (0x80000 - 0x100)]) + '\n0 0 0 0 0\nf_%06x\n' % BASE)
    p = subprocess.run(['sh', '-c', 'ulimit -s %d; exec "$0" "$@"' % stack_kb, str(exe), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'),
                        str(tmp_path / 'out.bin'), str(tmp_path / 'log.txt')], capture_output=True, text=True)
    assert p.returncode == 0, (p.returncode, p.stderr[-300:])
    rows = (tmp_path / 'log.txt').read_text().split('\n')
    return [int(x, 16) for x in rows[:8]], [int(x, 16) for x in rows[8:16]]


def test_a_coroutine_of_run_time_jumps_runs_in_a_loop_not_in_frames(tmp_path):
    img = image(0x1100)
    src, _, entries = recomp.generate(img, BASE, auto=[0x1000, 0x101c, 0x1100], with_main=True, flow=Flow(dynamic={0x101a, 0x1102}))
    assert 'JMP_TO(m->a[5]);' in src and 'JMP_TO(m->a[4]);' in src and 'call_addr(m, m->a[5]); return;' not in src
    assert 'static void f_001100_j(M68 *m) {' in src and 'void f_001100(M68 *m) { JMP_RUN(f_001100_j, 0x1100u); }' in src
    assert 'void f_001000(M68 *m) {' in src and 'f_001000_j' not in src        # a routine without such a jump is one function, as before
    d, a = build_and_run(tmp_path, src, {BASE: img})
    assert d[0] == HOPS and d[7] == 0 and d[2] == 9                             # every hop made; the bsr's caller went on behind the chain
    assert a[7] == 0x80000 - 0x100 + 4                                         # (the driver's entry has no return address: its rts took a long)


def test_the_same_chain_as_the_optimiser_makes_it(tmp_path):
    img = image(0x1100)
    src, _, _ = recomp.generate(img, BASE, auto=[0x1000, 0x101c, 0x1100], with_main=True, flow=Flow(dynamic={0x101a, 0x1102}))
    d, _ = build_and_run(tmp_path, src, {BASE: img}, opt=('-O2',), stack_kb=8192)
    assert d[0] == HOPS and d[7] == 0 and d[2] == 9


def test_the_chain_through_an_overlay_module(tmp_path):
    """The coroutine is a module loaded at $2000: every other hop goes through overlay_call and the module's dispatcher -
    the module's entry is reached from the loop too and hands its target back."""
    img = image(0x2000, with_co=False)
    main, _, _ = recomp.generate(img, BASE, auto=[0x1000, 0x101c], with_main=True, flow=Flow(dynamic={0x101a}, overlays=[(0x2000, 0x100, 4)]))
    mod, _, _ = recomp.generate(bytes.fromhex(CO), 0x2000, auto=[0x2000],
                                flow=Flow(prefix=('co_', 0x2000, 0x2100), lib=True, module=(0x2000, 4), dynamic={0x2002}, overlays=[(0x2000, 0x100, 4)]))
    assert 'void f_co_002000(M68 *m) { JMP_RUN(f_co_002000_j, 0x2000u); }' in mod
    d, _ = build_and_run(tmp_path, main + '\n' + mod, {BASE: img, 0x2000: bytes.fromhex(CO)})
    assert d[0] == HOPS and d[7] == 0 and d[2] == 9


def test_the_profiles_entry_keeps_its_count_around_the_loop(tmp_path):
    img = image(0x1100)
    src, _, _ = recomp.generate(img, BASE, auto=[0x1000, 0x101c, 0x1100], with_main=True, profile=True, flow=Flow(dynamic={0x101a, 0x1102}))
    assert 'f_001100_body(m);' not in src.split('static void f_001100_body(M68 *m) {')[0].split('void f_001100(M68 *m) {')[1]
    assert 'JMP_RUN(f_001100_body, 0x1100u); prof_leave(); }' in src
    d, _ = build_and_run(tmp_path, src, {BASE: img})
    assert d[0] == HOPS and d[2] == 9
