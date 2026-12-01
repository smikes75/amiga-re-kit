| tests/data/aud_irq.bin (kit 1.7.1, ABTA KIT-GAP G14): m68k-elf-as -m68000 --register-prefix-optional, linked at $40000.
| aud_irq_vamiga.bin = its table ($60000, 512 records: VHPOSR, frame counter, stacked PC) on vAmiga: the boot block copies
| it to $40000, arek bpstate --address <full> --set-at 22. The host's state: arek bpstate --address <enable> (frame 1055,
| line 0, h 87), reduced to the probe (tests/test_host_g13.py).
| AUD3 interrupt timing probe: AUD3 plays 3-word blocks at period 123 (volume 0); the level-4 handler stores VHPOSR at
| its entry and the stacked PC (341 records). The main loop mixes instruction lengths. VERTB counts frames; the audio
| starts at frame 850 (after the capture point) - "enable" is where arek bpstate takes the host's state.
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
        lea     l4(pc),a0
        move.l  a0,0x70
        move.l  #0x60000,0x5fff8
        clr.w   0x5fff6
        move.l  #0x50000,0xd0(a6)        | AUD3LC
        move.w  #3,0xd4(a6)              | AUD3LEN
        move.w  #123,0xd6(a6)            | AUD3PER
        move.w  #0,0xd8(a6)              | AUD3VOL
        move.w  #0xc420,0x9a(a6)         | INTENA: master, AUD3, VERTB
        move.w  #0x2000,sr
wait:   cmpi.w  #850,0x5fff6
        bcs.s   wait
        nop
enable: move.w  #0x8208,0x96(a6)         | DMAEN + AUD3
loop:   addq.w  #1,d4
        move.l  d4,d6
        nop
        mulu    d4,d6
        add.l   d6,d7
        lsl.l   #3,d6
        move.w  d6,0x5fff4
        bra.s   loop
l3:     addq.w  #1,0x5fff6
        move.w  #0x0020,0xdff09c
        move.w  #0x0020,0xdff09c
        rte
l4:     move.w  0xdff006,0x5fff2
        movem.l a0,-(a7)
        movea.l 0x5fff8,a0
        cmpa.l  #0x61000,a0
        bcc.s   full
        move.w  0x5fff2,(a0)+
        move.w  0x5fff6,(a0)+
        move.l  6(a7),(a0)+              | the stacked PC
        move.l  a0,0x5fff8
full:   movem.l (a7)+,a0
        move.w  #0x0400,0xdff09c
        move.w  #0x0400,0xdff09c
        rte
