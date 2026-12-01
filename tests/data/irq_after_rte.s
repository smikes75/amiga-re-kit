| tests/data/irq_after_rte.bin (kit 1.7.0, ABTA KIT-GAP G11): m68k-elf-as -m68000 --register-prefix-optional, linked at $40000;
| irq_after_rte_vamiga.bin = its table ($60000) recorded on vAmiga (arek bpstate at "full", frame 789): 341 records.
| G11 probe: the VBL handler raises COPER itself (INTREQ $8010), reads VHPOSR, acks VERTB and returns; COPER (level 3,
| pending all along) is taken after the rte. The COPER handler stores VHPOSR at its entry, both stacked PCs, the VBL's read.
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
        lea     l3(pc),a0
        move.l  a0,0x6c
        move.l  #0x60000,0x5fff8
        move.w  #0xc030,0x9a(a6)        | VERTB COPER
        move.w  #0x2000,sr
loop:   addq.w  #1,d4
        move.l  d4,d6
        mulu    d4,d6
        nop
        add.l   d6,d7
        lsl.l   #3,d6
        bra.s   loop
l3:     btst    #5,0xdff01f             | VERTB?
        beq.s   cop
        move.w  #0x8010,0xdff09c        | raise COPER
        move.l  2(a7),0x5fff0            | the VBL's stacked PC
        move.w  0xdff006,0x5ffee         | the beam before the ack
        move.w  #0x0020,0xdff09c
        rte
cop:    move.w  0xdff006,d0
        movem.l a0,-(a7)
        movea.l 0x5fff8,a0
        cmpa.l  #0x61000,a0
        bcc.s   full
        move.w  d0,(a0)+
        move.w  0x5ffee,(a0)+
        move.l  6(a7),(a0)+             | COPER's stacked PC
        move.l  0x5fff0,(a0)+
        move.l  a0,0x5fff8
full:   movem.l (a7)+,a0
        move.w  #0x0010,0xdff09c
        move.w  #0x0010,0xdff09c
        rte
