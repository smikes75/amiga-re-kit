"""engine_save / engine_load (kit 1.17.0, Alien Breed Tower Assault): the game's state as a block of bytes.

A synthetic game - a main loop that counts, calls a subroutine, writes a colour and never waits; a level-3 handler with
the only wait loop; Paula playing a sample; a disk read at the start. The state is taken in the middle of a frame, at a
save point the main context passes (the loop's head, or the subroutine's entry). Put back, the run must go on exactly as
the run that was never interrupted: the same frame number, the same memory, the same picture, the same samples."""
import os
import shutil
import struct
import subprocess

import pytest

from arek import bus, host
from arek.m68k import recomp

HOST = os.path.dirname(os.path.abspath(host.__file__))
MAIN, LOOP, RET, SUB, L3, L4 = 0x1000, 0x1040, 0x104a, 0x1300, 0x1100, 0x1180
PROG = {
    MAIN: '4df900dff000'          # lea $dff000,a6
          '3d7cc020009a'          # move.w #$c020,$9a(a6)    INTENA: master + VERTB
          '7800'                  # moveq #0,d4              disk 0
          '323c0003'              # move.w #3,d1             sector 3
          '343c0002'              # move.w #2,d2             two sectors
          '41f85000'              # lea $5000.w,a0
          '4eb900001200'          # jsr $1200                the game's read routine (extern)
          '2d7c0000600000a0'      # move.l #$6000,$a0(a6)    AUD0LC
          '3d7c001000a4'          # move.w #16,$a4(a6)       AUD0LEN
          '3d7c010000a6'          # move.w #$100,$a6(a6)     AUD0PER
          '3d7c004000a8'          # move.w #64,$a8(a6)       AUD0VOL
          '3d7c82010096'          # move.w #$8201,$96(a6)    DMACON: master + AUD0
          '52784000'              # LOOP: addq.w #1,$4000    a routine entry the loop passes: a save point
          '4eb900001300'          #       jsr $1300
          '33f8400000dff180'      # RET:  move.w $4000.w,$dff180   COLOR00 all through the frame: the picture shows the phase
          '60ec',                 #       bra.s LOOP
    SUB: '52784004'               # addq.w #1,$4004          the other save point: a subroutine's entry
         '31f900dff0064006'       # move.w $dff006,$4006.w   the beam's place into memory
         '4e75',                  # rts
    L3: '52784002'                # addq.w #1,$4002
        '33fc002000dff09c'        # move.w #$20,$dff09c      clear VERTB
        '123900dff006'            # move.b $dff006,d1        the only wait loop, inside the handler
        'b23900dff006'            # w: cmp.b $dff006,d1
        '67f8'                    #    beq.s w
        '4e73',                   # rte
    L4: '4e73',
}
EXTERNS = '''
AHD_EXTERN(game_read, m->d[4], (int16_t)m->d[1], (uint16_t)m->d[2], m->a[0])
'''
KW = dict(defines=['HOST_L4=f_001180'])


def clang():
    cc = bus.compiler()
    if not cc:
        return False
    r = subprocess.run([cc, '--version'], capture_output=True, text=True)
    return 'clang' in (r.stdout + r.stderr)


def build_state(tmp_path):
    img = bytearray(0x2000)
    for at, hx in PROG.items():
        img[at:at + len(hx) // 2] = bytes.fromhex(hx)
    flow = recomp.flow_from_specs(bytes(img), 0, extern=['1200=game_read'])
    src, _, _ = recomp.generate(bytes(img), 0, auto=[MAIN, L3, L4, LOOP, RET], timing=True, bus_table=True, flow=flow)
    assert 'void f_001040(M68 *m)' in src and 'void f_00104a(M68 *m)' in src and 'void f_001300(M68 *m)' in src
    (tmp_path / 'game.c').write_text(src)
    (tmp_path / 'externs.c').write_text(EXTERNS)
    st = tmp_path / 'state'
    st.mkdir()
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    ram[0x6000:0x6020] = bytes((i * 37 + 11) & 0xff for i in range(32))       # the sample
    (st / 'chip.bin').write_bytes(ram)
    creg = bytearray(512)
    creg[0x96:0x98] = struct.pack('>H', 0x0200)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2000 0 0 1000\nfe 0 0 0 0 5500\n100\n')
    host.pack(str(st), str(tmp_path / 'state.bin'))
    adf = bytes(((i * 7) ^ (i >> 9)) & 0xff for i in range(80 * 2 * 11 * 512))
    (tmp_path / 'disk.adf').write_bytes(adf)
    return adf


def native_run(tmp_path, out, frames, save_at, extra=()):
    exe = [p for p in (out / 'arek_host_engine', out / 'arek_host_engine_mt') if p.exists()][0]
    aud = tmp_path / (out.name + '.aud')
    r = subprocess.run([str(exe), str(tmp_path / 'state.bin'), str(frames), '--disk', '0', str(tmp_path / 'disk.adf'), '--keys', 'none',
                        '--audhash', '--audout', str(aud)] + (['--save', str(save_at)] if save_at is not None else []) + list(extra),
                       capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stderr
    return {ln.split()[0]: ln.split()[1:] for ln in r.stdout.splitlines()}, aud.read_bytes()


def check_again(lines, aud, frames, save_at, pc):
    saved, first, again = lines['saved'], lines['first'], lines['again']
    assert saved[4] == '%06x' % pc
    done = int(saved[saved.index('after') + 1])
    assert save_at <= done <= save_at + 1                               # the first save point behind the request
    assert first[:6] == again[:6]                                       # frame N hash H rgb R: memory, picture, frame number
    assert again[-2:] == ['load', '0']
    s1, s2 = int(first[-1]), int(again[again.index('audio') + 1])       # 16-bit values written by the end of each run
    tail = aud[2 * s1:2 * s2]
    assert len(tail) > 4 * 400 * (frames - done - 1) and any(tail)      # some hundred stereo frames a frame, and not silence
    assert aud[2 * s1 - len(tail):2 * s1] == tail                       # the frames behind the save point sound the same again
    return done


@pytest.mark.parametrize('thread', [False, True])
def test_a_state_taken_in_the_main_loop_goes_on_as_the_run_would(tmp_path, thread):
    if not clang():
        pytest.skip('no clang (the state region is clang\'s #pragma clang section)')
    build_state(tmp_path)
    out = tmp_path / 'n'
    cmd = host.engine_build(str(out), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', native=True, thread=thread,
                            src=str(tmp_path / 'externs.c'), save_pcs=['%x' % LOOP], **KW)
    assert '-DAREK_STATE=1' in cmd and '-DENGINE_SAVE_PCS=0x1040u' in cmd
    lines, aud = native_run(tmp_path, out, 14, 6)
    check_again(lines, aud, 14, 6, LOOP)
    assert len(lines['saved'][-1]) == 16 and int(lines['saved'][0]) > 0x80000   # the id; the block holds the memory at least
    # the same build without a request: the run's own line is the uninterrupted one, and the first run of --save is it too
    plain, _ = native_run(tmp_path, out, 14, None)
    assert 'saved' not in plain and plain['frames'][1:] == ['frame', lines['first'][1], 'hash', lines['first'][3]]
    # a build without save points says no and runs the same
    out2 = tmp_path / 'n2'
    host.engine_build(str(out2), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', native=True, thread=thread,
                      src=str(tmp_path / 'externs.c'), **KW)
    none, _ = native_run(tmp_path, out2, 14, 6)
    assert 'saved' not in none and none['frames'] == plain['frames']


def test_a_state_taken_in_a_subroutine_returns_through_the_stack(tmp_path):
    """The save point is a subroutine's entry: put back, the routine runs with an empty native stack and its rts leaves
    the engine's entry call - ENGINE_DYNAMIC goes on at the return address the 68000's stack holds (a translated entry)."""
    if not clang():
        pytest.skip('no clang')
    build_state(tmp_path)
    out = tmp_path / 'n'
    host.engine_build(str(out), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', native=True, dynamic=True,
                      src=str(tmp_path / 'externs.c'), save_pcs=[SUB], **KW)
    lines, aud = native_run(tmp_path, out, 12, 4)
    check_again(lines, aud, 12, 4, SUB)
    # without ENGINE_DYNAMIC the routine's rts ends the run: the engine says so (the frames behind the state never come)
    out2 = tmp_path / 'n2'
    host.engine_build(str(out2), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', native=True,
                      src=str(tmp_path / 'externs.c'), save_pcs=[SUB], **KW)
    lines2, _ = native_run(tmp_path, out2, 12, 4)
    assert lines2['saved'][:5] == lines['saved'][:5] and lines2['first'] == lines['first']
    assert lines2['again'][:2] != lines2['first'][:2] and lines2['frames'][0] == '0'


def test_save_point_arguments():
    assert host.save_pc_list(['c00abc', '$1300,1040']) == [0xc00abc, 0x1300, 0x1040] and host.save_pc_list(0x1040) == [0x1040]
    assert host.save_pc_list(None) == [] and host.save_pc_list('') == []
    cmd = host.engine_command('o', 'g/game.c', 'f_1', 'f_2', thread=True, save_pcs=['c00abc'])
    assert cmd[0] == 'emcc' and os.path.join('o', 'obj', 'arek_host_engine.o') in cmd and os.path.join('o', 'arek_state_tab.c') in cmd
    assert not any(x.endswith('arek_host_engine.c') for x in cmd) and any('"_engine_load"' in x for x in cmd)
    first = host.engine_state_compile('o', 'g/game.c', 'f_1', 'f_2', save_pcs=['c00abc'])
    assert first[0] == 'emcc' and '-c' in first and '-DENGINE_SAVE_PCS=0xc00abcu' in first and '-DENGINE_THREAD=1' in first
    plain = host.engine_command('o', 'g/game.c', 'f_1', 'f_2', thread=True)
    assert any(x.endswith('arek_host_engine.c') for x in plain) and '-DAREK_STATE=1' not in plain
    lib = host.engine_lib_commands('o', 'g/game.c', 'f_1', 'f_2', save_pcs=[0x1040])
    assert '-DAREK_STATE=1' in lib[0]


DRIVE = r'''
const fs = require('fs');
const [js, wasm, statePath, diskPath, other] = process.argv.slice(2);
const open = async (j, w) => await require(j)({ wasmBinary: fs.readFileSync(w) });
const until = async (f) => { const t0 = Date.now(); while (!f() && Date.now() - t0 < 30000) await new Promise((r) => setTimeout(r, 1)); if (!f()) throw new Error('hung'); };
const st = fs.readFileSync(statePath), disk = fs.readFileSync(diskPath);
const start = (M) => { const p = M._engine_alloc(st.length); M.HEAPU8.set(st, p); if (M._engine_init(p, st.length)) throw new Error('init');
  const q = M._engine_alloc(disk.length); M.HEAPU8.set(disk, q); M._engine_set_disk(0, q, disk.length); M._engine_hash_on(1); };
const frames = async (M, from, to) => { for (let f = from + 1; f <= to; f++) { M._engine_allow(f); await until(() => M._engine_done() >= f || M._engine_error()); } };
const str = (M, p) => { let s = ''; for (let i = p; M.HEAPU8[i]; i++) s += String.fromCharCode(M.HEAPU8[i]); return s; };
const line = (M) => { const n = M._engine_done(); return M._engine_fr_frame(n - 1) + ' ' + str(M, M._engine_hash_hex()); };
const sound = (M, k) => { const n = M._engine_done(), ring = M._engine_aud_ring() >> 1, size = M._engine_aud_size(); let h = 0;   // the last k frames' samples
  for (let f = n - k; f < n; f++) { const a = M._engine_fr_aud0(f), c = M._engine_fr_naud(f); for (let i = 0; i < 2 * c; i++) h = (Math.imul(h, 31) + M.HEAP16[ring + (2 * a + i) % (2 * size)]) | 0; }
  return h; };
(async () => {
  const M = await open(js, wasm);
  start(M); M._engine_allow(0); if (M._engine_run()) throw new Error('run');
  await frames(M, 0, 6);
  if (M._engine_save()) throw new Error('save');
  await frames(M, 6, 8); await until(() => M._engine_saved());
  const n = M._engine_saved(), block = M.HEAPU8.slice(M._engine_save_data(), M._engine_save_data() + n); M._engine_save_free();
  const id = str(M, M._engine_save_id());
  console.log('busy', M._engine_load(M._engine_save_data(), 0), (() => { const p = M._engine_alloc(n); M.HEAPU8.set(block, p); return M._engine_load(p, n); })());
  await frames(M, 8, 16);
  const want = line(M), wantSound = sound(M, 6);
  console.log('first', want, wantSound, n, id);
  // the same instance: stop, the state back, the frames behind it again
  const again = async (X, label, stop) => {
    if (stop) { X._engine_stop(); await until(() => X._engine_parked()); }
    const p = X._engine_alloc(n); X.HEAPU8.set(block, p);
    const r = X._engine_load(p, n);
    X._engine_allow(0); if (X._engine_run()) throw new Error('run again');
    let k = 0; while (k < 40) { await frames(X, k, k + 1); k++; if (line(X) === want) break; }
    console.log(label, line(X), sound(X, 6), r, k);
  };
  await again(M, 'again', true);
  // a new instance of the same file: a session of its own
  const N = await open(js, wasm); start(N); await again(N, 'fresh', false);
  // a cut block, no block, another build
  const N2 = await open(js, wasm); start(N2); { const p = N2._engine_alloc(n); N2.HEAPU8.set(block, p);
    console.log('refused', N2._engine_load(p, n - 1), N2._engine_load(p, 8), N2._engine_load(0, n)); }
  if (other) { const O = await open(other.replace(/\.wasm$/, '.js'), other); start(O); const p = O._engine_alloc(n); O.HEAPU8.set(block, p);
    console.log('other', O._engine_load(p, n), str(O, O._engine_save_id()) !== id); }
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
'''


def test_wasm_state_in_the_same_instance_and_in_a_new_one(tmp_path):
    """The page's way: the threaded WebAssembly build, engine_save while the game runs, the block copied out; then the
    state back in the same instance (engine_stop, engine_parked, engine_load, engine_run), in a new instance of the same
    file (a visitor's next session), and refused by another build and when it is cut off."""
    if not (shutil.which('emcc') and shutil.which('node')):
        pytest.skip('no emcc + node')
    build_state(tmp_path)
    args = (str(tmp_path / 'game.c'), 'f_001100', 'f_001000')
    cmd = host.engine_build(str(tmp_path / 'w'), *args, thread=True, src=str(tmp_path / 'externs.c'), save_pcs=[LOOP], **KW)
    assert str(tmp_path / 'w' / 'arek_state_tab.c') in cmd
    reg = host.wasm_state_region(str(tmp_path / 'w' / 'obj' / 'arek_host_engine.o'))
    segs, syms = host.wasm_object_data(str(tmp_path / 'w' / 'obj' / 'arek_host_engine.o'))
    assert reg['size'] > 0x80000 and syms['MEM'][0] == reg['segment'] and syms['AHD_IMG'][0] != reg['segment']
    assert segs[syms['AHD_IMG'][0]][1] == 'arek_keep'
    tab = (tmp_path / 'w' / 'arek_state_tab.c').read_text()
    assert 'AREK_ST_OFF = %du, AREK_ST_SIZE = %du' % (reg['offset'], reg['size']) in tab and reg['build'] in tab
    assert (tmp_path / 'w' / 'engine_mt.wasm').stat().st_size < 600000          # the region's zeros are not in the file
    # another build (the subroutine as a second save point): its states and this one's do not mix
    host.engine_build(str(tmp_path / 'o'), *args, thread=True, src=str(tmp_path / 'externs.c'), save_pcs=[LOOP, SUB], **KW)
    script = tmp_path / 'drive.js'
    script.write_text(DRIVE)
    r = subprocess.run(['node', str(script), str(tmp_path / 'w' / 'engine_mt.js'), str(tmp_path / 'w' / 'engine_mt.wasm'), str(tmp_path / 'state.bin'),
                        str(tmp_path / 'disk.adf'), str(tmp_path / 'o' / 'engine_mt.wasm')], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    out = {ln.split()[0]: ln.split()[1:] for ln in r.stdout.splitlines()}
    assert out['busy'] == ['-1', '-3']                                  # nothing given; the engine runs
    first = out['first']
    assert int(first[3]) > reg['size']                                  # the block: a head, the registers, the region
    assert out['again'][:3] == first[:3] and out['again'][3] == '0'     # frame, hash, the sound of the last six frames; loaded
    assert out['fresh'][:3] == first[:3] and out['fresh'][3] == '0'
    assert out['again'][4] == out['fresh'][4]                           # the same number of frames behind the save point
    assert out['refused'] == ['-1', '-1', '-1']
    assert out['other'] == ['-2', 'true']
    assert len(first[4]) == 16 and first[2] != '0'


def test_the_coroutine_build_has_no_save(tmp_path):
    if not (shutil.which('emcc') and shutil.which('node')):
        pytest.skip('no emcc + node')
    build_state(tmp_path)
    host.engine_build(str(tmp_path / 'a'), str(tmp_path / 'game.c'), 'f_001100', 'f_001000', src=str(tmp_path / 'externs.c'), save_pcs=[LOOP], **KW)
    script = tmp_path / 'no.js'
    script.write_text('''
const fs = require('fs');
(async () => { const M = await require(%s)({ wasmBinary: fs.readFileSync(%s) });
  console.log(M._engine_save(), M._engine_saved(), M._engine_load(0, 0)); process.exit(0); })().catch((e) => { console.error(e); process.exit(1); });
''' % (repr(str(tmp_path / 'a' / 'engine.js')), repr(str(tmp_path / 'a' / 'engine.wasm'))))
    r = subprocess.run(['node', str(script)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ['-1', '0', '-4']
