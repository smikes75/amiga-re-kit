| tests/data/clr_wo.bin: m68k-elf-as -m68000 --register-prefix-optional, linked at $40000. Measured on vAmiga (VAHeadless
| 899da5d-kit-keys, arek trace run --reglog --reglog-regs 0a8,180, 2026-12-02): every clr / st writes $303C (the
| prefetched move.w #imm,d0) first, then its own 0 / $FFFF four colour clocks later.
| clr_wo.s - kit 1.7.4 (ABTA KIT-GAP G17): clr and st of write-only custom registers - the 68000 reads before it writes,
| a write-only register takes the word on the bus (vAmiga peekCustomFaulty16), then the instruction's own write.
| DMA off; each line: clr.w AUD0VOL, clr.b AUD0VOL+1, st AUD0VOL, clr.w COLOR00, clr.l AUD0LC (one of them per line, in turn).
        .text
        .globl start
start:  lea     super(pc),a0
        move.l  a0,0x80
        trap    #0
super:  lea     0x7e000,a7
        lea     0xdff000,a6
        move.w  #0x7fff,0x9a(a6)
        move.w  #0x7fff,0x9c(a6)
        move.w  #0x7fff,0x96(a6)
        moveq   #0,d5
loop:   move.b  6(a6),d7
wl:     cmp.b   6(a6),d7
        beq.s   wl
        move.w  d5,d1
        andi.w  #3,d1
        add.w   d1,d1
        move.w  jt(pc,d1.w),d1
        jmp     jt(pc,d1.w)
jt:     .word   k0-jt,k1-jt,k2-jt,k3-jt
k0:     clr.w   0xdff0a8
        move.w  #0x1234,d0
        bra.s   next
k1:     clr.b   0xdff0a9
        move.w  #0x5678,d0
        bra.s   next
k2:     st      0xdff0a8
        move.w  #0x9abc,d0
        bra.s   next
k3:     clr.w   0xdff180
        move.w  #0xdef0,d0
next:   addq.w  #1,d5
        bra.s   loop
