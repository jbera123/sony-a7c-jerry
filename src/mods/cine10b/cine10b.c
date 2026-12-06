/* Cine10b: RAM-only 10-bit 4:2:2 1080p recording experiment. Target: Sony ILCE-7C FW 2.00 only.
 * SMOD v2 mod with a submenu (Stage). Own code, written from a static read of the camera's own
 * av-cam.bin; the idea and the list of what to change come from the A6400 "Cine422" mod
 * (PCIEARIA/A6400-Extra-Menu, based on ivica00/bionz-x-research), used as reference only.
 *
 * What it edits (all in av-cam's RAM image, physical = 0x035C6000 + av-cam.bin file offset, via
 * /dev/mem; nothing touches flash, Backup.bin or /usr):
 *   Rows     the five 1080p 50M encoder rows (stride 0x64, row 10..14 from 4K row 0 at 0x03EA52B8):
 *            profile bytes 64 xx 01 00 05 07 -> 7A 33 02 01 04 06 (High 4:2:2 10-bit), create-channel
 *            bytes 00 01 01 03 05 07 -> 01 02 01 03 04 06, rate words -> the stock 100M words.
 *            The firmware already holds 7A rows and 01 02 01 03 04 06 channels of its own.
 *   Path     IMOLA chroma guard 0x03691AB4, site 0x03A10F90, readout remap 0x0393BEAA (forces the
 *            readout mode field to 1): the patched bytes are the A6400 ones; the A7C stock bytes of
 *            all three sites match the A6400 ones (anchor: last literal byte differs, harmless).
 *   Full     six 1080p mode-table words 0x295 -> 0x2d9 (the id the 3840x2160 constructor uses).
 *            THIS ONE IS A HYPOTHESIS: the A6400 layout there differs.
 * Stage option: Check = read-only, logs what it sees; Rows; Rows+Path; Full.
 * Every item is checked to hold either the stock or the patched bytes before anything is written;
 * any other value (other firmware, someone else's patch) = nothing is written. A failed write or
 * read-back puts every item back to stock. OFF puts every item back to stock.
 * Log: /tmp_bt/mods/cine10b.log
 */
#include <stdint.h>

#define AVCAM_PA        0x035C6000u
#define AVCAM_SIZE      0x010A5810u        /* av-cam.bin on FW 2.00: every address below is inside it */
#define ORIL_W0         0xEA00000Au
#define ORIL_W1         0x4C49524Fu        /* "ORIL" */
#define ORIL_VER        4u
#define ORIL_DATA_VA    0x64587400u        /* header +0xB8 / +0xBC on the user's dump */
#define ORIL_DATA_SZ    0x000CA5C0u

#define ROW_PA          0x03EA52B8u        /* 4K row 0 */
#define CHHD_PA         0x03EA9DE8u        /* create-channel of HD row 10 */
#define ROW_STRIDE      0x64u
#define CH_STRIDE       0x28u

#define CINE_MAGIC      0x43313042u        /* "C10B" */
#define PAGE            0x1000u
#define NR_write 4
#define NR_open  5
#define NR_close 6
#define NR_munmap 91
#define NR_mmap2 192
#define O_RDWR_SYNC     (2 | 0x101000)
#define O_WRONLY_CREAT_APPEND 0x441
#define PROT_R 1
#define PROT_RW 3
#define MAP_SHARED 1

#define MAXLEN 26

typedef struct {
    uint32_t pa;
    uint8_t  len;
    uint8_t  stage;      /* patched from this Stage option upwards (1 Rows, 2 Path, 3 Full) */
    uint8_t  stock[MAXLEN];
    uint8_t  pat[MAXLEN];
} item_t;

#define W(x) (uint8_t)((x) & 0xffu), (uint8_t)(((x) >> 8) & 0xffu), (uint8_t)(((x) >> 16) & 0xffu), (uint8_t)(((x) >> 24) & 0xffu)
#define RPA(k) (ROW_PA + (10u + (k)) * ROW_STRIDE)
#define CPA(k) (CHHD_PA + (k) * CH_STRIDE)

/* One HD row (k = 0..4) and its channel: A6400 values (cine422) with the A7C stock verified. */
#define ROWITEMS(k, LVL) \
    { RPA(k) + 0x25u, 6, 1, {0x64, LVL, 0x01, 0x00, 0x05, 0x07}, {0x7A, 0x33, 0x02, 0x01, 0x04, 0x06} }, \
    { CPA(k),         6, 1, {0x00, 0x01, 0x01, 0x03, 0x05, 0x07}, {0x01, 0x02, 0x01, 0x03, 0x04, 0x06} }, \
    { RPA(k) + 0x38u, 4, 1, {W(0x000BEBC1u)}, {W(0x00172068u)} }, \
    { RPA(k) + 0x3Cu, 4, 1, {W(0x00000006u)}, {W(0x00000007u)} }, \
    { RPA(k) + 0x40u, 4, 1, {W(0x00003937u)}, {W(0x00002FAEu)} }, \
    { RPA(k) + 0x44u, 4, 1, {W(0x00000004u)}, {W(0x00000005u)} }, \
    { RPA(k) + 0x48u, 4, 1, {W(0x0003D08Fu)}, {W(0x00031974u)} }

#define MODEWORD(pa) { (pa), 4, 3, {W(0x00000295u)}, {W(0x000002D9u)} }

static const item_t ITEMS[] = {
    ROWITEMS(0, 0x2A), ROWITEMS(1, 0x2A), ROWITEMS(2, 0x29), ROWITEMS(3, 0x29), ROWITEMS(4, 0x29),
    /* readout remap at the 6-way switch on field 0xe60: cmp r3,#0; beq skip; movs r3,#1; b store */
    { 0x0393BEAAu, 8, 2, {0x01,0x3b,0x04,0x2b,0x1a,0xd8,0xe5,0x4b}, {0x00,0x2b,0x1b,0xd0,0x01,0x23,0x17,0xe0} },
    /* IMOLA chroma guard */
    { 0x03691AB4u, 14, 2,
      {0x91,0xf8,0x36,0x30,0x03,0xb1,0x01,0x23,0x63,0x61,0x00,0x23,0xe3,0x61},
      {0x00,0x23,0x63,0x61,0xa2,0x69,0x00,0x2a,0x08,0xbf,0x01,0x23,0xe3,0x61} },
    { 0x03A10F90u, 26, 2,
      {0x84,0xf8,0x20,0x60,0x84,0xf8,0x21,0x60,0xe3,0x61,0x02,0x23,0x84,0xf8,0x22,0x60,0x84,0xf8,0x23,0x30,0xd5,0xf8,0xb0,0x77,0x00,0x2f},
      {0x26,0x62,0xd5,0xf8,0xb0,0x77,0x00,0x2f,0x08,0xbf,0x5b,0x00,0xe3,0x61,0x02,0x23,0x84,0xf8,0x23,0x30,0x00,0x2f,0x00,0xbf,0x00,0xbf} },
    /* hypothesis: six 1080-class entries of the 29-entry mode table, field 0 */
    MODEWORD(0x045DC51Cu), MODEWORD(0x045DC554u), MODEWORD(0x045DC58Cu),
    MODEWORD(0x045DC5C4u), MODEWORD(0x045DC5FCu), MODEWORD(0x045DC634u),
};
#define NITEMS ((uint32_t)(sizeof(ITEMS) / sizeof(ITEMS[0])))

_Static_assert(NITEMS == 35u + 3u + 6u, "item count");

struct cine_state {
    uint8_t  cfg[8];              /* cfg[0] = Stage (core writes the submenu index here) */
    uint32_t magic;
    volatile uint32_t active;
    uint32_t applied_stage;
    uint32_t applies;
    int32_t  last_err;
};
_Static_assert(sizeof(struct cine_state) <= 64, "bss");

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define ST ((struct cine_state *)__smod_bss)

static long sc3(long n, long a, long b, long c) {
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}
static long sc6(long n, long a, long b, long c, long d, long e, long f) {
    register long r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c,
                  r3 __asm__("r3") = d, r4 __asm__("r4") = e, r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}
static int is_err(long r) { return (unsigned long)r >= 0xfffff001ul; }

static void log_line(const char *tag, uint32_t a, uint32_t b) {
    char buf[48];
    int n = 0;
    while (tag[n] && n < 16) { buf[n] = tag[n]; n++; }
    for (int w = 0; w < 2; w++) {
        uint32_t v = w ? b : a;
        buf[n++] = ' ';
        for (int sh = 28; sh >= 0; sh -= 4) {
            unsigned d = (v >> sh) & 0xfu;
            buf[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
        }
    }
    buf[n++] = '\n';
    long fd = sc3(NR_open, (long)"/tmp_bt/mods/cine10b.log", O_WRONLY_CREAT_APPEND, 0644);
    if (!is_err(fd)) { (void)sc3(NR_write, fd, (long)buf, n); (void)sc3(NR_close, fd, 0, 0); }
}

static volatile uint8_t *map_page(long fd, uint32_t pa, int rw) {
    long p = sc6(NR_mmap2, 0, (long)PAGE, rw ? PROT_RW : PROT_R, MAP_SHARED, fd, (long)(pa / PAGE));
    return is_err(p) ? (volatile uint8_t *)0 : (volatile uint8_t *)p;
}
static void unmap_page(volatile uint8_t *p) { (void)sc3(NR_munmap, (long)p, (long)PAGE, 0); }

/* 0 = stock, 1 = patched, -1 = neither (or unmappable) */
static int item_state(long fd, const item_t *it) {
    volatile uint8_t *m = map_page(fd, it->pa & ~(PAGE - 1u), 0);
    if (!m) return -1;
    const volatile uint8_t *p = m + (it->pa & (PAGE - 1u));
    int is_stock = 1, is_pat = 1;
    for (uint32_t i = 0; i < it->len; i++) {
        if (p[i] != it->stock[i]) is_stock = 0;
        if (p[i] != it->pat[i]) is_pat = 0;
    }
    unmap_page(m);
    return is_stock ? 0 : (is_pat ? 1 : -1);
}

/* Write the wanted image and read it back. 0 = ok. */
static int item_write(long fd, const item_t *it, int want_patched) {
    volatile uint8_t *m = map_page(fd, it->pa & ~(PAGE - 1u), 1);
    if (!m) return -1;
    volatile uint8_t *p = m + (it->pa & (PAGE - 1u));
    const uint8_t *src = want_patched ? it->pat : it->stock;
    if (it->len == 4u && ((it->pa & 3u) == 0)) {
        uint32_t v = (uint32_t)src[0] | ((uint32_t)src[1] << 8) | ((uint32_t)src[2] << 16) | ((uint32_t)src[3] << 24);
        *(volatile uint32_t *)p = v;
    } else {
        for (uint32_t i = 0; i < it->len; i++) p[i] = src[i];
    }
    __asm__ volatile("dsb" ::: "memory");
    int ok = 1;
    for (uint32_t i = 0; i < it->len; i++) if (p[i] != src[i]) ok = 0;
    unmap_page(m);
    return ok ? 0 : -2;
}

static int header_ok(long fd) {
    volatile uint8_t *m = map_page(fd, AVCAM_PA, 0);
    if (!m) return 0;
    const volatile uint32_t *h = (const volatile uint32_t *)m;
    int ok = h[0] == ORIL_W0 && h[1] == ORIL_W1 && h[2] == ORIL_VER &&
             h[0xB8 / 4] == ORIL_DATA_VA && h[0xBC / 4] == ORIL_DATA_SZ;
    log_line("hdr", h[0xB8 / 4], h[0xBC / 4]);
    unmap_page(m);
    return ok;
}

/* Bring every item to the image of `stage` (0 = all stock; writes only what differs, so Check only
 * on a stock camera maps nothing writable). Returns 0 on success. */
static int apply_stage(uint32_t stage) {
    long fd = sc3(NR_open, (long)"/dev/mem", O_RDWR_SYNC, 0);
    if (is_err(fd)) { ST->last_err = -1; log_line("err_open", 0, 0); return -1; }
    int rc = 0;
    int8_t state[NITEMS];
    if (!header_ok(fd)) { ST->last_err = -2; log_line("err_header", 0, 0); rc = -2; goto out; }
    uint32_t nstock = 0, npat = 0;
    for (uint32_t i = 0; i < NITEMS; i++) {
        state[i] = (int8_t)item_state(fd, &ITEMS[i]);
        if (state[i] < 0) { ST->last_err = -3; log_line("err_item", i, ITEMS[i].pa); rc = -3; goto out; }
        if (state[i]) npat++; else nstock++;
    }
    log_line("pre", nstock, npat);
    for (uint32_t i = 0; i < NITEMS; i++) {
        int want = ITEMS[i].stage <= stage;
        if (state[i] == want) continue;
        if (item_write(fd, &ITEMS[i], want) < 0) {
            ST->last_err = -4;
            log_line("err_write", i, ITEMS[i].pa);
            for (uint32_t j = 0; j < NITEMS; j++) (void)item_write(fd, &ITEMS[j], 0);   /* roll back */
            rc = -4;
            goto out;
        }
    }
    ST->applies++;
    ST->applied_stage = stage;
out:
    (void)sc3(NR_close, fd, 0, 0);
    return rc;
}

static uint32_t cur_stage(void) { return ST->cfg[0] < 4u ? ST->cfg[0] : 0u; }

static void init_state(void) {
    if (ST->magic != CINE_MAGIC) { ST->magic = CINE_MAGIC; ST->active = 0; ST->applied_stage = 0; ST->applies = 0; ST->last_err = 0; }
}

__attribute__((section(".text.arri_life"), used)) void c10_life(int on) {
    init_state();
    if (on) {
        uint32_t s = cur_stage();
        log_line("on_stage", s, 0);
        int rc = apply_stage(s);
        ST->active = rc == 0 ? 1u : 0u;
        log_line("on_rc", (uint32_t)rc, ST->applied_stage);
    } else {
        int rc = apply_stage(0u);             /* everything back to stock */
        ST->active = 0;
        ST->applied_stage = 0;
        log_line("off_rc", (uint32_t)rc, ST->applies);
    }
}

/* Called by the core with reason 2 when the Stage value changes while the mod is ON. */
__attribute__((used)) void c10_cfg(int reason) {
    if (reason != 2 || ST->magic != CINE_MAGIC || !ST->active) return;
    uint32_t s = cur_stage();
    int rc = apply_stage(s);
    log_line("cfg_rc", (uint32_t)rc, s);
}
