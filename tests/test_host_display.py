"""The C renderer (arek_display.h) against arek.display (Python) on synthetic chip RAM, and the two measured
rules both carry: the DDFSTRT delay of the first pixel and the sprite slots the bitplanes take."""
import os
import struct
import subprocess

import pytest

from arek import bus, display, host
from arek.display import HALF

COP = 0x1000
END = [0xffff, 0xfffe]


def ram_with(copper, extra=()):
    ram = bytearray(0x80000)
    struct.pack_into('>%dH' % len(copper), ram, COP, *copper)
    for addr, words in extra:
        struct.pack_into('>%dH' % len(words), ram, addr, *words)
    return ram


def setup(planes=1, con0=None, con1=0, con2=0x24, ptrs=(0x10000,), ddfstrt=0x38):
    c = [0x100, con0 if con0 is not None else (planes << 12) | 0x200, 0x102, con1, 0x104, con2,
         0x08e, 0x2c81, 0x090, 0x2cc1, 0x092, ddfstrt, 0x094, 0xd0, 0x108, 0, 0x10a, 0]
    for k, p in enumerate(ptrs):
        c += [0x0e0 + 4 * k, p >> 16, 0x0e2 + 4 * k, p & 0xffff]
    return c


def sprite(addr, vstart, vstop, hstart, rows, attach=False):
    pos = (vstart & 0xff) << 8 | (hstart >> 1) & 0xff
    ctl = (vstop & 0xff) << 8 | (0x80 if attach else 0) | (vstart >> 8 & 1) << 2 | (vstop >> 8 & 1) << 1 | hstart & 1
    return (addr, [pos, ctl] + [w for r in rows for w in r] + [0, 0])


def sprite_copper(ptrs):
    c = []
    for k, p in enumerate(ptrs):
        c += [0x120 + 4 * k, p >> 16, 0x122 + 4 * k, p & 0xffff]
    return c


PLANES = [(0x10000 + 0x2000 * k, [0xf0f0 ^ (0x1111 * k)] * 20 + [0x8001] * 20) for k in range(6)]
COLORS = [0x180 + 2 * i for i in range(32)]
PALETTE = [((i * 37) & 0xf) << 8 | ((i * 11) & 0xf) << 4 | (i & 0xf) for i in range(32)]


SPAT = [0xff00, 0x0ff0, 0x00ff, 0xf00f, 0xffff, 0xc003, 0x3ffc, 0x8001, 0xfff0, 0x0fff, 0xf0f0, 0x0f0f]   # a sprite's rows, each its own picture


def with_colours(c):
    return c + [x for pair in zip(COLORS, PALETTE) for x in pair]


CASES = {
    'one plane': ram_with(with_colours(setup()) + END, PLANES[:1]),
    'five planes scrolled': ram_with(with_colours(setup(5, con1=0x35, ptrs=[p for p, _ in PLANES[:5]])) + END, PLANES[:5]),
    'dual playfield pf2 front': ram_with(with_colours(setup(4, con0=0x4600, con2=0x44, ptrs=[p for p, _ in PLANES[:4]])) + END, PLANES[:4]),
    'ehb': ram_with(with_colours(setup(6, ptrs=[p for p, _ in PLANES])) + END, PLANES),
    'wait and move mid line': ram_with(with_colours(setup()) + [0x4007, 0xfffe, 0x182, 0x0f0, 0x4051, 0xfffe, 0x182, 0x00f] + END, PLANES[:1]),
    'sprites attached and priority': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + sprite_copper([0x20000, 0x20100, 0x20200]) + END,
                                              PLANES[:2] + [sprite(0x20000, 0x40, 0x50, 0x100, [(0x8000, 0x4000)] * 16),
                                                            sprite(0x20100, 0x40, 0x50, 0x100, [(0x2000, 0x1000)] * 16, attach=True),
                                                            sprite(0x20200, 0x30, 0x60, 0x120, [(0xffff, 0)] * 48)]),
    'ham6': ram_with(with_colours(setup(6, con0=0x6a00, ptrs=[p for p, _ in PLANES])) + [0x4007, 0xfffe, 0x180, 0x123] + END, PLANES),
    'hires 4 planes': ram_with(with_colours(setup(4, con0=0xc200, ddfstrt=0x3c, ptrs=[p for p, _ in PLANES[:4]])) + [0x094, 0xd4, 0x4007, 0xfffe, 0x182, 0x0f0] + END, PLANES[:4]),
    'six planes copper mid line': ram_with(with_colours(setup(6, ptrs=[p for p, _ in PLANES])) + [0x4007, 0xfffe, 0x180, 0x0f0, 0x4055, 0xfffe, 0x180, 0x00f] + END, PLANES),
    'sprite dma off': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + sprite_copper([0x20000]) + END,
                               PLANES[:2] + [sprite(0x20000, 0x30, 0x60, 0x120, [(0xffff, 0)] * 48)]),
    # sprite DMA off between lines $48 and $50 (the Copper clears and sets DMACON SPREN): sprite 0's VSTOP $4c passes
    # without its slots, so it keeps its last data to the end of the vertical window ($12c); sprite 1 resumes after the
    # band, and its control words at VSTOP $58 come from the lagging data; sprite 2 reaches below the window
    # 1.0.40: bitplane DMA off between lines $48 and $50 (the Copper clears and sets DMACON BPLEN): no fetch, the pointers
    # stay, the band shows the background without the sprite (measured on the emulator: selftest display, lines $74-$79)
    'bitplane dma off band': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + sprite_copper([0x20000])
                                      + [0x4807, 0xfffe, 0x096, 0x0100, 0x5007, 0xfffe, 0x096, 0x8100] + END,
                                      PLANES[:2] + [sprite(0x20000, 0x40, 0x60, 0x120, [(0xffff, 0)] * 32)]),
    'sprite dma off band': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + sprite_copper([0x20000, 0x20100, 0x20200])
                                    + [0x4807, 0xfffe, 0x096, 0x0020, 0x5007, 0xfffe, 0x096, 0x8020] + END,
                                    PLANES[:2] + [sprite(0x20000, 0x40, 0x4c, 0x120, [(0xffff, 0)] * 12),
                                                  sprite(0x20100, 0x40, 0x58, 0x140, [(0x8000, 0)] * 24),
                                                  sprite(0x20200, 0x100, 0x140, 0x160, [(0xffff, 0xffff)] * 64)]),
    # the Copper's comparator sees the beam two CCK ahead: at the end of line 255 that is line 256, whose low byte is 0,
    # so a WAIT for line $21 set there passes on line 289 (0x121), not at once (Alien Breed II, G36)
    'copper wait wraps to the next line': ram_with(with_colours(setup(1, ptrs=[PLANES[0][0]])) + [0xffdf, 0xfffe, 0x2101, 0xfffe, 0x180, 0x0f0] + END, PLANES[:1]),
    # 1.0.47 (SWIV KIT-GAP 1): a MOVE below $40 stops the Copper for the frame - the green of line $60 never comes
    'copper stops at an illegal move': ram_with(with_colours(setup(1, ptrs=[PLANES[0][0]])) + [0x4007, 0xfffe, 0x180, 0x00f, 0x5007, 0xfffe, 0x000, 0x0000,
                                                                                         0x6007, 0xfffe, 0x180, 0x0f0] + END, PLANES[:1]),
    # 1.0.59 (SWIV's score line): BPLCON2 PF2P above 4 - planes 1-4 are ignored wherever plane 5 is set (colour 16;
    # half-bright 16 with plane 6), not in HAM; a sprite is in front of such a playfield
    'five planes illegal priority': ram_with(with_colours(setup(5, con2=0x3f, ptrs=[p for p, _ in PLANES[:5]])) + sprite_copper([0x20000]) + END,
                                             PLANES[:5] + [sprite(0x20000, 0x40, 0x50, 0x100, [(0xffff, 0)] * 16)]),
    'ehb illegal priority': ram_with(with_colours(setup(6, con2=0x3f, ptrs=[p for p, _ in PLANES])) + END, PLANES),
    'ham6 illegal priority': ram_with(with_colours(setup(6, con0=0x6a00, con2=0x3f, ptrs=[p for p, _ in PLANES])) + END, PLANES),
    # 1.0.69 (Turrican II KIT-GAP 36): the Copper switches sprite DMA off on line $48 and zeroes SPR0DATA / SPR0DATB - the
    # armed sprite shows nothing from there (without the two writes it keeps its last data: a stripe); on line $50 a
    # write to SPR1DATA arms sprite 1 without any DMA, on line $54 a write to SPR1CTL disarms it (measured on the
    # emulator: selftest display, lines $66-$69)
    'sprite data written by the copper': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + sprite_copper([0x20000])
                                                  + [0x4807, 0xfffe, 0x096, 0x0020, 0x144, 0, 0x146, 0,
                                                     0x5007, 0xfffe, 0x148, 0x0070, 0x14c, 0xff00, 0x14e, 0x0000, 0x5407, 0xfffe, 0x14a, 0] + END,
                                                  PLANES[:2] + [sprite(0x20000, 0x40, 0x60, 0x120, [(0xffff, 0)] * 32)]),
    # 1.0.70 (Turrican II KIT-GAP 36, the bar's first line): sprite 1 without DMA at pixel 194, its registers written by
    # the Copper in mid-line (measured on the emulator: selftest display, lines $66-$69) - SPR1DATA in cycle $60 counts
    # from pixel 194 (line $51 shows the new word), in cycle $62 from 198 (line $52 keeps the loaded word), SPR1CTL in
    # cycle $60 from 195 (line $53 still shows the sprite); zeroed before its start (line $59) it shows nothing; SPR1POS
    # moved right behind the loaded picture draws it a second time (line $5b), moved back it does not (line $5d)
    'sprite registers written in mid-line': ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]]))
                                                     + [0x5007, 0xfffe, 0x148, 0x0060, 0x14a, 0x0001, 0x14c, 0xff00, 0x14e, 0x0000,
                                                        0x515f, 0xfffe, 0x14c, 0x00ff, 0x5261, 0xfffe, 0x14c, 0xf0f0, 0x535f, 0xfffe, 0x14a, 0x0001,
                                                        0x5807, 0xfffe, 0x14c, 0xffff, 0x5941, 0xfffe, 0x14c, 0x0000,
                                                        0x5a07, 0xfffe, 0x14c, 0xffff, 0x5b61, 0xfffe, 0x148, 0x0070,
                                                        0x5c07, 0xfffe, 0x148, 0x0060, 0x5d61, 0xfffe, 0x148, 0x0050, 0x5e07, 0xfffe, 0x14a, 0] + END, PLANES[:2]),
    # 1.13.6 (Shadow of the Beast III, KIT-GAP G13): sprite 4 has no list - the Copper sets its pointer, SPR4POS (VSTART $50)
    # and SPR4CTL (VSTOP $54) on line $50 itself, before the sprite's slots ($25 / $27): Agnus compares at the write
    'sprite set up on its first line': ram_with(with_colours(setup(2, ptrs=[p for p, _ in PLANES[:2]]))
                                                + [0x5001, 0xfffe, 0x130, 0x0002, 0x132, 0x0400, 0x160, 0x5060, 0x162, 0x5400] + END,
                                                PLANES[:2] + [(0x20400, [w for k in range(4) for w in (SPAT[k], 0)] + [0, 0])]),
    # ... the same sprite set up behind the update for the next line (SPR4POS written in cycle $E2 of line $5F with VSTART
    # $60: the line it is compared with is the next one already), SPR4CTL (VSTOP $62) in line $60
    'sprite set up at the end of the line before': ram_with(with_colours(setup(2, ptrs=[p for p, _ in PLANES[:2]])) + [0x130, 0x0002, 0x132, 0x03fc]
                                                            + [0x5fdf, 0xfffe, 0x160, 0x6060, 0x162, 0x6200] + END,
                                                            PLANES[:2] + [(0x203fc, [0, 0] + [w for k in range(2) for w in (SPAT[k], 0)] + [0, 0])]),
    # ... and a sprite by DMA (VSTART $40, VSTOP $48, twelve rows of data in its list) whose SPR4CTL the Copper rewrites
    # (VSTOP $4A; then SPR4POS, VSTART $49) at the end of line $47: before the update for line $48 (the write in cycle
    # $DA) the stop is taken back and lines $48 / $49 show the list's rows 8 and 9; behind it (cycle $E2) the DMA is
    # off, line $48 fetches nothing and line $49 (the new VSTART) shows row 8
    'sprite stop rewritten before the update': ram_with(with_colours(setup(2, ptrs=[p for p, _ in PLANES[:2]])) + [0x130, 0x0002, 0x132, 0x0000]
                                                        + [0x47d9, 0xfffe, 0x162, 0x4a00, 0x160, 0x4960] + END,
                                                        PLANES[:2] + [sprite(0x20000, 0x40, 0x48, 0xc0, [(SPAT[k], 0) for k in range(12)])]),
    'sprite stop rewritten behind the update': ram_with(with_colours(setup(2, ptrs=[p for p, _ in PLANES[:2]])) + [0x130, 0x0002, 0x132, 0x0000]
                                                        + [0x47df, 0xfffe, 0x162, 0x4a00, 0x160, 0x4960] + END,
                                                        PLANES[:2] + [sprite(0x20000, 0x40, 0x48, 0xc0, [(SPAT[k], 0) for k in range(12)])]),
    # 1.0.73: a Copper jump in mid-line (COPJMP2 behind a WAIT), a colour MOVE in the second list - both renderers
    'copper jump in mid-line': ram_with(with_colours(setup(4, ptrs=[p for p, _ in PLANES[:4]]))
                                        + [0x4841, 0xfffe, 0x084, 0, 0x086, 0x2000, 0x08a, 0] + END,
                                        PLANES[:4] + [(0x2000, [0x180, 0x0f0, 0x48d1, 0xfffe, 0x180, 0x00f] + END)]),
    # 1.0.70: Copper MOVEs inside the bitplane fetch at 4 and 5 planes (slot 4 of a fetch group is the Copper's)
    'copper moves inside the fetch': ram_with(with_colours(setup(4, ptrs=[p for p, _ in PLANES[:4]]))
                                              + [w for k, hp in enumerate(range(0x41, 0x71, 2)) for w in (((0x40 + k) << 8) | hp, 0xfffe, 0x180, 0x111 * (k % 15 + 1))]
                                              + [0x6007, 0xfffe, 0x100, 0x5200]
                                              + [w for k, hp in enumerate(range(0x41, 0x71, 2)) for w in (((0x62 + k) << 8) | hp, 0xfffe, 0x180, 0x111 * (k % 15 + 1))] + END, PLANES[:5]),
    'ddfstrt 24 with sprites 3 and 4': ram_with(with_colours(setup(3, con1=0x88, ddfstrt=0x24, ptrs=[p for p, _ in PLANES[:3]]))
                                                + sprite_copper([0x20200, 0x20200, 0x20200, 0x20000, 0x20100]) + END,
                                                PLANES[:3] + [sprite(0x20000, 0x40, 0x50, 0x180, [(0xf0f0, 0x0ff0)] * 16),
                                                              sprite(0x20100, 0x40, 0x50, 0x1a0, [(0xffff, 0xffff)] * 16),
                                                              sprite(0x20200, 0x40, 0x50, 0x1c0, [(0x8000, 0)] * 16)]),
}


@pytest.fixture(scope='module')
def exe(tmp_path_factory):
    if not host.compiler():
        pytest.skip('no C compiler')
    return host.compile_render(str(tmp_path_factory.mktemp('render') / 'arek_display_render'))


@pytest.mark.parametrize('name', sorted(CASES))
def test_c_renderer_equals_python(exe, name):
    ram = CASES[name]
    regs = {0x096: 0x8380 if name == 'sprite dma off' else 0x83e0}                # DMAEN BPLEN COPEN (BLTEN SPREN)
    frame = display.render(ram, COP, regs=regs)
    py = frame.pixels
    c, rgb = host.render(ram, COP, regs=regs, exe=exe)
    bad = [(v, h) for v in range(312) for h in range(456) if py[v][h] != c[v][h]]
    assert not bad, (name, bad[:5], py[bad[0][0]][bad[0][1]] if bad else None, c[bad[0][0]][bad[0][1]] if bad else None)
    assert host.render.hires == frame.hires
    assert len(rgb) == 716 * 285 * 3 and display.to_screenshot(frame) == rgb


def test_ddfstrt_delay_and_sprite_slots_in_python():
    """DDFSTRT $24: scroll 8 lands where scroll 0 + the delay 2 * (DDFSTRT & 7) = 8 does (mod 16), so the scroll-0
    picture is the scroll-8 picture moved 8 pixels right; sprite 3 gets one word per line (striped), sprite 4 none,
    with DMACON known; without DMACON every slot is served (the bitplanes take none, sprite DMA is on)."""
    ram8 = CASES['ddfstrt 24 with sprites 3 and 4']
    ram0 = ram_with(with_colours(setup(3, con1=0x00, ddfstrt=0x24, ptrs=[p for p, _ in PLANES[:3]])) + END, PLANES[:3])
    regs = {0x096: 0x83e0}
    p8, p0 = display.render(ram8, COP, regs=regs).pixels[0x2c], display.render(ram0, COP, regs=regs).pixels[0x2c]
    assert any(p8[h] for h in range(129, 400)) and all(p0[h] == p8[h - 8] for h in range(137, 400))
    line = display.render(ram8, COP, regs=regs).pixels[0x41]
    hs3, hs4 = 0x180 + 1, 0x1a0 + 1
    assert any(line[h] for h in range(hs3, hs3 + 16)) and len({line[h] for h in range(hs3, hs3 + 16)}) == 2   # one word: 2 colours
    assert not any(line[h] for h in range(hs4, hs4 + 16))                                                     # never fetched
    full = display.render(ram8, COP).pixels[0x41]
    assert any(full[h] for h in range(hs4, hs4 + 16)) and len({full[h] for h in range(hs3, hs3 + 16)}) > 2


def test_package_and_copy(tmp_path):
    from arek import cli
    assert cli.main(['host', 'copy', str(tmp_path)]) == 0
    for name in host.FILES:
        assert (tmp_path / name).exists()
    here = os.path.dirname(os.path.abspath(host.__file__))
    assert 'arek_host_datadisk.h' in host.FILES and 'arek_host_disk.h' in host.FILES and 'arek_host_engine_check.js' in host.FILES and 'arek_host_engine_node.js' in host.FILES   # G55 (Alien Breed II): the list forgot the newest header; 1.0.20 the Node harness
    assert sorted(host.FILES) == sorted(f for f in os.listdir(here) if f.endswith(('.h', '.c', '.js'))) and len(host.FILES) == 15 and 'arek_host_floppy.h' in host.FILES and 'arek_scene.h' in host.FILES and 'arek_state.h' in host.FILES and 'arek_displog.h' in host.FILES   # 1.0.77: the scene recorder; 1.17.0: the state region
    import tomllib
    from pathlib import Path
    data = tomllib.loads((Path(__file__).parent.parent / 'pyproject.toml').read_text())['tool']['setuptools']['package-data']
    assert data['arek.host'] == ['*.c', '*.h', '*.js'] and 'selftest_audio.s' in data['arek.headless']


def test_ham6_hires_sprite_dma_and_six_planes_in_python():
    """HAM6 chains from COLOR00 and modifies one component; hires lines carry 912 pixels and the lowres average;
    sprites vanish without SPREN; with 6 planes the Copper's MOVE lands earlier (the second free even slot)."""
    ham = display.render(CASES['ham6'], COP, regs={0x096: 0x83e0})
    line = ham.pixels[0x2c]
    assert any(line[h] for h in range(129, 400))
    # the first visible pixel of the line: bits 4-5 of the plane pattern decide the component modified from COLOR00 (0)
    idx = sum(((0xf0f0 ^ (0x1111 * k)) >> 15 & 1) << k for k in range(6))
    ctl, c = (idx >> 4) & 3, idx & 15
    first = line[129]
    assert (ctl == 0 and first == PALETTE[c]) or (ctl == 1 and first == c) or (ctl == 2 and first == c << 8) or (ctl == 3 and first == c << 4)
    assert ham.pixels[0x40][129] != line[129] or ham.regs.get(0x180) == 0x123     # the WAIT at line $40 changed COLOR00, the chain start
    hr = display.render(CASES['hires 4 planes'], COP, regs={0x096: 0x83e0})
    assert 0x2c in hr.hires and len(hr.hires[0x2c]) == 912 and 0x10 not in hr.hires
    hl, ll = hr.hires[0x2c], hr.pixels[0x2c]
    assert all(ll[h] == display._avg12(hl[2 * h], hl[2 * h + 1]) for h in range(129, 400))
    assert any(hl[2 * h] != hl[2 * h + 1] for h in range(129, 400))              # real hires detail, not pairs
    off = display.render(CASES['sprite dma off'], COP, regs={0x096: 0x8380}).pixels[0x40]
    on = display.render(CASES['sprite dma off'], COP, regs={0x096: 0x83a0}).pixels[0x40]
    nobpl = display.render(CASES['sprite dma off'], COP, regs={0x096: 0x82a0}).pixels[0x40]      # 1.0.40: no bitplane DMA - no fetch, and no sprite without one
    assert not any(nobpl)
    assert not any(off[h] for h in range(0x121, 0x131)) and any(on[h] for h in range(0x121, 0x131))
    six = display.render(CASES['six planes copper mid line'], COP, regs={0x096: 0x83e0}).writes
    five = display.render(ram_with(with_colours(setup(5, ptrs=[p for p, _ in PLANES[:5]])) + [0x4007, 0xfffe, 0x180, 0x0f0, 0x4055, 0xfffe, 0x180, 0x00f] + END, PLANES[:5]), COP, regs={0x096: 0x83e0}).writes
    w6 = [w for w in six if w[0] == 0x40 and w[2] == 0x180 and w[3] == 0x00f][0]
    w5 = [w for w in five if w[0] == 0x40 and w[2] == 0x180 and w[3] == 0x00f][0]
    # WAIT $54 (seen from $52, h + 2): 5 planes wake at $52 (slot of plane 6 free), fetch in $54, MOVE behind plane 5's slot in $58
    # (1.0.70: $5A before - slot 4 counted as taken; the emulator's register log has $58); 6 planes wake at $54
    assert (w6[1], w5[1]) == (0x5c, 0x58)


def test_sprite_dma_off_band_window_and_dmacon_writes_in_python():
    """A sprite whose VSTOP passes while sprite DMA is off keeps its last data until the vertical window ends; one whose
    DMA resumes vanishes at VSTOP as usual; sprites are blank below DIWSTOP; a Copper write to DMACON sets or clears bits."""
    f = display.render(CASES['sprite dma off band'], COP, regs={0x096: 0x83e0})
    px = f.pixels
    s0 = lambda v: any(px[v][h] for h in range(0x121, 0x131))
    s1 = lambda v: any(px[v][h] for h in range(0x141, 0x151))
    s2 = lambda v: any(px[v][h] for h in range(0x161, 0x171))
    assert s0(0x47) and s0(0x4b) and s0(0x4c) and s0(0x60) and s0(0x12b) and not s0(0x12c)   # kept to the window's end
    assert s1(0x47) and s1(0x50) and s1(0x57) and not s1(0x58) and not s1(0x60)          # VSTOP with DMA on: gone
    assert not s2(0xff) and s2(0x100) and s2(0x12b) and not s2(0x12c) and not s2(0x130)   # below DIWSTOP: blank
    assert f.regs[0x096] == 0x83e0 and [w[3] for w in f.writes if w[2] == 0x096] == [0x0020, 0x8020]
    ram = ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + [0x090, 0x80c1] + sprite_copper([0x20000])
                   + [0x4807, 0xfffe, 0x096, 0x0020] + END, PLANES[:2] + [sprite(0x20000, 0x40, 0x4c, 0x120, [(0xffff, 0)] * 12)])
    sv = display.render(ram, COP, regs={0x096: 0x83e0}).pixels                                             # DIWSTOP v $80
    assert any(sv[0x7f][h] for h in range(0x121, 0x131)) and not any(sv[0x80][h] for h in range(0x121, 0x131))


def test_copper_wait_past_the_line_end_in_python():
    f = display.render(CASES['copper wait wraps to the next line'], COP, regs={0x096: 0x83e0})
    w = [x for x in f.writes if x[2] == 0x180 and x[3] == 0x0f0]
    assert w and w[0][0] == 0x121 and w[0][1] <= 4                                  # the MOVE lands at the start of line 289
    assert f.pixels[0x120][100] == 0 and f.pixels[0x121][100] == 0x0f0 and f.pixels[0xff][100] == 0


def test_bitplane_dma_off_band_keeps_the_pointers_and_hides_the_sprite():
    """1.0.40: the lines without bitplane DMA show COLOR00 only, and the line after the band goes on with the row of
    plane data the line before it would have been followed by."""
    regs = {0x096: 0x83e0}
    band = display.render(CASES['bitplane dma off band'], COP, regs=regs).pixels
    plain = display.render(CASES['sprite dma off'], COP, regs=regs).pixels          # the same planes without the band
    bg = band[0x48][0x40]
    assert all(px == bg for px in band[0x4a]) and band[0x47] != band[0x4a]         # background only: no planes, no sprite
    assert any(band[0x47][h] != bg for h in range(0x121, 0x131))                    # the sprite is there outside the band
    strip = lambda row: row[0x81:0x11f]                                             # the playfield left of the sprite
    assert strip(band[0x50]) == strip(plain[0x48])                                  # 8 lines without a fetch: the data is 8 rows behind


def test_an_illegal_move_stops_the_copper_in_python():
    """1.0.47 (SWIV KIT-GAP 1; vAmiga Copper::isIllegalAddress on OCS): a MOVE to a register below $40 stops the Copper
    until the next frame; one to $40-$7E does unless CDANG is set - and is let through when COPCON is not known."""
    regs = {0x096: 0x83e0}
    f = display.render(CASES['copper stops at an illegal move'], COP, regs=regs)
    assert f.pixels[0x48][0x40] == 0x00f and f.pixels[0x70][0x40] == 0x00f           # blue from line $40 on, never green
    assert not any(w[2] == 0x180 and w[3] == 0x0f0 for w in f.writes)
    blit = ram_with(with_colours(setup(1, ptrs=[PLANES[0][0]])) + [0x4007, 0xfffe, 0x180, 0x00f, 0x5007, 0xfffe, 0x066, 0x0000,
                                                                  0x6007, 0xfffe, 0x180, 0x0f0] + END, PLANES[:1])
    green = lambda **k: any(w[2] == 0x180 and w[3] == 0x0f0 for w in display.render(blit, COP, regs=regs, **k).writes)
    assert green() and green(cdang=True) and not green(cdang=False)                  # BLTDMOD: legal only with CDANG


def test_the_dac_table_is_every_component_times_17(tmp_path):
    """1.0.66: ard_pal_dac() - the Amiga's converter for all 0x2000 entries (a component * 17; half-bright shifts the 4
    bits first); ard_pal_init() stays vAmiga's monitor ($FFF 236, $888 106 - measured on SWIV's screenshots)."""
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    (tmp_path / 't.c').write_text("""
#include <stdio.h>
#include <stdint.h>
static uint8_t *MEM; static uint32_t MEMSZ; static uint16_t CREG[0x100];
#include "arek_display.h"
int main(void) {
    int bad = 0;
    ard_pal_init(); printf("%d %d %d ", ARD_PAL[0xfff][0], ARD_PAL[0x888][1], ARD_PAL[0][2]);
    ard_pal_dac();
    for (int c = 0; c < 0x2000; c++) for (int o = 0; o < 3; o++) {
        int n = (c >> (8 - 4 * o)) & 15; if (c & 0x1000) n >>= 1;
        if (ARD_PAL[c][o] != n * 17) bad++; }
    printf("%d %d %d %d %d\\n", bad, ARD_PAL[0xfff][0], ARD_PAL[0x1fff][0], ARD_PAL[0x0f1][1], ARD_PAL[0x0f1][2]);
    (void)MEM; (void)MEMSZ; (void)CREG; return 0; }
""")
    exe = tmp_path / 't'
    subprocess.run([cc, '-O1', '-I', os.path.dirname(os.path.abspath(host.__file__)), '-o', str(exe), str(tmp_path / 't.c'), '-lm'], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()
    assert out == ['236', '106', '0', '0', '255', '119', '255', '17'], out


def test_sprite_data_registers_written_by_the_copper_in_python():
    """1.0.69 (Turrican II KIT-GAP 36): the game's Copper list switches sprite DMA off at the edge of its status bar and
    zeroes SPRxDATA / SPRxDATB; the renderer ignored the two writes and a sprite across the edge stayed in the bar as a
    stripe. A write to SPRxDATA arms the sprite with that word (also without DMA), SPRxCTL disarms it."""
    regs = {0x096: 0x83e0}
    f = display.render(CASES['sprite data written by the copper'], COP, regs=regs).pixels
    plain = display.render(ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + END, PLANES[:2]), COP, regs=regs).pixels
    own = lambda v: sum(1 for a, b in zip(f[v], plain[v]) if a != b)
    assert own(0x44) > 0 and own(0x47) > 0                       # the sprite by DMA
    assert [own(v) for v in range(0x48, 0x50)] == [0] * 8        # zeroed: no stripe
    assert own(0x50) > 0 and own(0x53) > 0 and own(0x50) == own(0x53)   # armed by the write to SPR1DATA
    assert [own(v) for v in range(0x54, 0x60)] == [0] * 12       # disarmed by the write to SPR1CTL


def test_sprite_registers_written_in_mid_line_in_python():
    """1.0.70 (Turrican II KIT-GAP 36, the first line of the status bar): the game's Copper zeroes SPRxDATA / SPRxDATB
    in cycles 120-148 of the line a sprite further right is still on; the renderer took the line's sprites in cycle $34
    and showed the sprite one line longer than the emulator. A write counts from its pixel on (SPRxDATA / SPRxDATB
    2c + 2, SPRxPOS / SPRxCTL 2c + 3): a sprite that starts before it keeps the line's picture."""
    regs = {0x096: 0x83e0}
    f = display.render(CASES['sprite registers written in mid-line'], COP, regs=regs).pixels
    plain = display.render(ram_with(with_colours(setup(2, con2=0x02, ptrs=[p for p, _ in PLANES[:2]])) + END, PLANES[:2]), COP, regs=regs).pixels
    xs = lambda v: [h for h in range(456) if f[v][h] != plain[v][h]]
    run = lambda a, n: list(range(a, a + n))
    assert xs(0x50) == run(194, 8)                               # $FF00 from the line start
    assert xs(0x51) == run(202, 8)                               # $00FF written at the sprite's first pixel: this line
    assert xs(0x52) == run(202, 8)                               # $F0F0 written 4 pixels behind it: the loaded word stays
    assert xs(0x53) == run(194, 4) + run(202, 4)                 # ... and shows here; the CTL write came a pixel late
    assert [xs(v) for v in range(0x54, 0x58)] == [[]] * 4        # disarmed
    assert xs(0x58) == run(194, 16) and xs(0x59) == []           # zeroed before its start: nothing on that line
    assert xs(0x5a) == run(194, 16)
    assert xs(0x5b) == run(194, 16) + run(226, 16)               # the start moved right behind the picture: drawn twice
    assert xs(0x5c) == run(194, 16)
    assert xs(0x5d) == run(194, 16) and xs(0x5e) == []           # moved back before the write's pixel: once


def test_a_sprite_starts_and_stops_where_its_registers_are_written_in_python():
    """1.13.6 (Shadow of the Beast III, KIT-GAP G13): Agnus compares a sprite's VSTART / VSTOP with the line when SPRxPOS
    / SPRxCTL are written, and sets the DMA of the line to come near the end of the line before (vAmiga: setSPRxPOS /
    setSPRxCTL and the event in cycle $E1; a word arrives two cycles behind its write). The renderers did both at the
    line's start: a sprite the Copper set up on its first line was never fetched (the game's mountains and clouds),
    and a VSTOP rewritten behind the update fetched one more row on the old VSTOP line (22 pixels a frame)."""
    regs = {0x096: 0x83e0}
    plain = display.render(ram_with(with_colours(setup(2, ptrs=[p for p, _ in PLANES[:2]])) + END, PLANES[:2]), COP, regs=regs).pixels
    run = lambda a, n: list(range(a, a + n))

    def rows(name, lines):
        fr = display.render(CASES[name], COP, regs=regs)
        return fr, [[h for h in range(456) if fr.pixels[v][h] != plain[v][h]] for v in lines]
    fr, xs = rows('sprite set up on its first line', range(0x4f, 0x56))
    assert [(v, c) for v, c, off, _ in fr.writes if off in (0x160, 0x162)] == [(0x50, 12), (0x50, 16)]      # before the slots $25 / $27
    assert xs == [[], run(193, 8), run(197, 8), run(201, 8), run(193, 4) + run(205, 4), [], []]             # the four rows from line $50
    fr, xs = rows('sprite set up at the end of the line before', range(0x5f, 0x64))
    assert [(v, c) for v, c, off, _ in fr.writes if off in (0x160, 0x162)] == [(0x5f, 0xe2), (0x60, 2)]     # POS behind the update
    assert xs == [[], run(193, 8), run(197, 8), [], []]
    fr, xs = rows('sprite stop rewritten before the update', range(0x47, 0x4c))
    assert [(v, c) for v, c, off, _ in fr.writes if off == 0x162] == [(0x47, 0xda)]
    assert xs == [run(193, 1) + run(208, 1), run(193, 12), run(197, 12), [], []]                            # rows 7, 8, 9: the stop was taken back
    fr, xs = rows('sprite stop rewritten behind the update', range(0x47, 0x4c))
    assert [(v, c) for v, c, off, _ in fr.writes if off == 0x162] == [(0x47, 0xe2)]
    assert xs == [run(193, 1) + run(208, 1), [], run(193, 12), [], []]                                      # nothing on the old VSTOP line, row 8 on the new VSTART


def test_the_copper_gets_every_even_slot_no_plane_takes():
    """1.0.70: the cycle of a MOVE after a WAIT at 24 positions inside the bitplane fetch, as the emulator's register log
    has it (selftest disk with the WAIT moved, 1-6 planes): 1-4 planes one cycle behind the WAIT's position, 5 planes
    without slot 6, 6 planes without slots 2 and 6. Slot 4 counted as taken below 6 planes before - 18 of 24 positions
    came 2 cycles late at 1-4 planes, all 24 by 2-6 cycles at 5."""
    hps = list(range(0x41, 0x71, 2))
    want = {5: [0x44, 0x44, 0x48, 0x4a, 0x4c, 0x4c, 0x50, 0x52, 0x54, 0x54, 0x58, 0x5a, 0x5c, 0x5c, 0x60, 0x62, 0x64, 0x64, 0x68, 0x6a, 0x6c, 0x6c, 0x70, 0x72],
            6: [0x48, 0x48, 0x4c, 0x4c, 0x50, 0x50, 0x54, 0x54, 0x58, 0x58, 0x5c, 0x5c, 0x60, 0x60, 0x64, 0x64, 0x68, 0x68, 0x6c, 0x6c, 0x70, 0x70, 0x74, 0x74]}
    for n in range(1, 7):
        cop = setup(n, ptrs=[p for p, _ in PLANES[:n]]) + [w for k, hp in enumerate(hps) for w in (((0x40 + k) << 8) | hp, 0xfffe, 0x180, k + 1)] + END
        fr = display.render(ram_with(cop, PLANES[:n]), COP, regs={0x096: 0x83c0})
        got = [c for (line, c, off, v) in fr.writes if off == 0x180 and line >= 0x40]
        assert got == want.get(n, [hp + 1 for hp in hps]), (n, [hex(c) for c in got])


def test_a_copper_jump_takes_two_more_steps_in_the_renderers():
    """1.0.73 (vAmiga COP_JMP1 / COP_JMP2): the cycle of the MOVE behind a COPJMP2 in mid-line, as the emulator's register
    log has it (the selftest disk with a jump behind a WAIT at 12 positions, 4, 5 and 6 planes - 36 of 36; the MOVE came
    4 colour clocks early at all of them before): WAIT, COP2LCH, COP2LCL, COPJMP2, then the MOVE in the second list."""
    want = {0x41: (0, 0x52), 0x43: (0, 0x54), 0x45: (0, 0x56), 0x47: (0, 0x58), 0x49: (0, 0x5a), 0x4b: (0, 0x5c),
            0xd5: (1, 0x02), 0xd7: (1, 0x06), 0xd9: (1, 0x08), 0xdb: (1, 0x0a), 0xdd: (1, 0x0c), 0xdf: (1, 0x0e)}
    cop = setup(4, ptrs=[p for p, _ in PLANES[:4]])
    for k, hp in enumerate(sorted(want)):
        at = COP + 2 * (len(cop) + 8)                                             # the entry behind the COPJMP2
        cop += [((0x40 + 2 * k) << 8) | hp, 0xfffe, 0x084, at >> 16, 0x086, at & 0xffff, 0x08a, 0, 0x180, k + 1]
    fr = display.render(ram_with(cop + END, PLANES[:4]), COP, regs={0x096: 0x83c0})
    got = {v: (line, c) for (line, c, off, v) in fr.writes if off == 0x180 and line >= 0x40}
    for k, hp in enumerate(sorted(want)):
        assert got[k + 1] == (0x40 + 2 * k + want[hp][0], want[hp][1]), (hex(hp), got[k + 1])
