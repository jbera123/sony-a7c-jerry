/* ScreenColor v2: RAM-only screen tint through the display processor's 3x3 colour matrix.
 * Target: Sony ILCE-7C FW 2.00 only. SMOD v2 mod with a submenu (Tint, Strength). Own code.
 *
 * Hardware (CXD90045 VPH, register page phys 0xF3445000; same layout as the A6400, lead from
 * PCIEARIA/A6400-Extra-Menu DisplayCal, used here as a reference only, no code copied):
 *   +0x300 [26:16] m0  [10:0] m1      +0x304 [26:16] m2  [10:0] m3
 *   +0x308 [26:16] m4  [10:0] m5      +0x30c [26:16] m6  [10:0] m7
 *   +0x310 [10:0]  m8                 +0x314 bit 0 = matrix enable
 *   Coefficients are signed 11-bit, 512 = 1.0. Rows (m0..2, m3..5, m6..8) are taken to be the
 *   R, G, B outputs; the camera test confirms the order.
 * Checked on the user's FW 2.00 dump (av-cam.bin): setters at 0x63a7148c..0x63a7150c write exactly
 * these fields in that order; SetMatrix 0x63de26fa(u16 m[9]) is called from the VPH set-up code
 * 0x63de0780 (matrix computed by 0x63a89a20), so the firmware rewrites the matrix when the display
 * mode changes. Nothing on this path touches Backup/flash: these are plain hardware registers and
 * a battery pull resets them.
 *
 * ON  : map the VPH page (/dev/mem, O_SYNC), refuse if it reads all-ones (clock gated), take the
 *       current matrix as stock, write stock x tint gains, hook libObj's osal_wai_sem_tmo GOT slot
 *       as a heartbeat (as the ShutterSound trigger does) and re-apply at most every 100 ms when the
 *       firmware has rewritten the registers. A new value in the registers becomes the new stock.
 * edit: recompute and write at once (the screen changes while you pick = the preview).
 * OFF : unhook, write the last stock matrix and enable bit back, unmap.
 * Tints only scale rows down (gain <= 1.0), so nothing clips.
 */
#include <stdint.h>

#define LIBOBJ_REF_BASE      0x05d00000u
/* libObj.so .plt entry for dlsym (ARM mode, GOT slot 0x013d08d4). Relocated by the core (RLC1). */
#define LIBOBJ_PLT_DLSYM     (LIBOBJ_REF_BASE + 0x0010c60cu)
#define OBJ_GOT_SEM          0x013d0e04u   /* libObj R_ARM_JUMP_SLOT osal_wai_sem_tmo */

#define VPH_PAGE             0xF3445000u
#define MTX_OFF              0x300u
#define SC_MAGIC             0x32435353u   /* "SSC2" */
#define REAPPLY_MS           100u

#define NR_read     3
#define NR_write    4
#define NR_open     5
#define NR_close    6
#define NR_munmap   91
#define NR_mmap2    192
#define NR_clock_gettime 263
#define O_RDONLY    0
#define O_RDWR      2
#define O_SYNC_ARM  0x101000
#define O_WRONLY_CREAT_APPEND 0x441
#define PROT_RW     3
#define MAP_SHARED  1
#define PAGE        0x1000u
#define CLOCK_MONOTONIC 1

typedef void *(*dlsym_fn)(void *handle, const char *name);
typedef int (*sem_fn)(void *, void *, void *, void *);

/* Tint gains (1024 = 1.0) at full strength for rows R, G, B; scaled by the strength option.
 * Order must match the "Tint" labels in build_a7c.sh. */
static const uint16_t sc_cut[4][3] = {
    {    0,  341, 1024 },   /* Warm:    cut blue, a little green */
    { 1024,  341,    0 },   /* Cool:    cut red, a little green */
    {  512,    0,  512 },   /* Green:   cut red and blue */
    {    0, 1024,    0 },   /* Magenta: cut green */
};
/* Strength option -> fraction of the full cut, 1024 = 100%. Labels: 5 10 15 25 35 50 %. */
static const uint16_t sc_str[6] = { 51, 102, 154, 256, 358, 512 };

/* bss layout: the core writes the submenu indices at offset 0 (--submenu-bss-off 0). */
struct sc_state {
    uint8_t  cfg[8];               /* cfg[0] tint, cfg[1] strength */
    uint32_t magic;
    volatile uint32_t active;      /* tint applied, heartbeat may write */
    volatile uint32_t busy;
    uint32_t hooked;
    uint32_t map_base;             /* user address of the VPH page */
    uint32_t sem_slot;
    sem_fn   sem_real;
    uint32_t last_ms;
    uint32_t stock[6];             /* raw words +0x300..+0x314 as the firmware set them */
    uint32_t ours[6];              /* what we last wrote */
    uint32_t writes, rewrites, hb_calls;
    int32_t  last_err;
};
_Static_assert(sizeof(struct sc_state) <= 256, "ScreenColor bss");

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define SC ((struct sc_state *)__smod_bss)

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

static void sc_log(const char *tag, uint32_t val) {
    char b[40];
    int n = 0;
    while (tag[n] && n < 24) { b[n] = tag[n]; n++; }
    b[n++] = ' ';
    for (int sh = 28; sh >= 0; sh -= 4) {
        unsigned d = (val >> sh) & 0xfu;
        b[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
    }
    b[n++] = '\n';
    long fd = sc3(NR_open, (long)"/tmp_bt/mods/screen_color.log", O_WRONLY_CREAT_APPEND, 0644);
    if (!is_err(fd)) {
        (void)sc3(NR_write, fd, (long)b, n);
        (void)sc3(NR_close, fd, 0, 0);
    }
}

static uint32_t now_ms(void) {
    struct { long sec, nsec; } ts = { 0, 0 };
    (void)sc3(NR_clock_gettime, CLOCK_MONOTONIC, (long)&ts, 0);
    return (uint32_t)ts.sec * 1000u + (uint32_t)ts.nsec / 1000000u;
}

/* ---------------- matrix maths ---------------- */

static volatile uint32_t *regs(struct sc_state *s) { return (volatile uint32_t *)(s->map_base + MTX_OFF); }

static int32_t sx11(uint32_t v) { v &= 0x7ffu; return (v & 0x400u) ? (int32_t)v - 2048 : (int32_t)v; }

/* Coefficient k (0..8) from the six raw words. */
static int32_t coef(const uint32_t *w, int k) {
    if (k == 8) return sx11(w[4]);                /* m8 alone, in the low field of +0x310 */
    uint32_t word = w[k >> 1];
    return sx11((k & 1) ? word : (word >> 16));   /* even k: [26:16], odd k: [10:0] */
}

/* Stock matrix disabled: use the identity (512 on the diagonal). */
static void identity_words(uint32_t *w) {
    w[0] = 512u << 16;            /* m0=512 m1=0 */
    w[1] = 0;                     /* m2=0   m3=0 */
    w[2] = (512u << 16);          /* m4=512 m5=0 */
    w[3] = 0;                     /* m6=0   m7=0 */
    w[4] = 512u;                  /* m8=512 */
    w[5] = 1u;
}

static void build(struct sc_state *s, uint32_t *out) {
    uint32_t base[6];
    for (int i = 0; i < 6; i++) base[i] = s->stock[i];
    if (!(base[5] & 1u)) {        /* matrix off in stock: start from identity, keep other bits */
        uint32_t keep = base[5] & ~1u;
        identity_words(base);
        base[5] |= keep;
    }
    uint32_t t = s->cfg[0] < 4u ? s->cfg[0] : 0u;
    uint32_t st = sc_str[s->cfg[1] < 6u ? s->cfg[1] : 2u];
    int32_t c[9];
    for (int k = 0; k < 9; k++) {
        int row = k / 3;
        int32_t gain = 1024 - (int32_t)((sc_cut[t][row] * st) >> 10);   /* 512..1024 */
        int32_t v = (coef(base, k) * gain) / 1024;
        if (v > 1023) v = 1023;
        if (v < -1024) v = -1024;
        c[k] = v;
    }
    /* Pack; keep the bits outside the coefficient fields as the firmware set them. */
    const uint32_t HI = 0x07ff0000u, LO = 0x000007ffu;
    for (int i = 0; i < 4; i++) {
        uint32_t w = base[i] & ~(HI | LO);
        w |= ((uint32_t)c[2 * i] & 0x7ffu) << 16;
        w |= ((uint32_t)c[2 * i + 1] & 0x7ffu);
        out[i] = w;
    }
    out[4] = (base[4] & ~LO) | ((uint32_t)c[8] & 0x7ffu);
    out[5] = base[5] | 1u;
}

static void read_regs(struct sc_state *s, uint32_t *w) {
    volatile uint32_t *r = regs(s);
    for (int i = 0; i < 6; i++) w[i] = r[i];
}

static void write_regs(struct sc_state *s, const uint32_t *w) {
    volatile uint32_t *r = regs(s);
    for (int i = 0; i < 5; i++) r[i] = w[i];
    r[5] = w[5];                  /* enable last */
    __asm__ volatile("dsb" ::: "memory");
    s->writes++;
}

static void apply_now(struct sc_state *s) {
    uint32_t w[6];
    build(s, w);
    for (int i = 0; i < 6; i++) s->ours[i] = w[i];
    write_regs(s, w);
}

/* Log what the registers hold now (UI thread only: ON and edits). */
static void log_readback(struct sc_state *s) {
    uint32_t cur[6];
    read_regs(s, cur);
    for (int i = 0; i < 6; i++) sc_log(cur[i] == s->ours[i] ? "rb" : "rb_DIFF", cur[i]);
}

/* If the firmware rewrote the matrix, take its value as the new stock and apply again. */
static void check_and_reapply(struct sc_state *s) {
    uint32_t cur[6];
    read_regs(s, cur);
    int same = 1;
    for (int i = 0; i < 6; i++) if (cur[i] != s->ours[i]) same = 0;
    if (same) return;
    for (int i = 0; i < 6; i++) s->stock[i] = cur[i];
    s->rewrites++;
    apply_now(s);
}

/* ---------------- heartbeat hook ---------------- */

__attribute__((used)) int sc_sem(void *a, void *b, void *c, void *d) {
    struct sc_state *s = SC;
    sem_fn real = s->sem_real;
    if (s->active && !__atomic_exchange_n(&s->busy, 1u, __ATOMIC_ACQUIRE)) {
        s->hb_calls++;
        uint32_t t = now_ms();
        if (s->active && t - s->last_ms >= REAPPLY_MS) {
            s->last_ms = t;
            check_and_reapply(s);
        }
        __atomic_store_n(&s->busy, 0u, __ATOMIC_RELEASE);
    }
    return real(a, b, c, d);
}

static uint32_t hexval(const char *l, uint32_t *i) {
    uint32_t v = 0;
    for (;;) {
        char ch = l[*i];
        uint32_t dg;
        if (ch >= '0' && ch <= '9') dg = (uint32_t)(ch - '0');
        else if (ch >= 'a' && ch <= 'f') dg = (uint32_t)(ch - 'a' + 10);
        else break;
        v = v * 16u + dg;
        (*i)++;
    }
    return v;
}
static int ends_with_libobj(const char *l) {
    const char *leaf = 0;
    for (const char *p = l; *p; p++) if (*p == '/') leaf = p + 1;
    if (!leaf) return 0;
    const char *t = "libObj.so";
    while (*leaf && *leaf == *t) { leaf++; t++; }
    return *leaf == 0 && *t == 0;
}
struct objmap { uint32_t base, rx_hi, rw_lo, rw_hi; };
static void maps_line(const char *l, struct objmap *M) {
    if (!ends_with_libobj(l)) return;
    uint32_t i = 0;
    uint32_t lo = hexval(l, &i);
    if (l[i] != '-') return;
    i++;
    uint32_t hi = hexval(l, &i);
    if (l[i] != ' ') return;
    i++;
    char r = l[i], w = l[i + 1], x = l[i + 2];
    while (l[i] && l[i] != ' ') i++;
    while (l[i] == ' ') i++;
    uint32_t off = hexval(l, &i);
    if (off == 0 && r == 'r' && x == 'x' && !M->base) { M->base = lo; M->rx_hi = hi; }
    else if (x == 'x' && M->base && hi > M->rx_hi) M->rx_hi = hi;
    else if (r == 'r' && w == 'w' && x != 'x' && M->base &&
             lo <= M->base + OBJ_GOT_SEM && M->base + OBJ_GOT_SEM + 4u <= hi) { M->rw_lo = lo; M->rw_hi = hi; }
}
static int read_maps(struct objmap *M) {
    char buf[512], line[200];
    uint32_t len = 0;
    M->base = M->rx_hi = M->rw_lo = M->rw_hi = 0;
    long fd = sc3(NR_open, (long)"/proc/self/maps", O_RDONLY, 0);
    if (is_err(fd)) return 0;
    for (;;) {
        long got = sc3(NR_read, fd, (long)buf, (long)sizeof(buf));
        if (got <= 0 || is_err(got)) break;
        for (long k = 0; k < got; k++) {
            if (buf[k] != '\n') { if (len + 1u < sizeof(line)) line[len++] = buf[k]; continue; }
            line[len] = 0;
            maps_line(line, M);
            len = 0;
        }
    }
    (void)sc3(NR_close, fd, 0, 0);
    return M->base && M->rw_lo;
}

static int fail(struct sc_state *s, int32_t code) { s->last_err = code; sc_log("err", (uint32_t)code); return 0; }

static int hook_on(struct sc_state *s) {
    struct objmap M;
    if (s->hooked) return 1;
    if (!read_maps(&M)) return fail(s, -10);
    if (*(volatile uint32_t *)M.base != 0x464c457fu) return fail(s, -11);
    uint32_t slot = M.base + OBJ_GOT_SEM;
    if (slot < M.rw_lo || slot + 4u > M.rw_hi) return fail(s, -12);
    uint32_t mine = (uint32_t)&sc_sem;
    uint32_t v = *(volatile uint32_t *)slot;
    uint32_t real;
    if (v == mine) real = (uint32_t)s->sem_real;                 /* left from an earlier ON */
    else if (v >= M.base && v < M.rx_hi) {                       /* lazy: still the PLT stub */
        dlsym_fn ds = (dlsym_fn)(uintptr_t)LIBOBJ_PLT_DLSYM;
        real = (uint32_t)ds((void *)0, "osal_wai_sem_tmo");
    } else real = v;                                             /* bound, or another mod's hook */
    if (!real || real == mine) return fail(s, -13);
    s->sem_real = (sem_fn)real;
    s->sem_slot = slot;
    __asm__ volatile("dsb" ::: "memory");
    *(volatile uint32_t *)slot = mine;
    __asm__ volatile("dsb" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
    s->hooked = 1;
    sc_log("hooked", real);
    return 1;
}

static void hook_off(struct sc_state *s) {
    if (!s->hooked) return;
    uint32_t mine = (uint32_t)&sc_sem;
    if (*(volatile uint32_t *)s->sem_slot == mine) *(volatile uint32_t *)s->sem_slot = (uint32_t)s->sem_real;
    else sc_log("slot_changed", *(volatile uint32_t *)s->sem_slot);   /* another mod hooked after us */
    __asm__ volatile("dsb" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
    s->hooked = 0;    /* sem_real stays valid for threads already inside sc_sem */
}

/* ---------------- life cycle ---------------- */

static int map_on(struct sc_state *s) {
    if (s->map_base) return 1;
    long fd = sc3(NR_open, (long)"/dev/mem", O_RDWR | O_SYNC_ARM, 0);
    if (is_err(fd)) return fail(s, -1);
    long p = sc6(NR_mmap2, 0, (long)PAGE, PROT_RW, MAP_SHARED, fd, (long)(VPH_PAGE / PAGE));
    (void)sc3(NR_close, fd, 0, 0);
    if (is_err(p)) return fail(s, -2);
    s->map_base = (uint32_t)p;
    return 1;
}
static void map_off(struct sc_state *s) {
    if (s->map_base) (void)sc3(NR_munmap, (long)s->map_base, (long)PAGE, 0);
    s->map_base = 0;
}

static void sc_on(struct sc_state *s) {
    if (s->magic != SC_MAGIC) {
        s->magic = SC_MAGIC;
        s->active = 0; s->busy = 0; s->hooked = 0; s->map_base = 0;
        s->writes = s->rewrites = s->hb_calls = 0;
    }
    if (s->active) { apply_now(s); return; }
    if (!map_on(s)) return;
    uint32_t cur[6];
    read_regs(s, cur);
    int ones = 1;
    for (int i = 0; i < 6; i++) if (cur[i] != 0xffffffffu) ones = 0;
    if (ones) { map_off(s); fail(s, -3); return; }       /* page not clocked: touch nothing */
    for (int i = 0; i < 6; i++) { s->stock[i] = cur[i]; sc_log("stock", cur[i]); }
    apply_now(s);
    s->last_ms = now_ms();
    s->active = 1;
    sc_log("on_tint_str", ((uint32_t)s->cfg[0] << 8) | s->cfg[1]);
    log_readback(s);
    if (!hook_on(s)) sc_log("no_heartbeat", 0);         /* tint stays until the firmware rewrites */
    s->last_err = 0;
}

static void sc_off(struct sc_state *s) {
    if (s->magic != SC_MAGIC || !s->map_base) return;
    s->active = 0;
    hook_off(s);
    while (__atomic_load_n(&s->busy, __ATOMIC_ACQUIRE)) { }   /* a heartbeat may be mid-write */
    uint32_t cur[6];
    read_regs(s, cur);
    int ours = 1;
    for (int i = 0; i < 6; i++) if (cur[i] != s->ours[i]) ours = 0;
    if (ours) write_regs(s, s->stock);   /* if the firmware already rewrote it, leave its value */
    sc_log("off_w_rw", (s->writes << 16) | (s->rewrites & 0xffffu));
    sc_log("off_hb", s->hb_calls);
    map_off(s);
}

/* on(1) after ON, on(0) before OFF. */
__attribute__((section(".text.arri_life"), used)) void sc_life(int on) {
    if (on) sc_on(SC);
    else sc_off(SC);
}

/* Called by the core with reason 2 when a submenu value changes while the mod is ON. */
__attribute__((used)) void sc_cfg(int reason) {
    struct sc_state *s = SC;
    if (reason != 2 || s->magic != SC_MAGIC || !s->active) return;
    __atomic_store_n(&s->active, 0u, __ATOMIC_RELEASE);        /* keep the heartbeat out */
    while (__atomic_load_n(&s->busy, __ATOMIC_ACQUIRE)) { }
    check_and_reapply(s);       /* pick up a firmware rewrite first, then apply the new tint */
    apply_now(s);
    sc_log("tint_str", ((uint32_t)s->cfg[0] << 8) | s->cfg[1]);
    log_readback(s);
    __atomic_store_n(&s->active, 1u, __ATOMIC_RELEASE);
}
