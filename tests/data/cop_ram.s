| cop_ram.s - kit 1.7.3 (ABTA KIT-GAP G16): the CPU rewrites a Copper WAIT after the frame's start, before the Copper
| fetches it. The list: WAIT line 30, WAIT line X, MOVE INTREQ SET|COPER, end. Each frame on line 10 the CPU writes
| X = 40 + (frame * 7) & 63; the level-3 handler stores VHPOSR at COPER's entry and the frame count (200 records).
| VERTB counts frames; the Copper starts at frame 850 ("enable": where arek bpstate takes the host's state).
| Built:  m68k-elf-as -m68000 --register-prefix-optional -o cr.o cop_ram.s
|         m68k-elf-ld -e start -Ttext=0x40000 -o cr.elf cr.o && m68k-elf-objcopy -O binary cr.elf cop_ram.bin
| Recorded: the boot block copies it to $40000, arek bpstate --address <full> --set-at 24 on VAHeadless 899da5d-kit-keys:
| cop_ram_vamiga.bin = the 129 records written by then ($60000, 2026-12-02); the host's state: arek bpstate at <enable>
| (frame 1055, line 0, h 104), reduced to the probe (tests/test_host_g13.py).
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
        clr.w   0x5fff6
        lea     coplist(pc),a0
        move.l  a0,0x80(a6)
        move.w  #0xc030,0x9a(a6)         | INTENA: master, COPER, VERTB
        move.w  #0x2000,sr
wait:   cmpi.w  #850,0x5fff6
        bcs.s   wait
        lea     coplist+4(pc),a1
enable: move.w  d0,0x88(a6)              | COPJMP1
        move.w  #0x8280,0x96(a6)         | DMAEN COPEN
loop:   cmpi.b  #10,0xdff006
        bne.s   loop
        move.w  0x5fff6,d0               | X = 40 + (frame * 7) & 63
        mulu    #7,d0
        andi.w  #63,d0
        addi.w  #40,d0
        lsl.w   #8,d0
        ori.w   #1,d0
        move.w  d0,(a1)                  | the WAIT's first word
w11:    cmpi.b  #10,0xdff006
        beq.s   w11
        bra.s   loop
l3:     btst    #4,0xdff01f
        beq.s   vb
        move.w  0xdff006,0x5fff2
        movem.l a0,-(a7)
        movea.l 0x5fff8,a0
        cmpa.l  #0x60320,a0
        bcc.s   full
        move.w  0x5fff2,(a0)+
        move.w  0x5fff6,(a0)+
        move.l  a0,0x5fff8
full:   movem.l (a7)+,a0
        move.w  #0x0010,0xdff09c
        move.w  #0x0010,0xdff09c
        rte
vb:     addq.w  #1,0x5fff6
        move.w  #0x0020,0xdff09c
        move.w  #0x0020,0xdff09c
        rte
        .balign 4
coplist: .word  0x1e01,0xfffe            | WAIT line 30
        .word   0x2801,0xfffe            | WAIT line X (rewritten)
        .word   0x009c,0x8010            | INTREQ SET|COPER
        .word   0xffff,0xfffe
