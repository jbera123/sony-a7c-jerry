/*
 * PanelProbe.mod: READ-ONLY dump of the a7C FW 2.00 panel register images (own code, sony-a7c-jerry).
 *
 * The RTOS (av-cam.bin, VA 0x635C6000) keeps a RAM image of each panel's registers. Static analysis
 * of the user's FW 2.00 dump:
 *   panel 1 (LCD):  cfg 0x64586b88 (count @+1), reg addr 0x6458704c, values 0x64586b08
 *                   2nd list addr 0x645868a8 / values 0x645869d8, 3rd list 0x645870d8 / 0x645870ff
 *   panel 2 (EVF):  cfg 0x64586cb8, reg addr 0x64586e38, values 0x64586828 (EVF CALDAC code edits it)
 * The panel power-on sequence (0x63ae60fc) sends (addr, value) pairs built from these by 0x63adee24.
 * Physical = VA - 0x60000000 (checked in qemu-a7c: code bytes match av-cam.bin).
 *
 * ON: open /dev/mem read-only, map 1 page of av-cam code and 2 data pages, check three code
 * signatures (fail-closed: no data read if any differs), then append hex dumps to
 * /tmp_bt/mods/panel_probe.log. Never writes to /dev/mem. OFF does nothing.
 */
#include <stdint.h>

#define NR_write    4
#define NR_open     5
#define NR_close    6
#define NR_munmap   91
#define NR_mmap2    192
#define O_RDONLY    0
#define O_SYNC_ARM  0x101000
#define O_WRONLY_CREAT_APPEND 0x441
#define PROT_READ   1
#define MAP_SHARED  1
#define PAGE        0x1000u

#define VA2PA(v)    ((uint32_t)(v) - 0x60000000u)
#define CODE_PAGE   0x03721000u   /* contains 0x03721030 */
#define DATA_BASE   0x04586000u   /* 2 pages: 0x04586000..0x04587fff */
#define LOG_PATH    "/tmp_bt/mods/panel_probe.log"

static long sc3(long n, long a, long b, long c) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}
static long sc6(long n, long a, long b, long c, long d, long e, long f) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r3 __asm__("r3") = d;
    register long r4 __asm__("r4") = e;
    register long r5 __asm__("r5") = f;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return r0;
}
static int is_err(long r) { return (unsigned long)r >= 0xfffff001ul; }

static char hexd(unsigned d) { return (char)(d < 10u ? '0' + d : 'a' + d - 10u); }

/* One log line: tag, then n bytes (n <= 32) as hex. */
static void log_line(const char *tag, const volatile uint8_t *p, uint32_t n) {
    char b[24 + 1 + 64 + 1];
    uint32_t k = 0;
    while (tag[k] && k < 24u) { b[k] = tag[k]; k++; }
    b[k++] = ' ';
    for (uint32_t i = 0; i < n && i < 32u; i++) {
        uint8_t v = p[i];
        b[k++] = hexd(v >> 4);
        b[k++] = hexd(v & 0xfu);
    }
    b[k++] = '\n';
    long fd = sc3(NR_open, (long)LOG_PATH, O_WRONLY_CREAT_APPEND, 0644);
    if (!is_err(fd)) {
        (void)sc3(NR_write, fd, (long)b, (long)k);
        (void)sc3(NR_close, fd, 0, 0);
    }
}
static void log_word(const char *tag, uint32_t v) {
    uint8_t b[4] = { (uint8_t)(v >> 24), (uint8_t)(v >> 16), (uint8_t)(v >> 8), (uint8_t)v };
    log_line(tag, b, 4);
}

/* Dump len bytes at physical address pa (must lie in the mapped data window) in 32-byte lines. */
static void dump(const char *tag, const volatile uint8_t *win, uint32_t pa, uint32_t len) {
    if (pa < DATA_BASE || pa + len > DATA_BASE + 2u * PAGE) { log_word("range_err", pa); return; }
    for (uint32_t o = 0; o < len; o += 32u)
        log_line(tag, win + (pa - DATA_BASE) + o, (len - o) < 32u ? (len - o) : 32u);
}

struct sig { uint32_t pa; uint8_t b[16]; };
static const struct sig sigs[3] = {
    { 0x03721030u, { 0x0b, 0x68, 0x73, 0xb5, 0x08, 0x46, 0x9b, 0x68, 0x14, 0x46, 0x98, 0x47, 0x23, 0x68, 0xd3, 0xf8 } },
    { 0x03adee24u, { 0x01, 0x28, 0x2d, 0xe9, 0xf0, 0x43, 0x00, 0xaf, 0x07, 0xd0, 0x4e, 0x4b, 0x00, 0x22, 0x08, 0x46 } },
    { 0x03ae60fcu, { 0x01, 0x28, 0x2d, 0xe9, 0xf0, 0x47, 0x82, 0xb0, 0x02, 0xaf, 0x03, 0xd0, 0x02, 0x28, 0x40, 0xf0 } },
};

static int check_sig(long fd, const struct sig *s) {
    uint32_t lo = s->pa & ~(PAGE - 1u);
    long p = sc6(NR_mmap2, 0, (long)PAGE, PROT_READ, MAP_SHARED, fd, (long)(lo / PAGE));
    if (is_err(p)) { log_word("sig_map_err", s->pa); return 0; }
    const volatile uint8_t *m = (const volatile uint8_t *)(p + (long)(s->pa - lo));
    int ok = 1;
    for (int i = 0; i < 16; i++) if (m[i] != s->b[i]) ok = 0;
    (void)sc3(NR_munmap, p, (long)PAGE, 0);
    log_word(ok ? "sig_ok" : "sig_BAD", s->pa);
    return ok;
}

static void probe(void) {
    long fd = sc3(NR_open, (long)"/dev/mem", O_RDONLY | O_SYNC_ARM, 0);
    if (is_err(fd)) { log_word("open_err", (uint32_t)fd); return; }
    int ok = 1;
    for (int i = 0; i < 3; i++) ok &= check_sig(fd, &sigs[i]);
    if (!ok) { log_word("abort_no_dump", 0); (void)sc3(NR_close, fd, 0, 0); return; }

    long p = sc6(NR_mmap2, 0, (long)(2u * PAGE), PROT_READ, MAP_SHARED, fd, (long)(DATA_BASE / PAGE));
    if (is_err(p)) { log_word("data_map_err", (uint32_t)p); (void)sc3(NR_close, fd, 0, 0); return; }
    const volatile uint8_t *w = (const volatile uint8_t *)p;

    dump("lcd_cfg", w, VA2PA(0x64586b88u), 32u);
    dump("lcd_addr", w, VA2PA(0x6458704cu), 128u);
    dump("lcd_val", w, VA2PA(0x64586b08u), 128u);
    dump("lcd_addr2", w, VA2PA(0x645868a8u), 64u);
    dump("lcd_val2", w, VA2PA(0x645869d8u), 64u);
    dump("lcd_addr3", w, VA2PA(0x645870d8u), 39u);
    dump("lcd_val3", w, VA2PA(0x645870ffu), 39u);
    dump("evf_cfg", w, VA2PA(0x64586cb8u), 32u);
    dump("evf_addr", w, VA2PA(0x64586e38u), 128u);
    dump("evf_val", w, VA2PA(0x64586828u), 128u);
    log_word("done", 1);

    (void)sc3(NR_munmap, p, (long)(2u * PAGE), 0);
    (void)sc3(NR_close, fd, 0, 0);
}

__attribute__((section(".text.arri_life"), used)) void pp_life(int on) {
    if (on) probe();
}
