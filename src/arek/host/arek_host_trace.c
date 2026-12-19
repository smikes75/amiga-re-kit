/* arek_host_trace.c - the translated game from a state of the original (arek host state) with inputs per frame; writes
 * records in the kit's trace format (VTR2) so `arek trace compare` and `arek parity` hold it against the original.
 *
 *   cc -O2 -I lib -DGAME_SRC='"game.c"' -DTICK_PC=0xc01c72u -DHOST_ENTRY=f_c01c72 -DHOST_L3=f_c13e1c \
 *      arek_host_trace.c arek_bus.c arek_bus_vamiga.c -lm -o host_trace
 *   host_trace STATE_DIR OUT.vtr FRAMES [INPUTS.txt] [--full] [--skip-stack N] [--range START:LEN[h] ...] [--own FILE]
 *              [--pclog FILE PCS.txt] [--reglog FILE] [--reglog-regs SPEC] [--audlog FILE] [--shots PREFIX FIRST:LAST]
 *              [--displog PREFIX]
 * A record at every pass of TICK_PC outside an interrupt (the game's tick) and, with HOST_L3_PC, at every entry of the
 * level-3 handler; ranges 0:MEMSZ and SLOWBASE:SLOWSZ as FNV-1a 64 hashes (like --range ...h), with --full the bytes.
 * --inputs-pc PC[,PC...] (1.6.0): with --inputs-v, the line goes at the first pass of any of these pcs in the window (the
 * original's breakpoints; inside interrupts too) instead of TICK_PC / HOST_L3_PC; --inputs-index N: the lines the original
 * took before the state (`arek trace inputs-index ORIG.vtr --frame F` counts them; frames without a hit took none) instead
 * of the state's frame - --inputs-first. 1.6.1: a state with "@input N T" (arek host state, from a trace run --capture-at)
 * starts at the emulator's own count - N lines taken, T = the state's frame has had its line - unless --inputs-index.
 * INPUTS: line k = the keys of frame k (R L U D F S, as arek fuzz writes them); line 0 applies from the start, or with
 * --inputs-first F in the frame numbered F (1.0.46, Turrican II: the original takes line 0 at its first breakpoint hit in the
 * input window after the trace is armed - `arek trace inputs-frame ORIG.vtr` prints that frame; a state taken lower in a
 * frame starts one frame before it, and the lines ran a frame early). Before F the state's own inputs hold.
 * --skip-stack N: the slow RAM hash starts N bytes in (the stack below is not compared). --range START:LEN[h] ... (1.5.3,
 * ABTA KIT-GAP G9): the record holds these ranges instead (hex, `h` = an FNV-1a 64 hash, as `arek trace run --range`;
 * several after one --range or comma-separated; chip and slow RAM, anything else reads 0) - Tower Assault keeps its
 * stacks at the top of slow RAM: 0:80000h c00000:7f000h c7f000:1000. --own: the slot map of every
 * frame (bus_compare). --pclog: the time of every pass of the listed pcs (per-instruction timing against the original's
 * breakpoints). --reglog / --audlog: the host's register writes and samples in the VAHL_REGLOG / VAHL_AUDLOG layouts
 * (arek parity). --shots: the picture of frames FIRST..LAST as PREFIX_frame.raw (716 x 285 RGB24). --displog (1.22.0): the display log
 * PREFIX.dl + PREFIX.px of every frame (arek_displog.h) for `arek scene analyse`. No game data. */
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "arek_host_pre.h"
#ifndef GAME_SRC
#error "define GAME_SRC (the translation, e.g. \"game.c\")"
#endif
#include GAME_SRC
#undef main
#include "arek_bus_glue.h"
#ifndef HOST_L3
#error "define HOST_L3 (the translated level-3 handler)"
#endif
#include "arek_host.h"
#include "arek_displog.h"                         /* 1.22.0: --displog */
#ifndef TICK_PC
#error "define TICK_PC (the pc of the game's tick, e.g. 0xc01c72u)"
#endif
#ifndef HOST_ENTRY
#error "define HOST_ENTRY (the translated routine the run starts in, e.g. f_c01c72)"
#endif
void HOST_ENTRY(M68 *m);

static jmp_buf DONE;
static FILE *OUTF;
static long MAXFRAMES, HITS = 0;
static int FULL = 0;
static struct { uint32_t start, len; int hashed; } RNG[32]; static int NRNG = 0;   /* 1.5.3: --range */
static uint32_t H_SLOW_SKIP = 0;
static char **INP = 0; static long NINP = 0, INP_FIRST = -1;
static int INP_VLO = -1, INP_VHI = -1; static long INP_IDX = 0, INP_LAST = -1;   /* 1.0.61: --inputs-v */
static uint32_t INP_PCS[16]; static int NINP_PCS = 0; static long INP_INDEX0 = -1;   /* 1.6.0: --inputs-pc, --inputs-index */
static void tick_input(void);

static uint64_t fnv(const uint8_t *p, size_t n) {
    uint64_t h = 0xcbf29ce484222325ull;
    for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 0x100000001b3ull; }
    return h;
}
static void put32(uint32_t v) { fwrite(&v, 4, 1, OUTF); }       /* little endian host */
static uint8_t rng_byte(uint32_t a) {                            /* chip or slow RAM, else 0 */
    if (a < MEMSZ) return MEM[a];
#if SLOWSZ
    if (a - SLOWBASE < SLOWSZ) return SLOW[a - SLOWBASE];
#endif
    return 0;
}
static int rng_parse(const char *spec) {                         /* "START:LEN[h][,START:LEN[h]...]": 1 when it was one */
    const char *p = spec;
    while (*p) {
        char *e; unsigned long a = strtoul(p, &e, 16);
        if (e == p || *e != ':') return 0;
        const char *q = e + 1; unsigned long n = strtoul(q, &e, 16);
        if (e == q || !n) return 0;
        int h = *e == 'h'; if (h) e++;
        if (*e && *e != ',') return 0;
        if (NRNG < (int)(sizeof RNG / sizeof RNG[0])) { RNG[NRNG].start = (uint32_t)a; RNG[NRNG].len = (uint32_t)n; RNG[NRNG].hashed = h; NRNG++; }
        p = *e ? e + 1 : e;
    }
    return 1;
}
static void record(M68 *m, uint32_t addr) {
    long tt = (long)h_now();
    uint32_t head[24] = { 0x32525456u, addr, (uint32_t)HITS++, (uint32_t)(H_FRAME0 + H_FRAME), (uint32_t)(tt / HOST_HPOS),
                          (uint32_t)(tt % HOST_HPOS), sr_get(m) };
    for (int i = 0; i < 8; i++) { head[7 + i] = m->d[i]; head[15 + i] = m->a[i]; }
#if SLOWSZ
    head[23] = 2;
#else
    head[23] = 1;
#endif
    if (NRNG) head[23] = (uint32_t)NRNG;
    fwrite(head, 4, 24, OUTF);
    if (NRNG) {                                                  /* 1.5.3: the ranges asked for */
        for (int i = 0; i < NRNG; i++) {
            uint32_t a = RNG[i].start, n = RNG[i].len;
            put32(a); put32(n | (RNG[i].hashed ? 0x80000000u : 0));
            if (RNG[i].hashed) {
                uint64_t h = 0xcbf29ce484222325ull;
                if (a + n <= MEMSZ) h = fnv(MEM + a, n);
#if SLOWSZ
                else if (a >= SLOWBASE && a - SLOWBASE + n <= SLOWSZ) h = fnv(SLOW + (a - SLOWBASE), n);
#endif
                else for (uint32_t k = 0; k < n; k++) { h ^= rng_byte(a + k); h *= 0x100000001b3ull; }
                fwrite(&h, 8, 1, OUTF);
            } else for (uint32_t k = 0; k < n; k++) { uint8_t b = rng_byte(a + k); fwrite(&b, 1, 1, OUTF); }
        }
        return;
    }
    if (FULL) {
        put32(0); put32(MEMSZ); fwrite(MEM, 1, MEMSZ, OUTF);
#if SLOWSZ
        put32(SLOWBASE); put32(SLOWSZ); fwrite(SLOW, 1, SLOWSZ, OUTF);
#endif
    } else {
        uint64_t h;
        put32(0); put32(MEMSZ | 0x80000000u); h = fnv(MEM, MEMSZ); fwrite(&h, 8, 1, OUTF);
#if SLOWSZ
        put32(SLOWBASE + H_SLOW_SKIP); put32((SLOWSZ - H_SLOW_SKIP) | 0x80000000u); h = fnv(SLOW + H_SLOW_SKIP, SLOWSZ - H_SLOW_SKIP); fwrite(&h, 8, 1, OUTF);
#endif
    }
}
static FILE *R_PCLOG = 0; static uint8_t *R_PCSET = 0;
static int pc_listed(uint32_t pc) {
    if (pc < MEMSZ) return R_PCSET[pc >> 1];
#if SLOWSZ
    if (pc - SLOWBASE < SLOWSZ) return R_PCSET[(MEMSZ >> 1) + ((pc - SLOWBASE) >> 1)];
#endif
    return 0;
}
static void on_pc(M68 *m, uint32_t pc) {
    if (R_PCLOG && pc_listed(pc)) { long tt = (long)h_now(); fprintf(R_PCLOG, "%ld %06x %ld %ld\n", H_FRAME0 + H_FRAME, pc, tt / HOST_HPOS, tt % HOST_HPOS); }
    /* 1.6.0 (ABTA KIT-GAP G10): --inputs-pc - the line at the first pass of any of these pcs in the window, inside an
     * interrupt too: the original's breakpoints (VAHL_INPUTS takes it at the first hit of any). Tower Assault's VBL
     * handler reads JOY1DAT before the tick: the line taken at the tick came a frame late */
    if (NINP_PCS) for (int i = 0; i < NINP_PCS; i++) if (pc == INP_PCS[i]) { tick_input(); break; }
#ifdef HOST_L3_PC
    if (pc == HOST_L3_PC) { if (!NINP_PCS) tick_input(); record(m, pc); return; }
#endif
    if (pc == TICK_PC && !H_IN_IRQ) { if (!NINP_PCS) tick_input(); record(m, pc); }
}
static FILE *R_AUD = 0;
static void r_aud(int ch, double t, int value) {
    double rel = t - H_PAULA.frame_base; long fr = H_FRAME0 + H_FRAME; if (rel < 0) { rel += (double)H_LINES * HOST_HPOS; fr--; }
    long tt = (long)rel; uint32_t rec[3] = { (uint32_t)fr, (uint32_t)(((tt / HOST_HPOS) << 16) | (tt % HOST_HPOS)), ((uint32_t)(uint16_t)value << 16) | (uint32_t)ch };
    fwrite(rec, 4, 3, R_AUD);
}
static FILE *R_REG = 0;
static uint8_t R_MASK[0x100]; static int R_MASKED = 0;   /* 1.0.8: --reglog-regs 040-076,09c,... (Turrican II KIT-GAPS 11); else the default set */
static int r_regs_parse(const char *spec) {
    memset(R_MASK, 0, sizeof R_MASK);
    while (*spec) {
        char *e; unsigned a = (unsigned)strtoul(spec, &e, 16), b = a;
        if (e == spec) return 0;
        if (*e == '-') { b = (unsigned)strtoul(e + 1, &e, 16); }
        for (unsigned r = a & ~1u; r <= b && r < 0x200; r += 2) R_MASK[r >> 1] = 1;
        spec = *e == ',' ? e + 1 : e;
    }
    R_MASKED = 1; return 1;
}
static void r_reg(uint32_t off, uint32_t v) {
    if (R_MASKED) { if (off >= 0x200 || !R_MASK[off >> 1]) return; }
    else if (!(off == 0x096 || off == 0x09a || off == 0x09c || off == 0x09e || (off >= 0x0a0 && off < 0x0e0))) return;
    /* 1.0.56: with the timing model the write's own slot, as VAHL_REGLOG records it (the model's time is already behind
     * the cycle: every write of SWIV's boot was logged one colour clock late); past the frame's end: the next frame's */
    long tt = (long)(h_acc_abs() - H_PAULA.frame_base), fr = H_FRAME0 + H_FRAME;
    if (H_CIA_SYNC && tt >= (long)H_LINES * HOST_HPOS) { tt -= (long)H_LINES * HOST_HPOS; fr++; }
    uint32_t rec[4] = { (uint32_t)fr, (uint32_t)(((tt / HOST_HPOS) << 16) | (tt % HOST_HPOS)), (off << 16) | (v & 0xffff), h_pc0() & 0xffffff };   /* 1.9.1: the PC as vAmiga logs it (behind the last prefetch: the next instruction's) */
    fwrite(rec, 4, 4, R_REG);
}
static void apply_row(long k) {
    const char *s = (k >= 0 && k < NINP) ? INP[k] : "";
    int r = !!strchr(s, 'R'), l = !!strchr(s, 'L'), u = !!strchr(s, 'U'), d = !!strchr(s, 'D'), f = !!strchr(s, 'F');
    H_JOY1 = (uint16_t)((r << 1) | (r ^ d) | (l << 9) | ((l ^ u) << 8));
    H_CIAA_PRA = (uint8_t)((H_CIAA_PRA & 0x7f) | (f ? 0 : 0x80));
    if (strchr(s, 'M')) H_CIAA_PRA &= (uint8_t)~0x40;        /* 1.0.54: port 0's button (the left mouse button) - M pressed, m released, neither: as it was (the state's) */
    else if (strchr(s, 'm')) H_CIAA_PRA |= 0x40;
    /* 1.0.65: raw key events as the emulator's VAHL_INPUTS takes them (vamiga-keys-899da5d.patch) - K<hh> pressed, k<hh>
     * released, hh = the raw code in two lower-case hex digits; S = space ($40) held, as the emulator's lines have it.
     * They go through the host's keyboard (host_key: the serial port, the handshake), at the moment the line is taken */
    { static int sp_prev = 0; int sp = !!strchr(s, 'S');
      if (sp != sp_prev) { host_key(0x40, sp, h_abs()); sp_prev = sp; } }
    for (const char *q = s; q[0] && q[1] && q[2]; q++) {
        if (*q != 'K' && *q != 'k') continue;
        int hi = q[1] >= '0' && q[1] <= '7' ? q[1] - '0' : -1, lo = q[2] >= '0' && q[2] <= '9' ? q[2] - '0' : q[2] >= 'a' && q[2] <= 'f' ? q[2] - 'a' + 10 : -1;
        if (hi < 0 || lo < 0) continue;
        host_key(hi * 16 + lo, *q == 'K', h_abs()); q += 2;
    }
}
static void apply_input(long k) {
    if (INP_VLO >= 0) return;                                 /* --inputs-v: the lines go by the tick's hits (on_pc) */
    if (INP_FIRST >= 0) { k = H_FRAME0 + k - INP_FIRST; if (k < 0) return; }      /* the state's own inputs hold until line 0's frame */
    apply_row(k);
}
/* 1.0.61 --inputs-v LO:HI: the next input line at the first pass of the tick's pc in a frame on lines LO..HI - the rule
 * of the emulator's VAHL_INPUTS (its window: VAHL_INPUTS_V, 0:99 by default). By frame number (the default) both sides
 * agree as long as the original's breakpoint is hit in the window in EVERY frame; in a frame whose VBL handler starts
 * below it (SWIV, frame 16337: the VBL routine at line 107 behind a long blit) the original takes no line and is one
 * line behind from then on. With --inputs-first F the count starts as if every frame from F to the state's had one. */
static void tick_input(void) {
    if (INP_VLO < 0 || !NINP) return;
    long fr = H_FRAME0 + H_FRAME; int v = (int)(h_now() / HOST_HPOS);
    if (v < INP_VLO || v > INP_VHI || fr == INP_LAST || (INP_FIRST >= 0 && fr < INP_FIRST)) return;
    INP_LAST = fr;
    { static int dbg = -1; if (dbg < 0) dbg = getenv("HOST_INPUTS_DEBUG") != 0;     /* 1.6.1: where each line went in */
      if (dbg) fprintf(stderr, "input line %ld '%s' at frame %ld line %d h %d\n", INP_IDX, INP_IDX < NINP ? INP[INP_IDX] : "", fr, v, (int)(h_now() - (double)v * HOST_HPOS)); }
    apply_row(INP_IDX++);
}
static void on_frame(void) {
    if (H_FRAME >= MAXFRAMES) longjmp(DONE, 1);
    apply_input(H_FRAME);
}
static void rdfile(const char *dir, const char *n, void *buf, size_t len) {
    char p[512]; snprintf(p, sizeof p, "%s/%s", dir, n);
    FILE *f = fopen(p, "rb"); if (!f || fread(buf, 1, len, f) != len) { fprintf(stderr, "read %s\n", p); exit(1); } fclose(f);
}
int main(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "host_trace STATE_DIR OUT.vtr FRAMES [INPUTS.txt] [--inputs-first FRAME] [--inputs-v LO:HI] [--full] [--skip-stack N] [--range START:LEN[h] ...] [--own F] [--pclog F PCS] [--reglog F] [--reglog-regs SPEC] [--audlog F] [--shots P A:B] [--displog PREFIX]\n"); return 1; }
    MAXFRAMES = atol(argv[3]);
    for (int i = 4; i < argc; i++) {
        if (!strcmp(argv[i], "--full")) { FULL = 1; continue; }
        if (!strcmp(argv[i], "--inputs-first") && i + 1 < argc) { INP_FIRST = atol(argv[++i]); continue; }
        if (!strcmp(argv[i], "--inputs-pc") && i + 1 < argc) {   /* 1.6.0: hex pcs, comma-separated */
            char *p = argv[++i];
            while (*p && NINP_PCS < 16) { char *e; unsigned long x = strtoul(p, &e, 16); if (e == p) break; INP_PCS[NINP_PCS++] = (uint32_t)x; p = *e == ',' ? e + 1 : e; }
            continue; }
        if (!strcmp(argv[i], "--inputs-index") && i + 1 < argc) { INP_INDEX0 = atol(argv[++i]); continue; }   /* 1.6.0: the lines the original took before the state */
        if (!strcmp(argv[i], "--inputs-v") && i + 1 < argc) { const char *w = argv[++i], *c = strchr(w, ':'); INP_VLO = atoi(w); INP_VHI = c ? atoi(c + 1) : INP_VLO; continue; }
        if (!strcmp(argv[i], "--skip-stack") && i + 1 < argc) { H_SLOW_SKIP = (uint32_t)strtoul(argv[++i], 0, 0); continue; }
        if (!strcmp(argv[i], "--range")) {                       /* 1.5.3: one or more START:LEN[h] */
            int n = 0; while (i + 1 < argc && argv[i + 1][0] != '-' && strchr(argv[i + 1], ':') && rng_parse(argv[i + 1])) { i++; n++; }
            if (!n) { fprintf(stderr, "--range: START:LEN[h] (hex), e.g. 0:80000h c00000:7f000h c7f000:1000\n"); return 1; }
            continue; }
        if (!strcmp(argv[i], "--own") && i + 1 < argc) { H_OWN_DUMP = fopen(argv[++i], "wb"); continue; }
        if (!strcmp(argv[i], "--pclog") && i + 2 < argc) {
            R_PCLOG = fopen(argv[++i], "w"); R_PCSET = calloc((MEMSZ >> 1) + (SLOWSZ >> 1) + 1, 1);
            FILE *pf = fopen(argv[++i], "r"); unsigned x;
            while (pf && fscanf(pf, "%x", &x) == 1) { if (x < MEMSZ) R_PCSET[x >> 1] = 1;
#if SLOWSZ
                else if (x - SLOWBASE < SLOWSZ) R_PCSET[(MEMSZ >> 1) + ((x - SLOWBASE) >> 1)] = 1;
#endif
            }
            if (pf) fclose(pf); continue; }
        if (!strcmp(argv[i], "--reglog") && i + 1 < argc) { R_REG = fopen(argv[++i], "wb"); h_wr_cb = r_reg; continue; }
        if (!strcmp(argv[i], "--reglog-regs") && i + 1 < argc) { if (!r_regs_parse(argv[++i])) { fprintf(stderr, "--reglog-regs: hex offsets and ranges, e.g. 040-076,09c\n"); return 1; } continue; }
        if (!strcmp(argv[i], "--audlog") && i + 1 < argc) { R_AUD = fopen(argv[++i], "wb"); h_sample_cb = r_aud; continue; }
        if (!strcmp(argv[i], "--displog") && i + 1 < argc) { if (!ardl_open(argv[++i])) { fprintf(stderr, "--displog: cannot write %s.dl / .px\n", argv[i]); return 1; } continue; }   /* 1.22.0 */
        if (!strcmp(argv[i], "--shots") && i + 2 < argc) { H_SHOT_PREFIX = argv[++i]; sscanf(argv[++i], "%ld:%ld", &H_SHOT_FIRST, &H_SHOT_LAST); continue; }
        FILE *f = fopen(argv[i], "r"); if (!f) { perror(argv[i]); return 1; }
        static char line[64]; long cap = 0;
        while (fgets(line, sizeof line, f)) {
            if (NINP == cap) { cap = cap ? cap * 2 : 4096; INP = realloc(INP, cap * sizeof *INP); }
            line[strcspn(line, "\r\n")] = 0; INP[NINP++] = strdup(line);
        }
        fclose(f);
    }
    rdfile(argv[1], "chip.bin", MEM, MEMSZ);
#if SLOWSZ
    rdfile(argv[1], "slow.bin", SLOW, SLOWSZ);
#endif
    uint8_t cr[0x200]; rdfile(argv[1], "creg.bin", cr, sizeof cr);
    for (int i = 0; i < 0x100; i++) CREG[i] = (uint16_t)((cr[2 * i] << 8) | cr[2 * i + 1]);
    M68 m; memset(&m, 0, sizeof m);
    char p[512]; snprintf(p, sizeof p, "%s/state.txt", argv[1]);
    FILE *f = fopen(p, "r"); if (!f) { perror(p); return 1; }
    unsigned sr, intreq, entry, pra = 0xfe, sdr = 0, icr = 0, j0 = 0, j1 = 0, pot = 0x5500; double t0;
    for (int i = 0; i < 8; i++) if (fscanf(f, "%x", &m.d[i]) != 1) return 1;
    for (int i = 0; i < 8; i++) if (fscanf(f, "%x", &m.a[i]) != 1) return 1;
    if (fscanf(f, "%x %lf %x %x", &sr, &t0, &intreq, &entry) != 4) return 1;
    if (fscanf(f, "%x %x %x %x %x %x", &pra, &sdr, &icr, &j0, &j1, &pot) == 6) {
        H_CIAA_PRA = (uint8_t)pra; H_CIAA_SDR = (uint8_t)sdr; H_CIAA_ICR = (uint8_t)icr; H_JOY0 = (uint16_t)j0; H_JOY1 = (uint16_t)j1; H_POTGOR = (uint16_t)pot;
    }
    { long fr0 = 0; if (fscanf(f, "%ld", &fr0) == 1) H_FRAME0 = fr0; }
    unsigned cia[16]; int ncia = 0;
    while (ncia < 16 && fscanf(f, "%x", &cia[ncia]) == 1) ncia++;
    static char rest[4096]; { size_t n = fread(rest, 1, sizeof rest - 1, f); rest[n] = 0; }   /* the @ lines: @drive, @audio (1.0.60) */
    const char *drv = strstr(rest, "@drive");
    fclose(f);
    sr_set(&m, sr, 1); H_INTREQ = (uint16_t)intreq;
    H_LED_OFF = (pra >> 1) & 1;
    OUTF = fopen(argv[2], "wb"); if (!OUTF) { perror(argv[2]); return 1; }
    host_lof_state(rest); host_clock_state(rest);                  /* 1.5.3: the captured field and master clock (before host_init) */
    host_init(t0);
    if (ncia == 16) host_cia_state(cia);
    host_sp_state(&m, rest);                                       /* 1.4.0: user and supervisor stacks */
    if (drv) host_drive_state(drv);
    host_tod_state(rest);                                          /* 1.7.5: the CIAs' TOD counters */
    host_copper_state(rest);                                       /* 1.11.1: the Copper where the capture found it */
    host_audio_state(rest);
    host_display_init();
    h_pc_cb = on_pc; h_frame_cb = on_frame;
    if (NINP && INP_FIRST < 0 && (long)(t0 / HOST_HPOS) >= 100)
        fprintf(stderr, "note: the state starts on line %ld of frame %ld and input line 0 applies at once; the original takes line 0 at its "
                        "first breakpoint hit on lines 0-99 (VAHL_INPUTS_V) - if that is the next frame, pass --inputs-first %ld "
                        "(arek trace inputs-frame ORIG.vtr prints it)\n", (long)(t0 / HOST_HPOS), (long)H_FRAME0, (long)H_FRAME0 + 1);
    if (INP_VLO >= 0 && INP_FIRST >= 0 && H_FRAME0 > INP_FIRST) INP_IDX = H_FRAME0 - INP_FIRST;   /* the lines the original took before the state */
    { const char *q = strstr(rest, "@input "); long n; int tk;       /* 1.6.1 (ABTA G12): the emulator's count at the capture */
      if (q && INP_VLO >= 0 && INP_INDEX0 < 0 && sscanf(q, "@input %ld %d", &n, &tk) == 2) { INP_IDX = n; if (tk) INP_LAST = H_FRAME0; } }
    if (INP_VLO >= 0 && INP_INDEX0 >= 0) INP_IDX = INP_INDEX0;   /* 1.6.0: counted in the original's trace (arek trace inputs-index): frames without a hit in the window took none */
    if (NINP) apply_input(0);
    if (!setjmp(DONE)) {
        if (entry != TICK_PC) fprintf(stderr, "note: the state's pc %x is not TICK_PC %x; the run starts in HOST_ENTRY\n", entry, (unsigned)TICK_PC);
#ifdef AREK_RESUME
        TASK_RUN(&m, HOST_ENTRY(&m), H_IRQ_DEPTH = 0);
#else
        HOST_ENTRY(&m);
#endif
        fprintf(stderr, "the entry routine returned (the level ended?)\n");
    }
    fclose(OUTF);
    ardl_close();
    if (R_PCLOG) fclose(R_PCLOG);
    if (R_REG) fclose(R_REG);
    if (R_AUD) fclose(R_AUD);
    if (H_OWN_DUMP) fclose(H_OWN_DUMP);
#ifdef PROF_N
    if (getenv("AREK_PROFILE")) { FILE *pf = fopen(getenv("AREK_PROFILE"), "w"); if (pf) { prof_dump(pf, -1); fclose(pf); } }
#endif
#ifdef COV_N
    if (getenv("AREK_COVER")) { FILE *cf = fopen(getenv("AREK_COVER"), "w"); if (cf) { cov_dump(cf); fclose(cf); } }
#endif
    fprintf(stderr, "records %ld frames %ld irqs %ld io_unknown %ld (last %06x) oob %ld\n", HITS, H_FRAME, H_IRQS, H_IO_UNKNOWN, H_IO_LAST, OOB_COUNT);
    if (getenv("HOST_STATS")) fprintf(stderr, "maps worked out again %ld for %ld writes kept back (a frame's most: %d fetched words kept of %d, %d writes to them of %d), blits in time %ld (%ld words, %ld at once)\n", arek_glue_bus()->remaps, arek_glue_bus()->deferred, arek_glue_bus()->cf_max, AREK_BUS_CF / 4 * 3, arek_glue_bus()->cw_max, AREK_BUS_CW, H_BLQ_BLITS, H_BLQ_WORDS, H_BLQ_FLUSHED);   /* 1.10.1, 1.13.3 */
    return 0;
}
