"""1.13.2 (Shadow of the Beast III, KIT-GAP G5): a read in the CIA area that selects no CIA for its byte. vAmiga gives the
byte of the CPU's instruction register (Memory::peekCIA8: sel 11 - both bytes; sel 01 - the odd byte, CIA-B on the even;
sel 10 - the even byte, CIA-A on the odd; peekCIA16 with sel 11: the whole word); the host gave $FF. The game, on a
machine without the memory it expects, unpacks to $BFFFC4 and reads the bytes back with `move.b -(a1),-(a2)`
(opcode $1521): the original holds $15 $21 $15 $21 ... there. Synthetic programs only."""
from arek.headless import trace

from test_host_blit_time import build

PROG = ('103900bfffc4'      # 1000 move.b $bfffc4,d0     no CIA, even byte: the opcode's high byte
        '123900bfffc5'      # 1006 move.b $bfffc5,d1     no CIA, odd byte: its low byte
        '343900bfffc4'      # 100c move.w $bfffc4,d2     no CIA, a word: the opcode
        '163900bfd001'      # 1012 move.b $bfd001,d3     CIA-B's page, the odd byte: no CIA for it
        '183900bfe000'      # 1018 move.b $bfe000,d4     CIA-A's page, the even byte: no CIA for it
        '43f900bfffc6'      # 101e lea $bfffc6,a1
        '45f900005002'      # 1024 lea $5002,a2
        '1521'              # 102a move.b -(a1),-(a2)    the game's read: $bfffc5 -> $5001
        '1521'              # 102c move.b -(a1),-(a2)                     $bfffc4 -> $5000
        '4e71'              # 102e nop                   <- the record
        '60fe')             # 1030 bra.s *


def test_a_read_that_selects_no_cia_gives_the_instruction_registers_byte(tmp_path):
    import subprocess
    exe, st = build(tmp_path, PROG, 0x102e)
    out = tmp_path / 'r.vtr'
    r = subprocess.run([str(exe), str(st), str(out), '1', '--range', '5000:2'], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    rec = next(iter(trace.records(str(out))))
    d = rec['d']
    assert d[0] & 0xff == 0x10 and d[1] & 0xff == 0x39                # the reading instructions' own opcodes: $1039, $1239
    assert d[2] & 0xffff == 0x3439
    assert d[3] & 0xff == 0x39 and d[4] & 0xff == 0x18                 # $1639's low byte, $1839's high byte
    assert rec['ranges'][0x5000] == bytes([0x15, 0x21])                # as the original's memory behind the game's copy
    assert 'io_unknown 7' in r.stdout + r.stderr                       # still counted: nothing answers there
