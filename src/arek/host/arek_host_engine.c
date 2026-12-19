/* arek_host_engine.c - the engine of a rebuild for a web page: the translated game on the kit's host (arek_host.h),
 * driven frame by frame by the page, which reads every frame's picture (vAmiga's screenshot layout) and sound (48 kHz
 * stereo) and gives the inputs and the disk images (arek_host_disk.h). Built with Emscripten ASYNCIFY (arek host engine):
 * the game runs as a coroutine in the page's thread - when it has finished more frames than the page allowed, its next
 * wait loop (WAIT_LOOP of the translation, the beam or a counter an interrupt bumps) sleeps in js_wait() until
 * engine_allow(n) and Module.__engineResume(); meanwhile the page draws. ASYNCIFY instruments only js_wait's callers,
 * so the game sleeps in wait loops only (as the Superfrog and Alien Breed II rebuilds). ENGINE_THREAD (arek host engine
 * --thread; the page served with COOP/COEP): the game runs in its own thread (a pthread = a Web Worker) and waits at the
 * end of every frame for the page's permit (a futex), no ASYNCIFY (the build takes minutes, not tens of them); the page
 * composes from the same memory. The sound: the frames' samples go into the ring G_AUD with a count of samples written
 * (engine_aud_written) that an AudioWorklet over the shared memory reads (wb-zvuk-worklet.js), writing the count read
 * (engine_aud_read); when the reserve falls under engine_aud_low the thread computes on without a permit, so a stalled
 * main thread does not interrupt the sound (canon D, E). engine_stop parks the thread (a longjmp in its own thread),
 * engine_run after a new engine_init wakes it. Built natively (cc), the same file runs the game for N frames (in a
 * thread with -DENGINE_THREAD) and prints a line the Node check compares (arek_host_engine_check.js). ENGINE_LIB (arek host
 * engine --lib [--target arm64-apple-ios17.0[-simulator]], 1.2.0): the same thread build without main() as a static library
 * for an app, with the header arek_engine.h:
 *
 *   arek host engine OUT --game game.c --l3 f_c13e1c --entry f_c01c72 [--dynamic] [--ovl overlays.c] [--src externs.c]
 *   arek_host_engine STATE.bin FRAMES [--disk N FILE]... [--keys alt|none] [--shot OUT.raw] [--dump CHIP.bin]  (native)
 *   node arek_host_engine_check.js OUT STATE.bin FRAMES [DISK.adf ...]                       (the same line from wasm)
 *   arek host engine OUT --game game.c --l3 f_x --entry f_y --lib [--target T]   ->  OUT/libarek_engine.a + OUT/arek_engine.h
 *
 * STATE.bin: `arek host pack` of a state folder (arek host state): "AREKSTATE1", chip RAM, slow RAM, the custom
 * registers, state.txt. ENGINE_DYNAMIC: when HOST_ENTRY returns, the run goes on at the return address its rts popped
 * (call_addr; a level loop that returns to a dispatcher). ENGINE_FRAME_RECORD(n) (1.0.16): a function of the project called
 * when frame n is done, before it is published (the page sees engine_done() > n only after it). ENGINE_SRC: the project's file with its extern routines
 * (AHD_EXTERN) and hooks, included after the host. No game data: the state and the disks come from the page. */
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef ENGINE_LIB
/* 1.2.0 (AmiBounce for iPhone, KIT-GAP 5): a static library for an app (arek host engine --lib, iOS / macOS): the game in
 * its own thread exactly as ENGINE_THREAD, no main(); the app calls the API of arek_engine.h (engine_init, engine_set_disk,
 * engine_run, engine_allow, engine_done, engine_keys, engine_poke8 ...) as the page does */
#ifndef ENGINE_THREAD
#define ENGINE_THREAD 1
#endif
#endif
#if defined(ENGINE_ASYNC) && !defined(__EMSCRIPTEN__) && !defined(ENGINE_THREAD)
#error "ENGINE_ASYNC is the Emscripten ASYNCIFY build; natively build a library with -DENGINE_LIB (arek host engine --lib)"
#endif
#ifdef ENGINE_THREAD
#include <pthread.h>
#include <time.h>
#ifdef __EMSCRIPTEN__
#include <emscripten/threading.h>
#endif
#endif
#ifdef __EMSCRIPTEN__
#include <emscripten.h>
#endif
/* 1.17.0: the engine's STATE (engine_save / engine_load) - every variable the translation, the kit's models and the
 * project's file define from here to AREK_STATE_OFF (arek_state.h; with -DAREK_STATE=1 and clang, else nothing changes) */
#include "arek_state.h"
AREK_STATE_ON
#ifdef AREK_STATE_ACTIVE
char AREK_ST_ANCHOR = 1;                                   /* WebAssembly: the region is one data segment of this object - the build finds it by this symbol */
#endif
#include "arek_host_pre.h"
#define UNKNOWN_HOOK 1
#define OVERLAY_HOOK 1
struct M68; void host_wait_loop(uint32_t pc, uint32_t addr);
#define WAIT_LOOP(m, pc, addr) host_wait_loop(pc, addr)
#ifndef GAME_SRC
#error "define GAME_SRC (the translation, e.g. \"game.c\")"
#endif
#include GAME_SRC
#undef main
#ifdef OVL_SRC
#include OVL_SRC
#endif
#include "arek_bus_glue.h"
#ifndef HOST_L3
#error "define HOST_L3 (the translated level-3 handler)"
#endif
#include "arek_host.h"
#include "arek_host_disk.h"
#ifndef HOST_ENTRY
#error "define HOST_ENTRY (the translated routine the run starts in, e.g. f_c01c72)"
#endif
void HOST_ENTRY(M68 *m);
#ifdef ENGINE_SRC
#include ENGINE_SRC
#endif
AREK_STATE_OFF                                             /* the engine's own variables below are the page's side: not state */
#ifdef __EMSCRIPTEN__
#define API EMSCRIPTEN_KEEPALIVE
#else
#define API
#endif

/* the page's view of a frame */
#define G_NFR 32
#define G_AUDN (48000 * 8)                                 /* the sound ring: 8 s of stereo frames */
typedef struct { long frame; int aud0, naud, led; } GFr;
static GFr G_FR[G_NFR];
static int16_t G_AUD[G_AUDN * 2]; static int G_AW = 0;
static volatile int G_DONE = 0, G_ALLOW = 0, G_END = 0, G_WAIT = 0; static volatile uint32_t G_ERR = 0;
static volatile int32_t G_AWT = 0, G_ARD = -1, G_ALOW = 0; static int G_HASHON = 0;
static void g_hash_now(void);   /* samples written (stereo frames), read by the worklet (-1 = none), the low mark */
static M68 E_M; static uint32_t E_ENTRY = 0, E_RESUME_PC = 0;   /* E_RESUME_PC (1.17.0): engine_load - the run goes on at this routine, not at HOST_ENTRY */
static int E_KEYS = 0, E_KEYS2 = -1, E_KEYMODE = 0, E_KBD = 0, E_KEYBASE = 0;   /* E_KBD (1.0.66): raw keys through the host's keyboard */
/* 1.0.43: raw keys wait in a ring, one is given to the game per frame (the keyboard handshake needs that pace). The
 * single slot before lost the first of two events inside one game frame - a press and its release within 20 ms left
 * only the release, a lost release was a key held for good. The page writes (E_KQ_W), the game's side reads (E_KQ_R). */
#define E_KEYQ 32
static volatile int E_KQ[E_KEYQ]; static volatile unsigned E_KQ_W = 0, E_KQ_R = 0;

/* the translation's run-time targets it does not know: the page sees the address (engine_error), the game sleeps */
void unknown_hook(uint32_t a) { if (!G_ERR) G_ERR = a; }
void overlay_unknown_hook(M68 *m, uint32_t base, uint32_t entry, uint64_t fp) { (void)m; (void)base; (void)fp; if (!G_ERR) G_ERR = entry; }

#if defined(ENGINE_THREAD)
/* the game's thread waits for the page: a futex in the browser, a condition natively; stop = a longjmp in the thread */
static volatile int G_RUN = 0, G_STOP = 0, G_PARK = 0, G_GO = 0;
static jmp_buf G_STOPJ;
#ifdef __EMSCRIPTEN__
static void g_wait_allow(int seen) { emscripten_futex_wait((void *)&G_ALLOW, (uint32_t)seen, 4.0); }
static void g_wake_allow(void) { emscripten_futex_wake((void *)&G_ALLOW, 1); }
static void g_wait_go(void) { emscripten_futex_wait((void *)&G_GO, 0, 100.0); }
static void g_wake_go(void) { emscripten_futex_wake((void *)&G_GO, 1); }
#else
static pthread_mutex_t G_MX = PTHREAD_MUTEX_INITIALIZER; static pthread_cond_t G_CV = PTHREAD_COND_INITIALIZER;
static void g_wait_ms(volatile int *var, int seen, int ms) {
    struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts); ts.tv_nsec += (long)ms * 1000000L; if (ts.tv_nsec >= 1000000000L) { ts.tv_sec++; ts.tv_nsec -= 1000000000L; }
    pthread_mutex_lock(&G_MX); if (*var == seen) pthread_cond_timedwait(&G_CV, &G_MX, &ts); pthread_mutex_unlock(&G_MX);
}
static void g_wake(void) { pthread_mutex_lock(&G_MX); pthread_cond_broadcast(&G_CV); pthread_mutex_unlock(&G_MX); }
static void g_wait_allow(int seen) { g_wait_ms(&G_ALLOW, seen, 4); }
static void g_wake_allow(void) { g_wake(); }
static void g_wait_go(void) { g_wait_ms(&G_GO, 0, 100); }
static void g_wake_go(void) { g_wake(); }
#endif
static void g_check_stop(void) { if (__atomic_load_n(&G_STOP, __ATOMIC_SEQ_CST)) longjmp(G_STOPJ, 1); }
static void g_sleep_forever(void) { G_WAIT = 1; for (;;) { g_check_stop(); g_wait_allow(__atomic_load_n(&G_ALLOW, __ATOMIC_SEQ_CST)); } }
/* the end of a frame in the thread: wait for the page's permit, unless the sound's reserve is under the low mark */
static void g_pace(void) {
    if (G_ERR || G_END) g_sleep_forever();
    for (;;) {
        g_check_stop();
        int allow = __atomic_load_n(&G_ALLOW, __ATOMIC_SEQ_CST);
        if (G_DONE < allow) break;
        int32_t rd = __atomic_load_n(&G_ARD, __ATOMIC_SEQ_CST), lo = __atomic_load_n(&G_ALOW, __ATOMIC_SEQ_CST);
        if (rd >= 0 && lo > 0 && G_AWT - rd < lo) break;
        G_WAIT = 1; g_wait_allow(allow); G_WAIT = 0;
    }
}
void host_wait_loop(uint32_t pc, uint32_t addr) { (void)pc; (void)addr; }
#else
#ifdef ENGINE_ASYNC
EM_ASYNC_JS(void, js_wait, (void), { await new Promise((res) => { Module.__engineResume = res; }); Module.__engineResume = null; });
#else
static jmp_buf G_STOPJ;
static void js_wait(void) { longjmp(G_STOPJ, 1); }        /* natively the run ends where the page would wait */
#endif
/* WAIT_LOOP of the translation: the game waits for the beam / a counter; here it sleeps when it is ahead of the page */
void host_wait_loop(uint32_t pc, uint32_t addr) {
    (void)pc; (void)addr;
    while (G_DONE >= G_ALLOW || G_ERR || G_END) { G_WAIT = 1; js_wait(); }
    G_WAIT = 0;
}
#endif
/* inputs at the start of a frame: keys bits 1 R 2 L 4 U 8 D 16 F on port 1 (JOY1DAT, fire = CIA-A PRA bit 7), keys2 on
 * port 0 (-1 = none); a raw key as the keyboard sends it (~((code << 1) | released) into SDR, SP in ICR) */
static void e_apply_keys(void) {
    if (E_KEYMODE == 1) E_KEYS = ((G_DONE + E_KEYBASE - 1) / 40) % 2 ? 4 : 1;   /* the check's pattern (arek_host_engine_check.js); E_KEYBASE (1.17.0): the frames before a loaded state, the pattern goes on */
    int k = E_KEYS, r = k & 1, l = (k >> 1) & 1, u = (k >> 2) & 1, d = (k >> 3) & 1, f = (k >> 4) & 1;
    H_JOY1 = (uint16_t)((r << 1) | (r ^ d) | (l << 9) | ((l ^ u) << 8));
    H_CIAA_PRA = (uint8_t)((H_CIAA_PRA & 0x7f) | (f ? 0 : 0x80));
    if (E_KEYS2 >= 0) {
        k = E_KEYS2; r = k & 1; l = (k >> 1) & 1; u = (k >> 2) & 1; d = (k >> 3) & 1; f = (k >> 4) & 1;
        H_JOY0 = (uint16_t)((r << 1) | (r ^ d) | (l << 9) | ((l ^ u) << 8));
        H_CIAA_PRA = (uint8_t)((H_CIAA_PRA & 0xbf) | (f ? 0 : 0x40));
    }
    unsigned kr = E_KQ_R;
    if (E_KBD) {                                   /* 1.0.66: every waiting event to the keyboard (host_key: the serial port, the handshake, its queue) */
        while (kr != __atomic_load_n(&E_KQ_W, __ATOMIC_SEQ_CST)) {
            int v = E_KQ[kr % E_KEYQ]; __atomic_store_n(&E_KQ_R, ++kr, __ATOMIC_SEQ_CST);
            host_key(v & 0x7f, (v & 0x100) != 0, h_abs());
        }
        return;
    }
    if (kr != __atomic_load_n(&E_KQ_W, __ATOMIC_SEQ_CST)) {
        int v = E_KQ[kr % E_KEYQ], c = v & 0x7f; __atomic_store_n(&E_KQ_R, kr + 1, __ATOMIC_SEQ_CST);
        H_CIAA_SDR = (uint8_t)~((c << 1) | ((v & 0x100) ? 0 : 1)); H_CIAA_ICR |= 0x08; h_cia_raise(0); }   /* 1.0.12: SP in ICR raises PORTS when the game enabled it (Turrican II KIT-GAPS 19) */
}
static volatile double E_GAIN[8][2];                     /* 1.0.93: engine_aud_gain - the page's mixer, taken at the next frame's start */
static volatile int E_GAIN_PEND = 0;
static volatile double E_MIX[HOST_AUD_GROUPS];               /* 1.0.93: engine_aud_mix - the groups' levels, taken at the next frame's start */
static volatile uint64_t E_MIX_PEND = 0;
static volatile double E_BASE = 1; static volatile int E_BASE_PEND = 0;   /* 1.0.94: engine_aud_mix(-1, level) */
static uint64_t G_AUDH = 1469598103934665603ULL; static long G_AUDS = 0; static int G_AUDHASH = 0;   /* 1.0.93: --audhash */
static int E_SAVE_AT = -1; int engine_save(void);          /* 1.17.0: the native check's --save F - asked when F frames are done */
static FILE *G_AUDOUT = 0;                                /* 1.0.93: --audout FILE - every sample, stereo int16 little-endian */
static volatile int E_FAST_PEND = 0;                      /* 1.18.0: engine_fast_load - 1 on, 2 off, taken at a frame's start */
static volatile int E_CPU_PEND = 0, E_DAC_PEND = 0, E_PIC_PEND = 0;   /* E_DAC_PEND: 1 = the Amiga's converter, 2 = the monitor; E_PIC_PEND: 1 = picture on, 2 = off */
static void e_frame_start(void) { e_apply_keys(); if (E_CPU_PEND) { H_CPU_NUM = E_CPU_PEND; E_CPU_PEND = 0; }
    if (E_FAST_PEND) { H_FASTLOAD = E_FAST_PEND == 1; E_FAST_PEND = 0; }
    { int pend = __atomic_exchange_n(&E_GAIN_PEND, 0, __ATOMIC_SEQ_CST);   /* 1.0.93: the gains ramp across this frame */
      for (int c = 0; c < 8; c++) if (pend & (1 << c)) ara_gain_to(c, E_GAIN[c][0], E_GAIN[c][1]); }
    { uint64_t pend = __atomic_exchange_n(&E_MIX_PEND, 0, __ATOMIC_SEQ_CST);   /* 1.0.93: the mixer's groups */
      for (int g = 0; g < HOST_AUD_GROUPS; g++) if (pend & (1ULL << g)) host_aud_mix(g, E_MIX[g]);
      if (__atomic_exchange_n(&E_BASE_PEND, 0, __ATOMIC_SEQ_CST)) host_aud_base(E_BASE); }
    if (E_PIC_PEND) { ARD_PICTURE = E_PIC_PEND == 1; E_PIC_PEND = 0; } }   /* 1.0.86: a whole frame with or without its picture */
/* the frame is drawn (ARD_PIX): its screenshot, its samples into the ring, its record; the page may now read them */
static void e_frame_done(void) {
    int n = G_DONE; GFr *f = &G_FR[n % G_NFR];
    if (E_DAC_PEND) { if (E_DAC_PEND == 1) ard_pal_dac(); else ard_pal_init(); E_DAC_PEND = 0; }   /* in the engine's thread, between two pictures */
    if (ARD_PICTURE) ard_to_rgb();                        /* 1.0.86: engine_picture(0) - the page draws from the game's state */
    ara_until(H_PAULA.frame_base + (double)H_LINES * HOST_HPOS);
    f->frame = H_FRAME0 + H_FRAME; f->led = H_LED_OFF < 0 ? -1 : !H_LED_OFF; f->aud0 = G_AW; f->naud = ARA_N;
    for (int i = 0; i < ARA_N; i++) { int w = (G_AW + i) % G_AUDN; G_AUD[2 * w] = ARA_BUF[2 * i]; G_AUD[2 * w + 1] = ARA_BUF[2 * i + 1]; }
    if (G_AUDOUT && ARA_N) fwrite(ARA_BUF, 4, (size_t)ARA_N, G_AUDOUT);
    if (G_AUDHASH) for (int i = 0; i < 2 * ARA_N; i++) { uint16_t v = (uint16_t)ARA_BUF[i]; G_AUDH = (G_AUDH ^ (v & 0xff)) * 1099511628211ULL; G_AUDH = (G_AUDH ^ (v >> 8)) * 1099511628211ULL; G_AUDS++; }
    G_AW = (G_AW + ARA_N) % G_AUDN; __atomic_store_n(&G_AWT, G_AWT + ARA_N, __ATOMIC_SEQ_CST); ARA_N = 0;
    if (G_HASHON) g_hash_now();
#ifdef ENGINE_FRAME_RECORD
    ENGINE_FRAME_RECORD(n);                               /* 1.0.16: the project's record of frame n (a scene record for wb-scene) into
                                                             its own ring slot n % engine_nfr(), BEFORE the frame is published */
#endif
    if (E_SAVE_AT >= 0 && n + 1 >= E_SAVE_AT) { E_SAVE_AT = -1; engine_save(); }
    __atomic_store_n(&G_DONE, n + 1, __ATOMIC_SEQ_CST);  /* the game sleeps at its next wait loop (a thread: here) */
#ifdef ENGINE_THREAD
    g_pace();
#endif
}

API uint8_t *engine_alloc(int n) { return (uint8_t *)malloc((size_t)(n > 0 ? n : 1)); }
/* the packed state (arek host pack): 0 = ready for engine_run */
API int engine_init(const uint8_t *p, int n) {
    static const char magic[] = "AREKSTATE1";
    if (n < 11 + 2 * 0x80000 + 0x200 + 2 || memcmp(p, magic, 10)) return -1;
    const uint8_t *end = p + n; p += 11;
    memcpy(MEM, p, MEMSZ < 0x80000 ? MEMSZ : 0x80000); p += 0x80000;
#if SLOWSZ
    memcpy(SLOW, p, SLOWSZ < 0x80000 ? SLOWSZ : 0x80000);
#endif
    p += 0x80000;
    for (int i = 0; i < 0x100; i++) CREG[i] = (uint16_t)((p[2 * i] << 8) | p[2 * i + 1]);
    p += 0x200;
    if (!memchr(p, 0, (size_t)(end - p))) return -2;
    const char *st = (const char *)p; int k = 0, used;
    memset(&E_M, 0, sizeof E_M);
    unsigned sr, intreq, entry, pra = 0xfe, sdr = 0, icr = 0, j0 = 0, j1 = 0, pot = 0x5500; double t0; long fr0 = 0;
    for (int i = 0; i < 8; i++) { if (sscanf(st + k, "%x%n", &E_M.d[i], &used) != 1) return -3; k += used; }
    for (int i = 0; i < 8; i++) { if (sscanf(st + k, "%x%n", &E_M.a[i], &used) != 1) return -3; k += used; }
    if (sscanf(st + k, "%x %lf %x %x%n", &sr, &t0, &intreq, &entry, &used) != 4) return -3;
    k += used;
    if (sscanf(st + k, "%x %x %x %x %x %x%n", &pra, &sdr, &icr, &j0, &j1, &pot, &used) == 6) {
        k += used; H_CIAA_PRA = (uint8_t)pra; H_CIAA_SDR = (uint8_t)sdr; H_CIAA_ICR = (uint8_t)icr;
        H_JOY0 = (uint16_t)j0; H_JOY1 = (uint16_t)j1; H_POTGOR = (uint16_t)pot;
        if (sscanf(st + k, "%ld%n", &fr0, &used) == 1) { H_FRAME0 = fr0; k += used; }
    }
    unsigned cia[16]; int ncia = 0;
    while (ncia < 16 && sscanf(st + k, "%x%n", &cia[ncia], &used) == 1) { ncia++; k += used; }
    sr_set(&E_M, sr, 1); H_INTREQ = (uint16_t)intreq; H_LED_OFF = (pra >> 1) & 1;
    E_ENTRY = entry; E_RESUME_PC = 0; H_RESUME = 0; H_SAVE_REQ = 0;
    H_LOF0 = -1; H_CLOCK0 = -1; host_lof_state(st); host_clock_state(st);   /* 1.5.3: the captured field and master clock (before host_init) */
    host_init(t0);
    if (ncia == 16) host_cia_state(cia);
    host_sp_state(&E_M, st);                                       /* 1.4.0: user and supervisor stacks */
    { const char *dv = strstr(st, "@drive"); if (dv) host_drive_state(dv); }
    host_tod_state(st);                                            /* 1.7.5: the CIAs' TOD counters */
    host_copper_state(st);                                         /* 1.11.1: the Copper where the capture found it */
    host_audio_state(st);                                          /* 1.0.60: Paula's channels of a capture */
    host_display_init();
    h_frame_cb = e_frame_start; h_frame_done_cb = e_frame_done;
    G_DONE = 0; G_END = 0; G_WAIT = 0; G_ERR = 0; G_AW = 0;
    E_KQ_R = 0; E_KQ_W = 0;
    if (E_PIC_PEND) { ARD_PICTURE = E_PIC_PEND == 1; E_PIC_PEND = 0; }   /* 1.0.86: engine_picture before the state - the first (partial) frame too */
    __atomic_store_n(&G_AWT, 0, __ATOMIC_SEQ_CST); __atomic_store_n(&G_ARD, -1, __ATOMIC_SEQ_CST);   /* with G_AW: the worklet's place is count % n */
    return 0;
}
/* 1.17.0: what the page counts starts anew behind engine_load, as behind engine_init */
__attribute__((unused)) static void e_page_reset(void) {
    G_DONE = 0; G_END = 0; G_WAIT = 0; G_ERR = 0; G_AW = 0; E_KQ_R = 0; E_KQ_W = 0;
    __atomic_store_n(&G_AWT, 0, __ATOMIC_SEQ_CST); __atomic_store_n(&G_ARD, -1, __ATOMIC_SEQ_CST);
}
API int engine_set_disk(int n, const uint8_t *p, int len) { return ahd_set(n, p, len); }

/* ---- 1.17.0 (Alien Breed Tower Assault): the game's state as a block of bytes ----
 * engine_save() asks; the engine takes the state the next time the game's main context reaches a save point - an address
 * of ENGINE_SAVE_PCS (arek host engine --save-pc), a routine's entry the translation can be entered at - and
 * engine_saved() gives the block's size (engine_save_data, engine_save_free). The block is every variable of the state
 * region as it stood (arek_state.h: the 68000, the memory, every model of the kit in the middle of whatever it was doing,
 * the project's own) and the registers; the disk images are not in it. engine_load(block) while the engine is stopped
 * (engine_stop, engine_parked) puts it all back; engine_run goes on in the save point's routine, the tick of its first
 * instruction behind the boundary where the state was taken, with an empty native stack - the 68000's stack says where
 * the routine returns to (ENGINE_DYNAMIC). What the page counts starts anew as after engine_init (engine_done from 0,
 * the sound ring from its start). A state belongs to one build of the engine: another build refuses it (-2). Natively
 * a state is valid in the process that made it (the variables hold addresses); in WebAssembly in every session of the
 * same engine_mt.wasm. Not in the coroutine build, not with tasks (AREK_RESUME), not without clang: engine_save -1. */
#if defined(AREK_STATE_ACTIVE) && defined(ENGINE_SAVE_PCS) && !defined(AREK_RESUME)
#define ENGINE_SAVE_ON 1
static const uint32_t E_SAVE_PCS[] = { ENGINE_SAVE_PCS };
#if defined(__EMSCRIPTEN__) || defined(__wasm__)
extern const unsigned AREK_ST_OFF, AREK_ST_SIZE;           /* arek_state_tab.c: the build writes it from this file's object (the anchor's place in its segment, the segment's size) */
extern const unsigned long long AREK_ST_BUILD;             /* ... and the object's hash: the same sources built again take the same states */
#define E_BUILD_SEED (&AREK_ST_BUILD), sizeof AREK_ST_BUILD
static int e_ranges(char **lo, size_t *len) { lo[0] = &AREK_ST_ANCHOR - AREK_ST_OFF; len[0] = AREK_ST_SIZE; return 1; }
#elif defined(__APPLE__)
extern char E_SB0[] __asm("section$start$__DATA$arek_sb"), E_SB1[] __asm("section$end$__DATA$arek_sb");
extern char E_SD0[] __asm("section$start$__DATA$arek_sd"), E_SD1[] __asm("section$end$__DATA$arek_sd");
static int e_ranges(char **lo, size_t *len) { lo[0] = E_SB0; len[0] = (size_t)(E_SB1 - E_SB0); lo[1] = E_SD0; len[1] = (size_t)(E_SD1 - E_SD0); return 2; }
#else
extern char __start_arek_sb[], __stop_arek_sb[], __start_arek_sd[], __stop_arek_sd[];
static int e_ranges(char **lo, size_t *len) { lo[0] = __start_arek_sb; len[0] = (size_t)(__stop_arek_sb - __start_arek_sb);
    lo[1] = __start_arek_sd; len[1] = (size_t)(__stop_arek_sd - __start_arek_sd); return 2; }
#endif
#ifndef E_BUILD_SEED
static const char E_BUILD_AT[] = __DATE__ " " __TIME__;    /* natively a state lives in the process that made it anyway */
#define E_BUILD_SEED E_BUILD_AT, sizeof E_BUILD_AT
#endif
typedef struct { char magic[12]; uint32_t pc, nr, m68, done; uint64_t build, len[2], disk; int64_t frame; } ESaveHead;
static volatile int E_SAVE_N = 0; static uint8_t *volatile E_SAVE_BUF = 0;
static uint64_t e_fnv(uint64_t h, const void *p, size_t n) { const uint8_t *b = (const uint8_t *)p; for (size_t i = 0; i < n; i++) { h ^= b[i]; h *= 0x100000001b3ull; } return h; }
static uint64_t e_build_id(const size_t *len, int nr) {
    uint64_t h = e_fnv(0xcbf29ce484222325ull, E_BUILD_SEED);
    for (int i = 0; i < nr; i++) { uint64_t v = len[i]; h = e_fnv(h, &v, sizeof v); }
    uint32_t m = (uint32_t)sizeof(M68); return e_fnv(h, &m, sizeof m);
}
static uint64_t e_disk_id(void) { return AHD_IMG[0] ? e_fnv(0xcbf29ce484222325ull, AHD_IMG[0], (size_t)AHD_LEN[0]) : 0; }
/* the engine's own thread, at an instruction's boundary (tick_hook): the state as it stands, if this is a save point */
static void e_save_cb(M68 *m, uint32_t pc) {
    int hit = 0; for (unsigned i = 0; i < sizeof E_SAVE_PCS / sizeof E_SAVE_PCS[0]; i++) hit |= E_SAVE_PCS[i] == pc;
    if (!hit || m != &E_M || H_IRQ_DEPTH || H_JDEPTH) return;      /* the main context only: a handler's native frames cannot be made again */
    H_SAVE_REQ = 0;                                                 /* before the copy: a loaded state does not ask again */
    char *lo[2]; size_t len[2] = { 0, 0 }; int nr = e_ranges(lo, len);
    ESaveHead h; memset(&h, 0, sizeof h); memcpy(h.magic, "AREKSAVE1", 10);
    h.pc = pc; h.nr = (uint32_t)nr; h.m68 = (uint32_t)sizeof(M68); h.build = e_build_id(len, nr); h.len[0] = len[0]; h.len[1] = len[1];
    h.disk = e_disk_id(); h.frame = (int64_t)(H_FRAME0 + H_FRAME); h.done = (uint32_t)G_DONE;
    size_t total = sizeof h + sizeof(M68) + len[0] + len[1];
    uint8_t *b = (uint8_t *)malloc(total); if (!b) return;
    uint8_t *q = b; memcpy(q, &h, sizeof h); q += sizeof h; memcpy(q, &E_M, sizeof(M68)); q += sizeof(M68);
    for (int i = 0; i < nr; i++) { char *volatile src = lo[i]; memcpy(q, src, len[i]); q += len[i]; }
    uint8_t *old = E_SAVE_BUF; E_SAVE_BUF = b; free(old);
    __atomic_store_n(&E_SAVE_N, (int)total, __ATOMIC_SEQ_CST);
}
API int engine_save(void) { __atomic_store_n(&E_SAVE_N, 0, __ATOMIC_SEQ_CST); h_save_cb = e_save_cb; H_SAVE_REQ = 1; return 0; }
API int engine_saved(void) { return __atomic_load_n(&E_SAVE_N, __ATOMIC_SEQ_CST); }
API uint8_t *engine_save_data(void) { return E_SAVE_BUF; }
API void engine_save_free(void) { H_SAVE_REQ = 0; uint8_t *old = E_SAVE_BUF; __atomic_store_n(&E_SAVE_N, 0, __ATOMIC_SEQ_CST); E_SAVE_BUF = 0; free(old); }   /* also takes a request back that no save point has answered */
/* 16 hex digits that name this build's states (a key for the page's store): a state of another id is refused */
API const char *engine_save_id(void) { static char id[17]; char *lo[2]; size_t len[2] = { 0, 0 }; int nr = e_ranges(lo, len);
    snprintf(id, sizeof id, "%016llx", (unsigned long long)e_build_id(len, nr)); return id; }
/* 0 = loaded; -1 = not a state (or cut off), -2 = a state of another build, -3 = the engine runs (engine_stop first).
 * The disks are the page's: set them (engine_set_disk, a project's own insert) before engine_run - the drive takes the
 * image it finds then as the disk that was in it, no disk change. engine_load_disk() = 1 when the image in DF0 is, byte
 * for byte, the one that was there when the loaded state was taken. */
static uint64_t E_LOAD_DISK = 0;
API int engine_load_disk(void) { return E_LOAD_DISK == e_disk_id(); }
API int engine_load(const uint8_t *p, int n) {
    ESaveHead h; char *lo[2]; size_t len[2] = { 0, 0 }; int nr = e_ranges(lo, len);
    if (!p || n < (int)sizeof h) return -1;
    memcpy(&h, p, sizeof h);
    if (memcmp(h.magic, "AREKSAVE1", 10)) return -1;
    if (h.build != e_build_id(len, nr) || h.nr != (uint32_t)nr || h.m68 != sizeof(M68) || h.len[0] != len[0] || h.len[1] != len[1]) return -2;
    if ((size_t)n != sizeof h + sizeof(M68) + len[0] + len[1]) return -1;
#ifdef ENGINE_THREAD
    if (G_RUN && !__atomic_load_n(&G_PARK, __ATOMIC_SEQ_CST)) return -3;
#endif
    const uint8_t *q = p + sizeof h; memcpy(&E_M, q, sizeof(M68)); q += sizeof(M68);
    for (int i = 0; i < nr; i++) { char *volatile dst = lo[i]; memcpy(dst, q, len[i]); q += len[i]; }
    H_RESUME = 1; H_SAVE_REQ = 0; h_save_cb = e_save_cb; E_RESUME_PC = h.pc;
#ifdef JMP_TO
    JMP_LOOP = 0; JMP_PEND = 0;                        /* the runtime's jump loop mirrors the native stack, which is empty now */
#endif
#ifdef HOST_FLOPPY
    HFL.gen_on = 0; HFL.tvalid = 0;                    /* the image the drive finds in DF0 when it next looks is the disk that was in it: no disk change, the track encoded again */
#endif
    e_page_reset(); E_LOAD_DISK = h.disk;
    return 0;
}
#else
API int engine_save(void) { return -1; }
API int engine_saved(void) { return 0; }
API uint8_t *engine_save_data(void) { return 0; }
API void engine_save_free(void) {}
API const char *engine_save_id(void) { return ""; }
API int engine_load_disk(void) { return 0; }
API int engine_load(const uint8_t *p, int n) { (void)p; (void)n; return -4; }
#endif
static void g_game(void) {
#ifdef AREK_RESUME
    TASK_RUN(&E_M, HOST_ENTRY(&E_M), H_IRQ_DEPTH = 0);
#else
    { uint32_t rp = E_RESUME_PC; E_RESUME_PC = 0;
      if (rp) call_addr(&E_M, rp); else HOST_ENTRY(&E_M); }  /* 1.17.0: a loaded state - the routine of its save point, its first tick goes on behind the boundary (H_RESUME) */
#endif
#ifdef ENGINE_DYNAMIC
    for (;;) { uint32_t next = ((uint32_t)rd16_raw(E_M.a[7] - 4) << 16) | rd16_raw(E_M.a[7] - 2); call_addr(&E_M, next); }
#endif
}
#ifdef ENGINE_THREAD
#ifndef ENGINE_STACK
#define ENGINE_STACK (8u << 20)
#endif
static void *g_thread(void *arg) {
    (void)arg;
    for (;;) {
        if (!setjmp(G_STOPJ)) { g_game(); G_END = 1; g_sleep_forever(); }
        G_WAIT = 0; __atomic_store_n(&G_PARK, 1, __ATOMIC_SEQ_CST);
        while (!__atomic_load_n(&G_GO, __ATOMIC_SEQ_CST)) g_wait_go();
        __atomic_store_n(&G_GO, 0, __ATOMIC_SEQ_CST); __atomic_store_n(&G_STOP, 0, __ATOMIC_SEQ_CST); __atomic_store_n(&G_PARK, 0, __ATOMIC_SEQ_CST);
    }
    return 0;
}
/* after engine_init (and the disks): the first run creates the thread, a later one (after engine_stop and engine_parked)
 * wakes it; returns at once */
API int engine_run(void) {
    if (G_RUN && !G_PARK) return -1;
    if (G_RUN) { __atomic_store_n(&G_GO, 1, __ATOMIC_SEQ_CST); g_wake_go(); return 0; }
    G_RUN = 1; pthread_t t; pthread_attr_t *ap = 0;
#ifndef __EMSCRIPTEN__
    /* 1.20.1 (Turrican II): the game's thread gets the stack a main thread has. The default of a thread is 512 KB on
     * macOS and iOS (8 MB on Linux, and DEFAULT_PTHREAD_STACK_SIZE of the WebAssembly build is 8 MB): a game with deep
     * calls ran natively without --thread and not with it. -DENGINE_STACK=bytes for another size */
    pthread_attr_t at; int have = !pthread_attr_init(&at);
    if (have && !pthread_attr_setstacksize(&at, (size_t)(ENGINE_STACK))) ap = &at;
#endif
    int err = pthread_create(&t, ap, g_thread, 0);
#ifndef __EMSCRIPTEN__
    if (have) pthread_attr_destroy(&at);
#endif
    if (err) { G_RUN = 0; return -2; }
    pthread_detach(t); return 0;
}
API void engine_stop(void) { __atomic_store_n(&G_STOP, 1, __ATOMIC_SEQ_CST); g_wake_allow(); }
API int engine_parked(void) { return !G_RUN || __atomic_load_n(&G_PARK, __ATOMIC_SEQ_CST); }
API int engine_threaded(void) { return 1; }
#else
/* after engine_init (and the disks): the game from its entry; async it returns only when the game ends, natively when
 * it would wait for the page */
API int engine_run(void) {
    g_game();
    G_END = 1;
    for (;;) { G_WAIT = 1; js_wait(); }
    return 0;
}
API void engine_stop(void) {}
API int engine_parked(void) { return 0; }
API int engine_threaded(void) { return 0; }
#endif
/* 1.23.0: waiting = asleep with nothing allowed. The flag alone stays set between engine_allow() and the thread's waking, so a
 * page that asked right after its permit (WBLONGRUN.done() of a replay: release, then wait until the engine waits) took the
 * frame count from before the permit - `arek web fidelity` then counted a game slower than it was */
API int engine_waiting(void) { return G_WAIT && (G_ERR || G_END || G_DONE >= __atomic_load_n(&G_ALLOW, __ATOMIC_SEQ_CST)); }
API int engine_ended(void) { return G_END; }
API uint32_t engine_error(void) { return G_ERR; }
API int engine_done(void) { return __atomic_load_n(&G_DONE, __ATOMIC_SEQ_CST); }
API int engine_nfr(void) { return G_NFR; }              /* 1.0.16: the ring's length - a project's own record ring uses the same */
API void engine_allow(int n) { __atomic_store_n(&G_ALLOW, n, __ATOMIC_SEQ_CST);
#ifdef ENGINE_THREAD
    g_wake_allow();
#endif
}
API volatile int32_t *engine_aud_written(void) { return &G_AWT; }   /* the AudioWorklet over shared memory: samples written */
API volatile int32_t *engine_aud_read(void) { return &G_ARD; }      /* ... and read (the worklet writes it) */
API void engine_aud_low(int samples) { __atomic_store_n(&G_ALOW, samples, __ATOMIC_SEQ_CST); }   /* under it the thread computes on */
API void engine_keys(int k) { E_KEYS = k; }
API void engine_keys2(int k) { E_KEYS2 = k; }
API void engine_key(int code, int down) {
    unsigned w = __atomic_load_n(&E_KQ_W, __ATOMIC_SEQ_CST);
    if (w - __atomic_load_n(&E_KQ_R, __ATOMIC_SEQ_CST) >= E_KEYQ) return;      /* 32 events behind: the newest is dropped */
    E_KQ[w % E_KEYQ] = (code & 0x7f) | (down ? 0x100 : 0); __atomic_store_n(&E_KQ_W, w + 1, __ATOMIC_SEQ_CST);
}
/* 1.0.66 (SWIV, the second player on the keyboard): 1 = engine_key's events go through the host's keyboard as the
 * lines of host_trace do since 1.0.65 (K<hh> / k<hh>) - all that wait at the frame's start, in their order: the code
 * reaches SDR 1610 colour clocks later, the next one after the game's handshake. A recording of the page then replays
 * in the original with the same lines. 0 (the default) = as before: one event a frame straight into SDR. */
API void engine_keyboard(int on) { E_KBD = on; }
API double engine_fr_frame(int n) { return n < 0 ? -1 : (double)G_FR[n % G_NFR].frame; }
API int engine_fr_aud0(int n) { return G_FR[n % G_NFR].aud0; }
API int engine_fr_naud(int n) { return G_FR[n % G_NFR].naud; }
API int engine_fr_led(int n) { return G_FR[n % G_NFR].led; }
API int16_t *engine_aud_ring(void) { return G_AUD; }
API int engine_aud_size(void) { return G_AUDN; }
API uint8_t *engine_rgb(void) { return ARD_RGB; }           /* the last frame: 716 x 285 RGB24 */
/* 1.0.66 (SWIV, Xenon 2): the colours of engine_rgb from the next finished frame on (the first too) - 1 = as the Amiga's converter gives
 * them (a component * 17, what wb-scene's x17 draws in Enhanced), 0 = vAmiga's monitor (the default: what a screenshot
 * of the emulator holds, darker by 25 of 255 on average). The picture is in the engine's hash: a tool that compares
 * with the page sets the same. It stays over engine_init. */
API void engine_dac(int on) { E_DAC_PEND = on ? 1 : 2; }
/* 1.0.86 (SWIV KIT-GAPS 19): 0 = from the next frame the engine starts on (after engine_run(n) the coroutine may be in frame n + 1
 * already: then from n + 2; before engine_init: from the first, partial frame) no picture (no pixels, no RGB: ~70 % of the engine's work in SWIV) while the
 * Copper, the DMA slots, the sprite lines and the scene hooks run on - for a page that draws from the game's state; 1 = the picture
 * again from the next whole frame; -1 = ask. Returns the picture's state now (a pending change counts from the next frame). */
API int engine_picture(int on) { if (on >= 0) E_PIC_PEND = on ? 1 : 2; return ARD_PICTURE; }
/* 1.0.93 (SWIV, the user 2026-11-18: a sound mixer): channel ch's place in the stereo picture - 0-3 Paula, 4-7 the host's voices
 * (arek_host.h host_voice_*): left and right gain (the Amiga's wiring = 1/0 or 0/1; 0 silences, up to 2 = +6 dB). Taken at the
 * next frame's start and ramped linearly across that frame (no click); a gain above 1 or a sounding voice puts the
 * compressor-limiter in (arek_audio.h) - without them the output is bit for bit the plain mix. Call it at most once a
 * frame per channel. engine_aud_limit_min(): the lowest gain the limiter applied since the start (1 = never). */
API void engine_aud_gain(int ch, double l, double r) {
    ch &= 7; E_GAIN[ch][0] = l < 0 ? 0 : l > 4 ? 4 : l; E_GAIN[ch][1] = r < 0 ? 0 : r > 4 ? 4 : r;
    __atomic_or_fetch(&E_GAIN_PEND, 1 << ch, __ATOMIC_SEQ_CST);
}
API double engine_aud_limit_min(void) { return ARA_LIMIT_MIN; }
/* 1.0.93: the level of the game's sound kind `group` (0-63, arek_host.h host_aud_tag: the game's hook tags each sound at
 * its start) - 0 silences, 1 as the game, up to 4; taken at the next frame's start, also for the sounds of it playing now.
 * A level above 1 puts the limiter in. engine_aud_counts(): int32[64][3] - per group the sounds played on Paula, on the host's
 * voices, and dropped (counters since the start; the page lights a group when its counts move). 1.0.94: group -1 = every
 * channel's base level (tagged or not) - a page's headroom in Enhanced. */
API void engine_aud_mix(int group, double level) {
    if (group == -1) { E_BASE = level < 0 ? 0 : level > 4 ? 4 : level; __atomic_store_n(&E_BASE_PEND, 1, __ATOMIC_SEQ_CST); return; }
    if (group < 0 || group >= HOST_AUD_GROUPS) return;
    E_MIX[group] = level < 0 ? 0 : level > 4 ? 4 : level;
    __atomic_or_fetch(&E_MIX_PEND, 1ULL << group, __ATOMIC_SEQ_CST);
}
API int32_t *engine_aud_counts(void) { return &H_AUDCOUNT[0][0]; }
API int engine_rgb_w(void) { return ARD_SHOT_W; }
API int engine_rgb_h(void) { return ARD_SHOT_H; }
API uint16_t *engine_pix(void) { return &ARD_PIX[0][0]; }   /* 12-bit colours, ARD_LINES x ARD_WIDTH */
API int engine_pix_w(void) { return ARD_WIDTH; }
API int engine_pix_h(void) { return ARD_LINES; }
API int engine_led(void) { return H_LED_OFF < 0 ? -1 : !H_LED_OFF; }
/* 1.16.3 (Shadow of the Beast III, KIT-GAP G18): a copy of chip RAM (len bytes from 0) made at the frame's end gets the Copper
 * list's words back as the Copper read them in that frame (a word the CPU changed after its fetch is a frame early in the
 * copy); returns how many words that were. In the engine's own thread at the frame's end - ENGINE_FRAME_RECORD - or while the
 * engine is parked: the record is the running frame's. engine_cop_words: the words the Copper fetched (and those lost to a
 * full record: more than ARD_COPSEEN). */
API int engine_cop_seen(uint8_t *copy, int len) { return copy && len > 0 ? ard_cop_restore(copy, (uint32_t)len) : 0; }
API int engine_cop_words(void) { return ARD_CS_N + (int)ARD_CS_LOST; }
API double engine_frame_no(void) { return (double)(H_FRAME0 + H_FRAME); }
API int engine_peek8(uint32_t a) { if (a < MEMSZ) return MEM[a];
#if SLOWSZ
    if (a - SLOWBASE < SLOWSZ) return SLOW[a - SLOWBASE];
#endif
    return -1; }
/* 1.0.51: the CPU's speed from the next frame's start on - n sixteenths of the 68000's time per instruction (16 = the
 * original, 8 = twice as fast; 2 to 16). Deterministic by frame: the page sets it between frames, as a key. */
API int engine_cpu_speed(int n) { if (n < 2 || n > 16) return -1; E_CPU_PEND = n; return 0; }
/* 1.18.0: fast loading. engine_fast_load(1): from the next frame the drive needs no time to speed up, to settle or
 * to pass a track under the head (arek_host_floppy.h hfl_fast) and a replaced loader spends none (host_spend) - the
 * game's own work on what it read stays, and a page runs that without the clock (wb-takt's turbo) while
 * engine_loading() says so: bit 0 the drive's motor runs, 1 a disk read is under way, 2 a word came from the disk in
 * the last 50 frames, 3 a replaced routine spends the original's time, 4 the project says so (ENGINE_LOADING, a
 * function of its own: a level being set up behind the last read). The motor alone is no sign of loading - a game may
 * leave it running at a prompt. engine_disk_idle(): frames since the last word from the disk. */
API void engine_fast_load(int on) { E_FAST_PEND = on ? 1 : 2; }
#ifdef ENGINE_LOADING
int ENGINE_LOADING(void);
#endif
API int engine_disk_idle(void) { long d = H_FRAME0 + H_FRAME - H_DISK_LAST; return d > 1000000 ? 1000000 : (int)d; }
API int engine_loading(void) {
    int r = 0;
#ifdef HOST_FLOPPY
    if (HFL.motor) r |= 1;
    if (HFL.state) r |= 2;
#endif
    if (engine_disk_idle() <= 50) r |= 4;
    if (H_SPEND_ON) r |= 8;
#ifdef ENGINE_LOADING
    if (ENGINE_LOADING()) r |= 16;
#endif
    return r;
}
API void engine_poke8(uint32_t a, int v) { if (a < MEMSZ) MEM[a] = (uint8_t)v;
#if SLOWSZ
    else if (a - SLOWBASE < SLOWSZ) SLOW[a - SLOWBASE] = (uint8_t)v;
#endif
}
API double engine_disk_reads(void) { return (double)AHD_READS; }
API double engine_disk_fails(void) { return (double)AHD_FAIL; }
/* FNV-1a 64 of the last frame's picture and the chip RAM at the frame's end (engine_hash_on(1): taken in every frame's
 * end, so the coroutine - which runs on to its next wait loop - and the thread - which stops at the frame's end - agree);
 * the native and the wasm builds must agree */
static char G_HASH[17] = "0000000000000000";
static void g_hash_now(void) {
    uint64_t h = 0xcbf29ce484222325ull;
    if (ARD_PICTURE) for (size_t i = 0; i < sizeof ARD_RGB; i++) { h ^= ARD_RGB[i]; h *= 0x100000001b3ull; }   /* 1.0.86: without a picture the chip RAM only */
    for (size_t i = 0; i < MEMSZ; i++) { h ^= MEM[i]; h *= 0x100000001b3ull; }
    snprintf(G_HASH, sizeof G_HASH, "%016llx", (unsigned long long)h);
}
API void engine_hash_on(int on) { G_HASHON = on; }
API const char *engine_hash_hex(void) { if (!G_HASHON) g_hash_now(); return G_HASH; }

#if !defined(ENGINE_ASYNC) && !defined(ENGINE_LIB)
static uint8_t *rdall(const char *path, long *len) {
    FILE *f = fopen(path, "rb"); if (!f) { perror(path); exit(2); }
    fseek(f, 0, SEEK_END); *len = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = (uint8_t *)malloc((size_t)(*len > 0 ? *len : 1));
    if (*len > 0 && (long)fread(b, 1, (size_t)*len, f) != *len) { fprintf(stderr, "read %s\n", path); exit(2); }
    fclose(f); return b;
}
int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "arek_host_engine STATE.bin FRAMES [--disk N FILE]... [--keys alt|none] [--shot OUT.raw] [--dump CHIP.bin] [--no-picture] [--audhash] [--audout FILE] [--audmix K=LEVEL,...]\n"); return 2; }
    long len; uint8_t *st = rdall(argv[1], &len);
    int r = engine_init(st, (int)len);
    if (r) { fprintf(stderr, "engine_init %d\n", r); return 2; }
    int nframes = atoi(argv[2]); E_KEYMODE = 1; const char *shot = 0, *dump = 0; G_HASHON = 1; int twice = 0, disksum = 0;
#ifndef ENGINE_THREAD
    G_ALLOW = nframes;
#endif
    for (int i = 3; i < argc; i++) {
        if (!strcmp(argv[i], "--disk") && i + 2 < argc) { int n = atoi(argv[i + 1]); if (ahd_set_file(n, argv[i + 2])) { fprintf(stderr, "disk %s\n", argv[i + 2]); return 2; } i += 2; }
        else if (!strcmp(argv[i], "--keys") && i + 1 < argc) { E_KEYMODE = strcmp(argv[++i], "none") ? 1 : 0; }
        else if (!strcmp(argv[i], "--keyboard")) E_KBD = 1;   /* 1.0.66: --key events through the host's keyboard */
        else if (!strcmp(argv[i], "--key") && i + 1 < argc) { int code = 0, down = 1; sscanf(argv[++i], "%x:%d", &code, &down); engine_key(code, down); }   /* 1.0.43: a raw key event before the run (repeat) */
        else if (!strcmp(argv[i], "--twice")) twice = 1;       /* 1.0.43: the run, then a restart from the same state and the run again: two lines, the same hash */
        else if (!strcmp(argv[i], "--fast-load")) { H_FASTLOAD = 1; disksum = 1; }   /* 1.18.0: engine_fast_load(1) from the first frame; the `disk` line */
        else if (!strcmp(argv[i], "--disk-sum")) disksum = 1;   /* the `disk` line of a run with the drive's own time: words read and the hash of them and their places */
        else if (!strcmp(argv[i], "--save") && i + 1 < argc) E_SAVE_AT = atoi(argv[++i]);   /* 1.17.0: engine_save when so many frames are done; behind the run the state is put back and the rest runs again: `first` and `again` must be the same line */
        else if (!strcmp(argv[i], "--shot") && i + 1 < argc) shot = argv[++i];
        else if (!strcmp(argv[i], "--dump") && i + 1 < argc) dump = argv[++i];
        else if (!strcmp(argv[i], "--no-picture")) ARD_PICTURE = 0;   /* 1.0.86: engine_picture(0) from the first frame (the hash: chip RAM only) */
        else if (!strcmp(argv[i], "--audhash")) G_AUDHASH = 1;
        else if (!strcmp(argv[i], "--audmix") && i + 1 < argc) {   /* 1.0.94: K=LEVEL,... - engine_aud_mix before the run (K -1 = the base), the page's mixer natively */
            for (char *q = argv[++i]; q && *q; ) { int k; double lv; if (sscanf(q, "%d=%lf", &k, &lv) == 2) engine_aud_mix(k, lv); q = strchr(q, ','); if (q) q++; } }
        else if (!strcmp(argv[i], "--audout") && i + 1 < argc) { G_AUDOUT = fopen(argv[++i], "wb"); if (!G_AUDOUT) { fprintf(stderr, "--audout %s\n", argv[i]); return 2; } }   /* 1.0.93: a hash of every output sample (the sound bit for bit) */
    }
#ifdef ENGINE_THREAD
    if (engine_run()) { fprintf(stderr, "engine_run failed\n"); return 2; }
    for (int f = 0; f < nframes; f++) {                       /* the page's side: one frame at a time, as the Node check does */
        engine_allow(f + 1);
        for (int i = 0; i < 100000 && engine_done() < f + 1 && !G_ERR; i++) { struct timespec ts = { 0, 1000000 }; nanosleep(&ts, 0); }
        if (engine_done() < f + 1) { fprintf(stderr, "frame %d never came\n", f + 1); return 3; }
    }
#else
    if (!setjmp(G_STOPJ)) engine_run();
    if (twice) {
        printf("frames %d frame %ld hash %s\n", G_DONE, G_DONE ? G_FR[(G_DONE - 1) % G_NFR].frame : -1L, engine_hash_hex());
        if (engine_init(st, (int)len)) { fprintf(stderr, "engine_init (restart)\n"); return 2; }
        G_ALLOW = nframes; G_HASHON = 1;
        if (!setjmp(G_STOPJ)) engine_run();
    }
#endif
    if (G_ERR) fprintf(stderr, "unknown routine %06x\n", G_ERR);
#ifdef ENGINE_SAVE_ON
    if (engine_saved()) {                                   /* --save: the state back, the frames behind it again */
        ESaveHead sh; memcpy(&sh, engine_save_data(), sizeof sh);
        printf("saved %d bytes at pc %06x frame %lld after %u frames id %s\n", engine_saved(), (unsigned)sh.pc, (long long)sh.frame, (unsigned)sh.done, engine_save_id());
        printf("first frame %ld hash %s rgb %016llx audio %ld\n", G_FR[(G_DONE - 1) % G_NFR].frame, engine_hash_hex(), (unsigned long long)e_fnv(1, ARD_RGB, sizeof ARD_RGB), G_AUDS);
        int left = nframes - (int)sh.done, n = engine_saved(); uint8_t *copy = (uint8_t *)malloc((size_t)n); memcpy(copy, engine_save_data(), (size_t)n); engine_save_free();
#ifdef ENGINE_THREAD
        engine_stop(); for (int i = 0; i < 100000 && !engine_parked(); i++) { struct timespec ts = { 0, 1000000 }; nanosleep(&ts, 0); }
#endif
        memset(MEM, 0x55, MEMSZ); memset(ARD_RGB, 0, sizeof ARD_RGB); H_FRAME = -7;   /* whatever stood there is gone */
        int lr = engine_load(copy, n); if (lr < 0) { fprintf(stderr, "engine_load %d\n", lr); return 4; }
        lr = !engine_load_disk(); E_KEYBASE = (int)sh.done;
        G_HASHON = 1;
#ifdef ENGINE_THREAD
        if (engine_run()) { fprintf(stderr, "engine_run failed\n"); return 2; }
        for (int f = 0; f < left; f++) { engine_allow(f + 1);
            for (int i = 0; i < 100000 && engine_done() < f + 1 && !G_ERR; i++) { struct timespec ts = { 0, 1000000 }; nanosleep(&ts, 0); }
            if (engine_done() < f + 1) { fprintf(stderr, "frame %d never came (loaded)\n", f + 1); return 3; } }
#else
        G_ALLOW = left; if (!setjmp(G_STOPJ)) engine_run();
#endif
        printf("again frame %ld hash %s rgb %016llx audio %ld load %d\n", G_DONE ? G_FR[(G_DONE - 1) % G_NFR].frame : -1L, engine_hash_hex(), (unsigned long long)e_fnv(1, ARD_RGB, sizeof ARD_RGB), G_AUDS, lr);
    }
#endif
    printf("frames %d frame %ld hash %s\n", G_DONE, G_DONE ? G_FR[(G_DONE - 1) % G_NFR].frame : -1L, engine_hash_hex());
    if (G_AUDHASH) printf("audio %ld samples hash %016llx limit %.4f\n", G_AUDS, (unsigned long long)G_AUDH, ARA_LIMIT_MIN);
#ifdef HOST_FLOPPY
    if (disksum) printf("disk words %ld sum %016llx idle %d loading %d\n", HFL.words, (unsigned long long)HFL.wsum, engine_disk_idle(), engine_loading());
#endif
    if (G_AUDOUT) fclose(G_AUDOUT);
    if (shot) { FILE *f = fopen(shot, "wb"); if (f) { fwrite(ARD_RGB, 1, sizeof ARD_RGB, f); fclose(f); } }
    if (dump) { FILE *f = fopen(dump, "wb"); if (f) { fwrite(MEM, 1, MEMSZ, f); fclose(f); } }
    return G_ERR ? 3 : 0;
}
#endif
