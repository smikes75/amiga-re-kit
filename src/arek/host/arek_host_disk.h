/* arek_host_disk.h - the game's disk reads served from disk images given at run time (a visitor's ADF in the browser
 * through engine_set_disk, a file on the command line natively), for a rebuild that ships no game data: the game's
 * read routine is replaced with `arek recomp --extern ADDR=name` by a few lines that call ahd_read(). Extracted from
 * the Alien Breed II project (docs/HOST.md). Header-only, MIT. No game data: which registers carry the disk, the first
 * sector, the count and the destination, the disk identities and any sector remapping are the project's, in the
 * extern routine:
 *
 *   AHD_EXTERN(game_read, m->d[4] == 0x123111u ? 0 : 1, (int16_t)m->d[1], (uint16_t)m->d[2], m->a[0])
 *   // = void game_read(M68 *m) { D0 = 0 when the sectors were read, -1 otherwise; then rts }
 *
 * ahd_set(n, bytes, len) keeps a copy of image n (0-based; AHD_DISKS of them); ahd_read(disk, sector, count, dest)
 * copies count sectors of 512 bytes to dest through the translation's memory (chip and slow RAM) and returns 1, or 0
 * (no image, outside it, a bad disk) counting the failure; AHD_READS / AHD_FAIL / AHD_LAST_* for the page's diagnostics.
 * Needs before it: the translation (MEM, wr8_raw, rd8_raw, M68). */
#ifndef AREK_HOST_DISK_H
#define AREK_HOST_DISK_H
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifndef AHD_DISKS
#define AHD_DISKS 4
#endif
#define AHD_SECTOR 512
#ifndef AREK_KEEP
#define AREK_KEEP
#endif
/* 1.17.0: the images are the page's (malloc'ed copies) and not part of a saved state (arek_state.h): a loaded state
 * finds the disks the page has set */
AREK_KEEP static uint8_t *AHD_IMG[AHD_DISKS]; AREK_KEEP static long AHD_LEN[AHD_DISKS];
static long AHD_READS = 0, AHD_FAIL = 0; static int AHD_LAST_DISK = -1; static long AHD_LAST_SEC = 0; static int AHD_LAST_N = 0;
AREK_KEEP static unsigned AHD_GEN[AHD_DISKS];   /* 1.4.0 (ABTA G5): counts the images set in each slot - the floppy model sees a disk change */
static int ahd_set(int n, const uint8_t *p, long len) {
    if (n < 0 || n >= AHD_DISKS || len < 0) return -1;
    AHD_GEN[n]++;
    free(AHD_IMG[n]); AHD_IMG[n] = 0; AHD_LEN[n] = 0;
    if (!p || !len) return 0;
    AHD_IMG[n] = (uint8_t *)malloc((size_t)len); if (!AHD_IMG[n]) return -2;
    memcpy(AHD_IMG[n], p, (size_t)len); AHD_LEN[n] = len; return 0;
}
static int ahd_set_file(int n, const char *path) {          /* natively: the image from a file */
    FILE *f = fopen(path, "rb"); if (!f) return -1;
    fseek(f, 0, SEEK_END); long len = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = (uint8_t *)malloc((size_t)(len > 0 ? len : 1)); int r = -1;
    if (b && len > 0 && (long)fread(b, 1, (size_t)len, f) == len) r = ahd_set(n, b, len);
    free(b); fclose(f); return r;
}
/* 1.16.0 (Shadow of the Beast III, KIT-GAP G16): an extended ADF (UAE-1ADF) - 12 bytes, then 12 bytes a track (2 reserved, 2 type:
 * 0 AmigaDOS sectors, 1 raw MFM; 4 bytes stored; 4 bits used), then the tracks' data. arek.eadf is the Python side. */
static int ahd_eadf(int disk) { return disk >= 0 && disk < AHD_DISKS && AHD_IMG[disk] && AHD_LEN[disk] >= 12 && !memcmp(AHD_IMG[disk], "UAE-1ADF", 8); }
static long ahd_be(const uint8_t *p, int n) { long v = 0; for (int i = 0; i < n; i++) v = (v << 8) | p[i]; return v; }
/* track `track` of the extended ADF in slot `disk`: its type, the bytes stored, the bits used, where its data stands; 0 = no such
 * track in the image (or the image is cut off) */
static int ahd_eadf_track(int disk, int track, int *type, long *stored, long *bits, const uint8_t **data) {
    const uint8_t *im = AHD_IMG[disk]; long len = AHD_LEN[disk], n = ahd_be(im + 10, 2), at = 12 + 12 * n;
    if (track < 0 || track >= n || at > len) return 0;
    for (int i = 0; i < track; i++) at += ahd_be(im + 12 + 12 * i + 4, 4);
    *type = (int)ahd_be(im + 12 + 12 * track + 2, 2); *stored = ahd_be(im + 12 + 12 * track + 4, 4); *bits = ahd_be(im + 12 + 12 * track + 8, 4);
    *data = im + at;
    return at >= 0 && *stored >= 0 && at + *stored <= len;
}
/* the 512 bytes of a sector: of an ADF, or of an extended ADF's track of sectors (a track of raw MFM has none to give) */
static const uint8_t *ahd_sector(int disk, long sector) {
    if (disk < 0 || disk >= AHD_DISKS || !AHD_IMG[disk] || sector < 0) return 0;
    if (ahd_eadf(disk)) { int type; long stored, bits; const uint8_t *d;
        if (!ahd_eadf_track(disk, (int)(sector / 11), &type, &stored, &bits, &d) || type != 0 || stored < 11 * AHD_SECTOR) return 0;
        return d + (sector % 11) * AHD_SECTOR; }
    return (sector + 1) * AHD_SECTOR <= AHD_LEN[disk] ? AHD_IMG[disk] + sector * AHD_SECTOR : 0;
}
static int ahd_read(int disk, long sector, int count, uint32_t dest) {
    AHD_READS++; AHD_LAST_DISK = disk; AHD_LAST_SEC = sector; AHD_LAST_N = count;
    int ok = disk >= 0 && disk < AHD_DISKS && AHD_IMG[disk] && sector >= 0 && count >= 0;
    for (int s = 0; ok && s < count; s++) if (!ahd_sector(disk, sector + s)) ok = 0;
    if (ok) for (int s = 0; s < count; s++) { const uint8_t *src = ahd_sector(disk, sector + s); for (int i = 0; i < AHD_SECTOR; i++) wr8_raw(dest + (uint32_t)(s * AHD_SECTOR + i), src[i]); }
    else AHD_FAIL++;
#ifndef __EMSCRIPTEN__
    if (getenv("AHD_LOG")) fprintf(stderr, "disk %d sector %ld count %d -> %06x %s\n", disk, sector, count, dest, ok ? "ok" : "FAILED");
#endif
    return ok;
}
static uint32_t ahd_rd32(uint32_t a) { return (rd8_raw(a) << 24) | (rd8_raw(a + 1) << 16) | (rd8_raw(a + 2) << 8) | rd8_raw(a + 3); }
/* the extern routine for a `jsr` the game makes: the caller pushed the return address, so it ends with an rts */
static inline void ahd_rts(M68 *m) { m->a[7] += 4; }
#define AHD_EXTERN(name, DISK, SECTOR, COUNT, DEST) \
    void name(M68 *m) { int ok = ahd_read((int)(DISK), (long)(SECTOR), (int)(COUNT), (uint32_t)(DEST)); m->d[0] = ok ? 0u : 0xffffffffu; ahd_rts(m); }
#endif
