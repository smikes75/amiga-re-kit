/* arek_displog.h - the display log of the kit's host (1.22.0): what the display model was given and what it drew, frame
 * by frame, for `arek scene analyse` (docs/SCENE-ANALYSE.md). Header-only, MIT. No game data.
 *
 *   PREFIX.dl   "ARDL", then u16 LE: version 1, lines, width; then records, each a tag and LE fields:
 *     'W'  line, cycle, register, value (4 x u16) - every display register write. The register has bit 15 set when the
 *          Copper wrote it; a write from outside (the CPU, the host) has cycle $ffff and the next line to be drawn.
 *     'L'  line (u16), planes (u8), hires (u8), words (u16), the first pixel column of the odd and of the even planes
 *          (2 x i16), BPLCON0, BPLCON1, BPLCON2, BPL1MOD, BPL2MOD, DDFSTRT, DDFSTOP, DIWSTRT, DIWSTOP (9 x u16), the six
 *          plane pointers before the fetch (6 x u32) - one line's bitplane fetch.
 *     'E'  frame number (u32) - the frame's end.
 *   PREFIX.px   per frame and line: the playfield's index of every lowres pixel before sprites and priorities
 *          (u8 x width; 253 a line or pixel without bitplane data, 254 not drawn, 255 outside the display window), then
 *          the two bits of every sprite at the pixel, covered or not (u16 x width, channel k at bits 2k and 2k + 1).
 *          lines x width x 3 bytes a frame (0.43 MB): a file for one analysis, not for keeping.
 *
 * Use: include this after arek_host.h, ardl_open(prefix) before the run and ardl_close() after it (the display model keeps
 * the sources of every pixel while the log is open: ARD_SRC_I, ARD_SRC_S). The trace driver does: host_trace ... --displog
 * PREFIX. The hooks it takes (ard_wr_cb, ard_fetch_cb, h_frame_done_cb) call the ones set before it. Hires lines are
 * logged as fetched ('L' with hires 1) without pixels. */
#ifndef AREK_DISPLOG_H
#define AREK_DISPLOG_H
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static FILE *ARDL_F = 0, *ARDL_P = 0;
static void (*ardl_prev_wr)(uint32_t, uint16_t) = 0;
static void (*ardl_prev_fetch)(int, int, const uint32_t *, int, const int *, int, uint16_t (*)[64]) = 0;
static void (*ardl_prev_done)(void) = 0;

static void ardl_w16(unsigned v) { fputc(v & 255, ARDL_F); fputc((v >> 8) & 255, ARDL_F); }
static void ardl_w32(uint32_t v) { ardl_w16(v & 0xffff); ardl_w16(v >> 16); }
static void ardl_wr(uint32_t off, uint16_t v) {
    int cop = ARD_WR_V >= 0;
    fputc('W', ARDL_F); ardl_w16((unsigned)(cop ? ARD_WR_V : ARD_NEXT)); ardl_w16(cop ? (unsigned)ARD_WR_C : 0xffffu); ardl_w16(off | (cop ? 0x8000u : 0)); ardl_w16(v);
    if (ardl_prev_wr) ardl_prev_wr(off, v);
}
static void ardl_fetch(int v, int n, const uint32_t *pt, int nw, const int *base, int hr, uint16_t (*words)[64]) {
    static const uint16_t regs[9] = { 0x100, 0x102, 0x104, 0x108, 0x10a, 0x092, 0x094, 0x08e, 0x090 };
    fputc('L', ARDL_F); ardl_w16((unsigned)v); fputc(n, ARDL_F); fputc(hr, ARDL_F); ardl_w16((unsigned)nw); ardl_w16((unsigned)base[0]); ardl_w16((unsigned)base[1]);
    for (int k = 0; k < 9; k++) ardl_w16(ARD_R[regs[k] >> 1]);
    for (int k = 0; k < 6; k++) ardl_w32(k < n ? pt[k] : 0);
    if (ardl_prev_fetch) ardl_prev_fetch(v, n, pt, nw, base, hr, words);
}
static void ardl_clear(void) { memset(ARD_SRC_I, 254, (size_t)ARD_LINES * ARD_WIDTH); memset(ARD_SRC_S, 0, (size_t)ARD_LINES * ARD_WIDTH * 2); }
static void ardl_done(void) {
    fputc('E', ARDL_F); ardl_w32((uint32_t)(H_FRAME0 + H_FRAME));
    for (int v = 0; v < ARD_LINES; v++) { fwrite(ARD_SRC_I + v * ARD_WIDTH, 1, ARD_WIDTH, ARDL_P); fwrite(ARD_SRC_S + v * ARD_WIDTH, 2, ARD_WIDTH, ARDL_P); }
    ardl_clear();
    if (ardl_prev_done) ardl_prev_done();
}
/* 1 = the log is open and written from the next frame on */
static int ardl_open(const char *prefix) {
    char p[1024];
    if (strlen(prefix) > sizeof p - 8) return 0;
    snprintf(p, sizeof p, "%s.dl", prefix); ARDL_F = fopen(p, "wb");
    snprintf(p, sizeof p, "%s.px", prefix); ARDL_P = fopen(p, "wb");
    if (!ARDL_F || !ARDL_P) { if (ARDL_F) fclose(ARDL_F); if (ARDL_P) fclose(ARDL_P); ARDL_F = ARDL_P = 0; return 0; }
    setvbuf(ARDL_F, 0, _IOFBF, 1 << 20); setvbuf(ARDL_P, 0, _IOFBF, 1 << 22);
    fwrite("ARDL", 1, 4, ARDL_F); ardl_w16(1); ardl_w16(ARD_LINES); ardl_w16(ARD_WIDTH);
    ARD_SRC_I = (uint8_t *)malloc((size_t)ARD_LINES * ARD_WIDTH); ARD_SRC_S = (uint16_t *)malloc((size_t)ARD_LINES * ARD_WIDTH * 2);
    if (!ARD_SRC_I || !ARD_SRC_S) { free(ARD_SRC_I); free(ARD_SRC_S); ARD_SRC_I = 0; ARD_SRC_S = 0; fclose(ARDL_F); fclose(ARDL_P); ARDL_F = ARDL_P = 0; return 0; }
    ardl_clear(); ARD_PICTURE = 1;
    ardl_prev_wr = ard_wr_cb; ard_wr_cb = ardl_wr;
    ardl_prev_fetch = ard_fetch_cb; ard_fetch_cb = ardl_fetch;
    ardl_prev_done = h_frame_done_cb; h_frame_done_cb = ardl_done;
    return 1;
}
static void ardl_close(void) { if (ARDL_F) fclose(ARDL_F); if (ARDL_P) fclose(ARDL_P); ARDL_F = ARDL_P = 0; }
#endif
