"""1.13.6 (Shadow of the Beast III, KIT-GAP G14 and G12): what a capture knows of the stop.

G14: vAmiga's `r agnus` does not print BPL1MOD / BPL2MOD - creg.bin held 0 for both, and a game that sets a modulo
once from the CPU (the game: `move.w #82,BPL1MOD` at a world's start) drew every line 82 bytes too early from a state.
A capture now logs the two registers' writes over its run (VAHL_REGLOG with VAHL_REGLOG_REGS) and takes the last one.

G12: with `--at-frames` the run's output holds the beam of every stamp before the stop's own dump; cpu.json took the
first of them as the stop's frame."""
import struct

from arek.headless import bpstate


def rec(frame, reg, value, v=0, h=0, pc=0):
    return struct.pack('<4I', frame, (v << 16) | h, (reg << 16) | value, pc)


def test_the_register_set_of_a_log():
    assert bpstate.reglog_set(None) == {0x096, 0x09a, 0x09c, 0x09e} | set(range(0x0a0, 0x0e0, 2))
    assert bpstate.reglog_set('0e0-0e6,08e,090') == {0x0e0, 0x0e2, 0x0e4, 0x0e6, 0x08e, 0x090}
    assert bpstate.reglog_set('108,10a') == {0x108, 0x10a}


def test_the_last_write_of_the_run_is_the_registers_word(tmp_path):
    log = tmp_path / 'regs.vrl'
    log.write_bytes(rec(10, 0x108, 0x0000) + rec(4000, 0x108, 0x0052) + rec(11000, 0x10a, 0x00b2) + rec(11499, 0x10a, 0x00b4)
                    + rec(11500, 0x10a, 0x00b2, v=3))
    st = {'chips': {'agnus': {'DMACON': 0x83e0}}}
    assert bpstate.logged_regs_fill(st, str(log), True) == ['BPL1MOD', 'BPL2MOD']
    assert st['chips']['agnus'] == {'DMACON': 0x83e0, 'BPL1MOD': 0x0052, 'BPL2MOD': 0x00b2}
    assert not log.exists()                                      # the capture's own log is not left in its folder
    creg = bpstate.chip_regs(st['chips'])
    assert creg[0x108:0x10c] == bytes([0x00, 0x52, 0x00, 0xb2]) and creg[0x096:0x098] == bytes([0x83, 0xe0])


def test_no_write_since_power_on_is_zero_and_a_printed_register_stays(tmp_path):
    st = {'chips': {}}
    assert bpstate.logged_regs_fill(st, str(tmp_path / 'none.vrl'), True) == ['BPL1MOD', 'BPL2MOD']   # the log is opened at the first write
    assert st['chips']['agnus'] == {'BPL1MOD': 0, 'BPL2MOD': 0}
    log = tmp_path / 'regs.vrl'
    log.write_bytes(rec(1, 0x108, 0x0052))
    st = {'chips': {'agnus': {'BPL1MOD': 0x0028}}}               # a build whose dump prints it: the dump wins
    assert bpstate.logged_regs_fill(st, str(log), True) == ['BPL2MOD']
    assert st['chips']['agnus'] == {'BPL1MOD': 0x0028, 'BPL2MOD': 0}


def test_the_users_own_register_log_keeps_what_was_asked_for(tmp_path):
    """`--reglog` together with `--capture-at`: the emulator writes one log - its set of registers is widened for the
    run and the two modulos are taken out again (the log is compared with a rebuild's, record by record)."""
    log = tmp_path / 'o.reg'
    mine = [rec(5, 0x096, 0x8200), rec(6, 0x0a8, 0x0040, pc=0x1234)]
    log.write_bytes(mine[0] + rec(5, 0x108, 0x0052) + mine[1] + rec(7, 0x10a, 0x00b2))
    st = {'chips': {}}
    assert bpstate.logged_regs_fill(st, str(log), False) == ['BPL1MOD', 'BPL2MOD']
    assert st['chips']['agnus'] == {'BPL1MOD': 0x0052, 'BPL2MOD': 0x00b2}
    assert log.read_bytes() == b''.join(mine)
    log.write_bytes(rec(5, 0x108, 0x0052) + rec(6, 0x0e0, 0x0001))
    st = {'chips': {}}
    bpstate.logged_regs_fill(st, str(log), False, '0e0-0f6,108')  # the user asked for BPL1MOD: its records stay
    assert log.read_bytes() == rec(5, 0x108, 0x0052) + rec(6, 0x0e0, 0x0001)


def test_the_runs_environment(tmp_path):
    vahl = tmp_path / 'VAHeadless'
    vahl.write_bytes(b'\x00VAHL_REGLOG\x00VAHL_REGLOG_REGS\x00VAHL_STOP_FRAME\x00')
    conf = {'VAHL': str(vahl)}
    assert bpstate.logged_regs_env(conf, '/c/regs.vrl') == {'VAHL_REGLOG': '/c/regs.vrl', 'VAHL_REGLOG_REGS': '108,10a'}
    assert bpstate.logged_regs_env(conf, '/c/regs.vrl', 'o.reg') == {'VAHL_REGLOG_REGS': '096,09a,09c,09e,0a0-0de,108,10a'}
    assert bpstate.logged_regs_env(conf, '/c/regs.vrl', 'o.reg', '0e0-0f6') == {'VAHL_REGLOG_REGS': '0e0-0f6,108,10a'}
    assert bpstate.reglog_set('096,09a,09c,09e,0a0-0de,108,10a') == bpstate.reglog_set(None) | {0x108, 0x10a}
    old = tmp_path / 'old'
    old.write_bytes(b'\x00VAHL_REGLOG\x00VAHL_TRACE\x00')        # a build before the register set: the dump as it is
    assert bpstate.logged_regs_env({'VAHL': str(old)}, '/c/regs.vrl') == {}
    assert bpstate.logged_regs_env({}, '/c/regs.vrl') == {}


STAMPS = ('vAmiga% debugger\nEntering RetroShell Debugger\n\ntry ? agnus beam\n\n'
          '                   Frame : 542 (PAL)\n                Position : (0,33)\n\ncommander\nmouse1 press left\n'
          'vAmiga% try ? agnus beam\n\n                   Frame : 8084 (PAL)\n                Position : (0,40)\n\n')
STOP = ('try debugger\nr cpu\n\n'
        '                 D0 - D3 : 0x00000001 0x00000027 0x00000003 0x00000004\n'
        '                 D4 - D7 : 0x00000005 0x00000006 0x00000007 0x00000008\n'
        '                 A0 - A3 : 0x00000011 0x00000012 0x00000013 0x00000014\n'
        '                 A4 - A7 : 0x00000015 0x00000016 0x00000017 0x00000018\n'
        '                      PC : 0x000056C4\n                   Flags : ttSm-<0>---Xnzvc\n'
        '? agnus\n\n                   Clock : 6534927584\n'
        '? agnus beam\n\n                   Frame : 11500 (PAL)\n                Position : (5,92)\n\n'
        'try r agnus\n\n                  DMACON : 0x83e0\n\ncommander\nmem save bin /c/ram.bin 0 16\nshutdown\n')


def test_the_stops_beam_is_the_stops_own_dump(tmp_path):
    """G12: `--capture-at 11500 --at-frames` - the stamps of seconds 11 and 164 stand before the stop's dump in the
    run's output; cpu.json said frame 542 and `arek host state` took the state's frame from it."""
    assert bpstate.parse_beam(STAMPS + STOP)['frame'] == 542     # the whole output: the first stamp (what cpu.json held)
    assert bpstate.stop_output(STAMPS + STOP) == STOP[STOP.index('r cpu'):]
    assert bpstate.stop_output('no dump at all') == 'no dump at all'
    dump = tmp_path / 'ram.bin'
    dump.write_bytes(bytes(16))
    st = bpstate.parse_stop(STAMPS + STOP, str(dump), [])
    assert st['beam'] == {'clock': 6534927584, 'frame': 11500, 'position': [5, 92]}
    assert st['pc'] == 0x56c4 and st['d'][1] == 0x27 and st['chips']['agnus']['DMACON'] == 0x83e0
    same = bpstate.parse_stop(STOP, str(dump), [])               # without stamps nothing changes
    assert same['beam'] == st['beam'] and same['pc'] == st['pc']


def test_a_capture_run_asks_for_the_log_and_fills_the_state(tmp_path, monkeypatch):
    """`trace.capture(capture_at=...)` end to end without an emulator: the environment it starts the run with, the
    registers in cpu.json / creg.bin, the log gone from the capture's folder."""
    import json
    from arek.headless import shot, trace
    vahl = tmp_path / 'VAHeadless'
    vahl.write_bytes(b'\x00'.join(k.encode() for k in ('VAHL_TRACE', 'VAHL_TRACE_RANGES', 'VAHL_REGLOG', 'VAHL_REGLOG_REGS',
                                                         'VAHL_STOP_FRAME', 'VAHL_ONSTOP', 'VAHL_STOP_ADDR', 'VAHL_TRACE_SKIP')))
    rom, adf = tmp_path / 'kick.rom', tmp_path / 'a.adf'
    rom.write_bytes(b'rom')
    adf.write_bytes(bytes(901120))
    conf = {'VAHL': str(vahl), 'ROM': str(rom), 'ADF1': str(adf)}
    cap, out = tmp_path / 'cap', tmp_path / 'c.vtr'
    seen = {}

    def run(conf_, script, capture=False, env=None, timeout=600, log_path=None):
        seen.update(env)
        (cap / 'ram_f11500.bin').write_bytes(bytes(64))
        with open(env['VAHL_REGLOG'], 'wb') as f:
            f.write(rec(4000, 0x108, 0x0052) + rec(11499, 0x10a, 0x00b2))
        out.write_bytes(b'')
        return STAMPS + STOP
    monkeypatch.setattr(shot, 'run_script', run)
    trace.capture(conf, str(out), [], 11, 240, breaks=[0x56c4], capture_at=11500, capture_dir=str(cap), capture_addr=0x56c4,
                  capture_ram=64, at_frames=True)
    assert seen['VAHL_REGLOG'] == str(cap / 'regs_f11500.vrl') and seen['VAHL_REGLOG_REGS'] == '108,10a'
    meta = json.loads((cap / 'cpu.json').read_text())
    assert meta['beam']['frame'] == 11500 and meta['regs_logged'] == ['BPL1MOD', 'BPL2MOD']
    assert meta['chips']['agnus']['BPL1MOD'] == 0x52 and meta['chips']['agnus']['BPL2MOD'] == 0xb2
    assert (cap / 'creg.bin').read_bytes()[0x108:0x10c] == bytes([0x00, 0x52, 0x00, 0xb2])
    assert not (cap / 'regs_f11500.vrl').exists()
