"""1.0.77: the scene recorder of the host (arek_scene.h) on a synthetic game - two ring buffers of 4 planes scrolled by the
Copper, a background ring the game restores from with copy blits, objects drawn with cookie-cut blits by one routine (the
hint), one of them in two parts, one with a shadow (a silhouette blit without B), one across the left edge (the previous
row's margin), pictures cut by the ring's end, and a score line in a fifth plane on the first lines. The display model
of the kit draws every frame; the record must explain the shown picture to the pixel (the clean playfield, the objects in
their order, the score line - nothing left for wb-scene's over), keep the camera's row continuous and place every object
where it was drawn, with its logical position from the hint. No game data."""
import json
import subprocess

import pytest

from arek import bus
from arek.host import __file__ as HOST_INIT
import os

HOST = os.path.dirname(HOST_INIT)

HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define MEMSZ 0x80000u
static uint8_t MEM[MEMSZ];
static uint16_t CREG[0x100];
typedef struct { uint32_t d[8], a[8]; } M68;
static uint32_t rd16_raw(uint32_t a) { return (uint32_t)((MEM[a & (MEMSZ - 1)] << 8) | MEM[(a + 1) & (MEMSZ - 1)]); }
static double h_now(void) { return 1000.0; }
static void (*h_pc_cb)(M68 *m, uint32_t pc) = 0;
static void (*h_wr_cb)(uint32_t off, uint32_t v) = 0;
#define H_IN_IRQ 0
#include "arek_display.h"
#ifdef DEFER                    /* the host's blitter since 1.10.0: a blit's D words are stored when the blitter writes them (arek_host.h) */
#define H_BLQ_MAX 65536
static uint32_t H_BLQ_A[H_BLQ_MAX]; static uint16_t H_BLQ_V[H_BLQ_MAX], H_BLQ_O[H_BLQ_MAX]; static int H_BLQ_N = 0, H_BLQ_I = 0;
#endif
#include "arek_scene.h"

#define RR 130                 /* ring rows */
#define RB 44                  /* bytes a row: 40 shown + 4 margin */
/* TORUS (1.13.0): the camera scrolls sideways too - a row's end is the next row's start, so the ring starts 2 bytes on for
   every 16 pixels (and the planes have SLACK rows more); the fine scroll is BPLCON1. HINT: the ring's rows and the buffers'
   starts in ArsConf, the game's camera word in cam_x. PICTURE: a full-screen picture at the hinted buffer's address. */
#ifdef TORUS
#define SLACK 2
#else
#define SLACK 0
#endif
#define PLSZ ((RR + SLACK) * RB)
#define CAMW 0x7e000u
#define WH 96                  /* window lines: DIW $2C-$8C (a stop under $80 would be line 256 and more) */
#define BUF0 0x10000u
#define BUF1 0x20000u
#define CLN 0x30000u
#define HUDM 0x3f000u
#define IMG 0x40000u
#define NODES 0x60000u
#define COP0 0x70000u
#define COP1 0x71000u
#define OBJPC 0x1234u
#define SP 0x7f000u
#ifndef NFRAMES
#define NFRAMES 120
#endif
static void w16(uint32_t a, uint16_t v) { MEM[a] = (uint8_t)(v >> 8); MEM[a + 1] = (uint8_t)v; }
static uint16_t r16(uint32_t a) { return (uint16_t)((MEM[a] << 8) | MEM[a + 1]); }
static M68 CPU;
static void wr(uint32_t off, uint16_t v) { if (h_wr_cb) h_wr_cb(off, v); CREG[off >> 1] = v; }
#ifdef DEFER
static void blq_flush(void) { while (H_BLQ_I < H_BLQ_N) { MEM[H_BLQ_A[H_BLQ_I]] = (uint8_t)(H_BLQ_V[H_BLQ_I] >> 8); MEM[H_BLQ_A[H_BLQ_I] + 1] = (uint8_t)H_BLQ_V[H_BLQ_I]; H_BLQ_I++; } H_BLQ_N = H_BLQ_I = 0; }
#else
static void blq_flush(void) { }
#endif
static void blit(uint16_t size) {        /* the runtime: the hook first, then the blit (area mode, ascending) */
    blq_flush();                         /* (the host: what the blit before has left, before the hooks) */
    if (h_wr_cb) h_wr_cb(0x058, size);
    uint16_t c0 = CREG[0x40 >> 1], c1 = CREG[0x42 >> 1], fwm = CREG[0x44 >> 1], lwm = CREG[0x46 >> 1]; uint8_t mt = (uint8_t)c0;
    int h = size >> 6, w = size & 63, ash = c0 >> 12, bsh = c1 >> 12, ua = (c0 >> 11) & 1, ub = (c0 >> 10) & 1, uc = (c0 >> 9) & 1;
    uint32_t pa = ((uint32_t)CREG[0x50 >> 1] << 16) | CREG[0x52 >> 1], pb = ((uint32_t)CREG[0x4c >> 1] << 16) | CREG[0x4e >> 1],
             pc = ((uint32_t)CREG[0x48 >> 1] << 16) | CREG[0x4a >> 1], pd = ((uint32_t)CREG[0x54 >> 1] << 16) | CREG[0x56 >> 1];
    int16_t ma = (int16_t)CREG[0x64 >> 1], mb = (int16_t)CREG[0x62 >> 1], mc = (int16_t)CREG[0x60 >> 1], md = (int16_t)CREG[0x66 >> 1];
    uint16_t ao = 0, bo = 0;
    for (int y = 0; y < h; y++) { for (int i = 0; i < w; i++) {
            uint16_t a = ua ? r16(pa) : CREG[0x74 >> 1], b = ub ? r16(pb) : CREG[0x72 >> 1], c = uc ? r16(pc) : CREG[0x70 >> 1];
            if (i == 0) a &= fwm; if (i == w - 1) a &= lwm;
            uint16_t as = (uint16_t)(((uint32_t)ao << 16 | a) >> ash), bs = (uint16_t)(((uint32_t)bo << 16 | b) >> bsh); ao = a; bo = b;
            uint16_t d = 0; for (int k = 0; k < 8; k++) if (mt & (1 << k)) d |= (uint16_t)(((k & 4) ? as : ~as) & ((k & 2) ? bs : ~bs) & ((k & 1) ? c : ~c));
#ifdef DEFER
            H_BLQ_A[H_BLQ_N] = pd; H_BLQ_O[H_BLQ_N] = r16(pd); H_BLQ_V[H_BLQ_N] = d; H_BLQ_N++;
#endif
            w16(pd, d); if (ua) pa += 2; if (ub) pb += 2; if (uc) pc += 2; pd += 2; }
        if (ua) pa += ma; if (ub) pb += mb; if (uc) pc += mc; pd += md; }
#ifdef DEFER                    /* the words that were there go back; the blitter has written a third of its words by the next instruction */
    for (int i = H_BLQ_N - 1; i >= 0; i--) w16(H_BLQ_A[i], H_BLQ_O[i]);
    for (H_BLQ_I = 0; H_BLQ_I < H_BLQ_N / 3; H_BLQ_I++) w16(H_BLQ_A[H_BLQ_I], H_BLQ_V[H_BLQ_I]);
#endif
}
static void setp(int off, uint32_t a) { wr(off, (uint16_t)(a >> 16)); wr(off + 2, (uint16_t)a); }
/* a picture: w words, h rows, 4 planes one after another, then the mask */
typedef struct { int w, h; uint32_t at; } Img;
static Img mkimg(uint32_t at, int w, int h, int seed) {
    Img im = { w, h, at };
    for (int y = 0; y < h; y++) for (int i = 0; i < w; i++) {
        uint16_t m = 0; for (int b = 0; b < 16; b++) { int x = i * 16 + b, cx = w * 8, cy = h / 2; if ((x - cx) * (x - cx) * h * h / (w * w * 64) + (y - cy) * (y - cy) * 4 < h * h) m |= (uint16_t)(0x8000 >> b); }
        w16(at + (uint32_t)(4 * w * h + y * w + i) * 2, m);
        for (int p = 0; p < 4; p++) w16(at + (uint32_t)(p * w * h + y * w + i) * 2, (uint16_t)(m & (uint16_t)(0x9e37u * (uint32_t)(y + 3 * i + 7 * p + seed))));
    }
    return im;
}
static int CURXW = 0;                              /* the camera's word column: where the ring starts now */
static uint32_t rowaddr(uint32_t buf, int p, int row) { return buf + (uint32_t)p * PLSZ + (uint32_t)(((row % RR) + RR) % RR) * RB + 2u * (uint32_t)CURXW; }
typedef struct { int sx, sy, w, h, top, xw; } Rect;
static Rect DRAWN[2][64]; static int NDRAWN[2];
/* rows y0..y0+n-1 of the picture at screen (sx, sy) of a buffer whose top row is top: one blit per plane and piece of the ring */
static void draw(uint32_t buf, int top, Img im, int sx, int sy, int shadow) {
    int sh = sx & 15, col = (sx >> 4) * 2;   /* sx may be negative: the previous row's margin */
    for (int r0 = 0; r0 < im.h;) {
        int row = ((top + sy + r0) % RR + RR) % RR, n = im.h - r0; if (row + n > RR) n = RR - row;   /* the ring's end cuts the picture */
        for (int p = 0; p < 4; p++) {
            uint32_t d = rowaddr(buf, p, row) + (uint32_t)col;
            setp(0x50, im.at + (uint32_t)(4 * im.w * im.h + r0 * im.w) * 2); setp(0x4c, im.at + (uint32_t)(p * im.w * im.h + r0 * im.w) * 2);
            setp(0x48, d); setp(0x54, d);
            wr(0x40, (uint16_t)(sh << 12 | (shadow ? 0x0b0a : 0x0fca))); wr(0x42, (uint16_t)(sh << 12));
            wr(0x44, 0xffff); wr(0x46, 0x0000); wr(0x64, (uint16_t)-2); wr(0x62, (uint16_t)-2); wr(0x60, (uint16_t)(RB - 2 * (im.w + 1))); wr(0x66, (uint16_t)(RB - 2 * (im.w + 1)));
            blit((uint16_t)(n << 6 | (im.w + 1)));
        }
        r0 += n;
    }
}
static void restore(uint32_t buf, Rect r) {   /* copy the background back, whole words, piece by piece, where the picture went */
    int top = r.top, col = (r.sx >> 4) * 2, w = r.w + 1, keep = CURXW; CURXW = r.xw;
    for (int r0 = 0; r0 < r.h;) {
        int row = ((top + r.sy + r0) % RR + RR) % RR, n = r.h - r0; if (row + n > RR) n = RR - row;
        for (int p = 0; p < 4; p++) {
            setp(0x50, rowaddr(CLN, p, row) + (uint32_t)col); setp(0x54, rowaddr(buf, p, row) + (uint32_t)col);
            wr(0x40, 0x09f0); wr(0x42, 0); wr(0x44, 0xffff); wr(0x46, 0xffff); wr(0x64, (uint16_t)(RB - 2 * w)); wr(0x66, (uint16_t)(RB - 2 * w));
            blit((uint16_t)(n << 6 | w));
        }
        r0 += n;
    }
    CURXW = keep;
}
static void copper(uint32_t at, uint32_t buf, int top, int fine) {
    uint32_t c = at; int wrapy = RR - top;   /* the window line where the ring starts again */
#define MOVE(r, v) do { w16(c, (uint16_t)(r)); w16(c + 2, (uint16_t)(v)); c += 4; } while (0)
#ifdef PICTURE
    for (int p = 0; p < 4; p++) { uint32_t a = buf + (uint32_t)p * 40 * WH; MOVE(0xe0 + 4 * p, a >> 16); MOVE(0xe2 + 4 * p, a); }
    MOVE(0x100, 0x4200); MOVE(0x108, 0); MOVE(0x10a, 0); (void)top; (void)fine; (void)wrapy;
#else
    for (int p = 0; p < 4; p++) { uint32_t a = rowaddr(buf, p, top); MOVE(0xe0 + 4 * p, a >> 16); MOVE(0xe2 + 4 * p, a); }
    MOVE(0x102, fine * 0x11);
    MOVE(0xf0, HUDM >> 16); MOVE(0xf2, HUDM); MOVE(0x100, 0x5200);
    w16(c, (uint16_t)((0x2c + 4) << 8 | 0x07)); w16(c + 2, 0xfffe); c += 4; MOVE(0x100, 0x4200);
    if (wrapy > 4 && wrapy < WH) { w16(c, (uint16_t)((0x2c + wrapy - 1) << 8 | 0xdf)); w16(c + 2, 0xfffe); c += 4;
        for (int p = 0; p < 4; p++) { uint32_t a = rowaddr(buf, p, 0); MOVE(0xe0 + 4 * p, a >> 16); MOVE(0xe2 + 4 * p, a); } }
#endif
    w16(c, 0xffff); w16(c + 2, 0xfffe);
}
int main(void) {
    for (int p = 0; p < 4; p++) for (int row = 0; row < RR + SLACK; row++) for (int b = 0; b < RB; b += 2) {   /* the background: a word for every address */
        uint16_t v = (uint16_t)(((row * 7 + b * 3) >> p) & 1 ? 0xf0f0 >> (row & 3) : 0x0ff0 << (b & 2)); uint32_t o = (uint32_t)p * PLSZ + (uint32_t)row * RB + (uint32_t)b;
        w16(CLN + o, v); w16(BUF0 + o, v); w16(BUF1 + o, v); }
    for (int y = 0; y < 4; y++) for (int b = 0; b < RB; b += 2) w16(HUDM + (uint32_t)(y * RB + b), (uint16_t)(b < 12 ? 0x7ffe : 0));
    for (int c = 0; c < 32; c++) ard_write((uint32_t)(0x180 + 2 * c), (uint16_t)(c * 0x111 + 0x13));
    ard_write(0x08e, 0x2c81); ard_write(0x090, (uint16_t)((0x2c + WH) << 8 | 0xc1)); ard_write(0x092, 0x38); ard_write(0x094, 0xd0);
    ard_write(0x102, 0); ard_write(0x104, 0x3f); ard_write(0x108, RB - 40); ard_write(0x10a, RB - 40); CREG[0x96 >> 1] = 0x0380;   /* 1.7.5: COPEN - the Copper stands without it */
    Img body = mkimg(IMG, 2, 12, 1), blade = mkimg(IMG + 0x400, 3, 5, 2), small = mkimg(IMG + 0x800, 1, 9, 3);
#ifdef HINT
    ArsConf cf = { OBJPC, 8, 12, 14, 10, 0, 0, CAMW, 0, RR, { BUF0, BUF1 } };
#else
    ArsConf cf = { OBJPC, 8, 12, 14, 10, 0, 0 };
#endif
    ars_conf(&cf); ars_on(1);
    int reasons[4] = { 0, 0, 0, 0 };
    int camy = 1000, bad_cam = 0, bad_camx = 0, bad_clean = 0, bad_compose = 0, bad_obj = 0, nobj = 0, valid = 0, prevcam = 0, prevcy = 0, camoff = 0, first_valid = -1, frames = 0, parts = 0, shadows = 0, left = 0, cut = 0, wraps = 0, nowraps = 0, cxmin = 1 << 30, cxmax = 0;
    for (int f = 0; f < NFRAMES; f++) {
        int pass = f / 2, buf = pass & 1; uint32_t B = buf ? BUF1 : BUF0;
#ifdef TORUS
        /* the camera: 20 passes with the ring's end outside the window (the top row 10-29 of 130, 96 shown), then down
           through the ring's end and round (5 rows a pass: this Copper list has no wrap in the score's 4 lines), and to
           the right all the time - more than a row's length (352 pixels) */
        int cy = 130 * 8 + (pass < 20 ? 10 + pass : 30 + 5 * (pass - 20)), cx = 40 + 7 * pass;
#ifdef COARSE
        cx = 48 + 16 * (pass / 3);
#endif
#ifdef NOX
        cx = 48;
#endif
#else
        int cy = camy - pass, cx = 0;
#endif
        int top = (cy % RR + RR) % RR, xw = (cx + 15) >> 4, fine = 16 * xw - cx;   /* the window's left edge: fine pixels left of word xw */
        static int EX[8][4];   /* expected per node: screen x, y of the picture's corner */
        CURXW = xw;
        if (cx < cxmin) cxmin = cx; if (cx > cxmax) cxmax = cx;
        if (!(f & 1)) {
            w16(CAMW, (uint16_t)cx);
#ifndef PICTURE
            for (int i = 0; i < NDRAWN[buf]; i++) restore(B, DRAWN[buf][i]);
            NDRAWN[buf] = 0;
            for (int i = 0; i < 5; i++) {
                uint32_t nd = NODES + (uint32_t)i * 32; int wx = cx + 30 + 60 * i + pass * (i - 2), wy = cy + 8 + ((i * 13 + pass * (i + 1)) % 50);
                if (i == 0) wx = cx - 9 + (pass % 7);                               /* across the left edge */
                if (i == 1) wy = cy + 86 + (pass % 12);                             /* through the window's bottom */
                if (i == 4) { wy = cy - 8 + (pass % 12); wx = cx + 200 + pass % 40; }    /* through its top (a game draws nothing into the right margin: there it is the next row's left edge) */
                w16(nd + 12, (uint16_t)wx); w16(nd + 14, (uint16_t)wy); w16(nd + 10, (uint16_t)(i == 2 ? (pass & 1) : 0));
                int sx = wx - cx - 3, sy = wy - cy - 2, bx = sx - fine;                 /* on the screen; in the buffer's row */
                CPU.a[0] = nd; CPU.a[7] = SP; ars_pc(&CPU, OBJPC); CPU.a[7] = SP - 8;   /* the routine and the calls inside it */
                if (i == 3) { draw(B, top, small, bx + 5, sy + 6, 1); DRAWN[buf][NDRAWN[buf]++] = (Rect){ bx + 5, sy + 6, 1, 9, top, xw }; }   /* its shadow first */
                draw(B, top, body, bx, sy, 0); DRAWN[buf][NDRAWN[buf]++] = (Rect){ bx, sy, 2, 12, top, xw };
                if (i == 2 && (pass & 1)) { draw(B, top, blade, bx - 8, sy - 4, 0); DRAWN[buf][NDRAWN[buf]++] = (Rect){ bx - 8, sy - 4, 3, 5, top, xw }; }   /* a second part every other pass */
                CPU.a[7] = SP + 4; ars_pc(&CPU, 0x2000);   /* returned */
                EX[i][0] = sx; EX[i][1] = sy; EX[i][2] = wx; EX[i][3] = wy;
            }
#endif
            copper(buf ? COP1 : COP0, B, top, fine);
            ard_write(0x080, (uint16_t)((buf ? COP1 : COP0) >> 16)); ard_write(0x082, (uint16_t)(buf ? COP1 : COP0));
        }
        blq_flush();
        ard_frame_start(); ard_until(ARD_LINES); ars_line(ARD_LINES);
        ars_record(f);
        ArsRec *R = &ARS_REC[f % ARS_NR];
        if (f < 4) continue;
        frames++;
        if (RR - top > 4 && RR - top < WH) wraps++; else nowraps++;
        if (!R->valid) { reasons[R->reason & 3]++; continue; }
        valid++;
        if (first_valid < 0) { first_valid = f; camoff = R->camx - cx; }
        if (valid > 1 && R->camy - prevcam != cy - prevcy) bad_cam++;
        if (R->camx - cx != camoff) bad_camx++;
        prevcam = R->camy; prevcy = cy;
        int W = R->w, H = R->h;
        for (int y = 4; y < H; y++) for (int x = (fine ? 16 : 0); x < W; x++) {   /* the clean playfield = the background ring at the camera (the first pixels of a line scrolled finely are the word before the row) */
            int row = (top + y) % RR, idx = 0, xb = x - fine;
            for (int p = 0; p < 4; p++) idx |= ((r16(rowaddr(CLN, p, row) + (uint32_t)(xb >> 4) * 2) >> (15 - (xb & 15))) & 1) << p;
            if (R->clean[y * W + x] != idx) bad_clean++; }
        static uint8_t comp[ARS_HMAX * ARS_WMAX]; memcpy(comp, R->clean, (size_t)(W * H));
        for (int i = 0; i < R->nobj; i++) { ArsObj *o = &R->obj[i]; nobj++;
            for (int y = 0; y < o->h; y++) for (int x = 0; x < o->w; x++) { int X = o->sx + x, Y = o->sy + y; uint8_t c = R->pix[o->pix + y * o->w + x];
                if (c != 255 && X >= 0 && X < W && Y >= 0 && Y < H) comp[Y * W + X] = c; }
            int nd = (int)((o->node - NODES) / 32); if (nd < 0 || nd > 4) { bad_obj++; continue; }
            if (o->x != EX[nd][2] || o->y != EX[nd][3]) bad_obj++;
            if (o->kind == 0) { int ex = EX[nd][0] - (nd == 2 && (pass & 1) ? 8 : 0), ey = EX[nd][1] - (nd == 2 && (pass & 1) ? 4 : 0);
                /* the corner of the drawn pixels: the masks' first set column / row */
                if (o->sx < ex || o->sx > ex + 16 || o->sy < ey || o->sy > ey + 4) bad_obj++;
                if (nd == 2 && (pass & 1)) parts++; if (nd == 0 && o->sx < 0) left++; if (o->sy < 0 || o->sy + o->h > H) cut++; }
            else shadows++;
        }
        for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { uint8_t c = R->hud[y * W + x]; if (c != 255) comp[y * W + x] = c; }
        for (int i = 0; i < W * H; i++) if (comp[i] != R->raw[i] && !(fine && i % W < 16)) bad_compose++;   /* (this list fetches no word early: a finely scrolled line's first pixels are not the row's) */
    }
    if (getenv("ARS_DUMP")) { FILE *df = fopen(getenv("ARS_DUMP"), "wb"); fwrite(&ARS_REC[(NFRAMES - 1) % ARS_NR], sizeof(ArsRec), 1, df); fclose(df); }
    printf("{\"layout\": [%d", ars_layout(0)); for (int i = 1; i < 14; i++) printf(", %d", ars_layout(i)); printf("], ");
    printf("\"frames\": %d, \"valid\": %d, \"bad_cam\": %d, \"bad_clean\": %d, \"bad_compose\": %d, \"bad_obj\": %d, \"objects\": %d, \"parts\": %d, \"shadows\": %d, \"left\": %d, \"cut\": %d, \"rings\": %d, \"reasons\": [%d, %d, %d], ",
           frames, valid, bad_cam, bad_clean, bad_compose, bad_obj, nobj, parts, shadows, left, cut, ARS_NRING, reasons[0], reasons[1], reasons[2]);
    printf("\"bad_camx\": %d, \"first_valid\": %d, \"wraps\": %d, \"nowraps\": %d, \"cx\": [%d, %d]}\n", bad_camx, first_valid, wraps, nowraps, cxmin, cxmax);
    return 0;
}
'''


def run_harness(tmp_path, *defs):
    cc = bus.compiler()
    if not cc:
        pytest.skip('no C compiler')
    (tmp_path / 'h.c').write_text(HARNESS)
    exe = tmp_path / 'h'
    r = subprocess.run([cc, '-O1', '-w', '-I', HOST, str(tmp_path / 'h.c'), '-o', str(exe), '-lm'] + ['-D' + d for d in defs], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120, env=dict(os.environ, ARS_DUMP=str(tmp_path / 'rec.bin')))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_ring_that_moves_sideways_with_the_hint_is_recorded_from_the_first_frame(tmp_path):
    """1.13.0 (Alien Breed Tower Assault, KIT-GAP G23): the game scrolls in eight directions through a ring of 304 rows of
    which the window shows 237 - the Copper's wrap is in the window only when the top row is in the ring's last 237, so
    whole levels were played without a record (the ring was learnt from a wrap seen); and a row's end is the next row's
    start, so the ring starts 2 bytes on for every 16 pixels the camera moves right. With the ring's rows and the
    buffers' starts in ArsConf (and the game's camera word) every frame has its record - here 66 frames without a wrap
    in the window, the camera 553 pixels to the right (a row is 352) with a fine scroll, down through the ring's end."""
    res = run_harness(tmp_path, 'TORUS', 'HINT', 'NFRAMES=160')
    print(res)
    assert res['valid'] == res['frames'] == 156 and res['first_valid'] == 4 and res['rings'] == 2
    assert res['nowraps'] == 66 and res['wraps'] == 90 and res['cx'] == [40, 593]
    assert res['bad_cam'] == 0 and res['bad_camx'] == 0                        # the camera to the pixel, both ways
    assert res['bad_clean'] == 0 and res['bad_obj'] == 0 and res['bad_compose'] == 0
    assert res['parts'] > 0 and res['shadows'] > 0 and res['left'] > 0 and res['cut'] > 0


def test_without_the_hint_the_record_begins_at_the_first_wrap_and_follows_the_ring_sideways(tmp_path):
    """No hint: nothing says where the ring ends until a frame shows it (reason 1 - 38 frames here). From then on the
    ring's start is followed from frame to frame (the top line moves by whole rows and a few columns), the second
    buffer's columns are counted from the first's (a word on or back when the fine scroll jumped between the two
    frames): the camera's x is one line over both buffers, also after more than a row's length (until 1.12.0 the start
    stayed where the first wrap showed it: x came back by a row's width and y went a row off)."""
    res = run_harness(tmp_path, 'TORUS', 'NFRAMES=160')
    print(res)
    assert res['frames'] == 156 and res['valid'] == 118 and res['first_valid'] == 42 and res['reasons'] == [0, 38, 0] and res['rings'] == 2
    assert res['bad_cam'] == 0 and res['bad_camx'] == 0
    assert res['bad_clean'] == 0 and res['bad_obj'] == 0 and res['bad_compose'] == 0


def test_a_full_screen_picture_in_a_hinted_buffers_memory_is_no_playfield(tmp_path):
    """The game shows another screen from the buffer's memory (Tower Assault's screen between two parts of a level: 256
    lines, the planes 10 240 bytes apart): planes nearer to each other than the hinted ring is long are not the ring."""
    res = run_harness(tmp_path, 'PICTURE', 'HINT', 'NFRAMES=24')
    assert res['frames'] == 20 and res['valid'] == 0 and res['reasons'] == [0, 20, 0] and res['rings'] == 0


def test_the_hint_changes_nothing_where_every_frame_shows_the_wrap(tmp_path):
    a, b = run_harness(tmp_path, 'HINT'), run_harness(tmp_path)
    assert a == b and a['valid'] == a['frames']


def test_a_blit_whose_words_are_still_to_come_is_recorded_as_it_will_be(tmp_path):
    """1.13.0: since 1.10.0 the host stores a blit's D words when the blitter writes them. The recorder took an object's
    words from memory when its routine returned - the last blit's were not there yet (Tower Assault, whose routine does
    not wait behind its last blit: 2.5 million pixels of 1499 frames not explained, 45 thousand with the words taken
    from the host's queue). The same game with a blitter that has written a third of a blit's words by the next
    instruction: the record is the one of a blitter that writes at once."""
    a, b = run_harness(tmp_path, 'DEFER'), run_harness(tmp_path)
    assert a == b and a['valid'] == a['frames'] and a['bad_compose'] == 0 and a['bad_obj'] == 0
    old = run_harness(tmp_path, 'DEFER', 'ARS_LEFT(k,w)=ars_mem(w)')          # the words from memory, as until 1.12.0
    assert old['bad_compose'] > 10000 and old['valid'] == old['frames']


def test_the_scene_recorder_explains_a_synthetic_game(tmp_path):
    res = run_harness(tmp_path)
    print(res)
    assert res['valid'] == res['frames'] and res['rings'] == 2
    assert res['bad_cam'] == 0 and res['bad_clean'] == 0 and res['bad_obj'] == 0
    assert res['bad_compose'] == 0
    assert res['parts'] > 0 and res['shadows'] > 0 and res['left'] > 0 and res['cut'] > 0


NODE_CHECK = r"""
const fs = require('fs'), R = require(process.argv[2]), L = JSON.parse(process.argv[4]), rec = fs.readFileSync(process.argv[3]);
const n = 119, heap = new Uint8Array(L[0] * L[9]); heap.set(rec, (n % L[9]) * L[0]);
const M = { HEAPU8: heap, _ars_rec: () => 0, _ars_layout: (i) => L[i] };
const r = R.reader(M).rec(n), st = {}, sc = R.toScene(r, st, null, { runOf: (img) => img & 0xff });
const W = r.w, H = r.h, comp = sc.window.idx.slice();
let over = 0; for (const v of sc.window.over) if (v !== 255) over++;
let place = 0, hud = 0, objs = 0;
for (const o of sc.objects) {
  if (o.node === undefined) { hud += o.screen ? 1 : 0; }
  else { objs++; const ro = r.objs.find((q) => q.node === o.node && q.kind === o.kind); if (!ro || o.x + o.ox !== r.camx + ro.sx || o.y + o.oy !== r.camy + ro.sy) place++; }
  const sx = o.x + o.ox - r.camx, sy = o.y + o.oy - r.camy;
  for (let y = 0; y < o.h; y++) for (let x = 0; x < o.w; x++) { const c = o.idx[y * o.w + x], X = sx + x, Y = sy + y; if (c !== 255 && X >= 0 && X < W && Y >= 0 && Y < H) comp[Y * W + X] = c; }
}
let diff = 0; for (let i = 0; i < W * H; i++) if (comp[i] !== r.raw[i]) diff++;
const groups = new Set(sc.objects.filter((o) => o.node !== undefined).map((o) => o.group)).size;
console.log(JSON.stringify({ valid: r.valid, w: W, h: H, objs, hud, over, place, diff, groups, pal: sc.window.pal.length, runs: sc.objects.filter((o) => o.run !== undefined).length }));
"""


def test_the_web_side_turns_a_record_into_wb_scenes(tmp_path):
    """wb-scenerec.js reads the record from the engine's memory (here: the harness's last record in a heap of its own) and
    gives wb-scene's record: the clean window with its palettes, every object at its logical position with the drawing's
    offset (x + ox = the camera + its place on the screen), a group per object and kind, the score line as one object fixed
    on the screen - and the composition of all that equals the picture as shown, so `over` stays empty."""
    from arek import web
    import shutil
    if not shutil.which('node'):
        pytest.skip('no node')
    res = run_harness(tmp_path)
    (tmp_path / 'check.js').write_text(NODE_CHECK)
    out = subprocess.run(['node', str(tmp_path / 'check.js'), os.path.join(os.path.dirname(web.__file__), 'wb-scenerec.js'), str(tmp_path / 'rec.bin'), json.dumps(res['layout'])],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    v = json.loads(out.stdout)
    print(v)
    assert v['valid'] == 1 and v['w'] == 320 and v['h'] == 96 and v['pal'] == 96 * 32 * 4
    assert v['objs'] >= 5 and v['hud'] == 1 and v['place'] == 0 and v['over'] == 0 and v['diff'] == 0
    assert v['groups'] == v['objs'] and v['runs'] == v['objs']
    assert 'wb-scenerec.js' in web.FILES


NODE_ATTACHED = r"""
const R = require(process.argv[2]);
const W = 8, H = 4, blank = () => new Uint8Array(W * H).fill(255);
const sl = (y, k, hs, att, da, db) => ({ y, k, hs, att, da, db });
const r = { w: W, h: H, camx: 0, camy: 0, h0: 100, v0: 50, pal: new Uint16Array(H * 32), clean: blank(), raw: blank(), hud: blank(), pix: new Uint8Array(0), objs: [], nx: [],
  sl: [sl(50, 0, 110, 0, 0x8000, 0x0000), sl(50, 1, 110, 1, 0x8000, 0x8000),          // the agent's example: 0:(1,0) 1:(1,1) -> 16 + 13
       sl(51, 0, 110, 0, 0x4000, 0xc000), sl(51, 1, 110, 1, 0x2000, 0x0000),          // the next line of the pair: 2, 3 and the odd one alone 4
       sl(50, 2, 130, 0, 0xc000, 0x4000), sl(50, 3, 130, 0, 0x8000, 0x8000),          // sprites 2 and 3 not attached: two sprites of two bits
       sl(52, 5, 140, 1, 0xffff, 0xffff),                                              // an attached odd sprite without its even one: not drawn
       sl(60, 6, 150, 0, 0x8000, 0), sl(61, 6, 150, 0, 0x4000, 0), sl(63, 6, 150, 0, 0x2000, 0),   // one figure: a line without data inside it
       sl(80, 6, 150, 0, 0x1000, 0), sl(80, 6, 166, 0, 0x0800, 0)] };                              // far below: another use of the channel, and a copy beside it
const sc = R.toScene(r, {}, null, {});
console.log(JSON.stringify({ v: R.VERSION, sprites: sc.sprites.map((s) => ({ k: s.k, h: s.h, x: s.x, y: s.y, id: s.id, px: Array.from(s.idx).map((c, i) => c === 255 ? null : [i % 16, i >> 4, c]).filter((q) => q) })) }));
"""


def test_an_attached_pair_is_one_sprite_of_four_bits(tmp_path):
    """wb-scenerec 1.1 (Alien Breed Tower Assault, KIT-GAP G25): the player is sprites 0-3 as two attached pairs; toScene
    made a sprite of two bits of every one and the player was a grey shape in Enhanced while the engine's own picture was
    right. A pair is one sprite of the scene: 16 + (the even sprite's bits | the odd one's << 2), the odd sprite is not a
    sprite of its own (as arek_display.h draws it); sprites that are not attached stay two bits in their pair's colours."""
    import shutil
    node = shutil.which('node')
    if not node:
        pytest.skip('no node')
    from arek import web
    (tmp_path / 'att.js').write_text(NODE_ATTACHED)
    out = subprocess.run([node, str(tmp_path / 'att.js'), os.path.join(os.path.dirname(web.__file__), 'wb-scenerec.js')], capture_output=True, text=True, check=True).stdout
    res = json.loads(out)
    assert res['v'] == '1.1'
    by = {s['k']: s for s in res['sprites']}
    six = [s for s in res['sprites'] if s['k'] == 6]
    by.pop(6)
    assert sorted(by) == [0, 2, 3]                                       # sprite 1 went into sprite 0; sprite 5 has no pair to show in
    assert [(s['x'], s['y'], s['h'], s['id']) for s in six] == [(50, 10, 4, 6001), (50, 30, 1, 6002), (66, 30, 1, 6003)]
    assert six[0]['px'] == [[0, 0, 28 + 1], [1, 1, 28 + 1], [2, 3, 28 + 1]]   # the line without data is in the figure, transparent
    assert by[0]['id'] == 1 and by[2]['id'] == 2001 and by[3]['id'] == 3001   # the id: the sprite's number and its order among its own runs
    assert by[0]['h'] == 2 and (by[0]['x'], by[0]['y']) == (10, 0)
    assert by[0]['px'] == [[0, 0, 16 + 13], [0, 1, 16 + 2], [1, 1, 16 + 3], [2, 1, 16 + 4]]
    assert by[2]['px'] == [[0, 0, 16 + 4 + 1], [1, 0, 16 + 4 + 3]] and by[3]['px'] == [[0, 0, 16 + 4 + 3]]
