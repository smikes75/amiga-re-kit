"""1.24.0 (Shadow of the Beast III, KIT-GAP G24): an overlay area whose parts are loaded apart, and a module that is not
the code the RAM holds.

The game's area $B000-$67700 holds the music ($B000) and the world's zones with their code ($5FE8C), two files loaded
independently. One key over both (224 bytes of the music + windows in the world's data) knew only the pairs it had
met: the title's music under a world (MUSIC + FX OFF: the world loads no music) and the end screens' music over what
a world left were "unknown module", though both halves were translated. Parts loaded apart are areas of their own -
one --overlay each, a module per part (the image may stay the dump of the whole, --prefix cuts the part): every pair
is known then. The price is a key per part, and the music's first 224 bytes are the same in worlds 1 and 2, whose
players differ in a few immediates - so with -DAREK_DISCOVER a module's routines compare their code with the RAM.
Synthetic programs only."""
import itertools
import json
import subprocess
import sys

import pytest

from arek import cli, discover
from arek.m68k import recomp
from arek.m68k.decoder import Flow

from test_overlays import MAIN
from test_overlay_windows import MOD_1, MOD_2, PLAIN, mod_flow, module
from test_recomp_semantics import run

# main at $1000: jsr $2000.w (the music) ; jsr $2100.w (the world) ; rts
BOTH = '4eb82000' '4eb82100'


def music(n):
    """$2000: moveq #n,d0 ; jsr $2104.w (into the world's part) ; rts ; $2008: addq.l #n,d3 ; rts"""
    b = bytearray(0x100)
    b[0:8] = bytes.fromhex('70%02x4eb821044e75' % n)
    b[8:12] = bytes.fromhex('%04x4e75' % (0x5083 | n << 9))
    return bytes(b)


def world(n):
    """$2100: moveq #n,d1 ; rts ; $2104: addq.l #n,d2 ; jsr $2008.w (into the music's part) ; rts"""
    b = bytearray(0x100)
    b[0:4] = bytes.fromhex('72%02x4e75' % n)
    b[4:12] = bytes.fromhex('%04x4eb820084e75' % (0x5082 | n << 9))
    return bytes(b)


ONE = [(0x2000, 0x200, 4, ((0x2100, 4),))]                 # one area, its key goes on in the world's part
PARTS = [(0x2000, 0x100, 4), (0x2100, 0x100, 4)]           # an area a part
WINDOWS = [(0x2000, 0x100, 4), (0x2100, 0x100, 0, ((0x2102, 2), (0x2104, 2)))]   # a part told by windows alone: KEY 0


def whole(n, name):
    """The module of the whole area as arek discover dumped it: music n and world n."""
    src, _, _ = recomp.generate(music(n) + world(n), 0x2000, auto=[0x2000, 0x2008, 0x2100, 0x2104],
                                flow=Flow(prefix=(name, 0x2000, 0x2200), lib=True, module=(0x2000, 4), overlays=ONE))
    return src


def part(n, lo, name, areas=PARTS):
    """The module of one part, translated from the same dump of the whole area: --prefix cuts the part."""
    key = next(a[2] for a in areas if a[0] == lo)
    src, _, _ = recomp.generate(music(n) + world(n), 0x2000, auto=[lo, lo + (8 if lo == 0x2000 else 4)],
                                flow=Flow(prefix=(name, lo, lo + 0x100), lib=True, module=(lo, key), overlays=areas))
    return src


@pytest.mark.parametrize('m, w', list(itertools.product((1, 2), (1, 2))))
def test_one_key_over_two_parts_knows_only_the_pairs_it_met(tmp_path, m, w):
    """Music m with world w: of the four pairs the whole-area modules know the two that were dumped."""
    extra = '\n' + whole(1, 'w1_') + '\n' + whole(2, 'w2_')
    args = dict(auto=(0x1000,), flow=Flow(overlays=ONE), extra_c=extra, ram_init={0x2000: music(m), 0x2100: world(w)})
    if m == w:
        d, *_ = run(tmp_path, BOTH, {}, **args)
        assert d[:4] == [m, w, w, m]
    else:
        with pytest.raises(subprocess.CalledProcessError) as e:
            run(tmp_path, BOTH, {}, **args)
        assert e.value.returncode == 5                     # "overlay_call: unknown module at 002000"


@pytest.mark.parametrize('m, w, areas', [x + (a,) for x in itertools.product((1, 2), (1, 2)) for a in (PARTS, WINDOWS)])
def test_parts_loaded_apart_are_areas_of_their_own(tmp_path, m, w, areas):
    """An --overlay for each part, a module per part out of the same two dumps: every pair runs, and the calls from
    one part into the other go to the module that is there now (d2: the world's routine called by the music, d3: the
    music's routine called by the world). A part with nothing constant at its base: KEY 0 and windows only."""
    extra = ''.join('\n' + part(n, lo, 'p%d%s_' % (n, 'm' if lo == 0x2000 else 'w'), areas) for n in (1, 2) for lo in (0x2000, 0x2100))
    d, *_ = run(tmp_path, BOTH, {}, auto=(0x1000,), flow=Flow(overlays=areas), extra_c=extra,
                ram_init={0x2000: music(m), 0x2100: world(w)})
    assert d[:4] == [m, w, w, m]


def test_a_part_is_a_module_cut_out_of_the_whole_dump():
    """The image stays the dump of the whole area; the module is the part: its extent, its key bytes at its own base, a
    call into the other part through overlay_call, a window in the other part read from the same image."""
    from arek.headless.trace import fnv1a64
    src = part(2, 0x2100, 'pw_')
    assert 'overlay_register(0x%016xull, ovl_pw_, "pw_", 0x2100u, 4u, 0x2200u)' % fnv1a64(world(2)[:4]) in src
    assert 'overlay_call(m, 0x2008u);' in src and 'f_pw_002008' not in src and 'f_pw_002000' not in src
    far = Flow(prefix=('pw_', 0x2100, 0x2200), lib=True, module=(0x2100, 4, ((0x2000, 2),)), overlays=PARTS)
    src, _, _ = recomp.generate(music(2) + world(2), 0x2000, auto=[0x2100], flow=far)
    assert 'overlay_register_w(0x%016xull, ovl_pw_' % fnv1a64(world(2)[:4] + music(2)[:2]) in src
    with pytest.raises(recomp.Unsupported, match='outside the image'):      # the part alone does not hold that window
        recomp.generate(world(2), 0x2100, auto=[0x2100], flow=far)
    src = part(2, 0x2100, 'pw_', WINDOWS)                  # KEY 0: the fingerprint is the windows'
    assert ('static const uint32_t w[] = { 0x2102u, 2u, 0x2104u, 2u }; overlay_register_w(0x%016xull, ovl_pw_, "pw_", 0x2100u, 0u, 0x2200u, 2u, w)'
            % fnv1a64(world(2)[2:6])) in src
    assert recomp.flow_from_specs(b'', 0, overlay=['b000:1d800:224+b4da:2', '28800:3ef00:0+52400:256+5fe8c:20'], module='28800:0').module == (0x28800, 0)


# ---- a module taken by its key that is not the code in the RAM (-DAREK_DISCOVER)

def test_other_code_under_one_key_ends_the_run(tmp_path):
    """MOD_1 and MOD_2 begin alike (the key's 4 bytes) and differ in an immediate at $2011. Only MOD_1 is translated;
    the RAM holds MOD_2. Before: MOD_1's translation ran, d0 = 1, nothing said. Now, under arek discover: a record and
    exit 42 at the routine with the other byte."""
    rec = tmp_path / 'unknown.jsonl'
    extra = '\n' + module(MOD_1, 'ovA_', mod_flow('ovA_'))
    args = dict(auto=(0x1000, 0x1010), flow=PLAIN, extra_c=extra, ram_init={0x2000: MOD_2})
    d, *_ = run(tmp_path, MAIN, {}, **args)
    assert d[0] == 1                                       # without -DAREK_DISCOVER as before (a game's build)
    with pytest.raises(subprocess.CalledProcessError) as e:
        run(tmp_path, MAIN, {}, pre_c='#define AREK_DISCOVER 1\n', env={'AREK_UNKNOWN': str(rec)}, **args)
    assert e.value.returncode == 42
    assert json.loads(rec.read_text()) == {'kind': 'code', 'module': 'ovA_', 'fn': '002010', 'insn': '002010',
                                           'addr': '002011', 'image': '01', 'ram': '02'}
    p = subprocess.run([str(tmp_path / 'r'), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'), str(tmp_path / 'o.bin'),
                        str(tmp_path / 'l.txt')], capture_output=True, text=True)
    assert p.returncode == 42 and '"kind": "code"' in p.stderr                  # without $AREK_UNKNOWN the record goes to stderr
    assert 'module ovA_, routine 002010: the instruction at 002010 was translated from 01 at 002011, the RAM holds 02' in p.stderr
    d, *_ = run(tmp_path, MAIN, {}, pre_c='#define AREK_DISCOVER 1\n', env={'AREK_DISCOVER_CODE': '0'}, **args)
    assert d[0] == 1                                       # the check switched off


def test_the_modules_own_code_passes_and_only_routines_that_run_are_compared(tmp_path):
    """The RAM holds the module the translation was made from: clean. A routine nobody enters (a root that led into
    data, whose bytes the game changes) is never compared."""
    junk = Flow(prefix=('ovA_', 0x2000, 0x2100), lib=True, module=(0x2000, 4))
    img = bytearray(MOD_1)
    img[0x18:0x1c] = bytes.fromhex('70074e75')             # $2018: moveq #7,d0 ; rts - "data" a static root pointed at
    src, _, _ = recomp.generate(bytes(img), 0x2000, auto=[0x2000, 0x2018], flow=junk)
    assert 'AREK_CODE("ovA_", 0x2018u, "2018:7007.4e75");' in src
    ram = bytearray(img)
    ram[0x18:0x1c] = b'\xff\xff\xff\xff'                   # the data changed since the dump
    d, *_ = run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=PLAIN, extra_c='\n' + src, ram_init={0x2000: bytes(ram)},
                pre_c='#define AREK_DISCOVER 1\n')
    assert d[0] == 1 and d[1] == 4


def test_the_check_is_a_line_of_a_modules_routines_only():
    """AREK_CODE(module, entry, "ADDR:HEX.HEX;ADDR:HEX"): runs of addresses, a dot between instructions. The main translation
    and a library have none; what the translation reads from the RAM itself (--live, --operand) and a place it knows as
    rewritten (--smc) are left out."""
    src = module(MOD_1, 'ovA_', mod_flow('ovA_'))
    assert '    AREK_CODE("ovA_", 0x2000u, "2000:4eb82010.4e75");' in src and '    AREK_CODE("ovA_", 0x2010u, "2010:7001.4e75");' in src
    assert src.count('#ifdef AREK_DISCOVER') == 1 and '#define AREK_CODE(mod, entry, s) ((void)0)' in src
    main, _, _ = recomp.generate(bytes.fromhex(MAIN + '4e75'), 0x1000, auto=[0x1000, 0x1010], with_main=True, flow=PLAIN)
    assert '    AREK_CODE("' not in main and '#define AREK_CODE' not in main and 'void arek_code_check(const char *mod, uint32_t entry, const char *s)' in main
    lib, _, _ = recomp.generate(MOD_1, 0x2000, auto=[0x2000], flow=Flow(prefix=('lib_', 0x2000, 0x2100), lib=True))
    assert '    AREK_CODE("' not in lib and '#define AREK_CODE' not in lib
    # $2000: move.w #5,d0 ; addq.w #1,d0 ; move.w #7,d1 ; rts - the first immediate live, the second place rewritten
    code = bytes.fromhex('303c0005' '5240' '323c0007' '4e75')
    f = Flow(prefix=('ovA_', 0x2000, 0x2100), lib=True, module=(0x2000, 4), live={0x2000}, smc={0x2006: [bytes.fromhex('323c0009')]})
    src, _, _ = recomp.generate(code, 0x2000, auto=[0x2000], flow=f)
    assert '    AREK_CODE("ovA_", 0x2000u, "2004:5240;200a:4e75");' in src
    f = Flow(prefix=('ovA_', 0x2000, 0x2100), lib=True, module=(0x2000, 4), operands={0x2000: '5'}, declare=[])
    src, _, _ = recomp.generate(code, 0x2000, auto=[0x2000], flow=f)
    assert '    AREK_CODE("ovA_", 0x2000u, "2004:5240.323c0007.4e75");' in src


def test_a_long_routine_goes_in_pieces(tmp_path):
    """A string literal of any length is not every compiler's: 2000 characters a piece, and the pieces compare as one."""
    code = bytes.fromhex('5280' * 1500 + '4e75') + bytes(4)                     # 1500 addq.l #1,d0 ; rts
    f = Flow(prefix=('ovL_', 0x2000, 0x2000 + len(code)), lib=True, module=(0x2000, 4))
    src, _, _ = recomp.generate(code, 0x2000, auto=[0x2000], flow=f)
    line = next(x for x in src.splitlines() if x.startswith('    AREK_CODE("ovL_"'))
    assert line.count('" "') == 3 and max(len(x) for x in line.split('" "')) < 2100
    big = Flow(overlays=[(0x2000, 0x2000, 4)], dynamic={0x100a})
    d, *_ = run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=big, extra_c='\n' + src, ram_init={0x2000: code},
                pre_c='#define AREK_DISCOVER 1\n')
    assert d[0] == 1500
    other = bytearray(code)
    other[2 * 1400 + 1] = 0x81                             # one instruction far inside: addq.l #1,d1
    with pytest.raises(subprocess.CalledProcessError) as e:
        run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=big, extra_c='\n' + src, ram_init={0x2000: bytes(other)},
            pre_c='#define AREK_DISCOVER 1\n', env={'AREK_UNKNOWN': str(tmp_path / 'u.jsonl')})
    r = json.loads((tmp_path / 'u.jsonl').read_text())
    assert e.value.returncode == 42 and r['insn'] == '%06x' % (0x2000 + 2 * 1400) and r['addr'] == '%06x' % (0x2000 + 2 * 1400 + 1)


def test_arek_discover_stops_at_other_code_and_says_what_to_do(tmp_path):
    """Exit 42 with a code record: the scenario stops with status "other code" (what ran from there on was not the
    game's code), nothing is added, the log names both causes; "code": false in the config runs without the check."""
    runpy = tmp_path / 'run.py'
    runpy.write_text('import json, os, sys\n'
                     'if os.environ.get("AREK_DISCOVER_CODE") == "0": print("frames 10 done"); sys.exit(0)\n'
                     'open(os.environ["AREK_UNKNOWN"], "a").write(json.dumps({"kind": "code", "module": "m1", "fn": "00b4c0", "insn": "00b4d8", '
                     '"addr": "00b4db", "image": "27", "ram": "47"}) + "\\n")\n'
                     'sys.exit(42)\n')
    conf = {'build': 'true', 'run': '%s run.py' % sys.executable, 'code': [['1000', '3000']], 'areas': [['b000', '5c700']],
            'clean': 'frames 10', 'scenarios': [{'name': 'w2'}]}
    (tmp_path / 'D.json').write_text(json.dumps(conf))
    said = []
    res = discover.run(tmp_path / 'D.json', log=said.append)
    assert res[0]['status'] == 'other code' and res[0]['rounds'] == 1 and res[0]['wild']['addr'] == '00b4db'
    assert res[0]['roots'] == [] and res[0]['modules'] == [] and not (tmp_path / 'discover/modules.json').exists()
    text = '\n'.join(said)
    assert 'w2 run 1: module m1 is not the code the RAM holds - in its routine 00b4c0 the instruction at 00b4d8 was translated from 27 at 00b4db, the RAM has 47; stopped' in text
    assert '--overlay BASE:SIZE:KEY+00b4db:LEN' in text and '--live 00b4d8 or --smc 00b4d8=WORDS' in text
    assert cli.main(['discover', str(tmp_path / 'D.json'), '--json']) == 1
    (tmp_path / 'D.json').write_text(json.dumps(dict(conf, code_check=False)))
    assert discover.run(tmp_path / 'D.json', log=lambda *a: None)[0]['status'] == 'clean'
    (tmp_path / 'D.json').write_text(json.dumps(dict(conf, scenarios=[{'name': 'w2', 'code_check': False}, {'name': 'w3'}])))
    assert [r['status'] for r in discover.run(tmp_path / 'D.json', log=lambda *a: None)] == ['clean', 'other code']
