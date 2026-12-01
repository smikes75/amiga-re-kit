| floating_bus5.s - kit 1.7.1 (ABTA KIT-GAP G13): floating_bus.s with 5 lowres bitplanes. With 4 the CPU has every even
| slot and a read never starts in a bitplane's slot; with 5 the free slots are 0, 2 and 4 of each 8 - a prefetch in 4 and
| the read in 6 (plane 5's): the word fetched there (Tower Assault V31: BPL5's $199E, the host took slot 5's).
| (floating_bus.s:) 4 lowres bitplanes (word = plane << 12 | index), sprite 0 ($8xxx words), audio channel 0 ($9xxx), the Copper; three
| frames to settle, then from line 8: 6 passes x 8 kinds x 16 delays, one test per line - a coarse delay (pass * 8 + 1
| dbf rounds) and a sled of 0-15 nops, then one read of $200000 (8 kinds: move.w (a3) / abs.l / move.l / after a write
| to -(a1) / move.b / after a read / d16(a3) / (a3)+). Each record at $60000: the word(s), VHPOSR after, kind << 8 | delay.
| Built:  m68k-elf-as -m68000 --register-prefix-optional -o fb.o floating_bus.s
|         m68k-elf-ld -e start -Ttext=0x40000 -o fb.elf fb.o && m68k-elf-objcopy -O binary fb.elf floating_bus.bin
| Recorded: the boot block copies it to $40000 (selftest._boot_disk with the bus self-test's stub), arek bpstate
| --address <done> on VAHeadless 899da5d-kit-keys, A500_OCS_1MB, Kickstart 1.3: floating_bus5_vamiga.bin (this file: floating_bus5.bin) = the 768
| records ($60000-$61800, 2026-12-01).
        .text
        .globl start
start:  lea     0xdff000,a6
        move.w  #0x7fff,0x9a(a6)
        move.w  #0x7fff,0x9c(a6)
        move.w  #0x7fff,0x96(a6)
        lea     0x50000,a0              | 5 planes x 0x2000, word = (k+1)<<12 | i
        moveq   #0,d7
pl:     move.w  d7,d0
        addq.w  #1,d0
        lsl.w   #8,d0
        lsl.w   #4,d0
        move.w  #0xfff,d1
        moveq   #0,d2
pw:     move.w  d0,d3
        or.w    d2,d3
        move.w  d3,(a0)+
        addq.w  #1,d2
        dbf     d1,pw
        lea     0x50000,a0
        move.w  d7,d0
        addq.w  #1,d0
        mulu    #0x2000,d0
        adda.l  d0,a0
        addq.w  #1,d7
        cmp.w   #5,d7
        bne.s   pl
        lea     0x5f000,a0              | sprite 0: POS/CTL, 192 lines of $8xxx words, end
        move.w  #0x3050,(a0)+
        move.w  #0xf000,(a0)+
        move.w  #0x8000,d1
        move.w  #191,d0
spl:    move.w  d1,(a0)+
        addq.w  #1,d1
        move.w  d1,(a0)+
        addq.w  #1,d1
        dbf     d0,spl
        clr.l   (a0)+
        clr.l   0x5fff0
        lea     0x5e000,a0              | audio sample: 256 words $9xxx
        move.w  #0x9000,d1
        move.w  #255,d0
au:     move.w  d1,(a0)+
        addq.w  #1,d1
        dbf     d0,au
        move.l  #0x5e000,0xa0(a6)
        move.w  #256,0xa4(a6)
        move.w  #124,0xa6(a6)
        move.w  #0,0xa8(a6)
        move.w  #0x2c81,0x8e(a6)        | the display as the Copper sets it: the same start on any machine state
        move.w  #0xf4c1,0x90(a6)
        move.w  #0x38,0x92(a6)
        move.w  #0xd0,0x94(a6)
        move.w  #0x5200,0x100(a6)
        lea     coplist(pc),a0
        move.l  a0,0x80(a6)
        move.w  d0,0x88(a6)
        move.w  #0x83a0,0x96(a6)        | DMAEN BPLEN COPEN SPREN
sync1:  cmp.b   #8,6(a6)                | audio from line 8: in step with the frame on any machine
        bne.s   sync1
        btst    #0,5(a6)
        bne.s   sync1
        move.w  #0x8001,0x96(a6)        | AUD0EN
        moveq   #2,d1                   | three frames to settle
sync0:  cmp.b   #0x2c,6(a6)             | line 300
        bne.s   sync0
        btst    #0,5(a6)
        beq.s   sync0
sx:     cmp.b   #0x2c,6(a6)
        beq.s   sx
        dbf     d1,sync0
sync:   cmp.b   #8,6(a6)                | line 8 (not 264)
        bne.s   sync
        btst    #0,5(a6)
        bne.s   sync
        lea     0x200000,a3
        lea     0x7f000,a1
        lea     cafe(pc),a5
        move.w  #0xbeef,d2
        lea     0x60000,a2
        moveq   #5,d6                   | passes
pass:   moveq   #0,d4                   | variant
outer:  moveq   #0,d5                   | delay
inner:  move.b  6(a6),d7
wl:     cmp.b   6(a6),d7
        beq.s   wl
        move.w  d6,d1                   | coarse delay: pass * 8 + 1 dbf rounds
        lsl.w   #3,d1
cdl:    dbf     d1,cdl
        moveq   #0,d0
        move.w  d4,d1
        lsl.w   #2,d1
        movea.l vtab(pc,d1.w),a4
        move.w  d5,d1
        add.w   d1,d1
        suba.w  d1,a4
        jmp     (a4)
vtab:   .long   v0,v1,v2,v3,v4,v5,v6,v7
back:   move.w  d0,(a2)+
        swap    d0
        move.w  d0,(a2)+
        move.w  6(a6),(a2)+
        move.w  d4,d1
        lsl.w   #8,d1
        or.w    d5,d1
        move.w  d1,(a2)+
        addq.w  #1,d5
        cmp.w   #16,d5
        bne.s   inner
        addq.w  #1,d4
        cmp.w   #8,d4
        bne.w   outer
        dbf     d6,pass
        move.l  a2,0x5fffc
done:   move.b  6(a6),d7
dw:     cmp.b   6(a6),d7
        beq.s   dw
        bra.s   done
        .rept 15
        nop
        .endr
v0:     move.w  (a3),d0
        moveq   #0x10,d3
        bra.w   back
        .rept 15
        nop
        .endr
v1:     move.w  0x200000,d0
        moveq   #0x11,d3
        bra.w   back
        .rept 15
        nop
        .endr
v2:     move.l  (a3),d0
        moveq   #0x12,d3
        bra.w   back
        .rept 15
        nop
        .endr
v3:     move.w  d2,-(a1)
        move.w  (a3),d0
        moveq   #0x13,d3
        bra.w   back
        .rept 15
        nop
        .endr
v4:     move.b  (a3),d0
        moveq   #0x14,d3
        bra.w   back
        .rept 15
        nop
        .endr
v5:     move.w  (a5),d1
        move.w  (a3),d0
        moveq   #0x15,d3
        bra.w   back
        .rept 15
        nop
        .endr
v6:     move.w  4(a3),d0
        moveq   #0x16,d3
        bra.w   back
        .rept 15
        nop
        .endr
v7:     move.w  (a3)+,d0
        subq.l  #2,a3
        bra.w   back
cafe:   .word   0xcafe
        .balign 4
coplist: .word  0x0e0,0x0005,0x0e2,0x0000,0x0e4,0x0005,0x0e6,0x2000
        .word   0x0e8,0x0005,0x0ea,0x4000,0x0ec,0x0005,0x0ee,0x6000,0x0f0,0x0005,0x0f2,0x8000
        .word   0x100,0x5200,0x102,0,0x104,0,0x108,0,0x10a,0
        .word   0x092,0x38,0x094,0xd0,0x08e,0x2c81,0x090,0xf4c1
        .word   0x120,0x0005,0x122,0xf000
        .word   0x124,0x0005,0x126,0xfff0,0x128,0x0005,0x12a,0xfff0,0x12c,0x0005,0x12e,0xfff0
        .word   0x130,0x0005,0x132,0xfff0,0x134,0x0005,0x136,0xfff0,0x138,0x0005,0x13a,0xfff0
        .word   0x13c,0x0005,0x13e,0xfff0
        .word   0xffff,0xfffe
