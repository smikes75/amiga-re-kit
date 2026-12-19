"""1.22.0: arek scene analyse - the structure of a picture from one run, with no hint from the game.

A synthetic game (made here, no game data) runs in the kit's trace host with --displog: a playfield of two planes the
display scrolls both ways with the camera (bitplane pointers and BPLCON1), under it a band the Copper gives pointers of
its own that go at half the camera's speed, a panel that stands, a sprite at a quarter of the camera's speed and one
that stands, a sky colour the Copper sets on five rows. The game keeps its camera in two words and a counter for each
slower layer. The analysis must find all of it from the log and the trace of the RAM. Then the parts that need no
host: counters that wrap, a counter of tiles, a log that is none, the draft of the adapter."""
import json
import os
import random
import struct
import subprocess

import pytest

from arek import bus, cli, host, scene
from arek.m68k import recomp

np = pytest.importorskip('numpy')

HOST = os.path.dirname(host.__file__)
BUS = os.path.dirname(bus.__file__)
COP = 0x3000
CAMX, CAMY, HALF, QUARTER = 0x4000, 0x4002, 0x4008, 0x400a
FRAMES = 330

# the game: every frame at line 300 the camera goes a pixel across (16..176 and back) and a pixel down (0..40 and back);
# the Copper list's pointers and BPLCON1 of both bands and the sprite's position are written from it
GAME = ('4df900dff000'              # 1000 lea $dff000,a6
        '203900dff004'              # 1006 move.l $dff004,d0            VPOSR, VHPOSR
        'e088'                      # 100c lsr.l #8,d0
        '024001ff'                  # 100e andi.w #$1ff,d0              the line
        '0c40012c'                  # 1012 cmpi.w #300,d0
        '66ee'                      # 1016 bne.s $1006
        '30384000'                  # 1018 move.w $4000.w,d0            <- the record's pc: camera x
        'd0784004'                  # 101c add.w $4004.w,d0
        '31c04000'                  # 1020 move.w d0,$4000.w
        '0c4000b0'                  # 1024 cmpi.w #176,d0
        '6504'                      # 1028 bcs.s $102e
        '44784004'                  # 102a neg.w $4004.w
        '0c400010'                  # 102e cmpi.w #16,d0
        '6204'                      # 1032 bhi.s $1038
        '44784004'                  # 1034 neg.w $4004.w
        '32384002'                  # 1038 move.w $4002.w,d1            camera y
        'd2784006'                  # 103c add.w $4006.w,d1
        '31c14002'                  # 1040 move.w d1,$4002.w
        '0c410028'                  # 1044 cmpi.w #40,d1
        '6504'                      # 1048 bcs.s $104e
        '44784006'                  # 104a neg.w $4006.w
        '4a41'                      # 104e tst.w d1
        '6604'                      # 1050 bne.s $1056
        '44784006'                  # 1052 neg.w $4006.w
        '3400' 'e84a' 'd442'        # 1056 move.w d0,d2 / lsr.w #4,d2 / add.w d2,d2      2 * (x >> 4)
        '3601' 'ed4b' 'd443'        # 105c move.w d1,d3 / lsl.w #6,d3 / add.w d3,d2      + 64 * y
        '31c2%(a1)04x'              # 1062 move.w d2,(BPL1PTL of the playfield).w
        '06423000'                  # 1066 addi.w #$3000,d2
        '31c2%(a2)04x'              # 106a move.w d2,(BPL2PTL).w
        '740f' '3600' '0243000f'    # 106e moveq #15,d2 / move.w d0,d3 / andi.w #15,d3
        '9443' '3602' 'e94b' '8443'  # 1076 sub.w d3,d2 / move.w d2,d3 / lsl.w #4,d3 / or.w d3,d2
        '31c2%(ac)04x'              # 107e move.w d2,(BPLCON1).w
        '3400' 'e24a'               # 1082 move.w d0,d2 / lsr.w #1,d2                    the band under it: x / 2
        '31c24008'                  # 1086 move.w d2,$4008.w
        '3602' 'e84b' 'd643'        # 108a move.w d2,d3 / lsr.w #4,d3 / add.w d3,d3
        '06436000'                  # 1090 addi.w #$6000,d3
        '31c3%(b1)04x'              # 1094 move.w d3,(the band's BPL1PTL).w
        '06431000'                  # 1098 addi.w #$1000,d3
        '31c3%(b2)04x'              # 109c move.w d3,(the band's BPL2PTL).w
        '0242000f' '760f' '9642'    # 10a0 andi.w #15,d2 / moveq #15,d3 / sub.w d2,d3
        '3403' 'e94a' '8642'        # 10a8 move.w d3,d2 / lsl.w #4,d2 / or.w d2,d3
        '31c3%(bc)04x'              # 10ae move.w d3,(the band's BPLCON1).w
        '3400' 'e44a'               # 10b2 move.w d0,d2 / lsr.w #2,d2                    the sprite: x / 4
        '31c2400a'                  # 10b6 move.w d2,$400a.w
        '363c0117'                  # 10ba move.w #279,d3
        '9642' 'e24b'               # 10be sub.w d2,d3 / lsr.w #1,d3
        '55f90001a003'              # 10c2 scs $1a003                                    HSTART's low bit
        '13c30001a001'              # 10c8 move.b d3,$1a001
        '023900010001a003'          # 10ce andi.b #1,$1a003
        '203900dff004' 'e088' '024001ff' '0c40012c'      # 10d6 the line again
        '67ee'                      # 10e6 beq.s $10d6
        '6000ff1c')                 # 10e8 bra.w $1006


def copper():
    """The Copper list and where the game writes into it."""
    c, at = [], {}

    def mv(reg, val, name=None):
        if name:
            at[name] = COP + 4 * len(c) + 2
        c.append((reg, val))

    for reg, val in ((0x08e, 0x2c81), (0x090, 0xf4c1), (0x092, 0x0030), (0x094, 0x00d0), (0x100, 0x2200), (0x104, 0x0024),
                     (0x108, 22), (0x10a, 22), (0x180, 0x004), (0x182, 0xfff), (0x184, 0xf80), (0x186, 0x08f),
                     (0x1a2, 0xff0), (0x1a4, 0xf0f), (0x1a6, 0x0ff), (0x1aa, 0xfa0), (0x1ac, 0xa0f), (0x1ae, 0x0fa)):
        mv(reg, val)
    for k in range(8):
        a = {0: 0x1a000, 2: 0x1a100}.get(k, 0x1b000)
        mv(0x120 + 4 * k, a >> 16); mv(0x122 + 4 * k, a & 0xffff)
    mv(0x0e0, 1); mv(0x0e2, 0, 'a1'); mv(0x0e4, 1); mv(0x0e6, 0x3000, 'a2'); mv(0x102, 0, 'ac')
    for line, col in ((54, 0x006), (74, 0x008), (94, 0x00a), (114, 0x00c)):      # the sky's colour, row by row
        c.append((line << 8 | 1, 0xfffe)); mv(0x180, col)
    c.append((144 << 8 | 1, 0xfffe))                                             # the band under the playfield
    mv(0x0e0, 1); mv(0x0e2, 0x6000, 'b1'); mv(0x0e4, 1); mv(0x0e6, 0x7000, 'b2'); mv(0x102, 0, 'bc'); mv(0x180, 0x020)
    c.append((204 << 8 | 1, 0xfffe))                                             # the panel
    mv(0x0e0, 1); mv(0x0e2, 0x8000); mv(0x0e4, 1); mv(0x0e6, 0x9000); mv(0x102, 0); mv(0x180, 0x200)
    c.append((0xffff, 0xfffe))
    return b''.join(struct.pack('>HH', a, b) for a, b in c), at


def sprite(vstart, rows, hstart, rnd):
    v = 0x2c + vstart
    d = struct.pack('>HH', v << 8 | hstart >> 1, (v + rows) << 8 | (hstart & 1))
    for _ in range(rows):
        d += struct.pack('>HH', rnd.getrandbits(16) | 0x8001, rnd.getrandbits(16))
    return d + bytes(4)


def build(tmp, cc):
    """The game's run in the trace host: the prefix of its display log and trace."""
    cop, at = copper()
    img = bytearray(0x2000)
    code = bytes.fromhex(GAME % at)
    img[0x1000:0x1000 + len(code)] = code
    img[0x1200:0x1202] = bytes.fromhex('4e73')
    src, _, _ = recomp.generate(bytes(img), 0, auto=[0x1000, 0x1200], timing=True, bus_table=True)
    (tmp / 'game.c').write_text(src)
    exe = tmp / 'host_trace'
    subprocess.run([cc, '-O1', '-w', '-I', BUS, '-I', HOST, '-I', str(tmp), '-DGAME_SRC="game.c"', '-DTICK_PC=0x1018u',
                    '-DHOST_IPL_MODEL=1', '-DHOST_ENTRY=f_001000', '-DHOST_L3=f_001200', os.path.join(HOST, 'arek_host_trace.c'),
                    os.path.join(BUS, 'arek_bus.c'), os.path.join(BUS, 'arek_bus_vamiga.c'), '-lm', '-o', str(exe)], check=True)
    rnd = random.Random(1974)
    ram = bytearray(0x80000)
    ram[:len(img)] = img
    ram[COP:COP + len(cop)] = cop
    ram[CAMX:CAMX + 8] = struct.pack('>4H', 96, 20, 1, 1)                        # x, y, their steps
    for a, n in ((0x10000, 148 * 64), (0x13000, 148 * 64), (0x16000, 60 * 64), (0x17000, 60 * 64), (0x18000, 40 * 64), (0x19000, 40 * 64)):
        ram[a:a + n] = bytes(rnd.getrandbits(8) for _ in range(n))               # the pictures: noise, every row its own
    s0, s2 = sprite(20, 16, 255, rnd), sprite(50, 12, 169, rnd)
    ram[0x1a000:0x1a000 + len(s0)] = s0
    ram[0x1a100:0x1a100 + len(s2)] = s2
    st = tmp / 'state'
    st.mkdir()
    (st / 'chip.bin').write_bytes(ram)
    (st / 'slow.bin').write_bytes(bytes(0x80000))
    creg = bytearray(512)
    creg[0x96:0x98] = struct.pack('>H', 0x03a0)                                   # DMAEN, BPLEN, COPEN, SPREN
    creg[0x80:0x84] = struct.pack('>HH', 0, COP)
    (st / 'creg.bin').write_bytes(creg)
    (st / 'state.txt').write_text('0 0 0 0 0 0 0 0\n0 0 0 0 0 0 0 7f000\n2700 %d 0 1000\nfe 0 0 0 0 5500\n100\n' % (10 * 227))
    prefix = str(tmp / 'run')
    r = subprocess.run([str(exe), str(st), prefix + '.vtr', str(FRAMES), '--range', '0:20000', '--displog', prefix],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return prefix


@pytest.fixture(scope='module')
def run(tmp_path_factory):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    prefix = build(tmp_path_factory.mktemp('scene'), cc)
    yield prefix, scene.analyse(prefix)
    for ext in ('.px', '.vtr', '.dl'):                      # 180 MB of pictures and memory
        os.unlink(prefix + ext)


def layer(r, source, row, kind=None):
    """The report's line of a source that covers a beam row."""
    hits = [e for e in r['layers'] if e['source'] == source and e['rows'][0] <= row <= e['rows'][1] and (kind is None or e['kind'] == kind)]
    assert len(hits) == 1, [(e['source'], e['rows'], e['kind']) for e in r['layers']]
    return hits[0]


def cell(r, e, axis, addr):
    m = [m for m in r['memory'] if m['source'] == e['source'] and m['rows'] == e['rows'] and m['axis'] == axis]
    assert m, [(x['source'], x['rows'], x['axis']) for x in r['memory']]
    c = [c for c in m[0]['cells'] if c['addr'] == addr or addr in c['same']]
    assert c, ['%x' % c['addr'] for c in m[0]['cells']]
    return c[0]


def test_the_display_log_holds_every_frame_with_its_writes_and_fetches(run):
    prefix, _ = run
    frames, px = scene.load(prefix)
    assert len(frames) == FRAMES and px.shape == (FRAMES, 313)
    assert [f['frame'] for f in frames[:3]] == [100, 101, 102]
    f = frames[50]
    assert sorted(f['fetch'])[0] == 0x2c and sorted(f['fetch'])[-1] == 0xf3 and len(f['fetch']) == 200
    assert f['fetch'][0x2c]['n'] == 2 and f['fetch'][0x2c]['nw'] == 21 and f['fetch'][0x2c]['hr'] == 0
    sky = [(line, val) for line, cck, reg, cop, val in f['writes'] if reg == 0x180 and cop]
    assert [v for _, v in sky] == [0x004, 0x006, 0x008, 0x00a, 0x00c, 0x020, 0x200] and [l for l, _ in sky][1:5] == [54, 74, 94, 114]
    row = px[50][0x2c + 30]                                                     # a row of the playfield with the sprite on it
    assert set(np.unique(row['i'][129:449]).tolist()) <= {0, 1, 2, 3} and (row['i'][:129] == 255).all() and (row['i'][449:] == 255).all()
    assert (px[50][10]['i'] == 255).all() or (px[50][10]['i'] >= 253).all()      # a line above the window: no picture
    assert (row['s'] & 3).any() and not (row['s'] >> 2).any()                    # sprite 0's bits, no other channel
    assert ((px[50][0x2c + 55]['s'] >> 4) & 3).any()                             # sprite 2 on its rows


def test_the_window_and_the_main_band(run):
    _, r = run
    assert r['window']['rows'] == [44, 243] and r['window']['columns'] == [129, 448] and r['window']['planes'] == 2
    assert not r['window']['dual'] and not r['window']['hires']
    assert r['main']['source'] == 'PF' and r['main']['rows'] == [44, 143]
    assert abs(r['main']['moved'][0] - (FRAMES - 1)) <= 3 and abs(r['main']['moved'][1] - (FRAMES - 1)) <= 3    # a pixel a frame both ways
    m = layer(r, 'PF', 100)
    assert m['main'] and m['kind'] == 'main' and m['display']['pointers'] > 0.98 and not m['display']['buffers']
    assert m['made_of']['planes'] == [1, 2] and m['made_of']['row_bytes'] == 42 and m['made_of']['next_row'] == 64
    assert m['made_of']['plane_at'] == [0, 0x3000] and m['made_of']['ring'] is None and not m['inside']


def test_a_band_with_pointers_of_its_own_at_half_the_speed_and_a_panel(run):
    _, r = run
    b = layer(r, 'PF', 170)
    assert b['rows'] == [144, 203] and b['kind'] == 'follows' and abs(b['across'] - 0.5) < 0.02 and abs(b['down']) < 0.02
    assert b['display']['pointers'] > 0.95
    p = layer(r, 'PF', 220)
    assert p['rows'] == [204, 243] and p['kind'] == 'fixed'


def test_a_sprite_layer_and_a_sprite_that_stands(run):
    _, r = run
    s = layer(r, 'SPR', 70)
    assert s['made_of'] == {'kind': 'sprites', 'channels': [0], 'times_a_line': 1} or s['made_of']['channels'] == [0]
    assert s['rows'] == [64, 79] and s['kind'] == 'follows' and abs(s['across'] - 0.25) < 0.03 and abs(s['down']) < 0.02
    f = layer(r, 'SPR', 100)
    assert f['rows'] == [94, 105] and f['kind'] == 'fixed' and f['made_of']['channels'] == [2]


def test_the_colours_of_the_copper_list(run):
    _, r = run
    c = {c['colour']: c for c in r['colours']}
    assert c[0]['rows'] == 7 and c[0]['sets'] == 1 and c[0]['values'] == 7 and c[0]['rows_stand']
    assert 1 not in c or c[1]['rows'] == 1                                      # set once at the top, always the same


def test_the_cells_of_the_camera_and_of_every_layer(run):
    _, r = run
    m = layer(r, 'PF', 100)
    x = cell(r, m, 'across', CAMX)
    assert abs(x['per_px'] - 1) < 0.02 and x['error'] < 0.3 and x['together'] > 0.97 and x['ahead'] == 0 and not x['wraps']
    y = cell(r, m, 'down', CAMY)
    assert abs(y['per_px'] - 1) < 0.02 and y['error'] < 0.3 and y['ahead'] == 0
    first = [m_ for m_ in r['memory'] if m_['source'] == 'PF' and m_['rows'] == m['rows'] and m_['axis'] == 'across'][0]['cells'][0]
    assert first['addr'] == CAMX                                                # the camera comes first
    h = cell(r, layer(r, 'PF', 170), 'across', HALF)
    assert abs(h['per_px'] - 1) < 0.03 and h['error'] < 0.6                     # the band's own counter: a unit a pixel of the band
    q = cell(r, layer(r, 'SPR', 70), 'across', QUARTER)
    assert abs(q['per_px'] - 1) < 0.05 and q['error'] < 0.8


def test_the_report_and_the_adapter(run, tmp_path, capsys):
    prefix, r = run
    t = scene.format_report(r)
    assert 'WINDOW  320 x 200: beam rows 44-243, columns 129-448; 2 bitplanes' in t
    assert 'PF   rows  44-143  across 1, down 1         [MAIN] BPL1/2, 42 bytes a row, the next row +64 bytes' in t
    assert 'scrolled by the display: pointers + BPLCON1 give the measured shift in 100 % of the moving frames' in t
    assert 'PF   rows 144-203  across 1/2, down 0' in t and 'PF   rows 204-243  fixed on the screen' in t
    assert 'SPR  rows  64-79   across 1/4, down 0       sprites 0' in t and 'SPR  rows  94-105  fixed on the screen      sprites 2' in t
    assert 'COLOR00  on   7 rows' in t and 'the same in every frame: fixed on the screen' in t
    assert '$004000.w  steps with it in 100 % of the frames; 1 per px, error 0.00 px; ahead +0' in t
    js = scene.adapter_js(r, '1.22.0')
    assert 'export const WINDOW = { rows: [44, 243], columns: [129, 448], width: 320, height: 200 };' in js
    assert 'export const CAMERA = { x: { addr: 0x4000, size: 2, perPx: 1 }, y: { addr: 0x4002, size: 2, perPx: 1 } };' in js
    assert "{ id: 'pf-100', source: 'PF', planes: [1, 2], band: [100, 159], kind: 'follows', speed: [0.5, 0]" in js
    assert "{ id: 'spr-50', source: 'SPR', sprites: [2], band: [50, 61], kind: 'fixed', speed: [0, 0], cells: [null, null] }," in js
    out, adapter = tmp_path / 'r.json', tmp_path / 'scene.js'
    assert cli.main(['scene', 'analyse', prefix, '--json', '--out', str(out), '--adapter', str(adapter), '--quiet', '--no-memory']) == 0
    j = json.loads(out.read_text())
    assert j['window'] == r['window'] and j['memory'] == [] and j['kit'] and [e['rows'] for e in j['layers']] == [e['rows'] for e in r['layers']]
    assert 'export function layers(peek' in adapter.read_text()
    assert cli.main(['scene', 'analyse', prefix, '--quiet', '--no-memory']) == 0
    assert 'LAYERS' in capsys.readouterr().out


def test_the_mcp_tool(run, tmp_path):
    pytest.importorskip('mcp')
    from arek import mcp_server
    prefix, r = run
    m = mcp_server.scene_analyse(prefix, memory=False, adapter=str(tmp_path / 'a.js'))
    assert m['window'] == r['window'] and m['kit'] and m['memory'] == [] and 'LAYERS' in m['text']
    assert [e['rows'] for e in m['layers']] == [e['rows'] for e in r['layers']]
    assert (tmp_path / 'a.js').read_text().startswith('// A draft of a scene adapter')
    json.dumps(m)


# ------------------------------------------------------------------ without a host
def records(cols, n):
    """A trace's records: the words of ``cols`` ({address: per-frame values}) in a range of 64 bytes from $100."""
    out = []
    for f in range(n):
        d = bytearray(64)
        for a, v in cols.items():
            d[a - 0x100:a - 0x100 + 2] = struct.pack('>H', int(v[f]) & 0xffff)
        out.append({'frame': 1000 + f, 'ranges': {0x100: bytes(d)}})
    return out


def camera(n=400):
    """A camera that walks right and back with rests, 0-3 px a frame."""
    rnd = random.Random(7)
    x, way, xs = 600, 1, []
    for f in range(n):
        if f % 90 == 0:
            way = -way
        x += way * (0 if 30 <= f % 90 < 40 else rnd.choice((1, 1, 2, 3)))
        xs.append(x)
    return np.array(xs)


def test_a_fine_counter_that_wraps_and_a_counter_of_tiles():
    x = camera()
    cols = {0x100: x, 0x104: (-x) & 31, 0x108: x >> 5, 0x10c: x // 2, 0x110: np.arange(len(x)) * 3 % 200, 0x114: (x * 7 + 13) % 50}
    Cl = scene.cells(records(cols, len(x)))
    found = {c['addr']: c for c in scene.follow(Cl, x - x[0], np.ones(len(x), bool), top=8)}
    assert abs(found[0x100]['per_px'] - 1) < 0.01 and found[0x100]['error'] < 0.1 and not found[0x100]['wraps']
    assert abs(found[0x104]['per_px'] + 1) < 0.02 and found[0x104]['error'] < 0.3 and found[0x104]['wraps'] == 32     # 31, 30 .. 0, 31: -1 a pixel
    assert abs(found[0x108]['per_px'] - 1 / 32) < 0.004 and 1.5 < found[0x108]['error'] < 13                           # one step per 32 px
    assert abs(found[0x10c]['per_px'] - 0.5) < 0.02
    assert 0x110 not in found                                                   # a clock is no camera when the camera rests and turns
    assert list(found)[0] == 0x100                                              # the exact one first
    t = scene.format_report(dict(run=dict(frames=1, first=0, last=0), window=dict(width=1, height=1, rows=[0, 0], columns=[0, 0], planes=1, dual=False, ham=False, hires=False),
                                 main=dict(source='PF', rows=[0, 0], moved=[99, 0], pace=[0, 0], even=[False, False], known=1), layers=[], colours=[],
                                 memory=[dict(source='PF', rows=[0, 0], axis='across', cells=list(found.values()), even=False)]))
    assert '$000104.w  steps with it in 100 % of the frames; -1 per px, error 0.00 px, wraps at 32; ahead +0' in t
    assert '1/32 per px' in t and '(a coarse counter: one step per 32 px)' in t


def test_a_cell_that_is_a_frame_ahead_and_a_jump_of_the_game():
    x = camera()
    ahead = np.concatenate([x[1:], x[-1:]])                                     # the game's cell: the next frame's picture
    broken = x.copy(); broken[250:] += 40                                       # one jump of the game in mid-run
    hop = x.copy(); hop[250:] += 12
    Cl = scene.cells(records({0x100: ahead, 0x104: broken, 0x108: hop}, len(x)))
    found = {c['addr']: c for c in scene.follow(Cl, x - x[0], np.ones(len(x), bool))}
    assert found[0x100]['ahead'] == 1 and found[0x100]['error'] < 0.1
    assert abs(found[0x104]['per_px'] - 1) < 0.02 and found[0x104]['error'] < 0.5 and found[0x104]['breaks'] == 1      # a new value: 40 away
    assert abs(found[0x108]['per_px'] - 1) < 0.02 and found[0x108]['error'] < 0.5 and found[0x108]['breaks'] == 1      # a step of 12 the picture did not make


def test_a_scroll_at_one_pace_is_told(tmp_path):
    assert scene._even(np.full(600, 0.25), None) and not scene._even(np.concatenate([np.full(300, 1.0), np.zeros(300)]), None)


def test_what_is_no_display_log_is_refused(tmp_path):
    with pytest.raises(scene.SceneError, match='no display log'):
        scene.load(str(tmp_path / 'none'))
    (tmp_path / 'x.dl').write_bytes(b'something else')
    with pytest.raises(scene.SceneError, match='is no display log'):
        scene.load(str(tmp_path / 'x'))
    (tmp_path / 'v.dl').write_bytes(b'ARDL' + struct.pack('<3H', 9, 313, 456))
    with pytest.raises(scene.SceneError, match='version 9'):
        scene.load(str(tmp_path / 'v'))
    (tmp_path / 'e.dl').write_bytes(b'ARDL' + struct.pack('<3H', 1, 313, 456))
    (tmp_path / 'e.px').write_bytes(b'')
    with pytest.raises(scene.SceneError, match='no whole frame'):
        scene.load(str(tmp_path / 'e'))
    assert cli.main(['scene', 'analyse', str(tmp_path / 'none'), '--quiet']) == 1


def test_a_trace_without_memory_is_refused():
    with pytest.raises(scene.SceneError, match='no memory ranges'):
        scene.cells([{'frame': f, 'ranges': {}} for f in range(40)])
    with pytest.raises(scene.SceneError, match='too few'):
        scene.cells(records({0x100: np.arange(10)}, 10))
