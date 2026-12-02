"""1.12.0 (Shadow of the Beast III, KIT-GAP G6): two modules that begin alike. The game's worlds 1 and 2 have the same
code at the area's base ($B000, equal for $6000 bytes) and differ further on ($52400, $62B00): by the first 256 bytes
they had one fingerprint, world 2 ran world 1's translation ("unknown routine 062be2 (mod_m1.c)") and arek discover had
nothing to add. An area's fingerprint may go on over further windows of RAM: `--overlay BASE:SIZE:KEY+ADDR:LEN`; a module
of that area registers with them. Synthetic programs only."""
import json
import subprocess

import pytest

from arek import cli, discover
from arek.headless.trace import fnv1a64
from arek.m68k import recomp
from arek.m68k.decoder import Flow

from test_overlays import MAIN
from test_recomp_semantics import run

# a module of $20 bytes at $2000: jsr $2010.w ; rts - and at $2010 moveq #N,d0 ; rts. The first 4 bytes are the same.
def image(n):
    b = bytearray(0x20)
    b[0:6] = bytes.fromhex('4eb820104e75')
    b[0x10:0x14] = bytes.fromhex('70%02x4e75' % n)
    return bytes(b)


MOD_1, MOD_2, MOD_3 = image(1), image(2), image(3)
WIN = ((0x2010, 4),)
PLAIN = Flow(overlays=[(0x2000, 0x100, 4)], dynamic={0x100a})
WINDOWED = Flow(overlays=[(0x2000, 0x100, 4, WIN)], dynamic={0x100a})


def module(code, name, flow):
    src, _, _ = recomp.generate(code, 0x2000, auto=[0x2000], flow=flow)
    return src


def mod_flow(name, win=None, area=None):
    return Flow(prefix=(name, 0x2000, 0x2100), lib=True, module=(0x2000, 4) + ((win,) if win else ()), overlays=area or ())


def test_two_modules_that_begin_alike_had_one_fingerprint(tmp_path):
    """Without a window the first registered module is taken for both - and the runtime says so at start-up."""
    extra = '\n' + module(MOD_1, 'ovA_', mod_flow('ovA_')) + '\n' + module(MOD_2, 'ovB_', mod_flow('ovB_'))
    d, *_ = run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=PLAIN, extra_c=extra, ram_init={0x2000: MOD_2})
    assert d[0] == 1                                       # the RAM holds module 2; module 1's translation ran
    p = subprocess.run([str(tmp_path / 'r'), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'), str(tmp_path / 'o.bin'),
                        str(tmp_path / 'l.txt')], capture_output=True, text=True)
    assert 'modules ovA_ and ovB_ have one fingerprint at 002000' in p.stderr and '--overlay BASE:SIZE:KEY+ADDR:LEN' in p.stderr


@pytest.mark.parametrize('loaded, d0', [(MOD_1, 1), (MOD_2, 2)])
def test_a_further_window_tells_them_apart(tmp_path, loaded, d0):
    extra = '\n' + module(MOD_1, 'ovA_', mod_flow('ovA_', WIN)) + '\n' + module(MOD_2, 'ovB_', mod_flow('ovB_', WIN))
    d, *_ = run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=WINDOWED, extra_c=extra, ram_init={0x2000: loaded})
    assert d[0] == d0 and d[1] == 4
    p = subprocess.run([str(tmp_path / 'r'), str(tmp_path / 'ram.bin'), str(tmp_path / 'regs.txt'), str(tmp_path / 'o.bin'),
                        str(tmp_path / 'l.txt')], capture_output=True, text=True)
    assert 'one fingerprint' not in p.stderr


def test_a_module_takes_the_windows_of_its_area():
    """A module translated with its area's --overlay (as every project's build does) registers with the area's windows -
    without them it would be taken for every module that begins like it."""
    own = module(MOD_2, 'ovB_', mod_flow('ovB_', WIN))
    inherited = module(MOD_2, 'ovB_', mod_flow('ovB_', None, [(0x2000, 0x100, 4, WIN)]))
    fp = '0x%016xull' % fnv1a64(MOD_2[:4] + MOD_2[0x10:0x14])
    for src in (own, inherited):
        assert 'static const uint32_t w[] = { 0x2010u, 4u }; overlay_register_w(%s, ovl_ovB_, "ovB_", 0x2000u, 4u, 0x' % fp in src
    plain = module(MOD_2, 'ovB_', mod_flow('ovB_'))
    assert 'overlay_register(0x%016xull, ovl_ovB_' % fnv1a64(MOD_2[:4]) in plain and 'overlay_register_w(0x' not in plain
    # a module of another area keeps its own fingerprint
    other = module(MOD_2, 'ovB_', mod_flow('ovB_', None, [(0x3000, 0x100, 4, ((0x3010, 4),))]))
    assert 'overlay_register(0x%016xull, ovl_ovB_' % fnv1a64(MOD_2[:4]) in other


def test_an_unknown_module_of_a_windowed_area_is_recorded_with_its_windows(tmp_path):
    """The record's fingerprint is the one the module will register under, and "more" spells the windows as the option
    does; arek discover keeps the field in the project's modules file."""
    rec = tmp_path / 'unknown.jsonl'
    extra = '\n' + module(MOD_1, 'ovA_', mod_flow('ovA_', WIN))
    with pytest.raises(subprocess.CalledProcessError) as e:
        run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=WINDOWED, ram_init={0x2000: MOD_3}, pre_c='#define AREK_DISCOVER 1\n',
            extra_c=extra, env={'AREK_UNKNOWN': str(rec)})
    assert e.value.returncode == 41
    r = json.loads(rec.read_text())
    assert r['kind'] == 'module' and r['key'] == 4 and r['more'] == '+2010:4'
    assert r['fp'] == '%016x' % fnv1a64(MOD_3[:4] + MOD_3[0x10:0x14])
    assert '0x%sull' % r['fp'] in module(MOD_3, 'ovC_', mod_flow('ovC_', WIN))
    (tmp_path / 'd.json').write_text(json.dumps({'build': 'true', 'run': 'true'}))
    pr = discover.Project(tmp_path / 'd.json')
    pr.add_module(r, tmp_path / r['dump'].split('/')[-1])
    m = json.loads((tmp_path / 'discover/modules.json').read_text())
    assert m[0]['more'] == '+2010:4' and m[0]['key'] == 4 and m[0]['fp'] == r['fp']
    # an area without windows: the record as before 1.12.0
    with pytest.raises(subprocess.CalledProcessError):
        run(tmp_path, MAIN, {}, auto=(0x1000, 0x1010), flow=PLAIN, ram_init={0x2000: MOD_3}, pre_c='#define AREK_DISCOVER 1\n',
            env={'AREK_UNKNOWN': str(tmp_path / 'u2.jsonl')})
    r2 = json.loads((tmp_path / 'u2.jsonl').read_text())
    assert 'more' not in r2 and r2['fp'] == '%016x' % fnv1a64(MOD_3[:4])


def test_the_options_spellings(tmp_path):
    fl = recomp.flow_from_specs(b'', 0, overlay=['b000:5a000:256+52400:256+62b00:512', '70000:2000', '2000:100+2010:4'],
                                module='b000:256+52400:256')
    assert fl.overlays == [(0xb000, 0x5a000, 256, ((0x52400, 256), (0x62b00, 512))), (0x70000, 0x2000, 256),
                           (0x2000, 0x100, 256, ((0x2010, 4),))]
    assert fl.module == (0xb000, 256, ((0x52400, 256),)) and fl.overlay_of(0xb100)[3][1] == (0x62b00, 512)
    assert recomp.flow_from_specs(b'', 0, module='b000:64').module == (0xb000, 64)
    for bad in ('b000:100+52400', 'b000:100+:4', 'b000:100+1:1+2:1+3:1+4:1+5:1'):
        with pytest.raises(recomp.Unsupported):
            recomp.flow_from_specs(b'', 0, overlay=[bad])
    with pytest.raises(recomp.Unsupported, match='outside the image'):
        module(MOD_2, 'ovB_', mod_flow('ovB_', ((0x2100, 4),)))
    g = tmp_path / 'a.bin'
    g.write_bytes(MOD_2)
    assert cli.main(['recomp', str(g), '--base', '0x2000', '--auto', '0x2000', '--lib', '--prefix', 'ovB_:2000:2100',
                     '--overlay-module', '2000:4', '--overlay', '2000:100:4+2010:4', '-o', str(tmp_path / 'a.c')]) == 0
    assert 'overlay_register_w(0x%016xull' % fnv1a64(MOD_2[:4] + MOD_2[0x10:0x14]) in (tmp_path / 'a.c').read_text()
