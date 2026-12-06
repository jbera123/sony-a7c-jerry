/* Shutter Sound: a Mods-tab submenu that swaps the a7C FW 2.00 shutter sound in RAM.
 *
 * Written for sony-a7c-jerry. How it works (found in the emulator, 2026-12-06):
 * the sound service keeps one 36-byte row per loaded system sound in RTOS memory:
 *   +8  length in bytes          +12 kind 0x00010602
 *   +24 physical sample buffer   +28 buffer capacity     +32 flags 0x0007xxxx
 * (the low half of the flags word and the row's address change between boots).
 * The shutter row is the one whose buffer holds exactly Dslr_Emnt_Shutter_Sha.bin.
 * Selecting a sound copies its samples into that buffer and sets the length. The
 * original samples are kept here and written back when the mod is switched off.
 * Only DRAM changes (through /dev/mem); a power cycle always restores stock.
 *
 * Sound files: headerless signed 8-bit mono PCM, a whole number of 32-byte blocks
 * (tools/a7c_sound_to_adf.py). Custom sounds go to /tmp_bt/mods/ss_custom1.bin, 2, 3 (the loader
 * lists only *.mod files there, and the deployer may already write to that folder).
 *
 * Playing it (camera test 2026-12-06): the a7C only has a mechanical shutter outside Silent
 * Shooting, so in normal shooting the firmware never plays this sound; swapping the buffer
 * alone is inaudible. While the mod is ON it therefore also plays the shutter sound (beep id
 * 0x0002, the row swapped above) when a shot starts:
 *   - libObj.so's GOT slot for MWF::ObjPin::Send is pointed at ss_send, which only looks at
 *     the message (category 0x200a, id 0x1026 = exposure start), sets a flag and tail-calls
 *     the real Send. No system calls or sound calls happen inside Send.
 *   - libObj.so's GOT slot for osal_wai_sem_tmo is pointed at ss_sem, a frequent call used here
 *     as a heartbeat: it takes the flag and posts "play system sound" to ObjSystemSound
 *     (IssueCommandAsync), then tail-calls the real function.
 *   Both slots are checked against dlsym() before they are touched and are put back on OFF.
 *   Screen Color hooks the same osal_wai_sem_tmo slot and chains into ss_sem. If the slot
 *   already holds another mod's hook, this mod leaves it alone (no loop) and ss_sem falls
 *   back to im.elf's PLT stub whenever the core has just zeroed our state (OFF->ON).
 *   The message and slot numbers were taken from public reverse engineering of the a7C
 *   (github.com/Tenderness-YU/a7c-look, FW 2.03) and checked against FW 2.00's libObj.so
 *   (readelf -r); this file is our own code.
 */
#include <stdint.h>

#define SCAN_PHYS   0x04200000u
#define SCAN_LEN    0x00080000u
#define ROW_FLAGS_HI 0x00070000u          /* upper half of the +32 word */
#define ROW_KIND    0x00010602u
#define MAX_SOUND   0x8000u          /* our file buffer; the camera buffer cap is checked too */
#define PAGE        0x1000u

#define NR_read     3
#define NR_write    4
#define NR_open     5
#define NR_close    6
#define NR_munmap   91
#define NR_mmap2    192
#define O_RDONLY    0
#define O_RDWR      2
#define O_WRONLY_CREAT_APPEND 0x441
#define O_SYNC_ARM  0x101000         /* O_SYNC on ARM: /dev/mem mmap becomes uncached */
#define PROT_RW     3
#define MAP_SHARED  1
#define NR_clock_gettime 263
#define CLOCK_MONOTONIC  1

/* FW 2.00 libObj.so (file offsets; readelf -r) and libdl-2.11.2.so (readelf --dyn-syms). */
#define OBJ_GOT_SEND   0x013d0264u   /* R_ARM_JUMP_SLOT _ZN3MWF6ObjPin4SendEjPNS_6ObjMsgE */
#define OBJ_GOT_SEM    0x013d0e04u   /* R_ARM_JUMP_SLOT osal_wai_sem_tmo */
#define OBJ_GOT_DLSYM  0x013d08d4u   /* R_ARM_JUMP_SLOT dlsym */
#define DL_DLSYM_OFF   0x00000c49u   /* dlsym@@GLIBC_2.4, Thumb */
#define OSAL_IM_PLT    0x00009118u   /* im.elf PLT stub osal_wai_sem_tmo: dlsym(RTLD_DEFAULT) answer on FW 2.00.
                                      * ss_sem falls back to it when sem_real reads 0 (the core zeroes our bss on
                                      * every ON, while another mod may still chain into ss_sem). */
#define SHOT_CAT       0x200au       /* exposure start message */
#define SHOT_MID       0x1026u
#define SS_MSG_CAT     0x3410u       /* ObjSystemSound "play" command */
#define SS_MSG_MID     0x1120u
#define SS_BEEP_SHA    0x0002u       /* beeplist BEEP_ID_SHA = the row this mod swaps */
#define PLAY_GAP_MS    25u           /* one play per exposure-start message; guards repeats */
#define LOG_PLAYS      16u

typedef void *(*dlsym_fn)(void *, const char *);
typedef void *(*dlopen_fn)(const char *, int);
#define RTLD_LAZY_NOLOAD 0x5     /* RTLD_LAZY | RTLD_NOLOAD: a handle to an already loaded library */
typedef int   (*getinst_fn)(const char *, int, void **);
typedef void  (*msg_ctor_fn)(void *, uint32_t, uint32_t);
typedef void  (*dtor_fn)(void *);
typedef void  (*addp_fn)(void *, uint32_t, const void *);
typedef void  (*prm_ctor_fn)(void *, uint32_t);
typedef int   (*issue_fn)(void *, void *);
typedef uint32_t (*getid_fn)(const void *);
typedef int   (*send_fn)(void *, uint32_t, void *);
typedef int   (*sem_fn)(void *, void *, void *, void *);

/* bss layout: [0] = submenu selection (written by the core), state after it. */
struct ss_state {
    uint8_t  cfg[4];
    uint32_t found;          /* 1 once the shutter row is known */
    uint32_t row;            /* physical address of the row */
    uint32_t buf;            /* physical address of the sample buffer */
    uint32_t cap;            /* buffer capacity */
    uint32_t orig_len;       /* original length (stock) */
    uint32_t cur_len;        /* length we last wrote */
    uint32_t cur_sel;        /* option shown as active */
    /* play-on-shot trigger */
    uint32_t hooked;         /* 1 while our two GOT slots are installed */
    uint32_t send_slot, sem_slot;
    send_fn  send_real;
    sem_fn   sem_real;
    getid_fn get_cat, get_mid;
    msg_ctor_fn msg_ctor;
    dtor_fn  msg_dtor, prm_dtor;
    addp_fn  msg_addp;
    prm_ctor_fn prm_ctor;
    issue_fn issue;
    void    *ss_inst;
    uint32_t pending;        /* set by ss_send, taken by ss_sem */
    uint32_t busy;           /* one heartbeat at a time does the play */
    uint32_t shots, plays, logged, last_play_ms;
    uint32_t sem_mine;       /* 1 when the sem GOT slot holds ss_sem (0: another mod owns it) */
    uint32_t send_calls, sem_calls, ring_idx;   /* diagnostics, read with /proc/PID/mem */
    uint32_t ring[16];                          /* last messages seen: category << 16 | id */
    uint8_t  orig[MAX_SOUND];
    uint8_t  file[MAX_SOUND];
};
extern uint8_t __smod_bss[] __attribute__((visibility("hidden"), aligned(4)));   /* ALIGN(4) in mod_v2.ld */
#define S ((volatile struct ss_state *)__smod_bss)
_Static_assert(sizeof(struct ss_state) == 65728, "keep --bss in build_a7c.sh in step");

/* ---- raw Linux system calls (ARM EABI) ---- */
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

static void ss_log(const char *tag, uint32_t val) {
    char b[48];
    int n = 0;
    while (tag[n] && n < 24) { b[n] = tag[n]; n++; }
    b[n++] = ' ';
    for (int s = 28; s >= 0; s -= 4) {
        unsigned d = (val >> s) & 0xfu;
        b[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
    }
    b[n++] = '\n';
    long fd = sc3(NR_open, (long)"/tmp_bt/mods/shutter_sound.log", O_WRONLY_CREAT_APPEND, 0644);
    if (!is_err(fd)) {
        (void)sc3(NR_write, fd, (long)b, n);
        (void)sc3(NR_close, fd, 0, 0);
    }
}

/* Map [phys, phys+len) of /dev/mem uncached. Returns the address of phys, or 0. */
static volatile uint8_t *map_phys(long fd, uint32_t phys, uint32_t len, uint32_t *base, uint32_t *size) {
    uint32_t lo = phys & ~(PAGE - 1u);
    uint32_t hi = (phys + len + PAGE - 1u) & ~(PAGE - 1u);
    long p = sc6(NR_mmap2, 0, (long)(hi - lo), PROT_RW, MAP_SHARED, fd, (long)(lo / PAGE));
    if (is_err(p)) return 0;
    *base = (uint32_t)p;
    *size = hi - lo;
    return (volatile uint8_t *)(p + (phys - lo));
}
static void unmap(uint32_t base, uint32_t size) { if (base) (void)sc3(NR_munmap, (long)base, (long)size, 0); }

/* Read a whole sound file into S->file. Returns its size, or 0 if missing or invalid. */
static uint32_t read_sound(const char *path) {
    long fd = sc3(NR_open, (long)path, O_RDONLY, 0);
    if (is_err(fd)) return 0;
    uint32_t n = 0;
    for (;;) {
        if (n == MAX_SOUND) {                     /* too big: make sure it really is */
            uint8_t extra;
            long r = sc3(NR_read, fd, (long)&extra, 1);
            if (r != 0) n = 0;
            break;
        }
        long r = sc3(NR_read, fd, (long)(S->file + n), (long)(MAX_SOUND - n));
        if (r < 0 || is_err(r)) { n = 0; break; }
        if (r == 0) break;
        n += (uint32_t)r;
    }
    (void)sc3(NR_close, fd, 0, 0);
    if (n == 0 || (n & 31u)) return 0;          /* must be whole 32-byte blocks */
    return n;
}

static const char *sound_path(uint32_t sel) {
    switch (sel) {
    case 1: return "/usr/share/avsystemsound/Dslr_Emnt_Shutter_Sha3.bin";
    case 2: return "/usr/share/avsystemsound/Dslr_Emnt_Shutter_Sha4.bin";
    case 3: return "/tmp_bt/mods/ss_custom1.bin";
    case 4: return "/tmp_bt/mods/ss_custom2.bin";
    case 5: return "/tmp_bt/mods/ss_custom3.bin";
    default: return 0;                           /* 0 = stock (the saved original) */
    }
}

static int same(volatile const uint8_t *a, volatile const uint8_t *b, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) if (a[i] != b[i]) return 0;
    return 1;
}
static void copy32(volatile uint8_t *dst, volatile const uint8_t *src, uint32_t n) {
    for (uint32_t i = 0; i < n; i += 4)
        *(volatile uint32_t *)(dst + i) = *(volatile const uint32_t *)(src + i);
}

/* Find the stock shutter row (needs the stock file in S->file, size n). */
static int find_row(long fd, uint32_t stock_len) {
    uint32_t mb = 0, ms = 0;
    volatile uint8_t *m = map_phys(fd, SCAN_PHYS, SCAN_LEN, &mb, &ms);
    if (!m) { ss_log("ss_err_map_scan", 0); return 0; }
    volatile const uint32_t *w = (volatile const uint32_t *)m;
    uint32_t hits = 0, row = 0, buf = 0, cap = 0;
    for (uint32_t i = 3; i + 5u < SCAN_LEN / 4u; i++) {      /* i = index of the kind word (+12) */
        if (w[i] != ROW_KIND || w[i - 1] != stock_len || (w[i + 5] & 0xffff0000u) != ROW_FLAGS_HI) continue;
        uint32_t b = w[i + 3], c = w[i + 4];
        if ((b & 3u) || c < stock_len || c > 0x100000u) continue;
        uint32_t bb = 0, bs = 0;
        volatile uint8_t *pb = map_phys(fd, b, stock_len, &bb, &bs);
        if (!pb) continue;
        if (same(pb, S->file, stock_len)) { hits++; row = SCAN_PHYS + (i - 3u) * 4u; buf = b; cap = c; }
        unmap(bb, bs);
    }
    unmap(mb, ms);
    ss_log("ss_scan_hits", hits);
    if (hits != 1) return 0;
    S->row = row; S->buf = buf; S->cap = cap; S->orig_len = stock_len; S->cur_len = stock_len;
    return 1;
}

/* Is the saved row still the one we wrote? */
static int row_ok(long fd) {
    uint32_t rb = 0, rs = 0;
    volatile uint8_t *r = map_phys(fd, S->row, 36, &rb, &rs);
    if (!r) return 0;
    volatile const uint32_t *w = (volatile const uint32_t *)r;
    int ok = (w[8] & 0xffff0000u) == ROW_FLAGS_HI && w[3] == ROW_KIND && w[6] == S->buf && w[7] == S->cap && w[2] == S->cur_len;
    unmap(rb, rs);
    return ok;
}

/* Write n bytes from src as the shutter sound; safest order first. */
static int load(long fd, volatile const uint8_t *src, uint32_t n) {
    if (n > S->cap) { ss_log("ss_err_too_big", n); return 0; }
    uint32_t rb = 0, rs = 0, bb = 0, bs = 0;
    volatile uint8_t *r = map_phys(fd, S->row, 36, &rb, &rs);
    volatile uint8_t *b = map_phys(fd, S->buf, n > S->cur_len ? n : S->cur_len, &bb, &bs);
    int ok = 0;
    if (r && b) {
        volatile uint32_t *len = (volatile uint32_t *)(r + 8);
        if (n > S->cur_len) { copy32(b, src, n); __asm__ volatile("dsb" ::: "memory"); *len = n; }
        else                { *len = n; __asm__ volatile("dsb" ::: "memory"); copy32(b, src, n); }
        __asm__ volatile("dsb" ::: "memory");
        ok = (*len == n) && same(b, src, n);
        if (ok) S->cur_len = n;
    }
    unmap(rb, rs);
    unmap(bb, bs);
    return ok;
}

static void apply(uint32_t sel) {
    long fd = sc3(NR_open, (long)"/dev/mem", O_RDWR | O_SYNC_ARM, 0);
    if (is_err(fd)) { ss_log("ss_err_devmem", (uint32_t)-fd); return; }
    if (S->found && !row_ok(fd)) { ss_log("ss_row_changed", S->row); S->found = 0; }
    if (!S->found) {
        uint32_t n = read_sound("/usr/share/avsystemsound/Dslr_Emnt_Shutter_Sha.bin");
        if (n && find_row(fd, n)) {
            copy32(S->orig, S->file, n);            /* the buffer matched this file byte for byte */
            S->found = 1;
            ss_log("ss_row", S->row);
        }
    }
    if (S->found) {
        const char *p = sound_path(sel);
        int ok;
        if (!p) {
            ok = load(fd, S->orig, S->orig_len);
        } else {
            uint32_t n = read_sound(p);
            ok = n ? load(fd, S->file, n) : 0;
            if (!n) ss_log("ss_err_file", sel);
        }
        if (ok) S->cur_sel = sel;
        ss_log(ok ? "ss_set" : "ss_err_set", (sel << 24) | S->cur_len);
    }
    (void)sc3(NR_close, fd, 0, 0);
}

/* ---------------- play-on-shot trigger ---------------- */

static uint32_t now_ms(void) {
    struct { long sec, nsec; } ts = { 0, 0 };
    (void)sc3(NR_clock_gettime, CLOCK_MONOTONIC, (long)&ts, 0);
    return (uint32_t)ts.sec * 1000u + (uint32_t)ts.nsec / 1000000u;
}

/* Post "play beep SS_BEEP_SHA" to ObjSystemSound. The objects are 8-byte aligned stack buffers,
 * larger than the firmware's (ObjMsg and Param), constructed and destroyed by its own code. */
static int play_sha(void) {
    uint64_t msg[16], p_id[8], p_one[8], p_zero[8];
    for (int i = 0; i < 16; i++) msg[i] = 0;
    for (int i = 0; i < 8; i++) { p_id[i] = 0; p_one[i] = 0; p_zero[i] = 0; }
    S->msg_ctor(msg, SS_MSG_CAT, SS_MSG_MID);
    S->prm_ctor(p_id, SS_BEEP_SHA);
    S->prm_ctor(p_one, 1u);
    S->prm_ctor(p_zero, 0u);
    S->msg_addp(msg, 0x1000u, p_id);
    S->msg_addp(msg, 0x1001u, p_one);
    S->msg_addp(msg, 0x1002u, p_zero);
    int rc = S->issue(S->ss_inst, msg);
    S->prm_dtor(p_zero);
    S->prm_dtor(p_one);
    S->prm_dtor(p_id);
    S->msg_dtor(msg);
    return rc;
}

/* Runs on whatever thread calls osal_wai_sem_tmo, before the real call. */
static __attribute__((noinline)) void heartbeat(void) {
    if (!S->pending) return;
    if (__atomic_exchange_n(&((struct ss_state *)S)->busy, 1u, __ATOMIC_ACQUIRE)) return;
    if (__atomic_exchange_n(&((struct ss_state *)S)->pending, 0u, __ATOMIC_ACQ_REL) && S->hooked) {
        uint32_t t = now_ms();
        if (!S->plays || t - S->last_play_ms >= PLAY_GAP_MS) {
            int rc = play_sha();
            S->last_play_ms = t;
            S->plays++;
            if (S->logged < LOG_PLAYS) {     /* rc in the top half, shots seen so far below */
                S->logged++;
                ss_log("ss_play", ((uint32_t)rc << 16) | (S->shots & 0xffffu));
            }
        }
    }
    __atomic_store_n(&((struct ss_state *)S)->busy, 0u, __ATOMIC_RELEASE);
}

/* GOT hooks: both end in a tail call, so no thread waits inside this mod's code. */
__attribute__((used)) int ss_send(void *self, uint32_t a, void *msg) {
    send_fn real = S->send_real;
    if (msg && S->hooked) {
        uint32_t cat = S->get_cat(msg), mid = S->get_mid(msg);
        S->send_calls++;
        S->ring[S->ring_idx & 15u] = (cat << 16) | (mid & 0xffffu);
        S->ring_idx++;
        if (cat == SHOT_CAT && mid == SHOT_MID) {
            S->shots++;
            S->pending = 1u;
        }
    }
    return real(self, a, msg);
}
__attribute__((used)) int ss_sem(void *a, void *b, void *c, void *d) {
    sem_fn real = S->sem_real;
    if (!real) real = (sem_fn)OSAL_IM_PLT;     /* bss was just zeroed: still reach the real wait */
    S->sem_calls++;
    heartbeat();
    return real(a, b, c, d);
}

/* Library ranges from /proc/self/maps. */
struct libs {
    uint32_t obj_base, obj_rx_hi;    /* libObj.so text (offset 0) */
    uint32_t obj_rw_lo, obj_rw_hi;   /* libObj.so writable data (holds the GOT) */
    uint32_t dl_base;                /* libdl-2.11.2.so (offset 0) */
    uint32_t osal_lo, osal_hi;       /* libosal_uipc.so text: where osal_wai_sem_tmo is bound */
};
static int streq(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
static uint32_t hexval(const char *l, uint32_t *i) {
    uint32_t v = 0;
    for (;;) {
        char c = l[*i];
        uint32_t d;
        if (c >= '0' && c <= '9') d = (uint32_t)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (uint32_t)(c - 'a' + 10);
        else break;
        v = v * 16u + d;
        (*i)++;
    }
    return v;
}
static void maps_line(const char *l, struct libs *L) {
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
    const char *leaf = 0;
    for (uint32_t j = i; l[j]; j++) if (l[j] == '/') leaf = l + j + 1;
    if (!leaf) return;
    if (streq(leaf, "libObj.so")) {
        /* Other mods may have split the text mapping (an "rwxp" page in the middle), so the text
         * range is the span of all executable pieces, and the data mapping is the writable,
         * non-executable piece that holds the GOT. */
        if (off == 0 && r == 'r' && x == 'x' && !L->obj_base) { L->obj_base = lo; L->obj_rx_hi = hi; }
        else if (x == 'x' && L->obj_base && hi > L->obj_rx_hi) L->obj_rx_hi = hi;
        else if (r == 'r' && w == 'w' && x != 'x' && L->obj_base &&
                 lo <= L->obj_base + OBJ_GOT_SEND && L->obj_base + OBJ_GOT_SEND + 4u <= hi) {
            L->obj_rw_lo = lo; L->obj_rw_hi = hi;
        }
    } else if (streq(leaf, "libdl-2.11.2.so") && off == 0 && x == 'x' && !L->dl_base) {
        L->dl_base = lo;
    } else if (streq(leaf, "libosal_uipc.so") && off == 0 && x == 'x' && !L->osal_lo) {
        L->osal_lo = lo; L->osal_hi = hi;
    }
}
static int read_maps(struct libs *L) {
    char buf[512], line[200];
    uint32_t len = 0;
    L->obj_base = L->obj_rx_hi = L->obj_rw_lo = L->obj_rw_hi = L->dl_base = 0;
    L->osal_lo = L->osal_hi = 0;
    long fd = sc3(NR_open, (long)"/proc/self/maps", O_RDONLY, 0);
    if (is_err(fd)) return 0;
    for (;;) {
        long got = sc3(NR_read, fd, (long)buf, (long)sizeof(buf));
        if (got <= 0 || is_err(got)) break;
        for (long k = 0; k < got; k++) {
            if (buf[k] != '\n') { if (len + 1u < sizeof(line)) line[len++] = buf[k]; continue; }
            line[len] = 0;
            maps_line(line, L);
            len = 0;
        }
    }
    (void)sc3(NR_close, fd, 0, 0);
    return L->obj_base && L->obj_rw_lo && L->dl_base;
}

/* The function a GOT slot will reach: its current value when bound, dlsym's answer while it is
 * still lazy (pointing back into libObj's PLT). 0 when the slot holds something we don't know. */
static uint32_t slot_target(const struct libs *L, uint32_t slot, uint32_t sym, uint32_t ours) {
    uint32_t v = *(volatile uint32_t *)slot;
    if (!sym) return 0;
    if (v == sym) return sym;
    if (v >= L->obj_base && v < L->obj_rx_hi) return sym;    /* lazy: PLT stub */
    if (v == ours) return sym;                               /* left over from an earlier load */
    return 0;
}

static int hook_err(uint32_t code) { ss_log("ss_hook_err", code); return 0; }

static int hooks_on(void) {
    struct libs L;
    if (S->hooked) return 1;
    ss_log("ss_trigger_v", 4);
    if (!read_maps(&L)) return hook_err(1);
    uint32_t send_slot = L.obj_base + OBJ_GOT_SEND, sem_slot = L.obj_base + OBJ_GOT_SEM;
    uint32_t dl_slot = L.obj_base + OBJ_GOT_DLSYM;
    if (*(volatile uint32_t *)L.obj_base != 0x464c457fu) return hook_err(2);      /* "\x7fELF" */
    if (send_slot < L.obj_rw_lo || send_slot + 4u > L.obj_rw_hi ||
        sem_slot < L.obj_rw_lo || sem_slot + 4u > L.obj_rw_hi ||
        dl_slot < L.obj_rw_lo || dl_slot + 4u > L.obj_rw_hi) return hook_err(3);
    dlsym_fn ds = (dlsym_fn)(L.dl_base + DL_DLSYM_OFF);
    uint32_t dlv = *(volatile uint32_t *)dl_slot;          /* libObj's own dlsym binding agrees? */
    if (dlv != (uint32_t)ds && !(dlv >= L.obj_base && dlv < L.obj_rx_hi)) return hook_err(4);

    uint32_t send_sym = (uint32_t)ds(0, "_ZN3MWF6ObjPin4SendEjPNS_6ObjMsgE");
    /* libObj binds osal_wai_sem_tmo into libosal_uipc.so, while dlsym(RTLD_DEFAULT) answers with
     * im.elf's PLT stub (0x9118). Ask libosal_uipc.so itself first, so that OFF can put back the
     * exact value the slot had before any mod touched it (emulator, 2026-12-06). */
    uint32_t sem_any  = (uint32_t)ds(0, "osal_wai_sem_tmo");
    uint32_t sem_sym  = 0;
    dlopen_fn dop = (dlopen_fn)ds(0, "dlopen");
    if (dop) {
        void *h = dop("libosal_uipc.so", RTLD_LAZY_NOLOAD);
        if (h) sem_sym = (uint32_t)ds(h, "osal_wai_sem_tmo");
    }
    ss_log("ss_sem_lib", sem_sym);
    if (!sem_sym) sem_sym = sem_any;
    S->get_cat  = (getid_fn)ds(0, "_ZNK3MWF6ObjMsg13GetCategoryIdEv");
    S->get_mid  = (getid_fn)ds(0, "_ZNK3MWF6ObjMsg12GetMessageIdEv");
    S->msg_ctor = (msg_ctor_fn)ds(0, "_ZN3MWF6ObjMsgC1Ejj");
    S->msg_dtor = (dtor_fn)ds(0, "_ZN3MWF6ObjMsgD1Ev");
    S->msg_addp = (addp_fn)ds(0, "_ZN3MWF6ObjMsg8AddParamEjRKNS_5ParamE");
    S->prm_ctor = (prm_ctor_fn)ds(0, "_ZN3MWF17ParamStd_TemplateIjLNS_5Param4TypeE8EEC1Ej");
    S->prm_dtor = (dtor_fn)ds(0, "_ZN3MWF17ParamStd_TemplateIjLNS_5Param4TypeE8EED1Ev");
    S->issue    = (issue_fn)ds(0, "_ZN3MWF5ObjIf17IssueCommandAsyncEPvPNS_6ObjMsgE");
    getinst_fn gi = (getinst_fn)ds(0, "_ZN3MWF5ObjIf11GetInstanceEPKciPPv");
    if (!S->get_cat || !S->get_mid || !S->msg_ctor || !S->msg_dtor || !S->msg_addp ||
        !S->prm_ctor || !S->prm_dtor || !S->issue || !gi) return hook_err(5);

    void *inst = 0;
    int irc = gi("ObjSystemSound", 0, &inst);
    if (!inst) { ss_log("ss_inst_rc", (uint32_t)irc); return hook_err(6); }
    S->ss_inst = inst;

    uint32_t my_send = (uint32_t)&ss_send, my_sem = (uint32_t)&ss_sem;
    if (sem_any != OSAL_IM_PLT) ss_log("ss_sem_plt", sem_any);   /* fallback constant would be stale */
    uint32_t send_real = slot_target(&L, send_slot, send_sym, my_send);
    uint32_t sem_real  = slot_target(&L, sem_slot, sem_sym, my_sem);
    uint32_t sem_mine  = 1;
    /* In the emulator the slot is bound into libosal_uipc.so while dlsym(RTLD_DEFAULT) answers
     * with another library's osal_wai_sem_tmo. The bound value is what libObj really calls, so
     * keep it when it points into libosal_uipc.so's text. */
    if (!sem_real) {
        uint32_t v = *(volatile uint32_t *)sem_slot;
        ss_log("ss_sem_dlsym", sem_sym);
        if (L.osal_lo && v >= L.osal_lo && v < L.osal_hi) sem_real = v;
    }
    if (!send_real) { ss_log("ss_send_slot", *(volatile uint32_t *)send_slot); return hook_err(7); }
    /* Another mod's hook in the sem slot (Screen Color). Never chain on top of it: if that hook
     * already chains into ss_sem (we were ON under it before) we would build a loop. Leave the
     * slot alone; plays still happen while that hook chains into ss_sem. */
    if (!sem_real) {
        ss_log("ss_sem_shared", *(volatile uint32_t *)sem_slot);
        if (!sem_sym) return hook_err(8);
        sem_real = sem_sym;
        sem_mine = 0;
    }

    S->send_real = (send_fn)send_real;
    S->sem_real  = (sem_fn)sem_real;
    S->send_slot = send_slot;
    S->sem_slot  = sem_slot;
    S->sem_mine  = sem_mine;
    S->pending = 0;
    S->busy = 0;
    S->hooked = 1;
    __asm__ volatile("dsb" ::: "memory");
    if (sem_mine) *(volatile uint32_t *)sem_slot = my_sem;
    *(volatile uint32_t *)send_slot = my_send;
    __asm__ volatile("dsb" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
    ss_log("ss_hooked", my_send);
    return 1;
}

static void hooks_off(void) {
    if (!S->hooked) return;
    uint32_t my_send = (uint32_t)&ss_send, my_sem = (uint32_t)&ss_sem;
    /* Put the real functions back (only where our hook is still the one installed). */
    if (*(volatile uint32_t *)S->send_slot == my_send) *(volatile uint32_t *)S->send_slot = (uint32_t)S->send_real;
    if (S->sem_mine && *(volatile uint32_t *)S->sem_slot == my_sem)
        *(volatile uint32_t *)S->sem_slot = (uint32_t)S->sem_real;
    __asm__ volatile("dsb" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
    S->hooked = 0;          /* the real pointers stay valid for threads already inside a hook */
    ss_log("ss_unhooked", S->plays);
    /* Diagnostics for the camera test: what the Send hook saw while ON. */
    ss_log("ss_shots", S->shots);
    ss_log("ss_send_calls", S->send_calls);
    ss_log("ss_sem_calls", S->sem_calls);
    uint32_t n = S->ring_idx < 16u ? S->ring_idx : 16u;
    for (uint32_t i = 0; i < n; i++) ss_log("ss_msg", S->ring[(S->ring_idx - n + i) & 15u]);
}

/* ON (1) and OFF (0) lifecycle; reason 2 = the selection changed while ON. */
__attribute__((section(".text.arri_life"), used)) void ss_life(int reason) {
    if (reason == 0) {
        hooks_off();
        if (S->found) apply(0);
        return;
    }
    apply(S->cfg[0]);
    if (reason == 1) (void)hooks_on();
}
