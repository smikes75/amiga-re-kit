/* arek_bus_vamiga.c - cast modelu sbernice odvozena z vAmiga (https://github.com/dirkwhoffmann/vAmiga, verze 899da5d):
 * poradi slotu bitplanu (Agnus SequencerBpl), stavovy automat copperu (Copper/CopperEvents: cteni jen v sudem volnem taktu, WAIT
 * s komparatorem h + 2, blokovany takt 0xE0) a mikroprogramy blitru SlowBlitter (Blitter/SlowBlitter.cpp).
 *
 * Odvozeno z vAmiga, Copyright (C) Dirk W. Hoffmann. Licence: Mozilla Public License 2.0 (MPL-2.0), https://mozilla.org/MPL/2.0/.
 * Tento soubor je pod MPL-2.0; zbytek modelu (arek_bus.c, arek_bus.h) ne. Kalibrace a overeni: README.md.
 */
#include <string.h>
#include "arek_bus.h"

/* plan 1-6 ve skupine 8 taktu lores (vAmiga SequencerBpl) */
static const uint8_t LORES_SLOT8[6] = { 7, 3, 5, 1, 6, 2 };
typedef struct { uint32_t ptr; int vs, ve, st, on, lastctl; } BSpr;   /* lastctl (1.11.2): the slot in which SPRxCTL last took effect - 1.19.1: the slot of the FRAME (line * hpos + h) */
/* 1.5.3 (ABTA KIT-GAP G7): the bitplane slots of a line's fetch window [ws, we) from slot `from` on, by BPLCON0 c0 - the
 * groups stay aligned to DDFSTRT, a plane the value does not have frees its slot */
static void arek_bpl_mark(uint8_t *L, int ws, int we, int from, uint16_t c0) {
    static const int8_t HP[8] = { 3, 1, 2, 0, 3, 1, 2, 0 };
    int np = (c0 >> 12) & 7, hires = c0 & 0x8000;
    for (int hh = from; hh < we; hh++) {
        int q = (hh - ws) & 7, p = -1;
        if (hires) { if (HP[q] < np) p = HP[q]; }
        else for (int i = 0; i < np && i < 6; i++) if (LORES_SLOT8[i] == q) p = i;
        if (p >= 0) L[hh] = (uint8_t)(8 + p); else if (L[hh] >= 8 && L[hh] < 16) L[hh] = 0;
    }
}   /* st: 0 no control words yet (line 25 brings them), 1 known; on: the data DMA is running */
/* 1.9.1 (ABTA KIT-GAP G20): DDFSTOP written while the line's fetch window [ws, we) is open, in effect from slot p (the
 * write's slot + 4). vAmiga Sequencer::setDDFSTOP: a stop that has not come yet is dropped, the new one counts when it
 * is still to come - the unit that begins there is the last; with no stop left the window runs to the hardware stop $D8.
 * A stop that has already come keeps the window as it is. Tower Assault's game list, the first frame it runs in: the
 * Copper's DDFSTOP $D0 in slot 152 of line 0, in a window open since $88 with the old stop $D8 - 10 units, not 11 (the
 * CPU got its slot 8 colour clocks late). Returns the window's new end. */
static int arek_bpl_restop(uint8_t *L, int ws, int we, int p, int olds, int news, uint16_t c0, int H) {
    if (ws < 0 || p >= we || olds <= p) return we;
    int st = news > p ? news : 0xd8, ne = ws + 8 * (((st - ws) >> 3) + 1);
    if (ne > H) ne = H;
    if (ne < we) { for (int hh = ne > p ? ne : p; hh < we; hh++) if (L[hh] >= 8 && L[hh] < 16) L[hh] = 0; }
    else if (ne > we) arek_bpl_mark(L, ws, ne, we, c0);
    return ne;
}

/* Pevne DMA snimku: obnova, sprity, bitplany, copper. Copper: kazdy krok ceka na volnou sbernici, FETCH/REQ jen v sudem taktu,
 * dalsi krok za 2 takty (vAmiga CopperEvents). Registry, ktere copper zapsal minuly snimek, plati na zacatku dalsiho (copr/copw). */
/* 1.10.1: where the word at `a` sits in a table kept by address (tab[h] = address + 1, 0 = free) - its slot, or the free
 * slot it would take (-1: the table is full) */
static int arek_ah_find(const uint32_t *tab, uint32_t a) {
    uint32_t h = ((a >> 1) * 2654435761u) >> 18;                   /* AREK_BUS_CF = 2^14 */
    for (int n = 0; n < AREK_BUS_CF; n++, h = (h + 1) & (AREK_BUS_CF - 1)) if (!tab[h] || tab[h] == a + 1) return (int)h;
    return -1;
}
/* 1.7.3: a Copper fetch - the word as it stood at slot k (the CPU's later writes this frame undone), kept in the table.
 * 1.10.1: rel = 0 for a word whose value cannot change the map - read as it stands, not kept (a write to it asks for
 * no new map) */
static uint32_t arek_bus_cop_rd(ArekBus *b, uint32_t a, uint32_t k, int rel) {
    if (!rel) return b->rd16(b->ctx, a);
    uint32_t w = (uint32_t)-1, best = 0xffffffffu;
    int h = arek_ah_find(b->cf_addr, a);
    if (h >= 0 && !b->cf_addr[h]) {                                /* the word's first fetch of this map */
        if (b->cfn < AREK_BUS_CF / 4 * 3) { b->cf_addr[h] = a + 1; b->cf_slot[h] = b->cf_first[h] = k; b->cfn++;
            if (a < b->cop_lo) b->cop_lo = a; if (a + 2 > b->cop_hi) b->cop_hi = a + 2; }
    } else if (h >= 0 && k > b->cf_slot[h]) b->cf_slot[h] = k;
    if (b->cwn) { int c = arek_ah_find(b->cwh_addr, a);
        if (c >= 0 && b->cwh_addr[c]) for (int i = b->cwh_head[c]; i >= 0; i = b->cw_next[i]) if (b->cw_slot[i] > k && b->cw_slot[i] < best) { best = b->cw_slot[i]; w = b->cw_old[i]; } }
    if (w == (uint32_t)-1) w = b->rd16(b->ctx, a);
    return w;
}
/* 1.10.1: does the data word of a MOVE to `reg` change the map? Not for a register the map does not read: the colours,
 * the bitplane pointers and data, BPLCON1-3, the modulos, a COPJMP strobe - and not for a MOVE that stops the Copper */
static int arek_cop_rel(const ArekBus *b, uint32_t reg) {
    if (reg >= 0x180 || (reg >= 0x0e0 && reg < 0x100) || (reg >= 0x102 && reg < 0x120) || reg == 0x088 || reg == 0x08a) return 0;
    if (reg < 0x040 || (reg < 0x080 && b->cdang == 0)) return 0;
    return 1;
}
/* 1.11.2: SPRxPOS / SPRxCTL take effect two colour clocks behind the write - the Copper's MOVE and the DMA's own control
 * words alike (vAmiga Agnus::pokeSPRxPOS / pokeSPRxCTL: recordRegisterChange(DMA_CYCLES(2)), then setSPRxPOS / setSPRxCTL:
 * the vertical counter is the next line's from $E1 on; VSTART on that line switches the sprite's DMA on, VSTOP off) */
#define AREK_SPR_SET(n_, ctl_, val_, vl_, hh_) do { BSpr *q_ = &S[n_]; int vv_ = (hh_) < 0xe1 ? (int)(vl_) : (int)(vl_) + 1; \
        if (ctl_) { q_->lastctl = (int)((vl_) * H + (hh_)); q_->vs = ((q_->vs < 0 ? 0 : q_->vs) & 0xff) | (int)(((val_) & 4) << 6); q_->ve = (int)(((val_) >> 8) | (((val_) & 2) << 7)); } \
        else q_->vs = ((q_->vs < 0 ? 0 : q_->vs) & 0x100) | (int)((val_) >> 8); \
        q_->st = 1; if (vv_ >= 26) { if (q_->vs == vv_) q_->on = 1; if (q_->ve == vv_) q_->on = 0; } } while (0)
#define AREK_SPR_PUSH(slot_, n_, ctl_, val_) do { if (sqn < 16) { SQ[sqn].slot = (slot_); SQ[sqn].n = (uint8_t)(n_); SQ[sqn].ctl = (uint8_t)(ctl_); SQ[sqn].val = (uint16_t)(val_); sqn++; } \
        else AREK_SPR_SET(n_, ctl_, val_, (slot_) / H, (slot_) % H); } while (0)
void arek_bus_frame_map(ArekBus *b) {
    const uint32_t H = (uint32_t)b->hpos, NL = (uint32_t)(b->lines < b->maxlines ? b->lines : b->maxlines);
    if (b->cfn > b->cf_max) b->cf_max = b->cfn;
    if (b->cwn > b->cw_max) b->cw_max = b->cwn;
    b->cfn = 0; b->cop_lo = 0xffffffffu; b->cop_hi = 0; memset(b->cf_addr, 0, sizeof b->cf_addr);
    if (!b->remap) { if (b->cwn) memset(b->cwh_addr, 0, sizeof b->cwh_addr); b->cwn = 0; }
    memset(b->own, 0, (size_t)b->maxlines * H); b->cop_int = -1; b->cop_irq_n = 0;   /* cela mapa: radky za koncem snimku drzi pristupy, ktere pretekly (jinak by zustaly obsazene) */
    uint16_t R[0x100]; memcpy(R, b->regs, sizeof R);
    /* registry, ktere copper zapsal: plati jeho hodnota, dokud registr neprepise procesor (arek_bus_cpu_write) - i ve snimcich, kdy
     * copper uz nepise (1.0.49, SWIV KIT-GAPS 6: seznam s BPLCON0 nahradil prazdny, model se po jednom snimku vratil k hodnote
     * procesoru a bitplany zmizely z mapy: 5120 slotu na snimek v originalu, 0 v modelu) */
    for (int i = 0; i < 0x100; i++) if (b->copw[i]) R[i] = b->copr[i];
    if (b->remap) memcpy(R, b->regs0, sizeof R);            /* 1.0.52: the frame again, from what it started with + the CPU's writes at their slots */
    else {
        /* 1.0.63: the writes that landed behind the previous frame's end - the frame starts with what the registers held
         * before them, and the journal brings them at their clocks (COP1LC after the Copper's first fetch does not move it) */
        for (int i = b->ln - 1; i >= 0; i--) R[b->lreg[i] >> 1] = b->lold[i];
        memcpy(b->regs0, R, sizeof R); b->jn = 0;
        for (int i = 0; i < b->ln && b->jn < 32; i++) { b->jt[b->jn] = b->lt[i]; b->jreg[b->jn] = b->lreg[i]; b->jval[b->jn] = b->lval[i]; b->jn++; }
        b->ln = 0;
    }
    int ji = 0;
/* 1.0.73 (Turrican II, a pass that took two frames instead of one): outside lines 25 .. last - 1 Agnus has no sprite slots,
 * but a write to DMACON that changes SPREN or DSKEN puts the new DMA bits into the REST OF THAT LINE's slot table, without
 * the vertical blank's mask (vAmiga Agnus::setDMACON: updateDasEvents(newDAS, h + 2)). A Copper list that switches sprite
 * DMA on at the top of line 0 gives every sprite whose slots are still to come and whose VSTOP equals the line (0 behind a
 * list's terminator) its two control-word fetches there: 6 slots a blit across the frame's end does not get. */
#define AREK_SPR_VBL(oldv, newv, hh) do { uint16_t od_ = ((oldv) & 0x200) ? (uint16_t)(oldv) : 0, nd_ = ((newv) & 0x200) ? (uint16_t)(newv) : 0; \
        if (((od_ ^ nd_) & 0x30) && (nd_ & 0x20) && (v < 25 || v >= NL - 1)) for (int n_ = 0; n_ < 8; n_++) { BSpr *p_ = &S[n_]; \
            for (int q_ = 0; q_ < 2; q_++) { int s_ = 0x15 + 4 * n_ + 2 * q_; \
                if (s_ < (int)(hh) + 2 || (int)v != (p_->st ? p_->ve : b->spr_ve0[n_])) continue; \
                uint32_t w_ = arek_bus_cop_rd(b, p_->ptr, v * H + (uint32_t)s_, 1); arek_bus_at(b, v * H + (uint32_t)s_, p_->ptr); p_->ptr += 2; L[s_] = (uint8_t)(16 + n_); \
                if (!q_) p_->vs = (p_->vs < 0 ? 0 : (p_->vs & 0x100)) | (int)(w_ >> 8); \
                else { p_->vs = (p_->vs < 0 ? 0 : (p_->vs & 0xff)) | (int)((w_ & 4) << 6); p_->ve = (int)((w_ >> 8) | ((w_ & 2) << 7)); p_->st = 1; p_->on = 0; } } } } while (0)
#define AREK_JOURNAL(at) while (ji < b->jn && b->jt[ji] <= (uint32_t)(at)) { uint32_t jr = b->jreg[ji]; uint16_t jv = b->jval[ji]; ji++; \
        if (jr == 0x096) { uint16_t jo = R[0x096 >> 1]; if (jv & 0x8000) R[0x096 >> 1] |= jv & 0x7fff; else R[0x096 >> 1] &= (uint16_t)~jv; \
                           if (L) AREK_SPR_VBL(jo, R[0x096 >> 1], (int)(at) - (int)(v * H)); } \
        else if (jr == 0x088) { cp = ((uint32_t)R[0x080 >> 1] << 16 | R[0x082 >> 1]) & b->chipmask; cst = 6; cnext = (int)(at); } \
        else if (jr == 0x08a) { cp = ((uint32_t)R[0x084 >> 1] << 16 | R[0x086 >> 1]) & b->chipmask; cst = 6; cnext = (int)(at); } \
        else { uint16_t jo_ = R[jr >> 1]; R[jr >> 1] = jv; \
               if (jr == 0x094 && L) bwe = arek_bpl_restop(L, bws, bwe, (int)b->jt[ji - 1] - (int)(v * H), jo_ & 0xfc, jv & 0xfc, R[0x100 >> 1], (int)H); \
               if (jr == 0x100 && L && bws >= 0) { int e_ = (int)b->jt[ji - 1] - (int)(v * H); if (e_ < bwe) arek_bpl_mark(L, bws, bwe, e_ > bws ? e_ : bws, jv); } \
               if ((jr == 0x080 || jr == 0x082) && !cact) cp = ((uint32_t)R[0x080 >> 1] << 16 | R[0x082 >> 1]) & b->chipmask; } }   /* vAmiga pokeCOP1LC: a Copper that has not run in this frame takes the new address at once */
    uint32_t cp = ((uint32_t)R[0x080 >> 1] << 16 | R[0x082 >> 1]) & b->chipmask; if (!cp) cp = b->cop_default;   /* COP1LC jeste nezapsany (start ze stavu) */
    int cact = 0;                                            /* 1.0.52: the Copper has fetched in this frame */
    int cst = 1, cnext = 0, cjmp = 0; uint16_t c1 = 0, c2 = 0; uint32_t cwait = 0, cmask = 0;   /* copper: 1 FETCH, 2 MOVE, 3 WAIT_OR_SKIP, 4 WAIT1, 5 WAIT2, 6 cekani, 7 SKIP1, 8 SKIP2, 0 stop */
    int capc = b->cap_on == 2, capv = capc ? (int)(b->cap_slot / H) : -1, caph = capc ? (int)(b->cap_slot % H) : 0;
    if (capc) {                                          /* 1.11.1: the Copper where the capture found it */
        c1 = b->cap_c1; c2 = b->cap_c2; cnext = (int)b->cap_slot; cact = 1;
        if (b->cap_n >= 4) { cp = (b->cap_pc + 4) & b->chipmask; cst = (c1 & 1) ? ((c2 & 1) ? 7 : 4) : 1; }   /* a WAIT goes on waiting, a SKIP skips, a MOVE is done */
        else if (b->cap_n >= 2) { cp = (b->cap_pc + 2) & b->chipmask; cst = (c1 & 1) ? 3 : 2; }
        else { cp = b->cap_pc & b->chipmask; cst = 1; }
    }
    if (!b->remap) b->vflop0 = b->vflop_end;            /* 1.5.2: the flip-flop as the frame before left it */
    int vflop = b->vflop0 < 0 ? 0 : b->vflop0; BSpr S[8];
    int bws = -1, bwe = -1;                                  /* 1.5.3: the line's bitplane fetch window, -1 = none */
    for (int n = 0; n < 8; n++) { S[n].ptr = ((uint32_t)R[(0x120 >> 1) + 2 * n] << 16 | R[(0x122 >> 1) + 2 * n]) & b->chipmask; S[n].st = 0; S[n].on = 0; S[n].vs = S[n].ve = -1; S[n].lastctl = -1; }
    struct { uint32_t slot; uint8_t n, ctl; uint16_t val; } SQ[16]; int sqn = 0;   /* 1.11.2: SPRxPOS / SPRxCTL on their way */
    for (uint32_t v = 0; v < NL; v++) {
        uint8_t *L = b->own + v * H;
        bws = bwe = -1;
        L[1] = L[3] = L[5] = L[H - 1] = 2;   /* obnova: PAL 1/3/5/226 */
        AREK_JOURNAL(v * H);
        { int s = R[0x08e >> 1] >> 8, e = (R[0x090 >> 1] >> 8) | ((R[0x090 >> 1] & 0x8000) ? 0 : 0x100);   /* vAmiga Sequencer::eolHandler */
          if ((int)v == e || v == 312) vflop = 0; else if ((int)v == s) vflop = 1; }
        uint16_t dma = R[0x096 >> 1]; int den = dma & 0x200;
        /* sprity: radek 25 nacte POS/CTL vzdy (i kdyz je copper zapsal), data od vstart do vstop - 1, na vstop dalsi POS/CTL.
         * Na radku s DMA bitplanu se sloty spritu od DDFSTRT - 1 dal nekonaji (DDFSTRT $24: sprite 3 jen $21, sprity 4-7 nic);
         * zmereno proti VAHL_BUSLOG (Alien Breed II, 2026-10-26). */
        int sp_lim = 0x7fff;
        if (den && (dma & 0x100) && vflop && ((R[0x100 >> 1] >> 12) & 7)) sp_lim = (R[0x092 >> 1] & 0xfc) - 1;
        /* 1.11.1: a start in the middle of a frame - the sprites as the capture's registers have them on its line: the
         * pointers where the DMA stands, VSTART / VSTOP from SPRxPOS / SPRxCTL, data running between the two. (The list
         * run again from the frame's start had set the pointers anew; the Copper now starts where the capture found it.) */
        if (capc && (int)v == capv) for (int n = 0; n < 8; n++) { uint32_t pos = R[(0x140 >> 1) + 4 * n], ctl = R[(0x142 >> 1) + 4 * n];
            S[n].vs = (int)((pos >> 8) | ((ctl & 4) << 6)); S[n].ve = (int)((ctl >> 8) | ((ctl & 2) << 7)); S[n].st = 1; S[n].lastctl = -1;
            S[n].on = S[n].vs <= (int)v && (int)v < S[n].ve; }
        /* 1.11.2 (Shadow of the Beast III, KIT-GAP G4): the sprites' two cycles are worked out AT their slots, in the loop
         * below - a list that re-arms a sprite with MOVEs to SPRxPOS / SPRxCTL on the line of its VSTOP, before its slots,
         * leaves no control-word fetch there (the map decided at the line's start and read the next "control words" out of
         * the sprite's data: sprite 5 of that game on lines it never has). sprl: this line has sprite cycles. */
        int sprl = v >= 25 && v < NL - 1 && !(capc && (int)v < capv);
        int bdone = 0;
        for (int h = 0; h < (int)H; h++) {
            /* bitplany radku podle registru na zacatku nacitani (DDFSTRT) */
            if (ji < b->jn && b->jt[ji] <= v * H + (uint32_t)h) { AREK_JOURNAL(v * H + (uint32_t)h); dma = R[0x096 >> 1]; den = dma & 0x200; }
            int ddfs = R[0x092 >> 1] & 0xfc;
            if (v || h) {                    /* rychlost: preskocit takty, kdy se nic nedeje (bitplany jeste ne, copper ceka nebo stoji) */
                int nh = (int)H; if (!bdone && ddfs >= h && ddfs < nh) nh = ddfs;
                if (cst != 0 && den && (dma & 0x80)) { int c = cnext - (int)(v * H); if (c < h) c = h; if (c < nh) nh = c; }
                if (ji < b->jn) { int c = (int)b->jt[ji] - (int)(v * H); if (c > h && c < nh) nh = c; }
                if (sprl && h <= 0x33) { int c = h < 0x15 ? 0x15 : h; if (c < nh) nh = c; }             /* 1.11.2: the sprites' slots */
                if (sqn) { int c = (int)SQ[0].slot - (int)(v * H); if (c < h) c = h; if (c < nh) nh = c; }   /* a register change on its way */
                if (h <= 0xdf && 0xdf < nh) nh = 0xdf;                                              /* the sprites' switch for the next line */
                if (nh > h) { h = nh - 1; continue; }
            }
            /* 1.11.2: what is due in this slot before the DMA's own cycles - SPRxPOS / SPRxCTL (vAmiga: the register slot first) */
            while (sqn && SQ[0].slot <= v * H + (uint32_t)h) {
                AREK_SPR_SET(SQ[0].n, SQ[0].ctl, SQ[0].val, SQ[0].slot / H, SQ[0].slot % H);
                sqn--; for (int k = 0; k < sqn; k++) SQ[k] = SQ[k + 1]; }
            if (!bdone && h == ddfs) {
                bdone = 1;
                /* 1.5.3: the window opens without planes too - BPLCON0 set later in it fetches from there (vAmiga: Tower
                 * Assault's logo, the Copper's BPLCON0 $C204 in slot 132 of line 0, hires 4 planes from slot 136) */
                if (den && (dma & 0x100) && vflop) {
                    int ddfe = R[0x094 >> 1] & 0xfc, groups = ((ddfe - ddfs) >> 3) + 1;
                    bws = ddfs; bwe = ddfs + 8 * groups; if (bwe > (int)H) bwe = (int)H;
                    arek_bpl_mark(L, bws, bwe, bws, R[0x100 >> 1]);
                }
            }
            /* 1.11.2: a sprite's cycle (vAmiga executeFirstSpriteCycle / executeSecondSpriteCycle). On the line that equals
             * VSTOP the DMA goes off and the cycle fetches the next control word - POS in the first, CTL in the second -
             * which takes effect two slots later (dropped when SPRxCTL took effect in the slot before: vAmiga's
             * lastCtlWrite); otherwise a sprite whose DMA is on fetches data. A cycle from DDFSTRT - 1 on a line with
             * bitplane DMA does nothing. 1.0.66: on at the line that EQUALS VSTART, off at the line that equals VSTOP. */
            if (sprl && h >= 0x15 && h <= 0x33 && (h & 1) && !(capc && (int)v == capv && h < caph)) {
                int n = (h - 0x15) >> 2, second = ((h - 0x15) >> 1) & 1; BSpr *p = &S[n];
                int free_ = h < sp_lim, sdma = den && (dma & 0x20);
                if (p->st && (int)v == p->ve) {
                    p->on = 0;
                    if (free_ && sdma) {
                        uint16_t w = (uint16_t)arek_bus_cop_rd(b, p->ptr, v * H + (uint32_t)h, 1);   /* 1.10.1: as it stood at its slot */
                        L[h] = (uint8_t)(16 + n); arek_bus_at(b, v * H + (uint32_t)h, p->ptr); p->ptr += 2;
                        /* the DMA's control word is dropped when SPRxCTL took effect one slot earlier (vAmiga pokeSPRxCTL:
                         * lastCtlWrite + 1 == pos.h). 1.19.1 (Shadow of the Beast III, KIT-GAP G23): on the SAME line only -
                         * vAmiga forgets the write at every line's end (hsync: lastCtlWrite = $FF); the model kept the
                         * slot for the whole frame, and a Copper MOVE SPR0CTL in slot 20 of line 38 dropped the control
                         * word sprite 0 fetched in slot 23 of line 96: the old VSTOP stayed and the two words of the
                         * new one (line 256) were never fetched - two DMA slots the CPU had instead */
                        if (p->lastctl + 1 != (int)(v * H) + h) AREK_SPR_PUSH(v * H + (uint32_t)h + 2, n, second, w);
                    }
                } else if (p->on && free_ && sdma) { L[h] = (uint8_t)(16 + n); arek_bus_at(b, v * H + (uint32_t)h, p->ptr); p->ptr += 2; }
            }
            /* vAmiga Agnus::updateSpriteDMA, in slot $DF for the line to come: line 25 is every sprite's VSTOP (its control
             * words come there), the frame's last line has no sprite DMA, any other line outside the vertical blank
             * switches a sprite on at its VSTART and off at its VSTOP */
            if (h == 0xdf) { int vn = (int)v + 1;
                if (vn == 25) { if (den && (dma & 0x20)) for (int n = 0; n < 8; n++) { S[n].ve = 25; S[n].st = 1; } }
                else if (vn == (int)NL - 1) { for (int n = 0; n < 8; n++) S[n].on = 0; }
                else if (vn >= 26) for (int n = 0; n < 8; n++) if (S[n].st) { if (S[n].vs == vn) S[n].on = 1; if (S[n].ve == vn) S[n].on = 0; } }
            /* copper (vAmiga CopperEvents): kazdy krok ceka na volnou sbernici, FETCH/REQ jen v sudem taktu, dalsi krok za 2 takty */
            if (v == 0 && h == 0 && den && (dma & 0x80) && !capc) { L[0] = 24; arek_bus_at(b, 0, AREK_BUS_AT_NONE); cst = 1; cnext = 2; continue; }   /* COP_VBLANK: copper list 1 */
            if (!(den && (dma & 0x80)) || cst == 0 || (int)(v * H + h) < cnext) continue;
            int freeb = (L[h] == 0);
            if (h == 0xe0 && freeb && cst != 6) { L[h] = 26; freeb = 0; }
            switch (cst) {
            case 1:   /* FETCH */
                if (!freeb) { cnext = v * H + h + 1; break; }
                cact = 1;
                L[h] = 24; arek_bus_at(b, v * H + h, cp); c1 = arek_bus_cop_rd(b, cp, v * H + h, 1); cp += 2; cst = (c1 & 1) ? 3 : 2; cnext = v * H + h + 2; break;
            case 2:   /* MOVE */
                if (!freeb) { cnext = v * H + h + 1; break; }
                L[h] = 24; arek_bus_at(b, v * H + h, cp); c2 = arek_bus_cop_rd(b, cp, v * H + h, arek_cop_rel(b, c1 & 0x1fe)); cp += 2; cst = 1; cnext = v * H + h + 2;
                { uint32_t reg = c1 & 0x1fe;
                  /* 1.0.47 (SWIV KIT-GAP 1; vAmiga Copper::isIllegalAddress, OCS): a MOVE below $40 stops the Copper until the
                   * next frame, one to $40-$7E does unless CDANG is set - a list of zeros (MOVE #0,$000) took every other
                   * free slot of the frame (18 407 against the original's 3). CDANG unknown (-1): $40-$7E is let through */
                  if (reg < 0x040 || (reg < 0x080 && b->cdang == 0)) { cst = 0; break; }
                  /* 1.0.73 (vAmiga COP_JMP1 / COP_JMP2): a jump takes two more steps - one that holds the bus without using it, one
                   * that waits for a free cycle - before the first fetch of the new list: 4 colour clocks */
                  if (reg == 0x088 || reg == 0x08a) { cjmp = (int)reg; cst = 10; }   /* 1.0.7: COPJMP2 (Turrican II KIT-GAPS 8: the intro jumps to a second list) */
                  else if (reg == 0x09c) { if ((c2 & 0x8010) == 0x8010 && b->cop_int < 0) b->cop_int = v * H + h + b->cop_lat;   /* INTREQ SET|COPER; zda preruseni dojde, rozhodne volajici */
                      if ((c2 & 0x8000) && (c2 & 0x7fff) && b->cop_irq_n < AREK_BUS_COPIRQ) { b->cop_irq[b->cop_irq_n].t = v * H + h + b->cop_lat; b->cop_irq[b->cop_irq_n].bits = (uint16_t)(c2 & 0x7fff); b->cop_irq_n++; } }   /* 1.0.6: kazdy SET, kterekoli bity */
                  else if (reg == 0x096) { uint16_t co = R[0x096 >> 1]; if (c2 & 0x8000) R[0x096 >> 1] |= c2 & 0x7fff; else R[0x096 >> 1] &= ~c2; dma = R[0x096 >> 1]; den = dma & 0x200;
                      AREK_SPR_VBL(co, dma, h);
                      if (c2 & 0x8000) b->regs[0x096 >> 1] |= c2 & 0x7fff; else b->regs[0x096 >> 1] &= ~c2; }   /* DMACON je jeden registr: zapis copperu plati i pro blitter a cteni DMACONR */
                  else if (reg >= 0x120 && reg < 0x140) { R[reg >> 1] = c2; int n = (reg - 0x120) >> 2; S[n].ptr = ((uint32_t)R[(0x120 >> 1) + 2 * n] << 16 | R[(0x122 >> 1) + 2 * n]) & b->chipmask; }
                  else if (reg >= 0x140 && reg < 0x180 && !(reg & 4)) {   /* SPRxPOS/SPRxCTL: Agnus z nich bere okno DMA spritu */
                      R[reg >> 1] = c2; AREK_SPR_PUSH(v * H + (uint32_t)h + 2, (reg - 0x140) >> 3, (reg >> 1) & 1, c2); }   /* 1.11.2: in effect two slots on */
                  else { uint16_t ro = R[reg >> 1]; R[reg >> 1] = c2;
                         if (reg == 0x094) bwe = arek_bpl_restop(L, bws, bwe, h + 4, ro & 0xfc, c2 & 0xfc, R[0x100 >> 1], (int)H);   /* 1.9.1 */
                         if (reg == 0x100 && bws >= 0 && h + 4 < bwe) arek_bpl_mark(L, bws, bwe, h + 4 > bws ? h + 4 : bws, c2); }   /* 1.5.3: vAmiga pokeBPLCON0 + 4 */
                  if (reg < 0x200) { b->copr[reg >> 1] = R[reg >> 1]; b->copw[reg >> 1] = 1; } }
                break;
            case 3:   /* WAIT_OR_SKIP: druhe slovo */
                if (!freeb) { cnext = v * H + h + 1; break; }
                L[h] = 24; arek_bus_at(b, v * H + h, cp); c2 = arek_bus_cop_rd(b, cp, v * H + h, 1); cp += 2; cst = (c2 & 1) ? 7 : 4; cnext = v * H + h + 2; break;
            case 10:  /* COP_JMP1: the bus is allocated (when it is free), not needed; from $E0 the next step comes a clock later */
                if (freeb) { L[h] = 24; arek_bus_at(b, v * H + h, AREK_BUS_AT_NONE); }
                cst = 11; cnext = v * H + h + (h == 0xe0 ? 1 : 2); break;
            case 11:  /* COP_JMP2: a free cycle, then the list's address */
                if (!freeb) { cnext = v * H + h + 1; break; }
                cp = (cjmp == 0x088 ? ((uint32_t)R[0x080 >> 1] << 16 | R[0x082 >> 1]) : ((uint32_t)R[0x084 >> 1] << 16 | R[0x086 >> 1])) & b->chipmask;
                cst = 1; cnext = v * H + h + 2; break;
            case 4: if (!freeb) { cnext = v * H + h + 1; break; } cst = 5; cnext = v * H + h + 2; break;
            case 7: if (!freeb) { cnext = v * H + h + 1; break; } cst = 8; cnext = v * H + h + 2; break;
            case 8: if (!freeb) { cnext = v * H + h + 1; break; } cst = 1; cnext = v * H + h + 2; break;   /* SKIP: bez preskoceni (hra ho v levelu nepouziva) */
            case 5:   /* WAIT2: najdi takt, kdy komparator projde (h + 2 v masce); 0xFFFF/FFFE = konec */
                if (!freeb) { cnext = v * H + h + 1; break; }
                { cwait = ((c1 >> 8) << 8) | (c1 & 0xfe); cmask = 0x8000 | ((c2 & 0x7f00)) | (c2 & 0xfe);
                  int found = -1;
                  for (uint32_t t = v * H + h; t < NL * H && found < 0; t++) {
                      uint32_t vv = t / H, hh = t % H, vb = vv & 0xff;
                      uint32_t vm = (cmask >> 8) & 0xff, vp = (cwait >> 8) & 0xff;
                      if ((vb & vm) < (vp & vm)) { t = vv * H + H - 1; continue; }   /* radek nevyhovuje: dalsi radek */
                      if ((vb & vm) > (vp & vm)) { found = (int)t; break; }
                      uint32_t hc = hh < 0xe0 ? hh + 2 : hh - 0xe0;
                      if ((hc & cmask & 0xff) >= (cwait & 0xff & cmask)) found = (int)t;
                  }
                  if (found < 0) { cst = 0; break; }
                  if (found == (int)(v * H + h)) { cst = 1; cnext = found + 2; } else { cst = 6; cnext = found; } }
                break;
            case 6:   /* WAKEUP: volna sbernice a sudy takt, pak FETCH */
                if (!freeb || (h & 1)) { cnext = v * H + h + 1; break; }
                cst = 1; cnext = v * H + h + 2; break;   /* vAmiga: COP_WAKEUP -> schedule(COP_FETCH), +2 */
            }
        }
    }
    for (int n = 0; n < 8; n++) b->spr_ve_end[n] = S[n].st ? S[n].ve : b->spr_ve0[n];   /* 1.0.73: for the next frame's line 0 (AREK_SPR_VBL) */
    b->vflop_end = vflop;                                    /* 1.5.2 */
}
/* ---- blitter po taktech (mikroprogramy SlowBlitter vAmigy, Blitter/SlowBlitter.cpp: 16 kombinaci kanalu, bez rezimu car a fill) ---- */
#define B_BUS 1
#define B_IDLE 2
#define B_WD 4
#define B_REP 8
#define B_DONE 16
static const uint8_t BPROG[16][6] = {
    { B_IDLE, B_IDLE | B_REP, 0, B_DONE, B_DONE, B_DONE },
    { B_IDLE, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE, B_DONE },
    { B_IDLE, B_BUS | B_REP, 0, B_DONE, B_DONE, B_DONE },
    { B_IDLE, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE },
    { B_IDLE, B_BUS, B_IDLE | B_REP, 0, B_DONE, B_DONE },
    { B_IDLE, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE },
    { B_IDLE, B_BUS, B_BUS | B_REP, 0, B_DONE, B_DONE },
    { B_IDLE, B_BUS, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE },
    { B_BUS, B_IDLE | B_REP, 0, B_DONE, B_DONE, B_DONE },
    { B_BUS, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE, B_DONE },
    { B_BUS, B_BUS | B_REP, 0, B_DONE, B_DONE, B_DONE },
    { B_BUS, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE },
    { B_BUS, B_BUS, B_IDLE | B_REP, 0, B_DONE, B_DONE },
    { B_BUS, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE, B_DONE },
    { B_BUS, B_BUS, B_BUS | B_REP, 0, B_DONE, B_DONE },
    { B_BUS, B_BUS, B_BUS, B_WD | B_REP, 0, B_WD | B_DONE },
};
/* stav blitru (ArekBus.bl): busy = BBUSY (maze se pri poslednim REPEAT, pred zapisem D), phase 1 STRT1, 2 STRT2, 3 bezi;
 * bls: procesor ceka 2 takty -> blitter bez BLTPRI ustoupi */
void arek_bus_blt_advance(ArekBus *b, uint32_t t) {     /* udalosti blitru v taktech bl.bt..t (vcetne) */
    const uint32_t cap = (uint32_t)(b->maxlines * b->hpos); uint16_t *CREG = b->regs;
    if (b->bl.on) arek_bus_fresh(b, t);                 /* 1.13.3: the blitter looks at the map up to t */
    while (b->bl.on && b->bl.bt <= t) {
        uint32_t c = b->bl.bt++; uint8_t o = c < cap ? b->own[c] : 0; int fr = (o == 0) && !(b->bls && !(CREG[0x096 >> 1] & 0x400));
        if (!(CREG[0x096 >> 1] & 0x200) || !(CREG[0x096 >> 1] & 0x40)) fr = 0;
        if (b->bl.phase == 1) { if (fr) b->bl.phase = 2; continue; }
        if (b->bl.phase == 2) { if (fr) b->bl.phase = 3; continue; }
        uint8_t in = b->bl.prog[b->bl.pc]; int bus = 0, idle = 0;
        /* 1.11.2 (SOTB3 KIT-GAP G4): vAmiga's SlowBlitter asks for the BLIT interrupt when its last instruction is first
         * tried, before the bus it may still wait for (Blitter::exec: BLTDONE -> scheduleIrqRel(BLIT, 1 cycle), once) */
        if ((in & B_DONE) && !b->bl.birq) { b->bl.birq = 1; if (b->blit_irq) b->blit_irq(b, c); }
        if (in & B_WD) { bus = !b->bl.lockD; idle = b->bl.lockD; } else { bus = in & B_BUS; idle = in & B_IDLE; }
        if ((bus || idle) && !fr) continue;
        if (bus && c < cap) b->own[c] = 25;
        b->bl.pc++;
        /* 1.10.0: a D word reaches memory here - the word held since the round before (vAmiga SlowBlitter: WRITE_D writes
         * dhold, the first round's is locked, the last word goes out in the step that ends the blit) */
        if (b->blit_wr && ((in & B_WD) ? bus : 0)) b->blit_wr(b, c, 0);
        if (in & B_REP) { b->bl.lockD = 0; if (--b->bl.left) b->bl.pc = 0; else b->bl.busy = 0; }
        if (in & B_DONE) { b->bl.on = 0; if (b->blit_wr) b->blit_wr(b, c, 1); break; }
    }
}
void arek_bus_blt_start(ArekBus *b, uint32_t t0, uint16_t con0, uint32_t words) {   /* t0 = takt zapisu BLTSIZE; registr plati o takt pozdeji */
    b->bl.on = 1; b->bl.busy = 1; b->bl.phase = 1; b->bl.pc = 0; b->bl.lockD = 1; b->bl.birq = 0; b->bl.left = words; b->bl.prog = BPROG[(con0 >> 8) & 15]; b->bl.bt = t0 + 2;
}

/* 1.0.52 (SWIV KIT-GAPS 9): see arek_bus.h */
int arek_bus_cpu_reg(ArekBus *b, uint32_t off, uint16_t v, uint32_t now) { return arek_bus_cpu_reg_at(b, off, v, now, now); }
int arek_bus_ram_write(ArekBus *b, uint32_t a, uint32_t now, uint16_t old) {
    a &= ~1u;
    if (!b->journal_on || a < b->cop_lo || a >= b->cop_hi) return 0;
    int h = arek_ah_find(b->cf_addr, a);
    if (h < 0 || !b->cf_addr[h]) return 0;                         /* not a word the Copper fetched (or one whose value the map does not read) */
    if (b->cwn < AREK_BUS_CW) { int c = arek_ah_find(b->cwh_addr, a);
        if (c >= 0) { int i = b->cwn++;
            b->cw_addr[i] = a; b->cw_slot[i] = now; b->cw_old[i] = old;
            if (!b->cwh_addr[c]) { b->cwh_addr[c] = a + 1; b->cwh_head[c] = -1; }
            b->cw_next[i] = b->cwh_head[c]; b->cwh_head[c] = i; } }
    if (b->cf_slot[h] <= now) return 0;                             /* not fetched again: the map stays */
    if (!b->lazy) return 1;                                         /* fetched again behind the write: the map from there on is another - the caller works it out (arek_bus_remap) */
    /* 1.13.3: the map is another from the word's NEXT fetch on - its first of the frame when that is still to come (a list
     * rewritten in the lines before the Copper reaches it: the title of Shadow of the Beast III, 349 words a frame
     * written in lines 4 - 39 and fetched from line 66 on - one map instead of 349); a word fetched before and again
     * (a list run in a loop): from the next slot, as until now */
    { uint32_t d = b->cf_first[h] > now ? b->cf_first[h] : now + 1;
      if (d < b->dirty) b->dirty = d;
      b->deferred++; }
    return 0;
}
void arek_bus_settle(ArekBus *b) {               /* the map kept back: slots before `dirty` are as they were worked out, the rest again */
    if (b->dirty == AREK_BUS_CLEAN) return;
    uint32_t d = b->dirty; b->dirty = AREK_BUS_CLEAN;
    arek_bus_remap(b, d ? d - 1 : 0);
}
int arek_bus_remap(ArekBus *b, uint32_t now) {   /* the frame worked out again; what has been (slots up to now) stays */
    static uint8_t old[512 * 256];
    size_t n = (size_t)b->maxlines * (size_t)b->hpos; if (n > sizeof old || !b->journal_on) return 0;
    memcpy(old, b->own, n);
    b->dirty = AREK_BUS_CLEAN;
    b->remap = 1; arek_bus_frame_map(b); b->remap = 0; b->remaps++;
    for (size_t k = 0; k < n; k++) {
        uint8_t o = old[k];
        if (k <= now) b->own[k] = o;
        else if (!b->own[k] && (o == AREK_BUS_CPU || (o >= AREK_BUS_AUDIO && o < AREK_BUS_BITPLANE) || o == AREK_BUS_BLITTER || o == 3)) b->own[k] = o;
    }
    return 1;
}
/* 1.5.2 (ABTA KIT-GAP G7): `at` = the slot from which the write takes effect (vAmiga recordRegisterChange: the write's
 * slot + its delay), `now` = the slot behind which the map has been (kept as it was) */
int arek_bus_cpu_reg_at(ArekBus *b, uint32_t off, uint16_t v, uint32_t now, uint32_t at) {
    static uint8_t old[512 * 256];                                 /* the host's map: 400 lines of 227 */
    off &= 0x1fe;
    if (!b->journal_on) return 0;
    if (!(off == 0x096 ? (v & 0x03a0) : (off == 0x088 || off == 0x08a || off == 0x08e || off == 0x090 || off == 0x092 || off == 0x094 || off == 0x100 ||
                                          (off >= 0x080 && off <= 0x086)))) return 0;
    { uint32_t cap = (uint32_t)(b->lines * b->hpos);
      if (at >= cap) {                                             /* 1.0.63: behind the frame's end - the next frame's */
          if (b->ln >= 8) return 0;
          b->lt[b->ln] = at - cap; b->lreg[b->ln] = (uint16_t)off; b->lval[b->ln] = v;
          b->lold[b->ln] = b->wold_reg == off ? b->wold : b->regs[off >> 1]; b->ln++;
          return 1;                                                /* the caller maps the next frame's first lines again */
      } }
    if (b->jn >= 32) return 0;
    b->jt[b->jn] = at; b->jreg[b->jn] = (uint16_t)off; b->jval[b->jn] = v; b->jn++;
    if (off >= 0x080 && off <= 0x086) return 0;                    /* COPxLC: only a later COPJMP (or the next frame) uses it */
    size_t n = (size_t)b->maxlines * (size_t)b->hpos; if (n > sizeof old) return 0;
    memcpy(old, b->own, n);
    double ci = b->cop_int; int cn = b->cop_irq_n;
    b->dirty = AREK_BUS_CLEAN;                                     /* 1.13.3: this map takes the words kept back with it */
    b->remap = 1; arek_bus_frame_map(b); b->remap = 0; b->remaps++;
    (void)ci; (void)cn;
    for (size_t k = 0; k < n; k++) {
        uint8_t o = old[k];
        if (k <= now) b->own[k] = o;                               /* what has been stays */
        else if (!b->own[k] && (o == AREK_BUS_CPU || (o >= AREK_BUS_AUDIO && o < AREK_BUS_BITPLANE) || o == AREK_BUS_BLITTER || o == 3)) b->own[k] = o;   /* 3: a disk word (arek_host_floppy.h) */
    }
    return 1;
}
