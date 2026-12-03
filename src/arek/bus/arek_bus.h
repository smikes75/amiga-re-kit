/* arek_bus.h - model sbernice Amigy (OCS/ECS, PAL i NTSC) po DMA slotech pro rekompilovane hry (cesta B kitu amiga-re-kit).
 *
 * Mapa vlastniku slotu snimku (obnova, zvuk, bitplany, sprity, copper, blitter, procesor), blitter po taktech, procesor podle pristupu
 * instrukci na sbernici. Bez hernich dat: vse, co patri hre (tabulky instrukci, kdy se vola preruseni, model Pauly), dela volajici.
 * Kody vlastniku jako bus log kitu (VAHL_BUSLOG): 0 volno, 1 procesor, 2 obnova, 4-7 zvuk, 8-15 bitplan, 16-23 sprite, 24 copper,
 * 25 blitter, 26 blokovano (copper v taktu 0xE0).
 *
 * Cas = takty CCK od zacatku snimku (radek * hpos + takt), double: procesor pocita interni cykly po polovinach taktu.
 * Funkce, ktere posouvaji cas procesoru, dostanou jeho dosavadni cas a vrati novy (volajici drzi svuj cas sam).
 *
 * Geometrie (zmereno proti VAHL_BUSLOG vAmiga 899da5d, docs/BUS.md kitu): PAL radek 227 taktu (vAmiga hCnt bez LOL; pole bus logu ma
 * 228 polozek, polozka 227 je v PAL vzdy 0), snimek 312 (kratky, LOF 0) nebo 313 radku (dlouhy, LOF 1). NTSC (radky 227/228 stridave
 * podle LOL, 262/263 radku) model zatim nedela: hpos je pevny po celou dobu behu.
 *
 * Soubory: arek_bus.c (procesor, instrukce, API), arek_bus_vamiga.c (mapa DMA snimku vcetne automatu copperu a mikroprogramy blitru,
 * odvozeno z vAmiga, Dirk W. Hoffmann, MPL-2.0). Lze prelozit samostatne nebo vlozit do jednoho prekladu (#include "arek_bus.c").
 */
#ifndef AREK_BUS_H
#define AREK_BUS_H
#include <stdint.h>

#define AREK_BUS_FREE 0
#define AREK_BUS_CPU 1
#define AREK_BUS_REFRESH 2
#define AREK_BUS_AUDIO 4       /* + kanal 0-3 */
#define AREK_BUS_BITPLANE 8    /* + plan 0-5 */
#define AREK_BUS_SPRITE 16     /* + sprite 0-7 */
#define AREK_BUS_COPPER 24
#define AREK_BUS_BLITTER 25
#define AREK_BUS_BLOCKED 26

typedef uint16_t (*arek_bus_rd16_fn)(void *ctx, uint32_t addr);   /* cteni chip RAM bez sbernice (copper list, POS/CTL spritu) */

/* Stav modelu. Volajici ho drzi (staticky nebo v halde); pole oznacena "cte volajici" smi cist, ostatni jsou vnitrni. */
#define AREK_BUS_CARRY 32                 /* carried accesses whose idle clocks between them are kept (1.0.61) */
typedef struct ArekBus {
    int hpos;                  /* takty na radek (PAL 227) */
    int lines;                 /* radku snimku (PAL 312 / 313) */
    int spr_ve0[8], spr_ve_end[8];   /* 1.0.73: every sprite's VSTOP at the frame's start (as the frame before left it) and at its end; -1 = not known */
    int maxlines;              /* kapacita mapy v radcich (>= lines; radky za koncem snimku drzi pristupy, ktere pretekly) */
    uint8_t *own;              /* cte volajici: own[radek * hpos + takt], maxlines * hpos bajtu; volajici do nej smi znacit sloty
                                  vlastnich modelu DMA (zvuk: arek_bus_mark) */
    uint16_t *regs;            /* registry volajiciho ($DFF000 + 2 i): model cte DMACON, BPLCON0, DDF, DIW, sprity, COP1LC, BLTxxx
                                  a zapisy copperu do DMACON propisuje i sem (jeden registr pro blitter i DMACONR) */
    arek_bus_rd16_fn rd16; void *ctx;
    uint32_t chipmask;         /* maska adres DMA (512 KB chip RAM: 0x7fffe) */
    int cdang;                 /* 1.0.47: COPCON bit 1 as the CPU last wrote it; -1 = not written in this run (a capture does not carry it) */
    uint32_t cop_default;      /* copper list, dokud COP1LC neni zapsany (start ze stavu, kdy registry nejsou v RAM); 0 = zadny */
    int slotoff;               /* slot procesoru: takty po zacatku sbernicoveho cyklu (Moira SYNC: 1) */
    double cop_lat;            /* latence preruseni copperu v taktech (pricte se k casu zapisu INTREQ) */
    double cop_int;            /* cte volajici: cas prvniho zapisu INTREQ SET|COPER copperem v tomto snimku (+ cop_lat), -1 = zadny */
    /* 1.0.6 (Turrican II KIT-GAPS 7): KAZDY zapis copperu MOVE INTREQ,SET|bity v tomto snimku - cas (+ cop_lat) a bity & 0x7fff
     * (uvod Turricanu II zveda RBF $0800 = uroven 5 copperem); cop_int = cas prvniho s bitem COPER (jako dosud) */
#define AREK_BUS_COPIRQ 8
/* 1.7.3: the words the Copper fetched this frame and the CPU's writes to them. 1.10.1 (Shadow of the Beast III, KIT-GAP G2:
 * a list of 2 300 instructions rebuilt every frame - a map worked out again at every write, 27 times the run time):
 * kept by address (open hashing), a word whose value cannot change the map is not kept at all (the data of a MOVE to a
 * colour, a bitplane pointer, BPLCON1-3, a modulo, BPLxDAT, a COPJMP strobe), a write is one word however many bytes */
#define AREK_BUS_CF 16384               /* hash slots for the fetched words (a power of two; 3/4 used at most: the rest is not watched) */
#define AREK_BUS_CW 8192                /* CPU writes to them a frame */
    struct { double t; uint16_t bits; } cop_irq[AREK_BUS_COPIRQ]; int cop_irq_n;
    uint32_t cpu_n, wait_n;    /* cte volajici: pristupy procesoru a takty cekani v tomto snimku */
    /* vnitrni: registry, ktere copper psal minuly snimek (plati na zacatku dalsiho), blitter, rozpracovana instrukce */
    uint16_t copr[0x100]; uint8_t copw[0x100];
    double last_t0, prev_t0; long last_slot, prev_slot;      /* 1.0.51: the last CPU access - when it was asked for and the slot it took (arek_bus_undo_last), and the one before */
    /* 1.0.52 (SWIV KIT-GAPS 9): the CPU's writes to the registers that steer DMA, with their slots, and the registers the
     * frame's map started from - arek_bus_cpu_reg works the rest of the frame out again (journal_on: the host's switch) */
    uint16_t regs0[0x100]; int jn, journal_on, remap; uint32_t jt[32]; uint16_t jreg[32], jval[32];
    /* 1.0.63 (SWIV, landscape 4): a write that lands behind the frame's end (the instruction began before it, or its
     * cycles are carried over) belongs to the NEXT frame: the caller has stored it in regs before the frame rolls, so the
     * next map would start from it - a Copper that latched COP1LC in clock 0 ran the new list a frame early. Kept here with
     * the value the register had, undone at the next frame's first map and replayed at its clock by the journal */
    int ln; uint32_t lt[8]; uint16_t lreg[8], lval[8], lold[8]; uint16_t wold; uint32_t wold_reg;
    double acc_t[4]; uint32_t poll_back;  /* 1.0.53: when the last four CPU accesses were asked for (0 = the last); the instruction samples its interrupt level poll_back cycles before its last (timing.bus_poll) */
    /* 1.0.55: the instruction's bus pattern (arek.m68k.buspat: Moira's order of idle clocks and bus cycles, and where the
     * interrupt level is sampled) - arek_bus_pat_begin; the accesses of the translation take its data cycles in order */
    void (*ahead)(struct ArekBus *b, uint32_t slot); uint32_t ahead_to;   /* 1.0.56: the host marks its DMA slots up to past `slot` and sets ahead_to (the slot from which it wants to be asked again) */
    int unserved, carry_k, poll_carried; uint32_t carry_fend; double carry_ask[32], carry_ret[32];   /* AREK_BUS_CARRY */
                           /* 1.0.56: accesses that found no slot before the cap past the frame's end (arek_bus_frame_carry) */
    int pat_off;                         /* the host's switch: 1 = do not use the patterns (HOST_BUS_PAT=0) */
    const uint8_t *pat; int pat_on, pat_n, pat_i, pat_pj, pat_pd, pat_acc, pat_v, poll_valid; double pat_poll;
    int pat_oob;                        /* 1.7.2: this instruction's data cycles go to unmapped memory: no slot (arek_bus_pat_oob) */
    /* 1.7.3 (ABTA KIT-GAP G16): the Copper list in RAM as the CPU changes it during the frame. The map's Copper fetches
     * (slot, address) and their range; the CPU's writes this frame to words the Copper fetches (address, the word
     * before, slot) - a fetch reads the word as it stood at its slot when the map is worked out again */
    uint32_t cop_lo, cop_hi; int cfn, cwn;
    uint32_t cf_slot[AREK_BUS_CF], cf_addr[AREK_BUS_CF];      /* by address: the word's address + 1 (0 = free), its LAST fetch's slot */
    uint32_t cf_first[AREK_BUS_CF];                           /* 1.13.3: and its first fetch's */
    /* 1.13.3 (Shadow of the Beast III, KIT-GAP G8): the map worked out again when it is needed, not at every write.
     * lazy = 1: arek_bus_ram_write keeps the slot from which the map is another (the changed word's next fetch) in
     * `dirty` and answers 0; arek_bus_access, arek_bus_blt_advance and arek_bus_frame work the map out again before
     * they look at that slot (arek_bus_settle) - once for all the words written till then. A host that reads what
     * the map gives at a time of its own (the Copper's interrupt) calls arek_bus_fresh(b, slot) first. */
    int lazy; uint32_t dirty; long deferred;
    uint32_t cw_addr[AREK_BUS_CW], cw_slot[AREK_BUS_CW]; uint16_t cw_old[AREK_BUS_CW]; int32_t cw_next[AREK_BUS_CW];
    uint32_t cwh_addr[AREK_BUS_CF]; int32_t cwh_head[AREK_BUS_CF];   /* 1.10.1: the written words by address: address + 1, the word's newest write (cw_next: the one before) */
    /* 1.11.1 (ABTA KIT-GAP G22): a start from a capture in the middle of a frame - the Copper as the capture found it. The
     * map of that first frame starts it there (cap_slot) at its instruction (cap_pc, cap_n words of it fetched, cap_c1 /
     * cap_c2) and not at COP1LC in clock 0: a list the CPU set in this frame is the NEXT frame's. cap_on: 2 = this frame */
    int cap_on, cap_n; uint32_t cap_slot, cap_pc; uint16_t cap_c1, cap_c2;
    long remaps; int cw_max, cf_max;     /* 1.10.1: maps worked out again inside a frame (arek_bus_remap, arek_bus_cpu_reg_at); the most writes and fetched words kept in a frame - for the host's count */
    int order2;                          /* 1.0.53: honour the bus table's fourth byte (the host's timing model) */
    uint32_t in_defer;                   /* 1.0.53: the instruction's last prefetch is still to come - 1 at its end, 2 / 3 before the data access after one / two (timing.bus_order) */
    int cpu_fast;                        /* 1.0.51: a faster CPU (the host moves its time back): a slot the CPU itself took is free for it */
    int last_wait;                       /* 1.0.50: colour clocks the last CPU access waited for a free slot (the host's IPL sample point) */
    struct { int on, busy, phase, pc, lockD, birq; uint32_t left, bt; const uint8_t *prog; } bl;   /* birq (1.11.2): the blit's interrupt has been asked for */
    int bls;
    uint32_t in_n, in_l, in_da, in_pre, in_tail;   /* in_tail (1.0.47): accesses the instruction makes at its END, after its remaining internal clocks */
    /* 1.5.0 (Alien Breed: Tower Assault, ABTA KIT-GAP G6 - the floating bus): what the CPU's last bus cycles were and
     * what DMA moved in a slot, for a read of unmapped memory (it gives the word last on the bus, arek_host.h) */
    uint8_t kind_next, last_kind, prev_kind;   /* AREK_BUS_K_*: the next access's kind (the caller sets it), the last two accesses' */
    int pat_np;                /* 0x80 items (program-stream reads) of the instruction's pattern run so far */
    void (*blit_irq)(struct ArekBus *b, uint32_t slot);   /* 1.11.2: NULL, or the caller's - the blit reached its last step in this slot (the first
                                  time it is tried, with or without the bus): Paula's BLIT request comes one colour clock later */
    void (*blit_wr)(struct ArekBus *b, uint32_t slot, int last);   /* 1.10.0: NULL, or the caller's - the blitter writes a D word in
                                  this slot (last: the blit's final step, with or without a word) */
    uint32_t *dma_at;          /* NULL, or the caller's maxlines * hpos array: per slot the address a DMA word came from
                                  (the frame map: Copper, sprites; the caller: audio, disk), AREK_BUS_AT_* */
    int vflop0, vflop_end;     /* 1.5.2 (ABTA): the vertical DIW flip-flop at the frame's start and at its end (-1 = not known):
                                  vAmiga clears it on VSTOP or line 312 only, so a short frame passes it on to the next */
} ArekBus;
#define AREK_BUS_K_PREFETCH 0      /* a read of the program stream */
#define AREK_BUS_K_DATA 1          /* an operand read or write */
#define AREK_BUS_AT_NONE 0xffffffffu   /* the slot is held without a transfer (the Copper's COP_JMP1, COP_VBLANK) */
#define AREK_BUS_AT_VAL 0x80000000u    /* bit 31: the low 16 bits are the word itself (a disk word, an audio word) */

/* Zalozeni: own = pole maxlines * hpos bajtu volajiciho, regs = registry volajiciho (0x100 slov), rd16 + ctx = cteni chip RAM. */
void arek_bus_init(ArekBus *b, int hpos, int lines, int maxlines, uint8_t *own, uint16_t *regs, arek_bus_rd16_fn rd16, void *ctx);

/* Zacatek snimku (paprsek na radku 0, takt 0): blitter dobehne do konce predchoziho snimku a jeho zbytek se prenese, pak pevna mapa
 * DMA noveho snimku (obnova 1/3/5/226, sprity, bitplany, copper po taktech z copper listu COP1LC). lines = radku noveho snimku.
 * Sloty zvuku si volajici dopise sam (arek_bus_mark), protoze zavisi na jeho modelu Pauly. Vynuluje cpu_n, wait_n, cop_int. */
void arek_bus_frame(ArekBus *b, int lines);
double arek_bus_frame_carry(ArekBus *b, double t);   /* 1.0.56: after arek_bus_frame - the accesses that found no slot before the frame rolled */

/* Procesor. arek_bus_insn: zacatek instrukce (dokonci predchozi), pre = internich polotaktu pred pristupy, accesses = pristupy, ktere
 * instrukce udela hned (prefetch); cycles = celkove cykly 68000 (zbytek po pristupech se pricte jako interni cykly pri dokonceni).
 * arek_bus_data: datovy pristup do chip sbernice (ceka na volny slot). arek_bus_slow: pristup mimo chip sbernici (CIA, E takt):
 * zapocita se do pristupu instrukce, trva cck taktu bez slotu. arek_bus_insn_end: dokonceni instrukce (pred prerusenim, mimo tabulku). */
double arek_bus_insn(ArekBus *b, double t, uint32_t cycles, uint32_t accesses, uint32_t pre);
double arek_bus_data(ArekBus *b, double t);
double arek_bus_slow(ArekBus *b, double t, double cck);
double arek_bus_insn_end(ArekBus *b, double t);
double arek_bus_access(ArekBus *b, double t);   /* jeden pristup procesoru (pouzivaji predchozi; vrati cas po pristupu) */

/* Blitter: zapis BLTSIZE procesorem (pristup uz zapocitany, t = cas procesoru po nem). Vraci cas procesoru (rezim car zatim jen
 * odhadem h * 8 taktu procesoru, blitter se nespusti). arek_bus_bbusy: BBUSY v taktu cteni DMACONR procesorem. */
/* 1.0.51: take the last CPU access back (its slot is free again) and return the time it was asked for - for an access the
 * 68000 makes AFTER something the model has not done yet (the prefetch behind a CIA access); the caller makes it again. Two calls take the last two back. */
double arek_bus_undo_last(ArekBus *b);
void arek_bus_pat_oob(ArekBus *b);      /* 1.7.2: the rest of the instruction's data cycles take no slot */
/* 1.0.55: an instruction by its pattern p = { n items, poll cycle (255: before the first), poll delta, items } with
 * items 1-127 = clocks without the bus, 0x80 = a read of the program stream, 0x81 = a data access, 0xfe = the clocks
 * that depend on the data (clocks - everything else). Runs up to the first data access; arek_bus_data / arek_bus_slow
 * take the data cycles in order, arek_bus_insn_end runs what is left. After the end b->pat_poll is the time the
 * instruction sampled the interrupt level (b->poll_valid). */
double arek_bus_pat_begin(ArekBus *b, double t, const uint8_t *p, uint32_t clocks);
double arek_bus_blit(ArekBus *b, double t, uint16_t con0, uint16_t con1, uint16_t size);
int arek_bus_bbusy(ArekBus *b, double t);

/* Slot DMA jineho modelu (zvuk): obsadi takt k, je-li volny. */
/* a CPU write to a custom register (G50, Alien Breed II): it is later than the Copper's write of the same register, so the
 * next frame's map starts from the CPU's value (regs), not the Copper's (copr) - e.g. COP1LC set by the CPU after a list
 * that wrote COP1LC to itself */
static inline void arek_bus_cpu_write(ArekBus *b, uint32_t off) { uint32_t i = (off & 0x1fe) >> 1; b->wold_reg = off & 0x1fe; b->wold = b->copw[i] ? b->copr[i] : b->regs[i]; b->copw[i] = 0; }   /* wold: what the frame map saw in the register before this write (1.0.63) */
/* 1.0.52: a CPU write of v to custom register off at slot now (the frame's colour clock): DMACON, DIWSTRT/STOP,
 * DDFSTRT/STOP, BPLCON0, COPJMP1/2 take effect in THIS frame's map from that slot on (the Copper switched on in the
 * middle of a frame runs from where its pointer stood, bitplane DMA starts on the next line...). Returns 1 when the
 * map was worked out again. Needs journal_on. */
int arek_bus_cpu_reg(ArekBus *b, uint32_t off, uint16_t v, uint32_t now);
int arek_bus_cpu_reg_at(ArekBus *b, uint32_t off, uint16_t v, uint32_t now, uint32_t at);   /* 1.5.2: the effect from slot `at` */
/* 1.7.3 (ABTA KIT-GAP G16): a CPU write to RAM word `a` (the word before: old) at slot now. Returns 1 when the Copper
 * fetches the word later in this frame: the caller writes it and calls arek_bus_remap(b, now) - Tower Assault rewrites
 * its split's WAIT (line 83 -> 81) while the Copper runs the list; the map had the old line, two lines of Copper work late */
int arek_bus_ram_write(ArekBus *b, uint32_t a, uint32_t now, uint16_t old);
int arek_bus_remap(ArekBus *b, uint32_t now);
#define AREK_BUS_CLEAN 0xffffffffu
void arek_bus_settle(ArekBus *b);                       /* 1.13.3: the map kept back by arek_bus_ram_write (lazy), now */
#define arek_bus_fresh(b, slot) do { if ((uint32_t)(slot) >= (b)->dirty) arek_bus_settle(b); } while (0)
static inline void arek_bus_mark(ArekBus *b, uint32_t k, uint8_t who) { if (k < (uint32_t)(b->maxlines * b->hpos) && !b->own[k]) b->own[k] = who; }
/* 1.5.0: a slot's DMA word (an address or AREK_BUS_AT_VAL | word) for the floating bus - kept when dma_at is set */
static inline void arek_bus_at(ArekBus *b, uint32_t k, uint32_t at) { if (b->dma_at && k < (uint32_t)(b->maxlines * b->hpos)) b->dma_at[k] = at; }

/* vnitrni (arek_bus_vamiga.c) */
void arek_bus_frame_map(ArekBus *b);
void arek_bus_blt_advance(ArekBus *b, uint32_t t);
void arek_bus_blt_start(ArekBus *b, uint32_t t0, uint16_t con0, uint32_t words);
#endif
