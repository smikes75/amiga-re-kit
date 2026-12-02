import json

import pytest

from arek import contract
from arek.headless import bpstate, config, shot


def test_config_load_and_paths(tmp_path):
    (tmp_path / 'local.conf').write_text('MACHINE = A500_OCS_1MB\nROM = "roms/k.rom"\nADF1 = disks/a.adf\n'
                                         'VAHL = bin/VAHeadless\nOBJDUMP = m68k-elf-objdump\n# x = y\n')
    c = config.load(tmp_path / 'local.conf')
    assert c['ROM'] == str(tmp_path / 'roms' / 'k.rom')
    assert c['ADF1'].endswith('a.adf') and c['OBJDUMP'] == 'm68k-elf-objdump'
    with pytest.raises(config.ConfigError):
        config.require(c, 'ROM')                         # file does not exist
    with pytest.raises(config.ConfigError):
        config.load(tmp_path / 'nope.conf')


def test_shot_script():
    s = shot.build_script({'ROM': '/r', 'MACHINE': 'A500_OCS_1MB'}, '/a.adf',
                          [(3, 'joystick2 press 1'), (1, 'keyboard press 0x40')], 5, '/o.png')
    lines = s.splitlines()
    assert lines[0] == 'regression setup A500_OCS_1MB "/r"'
    assert 'denise set FRAME_SKIPPING 0' in lines
    assert lines[3:] == ['regression run "/a.adf"', 'wait 1', 'keyboard press 0x40',
                         'wait 2', 'joystick2 press 1', 'wait 2', 'screenshot save /o.png']


@pytest.mark.parametrize('cmd', ['joystick 1 press fire', 'mouse 1 press left', 'joystick2 press fire',
                                 'joystick1 unpress fire', 'mouse1 move 5 -3', 'mouse1 move 0 50', 'mouse1 move dx=5'])
def test_shot_script_refuses_input_spellings_retroshell_rejects(cmd):
    with pytest.raises(shot.HeadlessError, match='joystick2 press 1|a number|mouse1 move dx=5 dy=-3'):
        shot.build_script({'ROM': '/r'}, '/a.adf', [(1, cmd)], 2, '/o.png')


@pytest.mark.parametrize('cmd', ['joystick2 press 1', 'joystick2 unpress 1', 'joystick2 pull left',
                                 'joystick2 release x', 'mouse1 press left', 'keyboard press 64', 'mouse1 move dx=5 dy=-3', 'mouse2 move dx=-128 dy=0'])
def test_shot_script_takes_the_measured_spellings(cmd):
    assert cmd in shot.build_script({'ROM': '/r'}, '/a.adf', [(1, cmd)], 2, '/o.png')


def test_disk_insert_goes_absolute_in_double_quotes_and_is_checked(tmp_path, monkeypatch):
    # 1.3.0 (ABTA KIT-GAP G2): RetroShell groups only double quotes; unquoted / single-quoted / escaped paths with spaces
    # stopped the script ("Too many arguments"), a missing file said only "Unsupported file type"
    d = tmp_path / 'Alien Breed (Team 17) B.adf'
    d.write_bytes(bytes(901120))
    want = 'df0 insert "%s"' % d
    for spelled in ('"%s"' % d, "'%s'" % d, str(d), str(d).replace(' ', '\\ ').replace('(', '\\(').replace(')', '\\)')):
        s = shot.build_script({'ROM': '/r'}, '/a.adf', [(1, 'df0 eject'), (1, 'df0 insert ' + spelled)], 2, '/o.png')
        assert want in s.splitlines(), spelled
    monkeypatch.chdir(tmp_path)
    assert shot.insert_event('df1 insert "Alien Breed (Team 17) B.adf"') == 'df1 insert "%s"' % d   # relative -> absolute
    with pytest.raises(shot.HeadlessError, match='no such disk image'):
        shot.build_script({'ROM': '/r'}, '/a.adf', [(1, 'df0 insert "%s"' % (tmp_path / 'missing.adf'))], 2, '/o.png')
    with pytest.raises(shot.HeadlessError, match='no such disk image'):
        shot.insert_event('df0 insert')
    (tmp_path / 'short.adf').write_bytes(bytes(1000))
    with pytest.raises(shot.HeadlessError, match='1000 bytes'):
        shot.insert_event('df0 insert short.adf')
    assert shot.insert_event('df0 eject') is None and shot.insert_event('joystick2 press 1') is None


def test_missing_disk_names_the_resolved_path(tmp_path):
    conf = tmp_path / 'sub' / 'x.conf'
    conf.parent.mkdir()
    conf.write_text('ADF1 = ADF/game.adf\n')
    c = config.load(conf)
    with pytest.raises(config.ConfigError, match='sub/ADF/game.adf.*directory of the conf file'):
        shot.check_disk(c, c['ADF1'])


def test_an_adf_of_the_wrong_size_is_named(tmp_path):
    bad = tmp_path / 'g.adf'
    bad.write_bytes(bytes(901122))
    with pytest.raises(config.ConfigError, match='901122 bytes'):
        shot.check_disk({}, str(bad))
    bad.write_bytes(bytes(901120))
    assert shot.check_disk({}, str(bad)) == str(bad)


def test_a_hanging_emulator_ends_with_a_clear_error(tmp_path):
    vahl = tmp_path / 'VAHeadless'
    vahl.write_text('#!/bin/sh\nsleep 5\n')
    vahl.chmod(0o755)
    with pytest.raises(shot.HeadlessError, match='did not finish within 1 s'):
        shot.run_script({'VAHL': str(vahl)}, 'shutdown\n', timeout=1)


RCPU = '''
D0 - D3 : 0x00000001 0x00000027 0x00000000 0xdeadbeef
D4 - D7 : 0x00000000 0x00000000 0x00000000 0x00000000
A0 - A3 : 0x00020000 0x00dff000 0x00000000 0x00000000
A4 - A7 : 0x00000000 0x00000000 0x00000000 0x0007fffc
PC      : 0x00020700
Flags   : ttSm-<0>---xNZvc
Clock   : 123456
Frame   : 42 (PAL)
Position: (100,20)
'''


def test_parse_regs_and_beam():
    st = bpstate.parse_regs(RCPU)
    assert st['d'][3] == 0xdeadbeef and st['a'][1] == 0xdff000 and st['pc'] == 0x20700
    assert st['ccr'] == {'x': 0, 'n': 1, 'z': 1, 'v': 0, 'c': 0}
    assert bpstate.parse_beam(RCPU) == {'clock': 123456, 'frame': 42, 'position': [100, 20]}
    with pytest.raises(ValueError):
        bpstate.parse_beam('nothing')


def _capture(folder, ram, pc=0x1000, d0=0):
    folder.mkdir()
    (folder / 'cpu.json').write_text(json.dumps({'breakpoint': pc, 'skip': 0, 'pc': pc,
                                                 'd': [d0] + [0] * 7, 'a': [0] * 8, 'regions': []}))
    (folder / ('ram_%x_0.bin' % pc)).write_bytes(ram)


def test_contract_compare(tmp_path):
    a = bytearray(4096)
    b = bytearray(4096)
    b[0x100:0x104] = b'\x01\x02\x03\x04'
    b[0x800] = 0xff
    _capture(tmp_path / 'a', bytes(a))
    _capture(tmp_path / 'b', bytes(b), d0=7)
    x, y = contract.load(tmp_path / 'a'), contract.load(tmp_path / 'b')
    runs = contract.compare(x['ram'], y['ram'])
    assert [(s, e) for s, e, _, _ in runs] == [(0x100, 0x104), (0x800, 0x801)]
    assert contract.compare(x['ram'], y['ram'], [(0x200, 0x400)]) == []
    assert contract.untouched(x['ram'], y['ram'], [(0x0, 0x200)])
    assert contract.diff_regs(x, y) == {'d0': (0, 7)}
    assert contract.format_runs([]) == 'OK - no differences'
    assert '000100-000104' in contract.format_runs(runs)


def test_machine_profiles_and_the_override(monkeypatch):
    """1.0.96 (SWIV KIT-GAP 24): MACHINE = A500_OCS_512K is vAmiga's A500_OCS_1MB with the slow memory removed, before the
    disk goes in; AREK_MACHINE overrides MACHINE; any other name goes to vAmiga as it is."""
    from arek.headless import config
    monkeypatch.delenv('AREK_MACHINE', raising=False)
    s = shot.build_script({'ROM': '/r', 'MACHINE': 'A500_OCS_512K'}, '/a.adf', [], 2, '/o.png').splitlines()
    assert s[0] == 'regression setup A500_OCS_1MB "/r"' and s[1] == 'mem set SLOW_RAM 0'
    assert s.index('mem set SLOW_RAM 0') < s.index('regression run "/a.adf"')
    assert config.machine({'ROM': '/r'}) == ('A500_OCS_1MB', ['regression setup A500_OCS_1MB "/r"'])
    assert config.machine({'ROM': '/r', 'MACHINE': 'A500_ECS_2MB'})[1] == ['regression setup A500_ECS_2MB "/r"']
    monkeypatch.setenv('AREK_MACHINE', 'A500_OCS_512K')
    assert config.machine({'ROM': '/r', 'MACHINE': 'A500_OCS_1MB'}) == ('A500_OCS_512K', ['regression setup A500_OCS_1MB "/r"', 'mem set SLOW_RAM 0'])


def test_the_script_stamps_the_beam_before_every_seconds_events_and_the_log_gives_the_frames():
    """1.8.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G19): `arek trace run --at-frames` - in which frame did
    `--at 156 "df0 eject"` run? A wait counts seconds of the master clock from where the commands before it ran, and the
    commands behind it run when the emulator next takes its command queue (line 0 of a frame): second 80 of Tower
    Assault's boot is frame 3950, not 80 x 49.92 = 3994. The script asks the debugger for the beam before the commands
    of each second - from the Commander through `debugger` / `commander`, inside a debugger block as it stands."""
    from arek import cli
    ev = [(8, 'mouse1 press left'), (15, 'debugger'), (15, 'w.w 3 $7010e'), (15, 'commander'), (16, 'mouse1 press left'),
          (16, 'debugger'), (16, 'break at $c008ca 0'), (16, 'commander'), (20, 'debugger'), (21, 'r cpu'), (21, 'commander')]
    plain = shot.build_script({'ROM': '/r'}, '/a.adf', ev, 30, '/o.png').splitlines()
    lines = shot.build_script({'ROM': '/r'}, '/a.adf', ev, 30, '/o.png', stamp=True).splitlines()
    assert [x for x in lines if x != shot.AT_STAMP] != plain and 'try ? agnus beam' == shot.AT_STAMP
    at = lines.index('wait 8')
    assert lines[at:at + 5] == ['wait 8', 'debugger', shot.AT_STAMP, 'commander', 'mouse1 press left']
    at = lines.index('wait 7')
    assert lines[at:at + 7] == ['wait 7', 'debugger', shot.AT_STAMP, 'commander', 'debugger', 'w.w 3 $7010e', 'commander']
    at = lines.index('wait 4')
    assert lines[at:at + 8] == ['wait 4', 'debugger', shot.AT_STAMP, 'commander', 'debugger', 'wait 1', shot.AT_STAMP, 'r cpu']   # second 21 begins inside the debugger
    assert lines.count(shot.AT_STAMP) == 5 and lines[-2:] == ['wait 9', 'screenshot save /o.png']
    log = ('wait 8\n\nLine 5: wait 8\nstd::exception\nvAmiga% debugger\nEntering RetroShell Debugger\n\ntry ? agnus beam\n\n'
           '                   Frame : 395 (PAL)\n                Position : (0,33)\n                 Latched : (0,0)\n'
           '                     LOF : 1\n\ncommander\nmouse1 press left\nwait 72\n\nvAmiga% try ? agnus beam\n\n'
           '                   Frame : 3950 (PAL)\n                Position : (0,20)\n\n'
           'try debugger\nr cpu\n? agnus beam\n\n                   Frame : 4000 (PAL)\n                Position : (310,28)\n')
    assert shot.at_frames(log) == [(395, 0, 33), (3950, 0, 20)]              # the stop script's own `? agnus beam` is not a stamp
    assert cli.build_parser().parse_args(['trace', 'run', 'o.vtr', '--arm', '1', '--end', '2', '--break', '0x100', '--at-frames']).at_frames
