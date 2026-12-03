/* MIT License - See NOTICE in src/mods/look_picker/
 * LookPicker.mod: SMOD v2 Live-View Glass Rail 18-slot LUT picker for Sony ILCE-7C FW 2.00.
 *
 * Frontend architecture (zero heap alloc, zero idle redraw, >60% unobstructed live view):
 * - Left 62% (0..395): transparent liveview with a compact top-left Live Badge capsule.
 * - Right floating rail (396..628): translucent glass dock with family accent bar,
 *   3 family quick-tabs (ZV / FILM / GR), 5-row rolling viewport over Stock + 18 LUTs,
 *   10-step real-time Strength bar (10%..100% via zvc_fl4.ko strength10), and A/B + Done dock.
 * - Typography & color: Sony native proportional English font (0x02066005 with fallback),
 *   GPU-native Widget::setFilterColor + Widget::setLocalScale + GEN_Panel native 1px borders.
 * - Ergonomics: live preview on scroll (UP/DOWN), live strength adjust (LEFT/RIGHT),
 *   instant close keeping look (OK / MENU / Done / tap unobstructed liveview), A/B compare,
 *   and 2s long-press MENU shortcut.
 */
#include <stdint.h>
#include "zvc_looks_data.h"

#define LP_MAGIC 0x4c504b32u /* "LPK2" */

#define LP_ROWS        5
#define LP_TOTAL_ITEMS 19 /* 0 = Stock (Off), 1..18 = LUT slots */
#define LP_NUM_PANELS  25
#define LP_NUM_LABELS  16
#define LP_PANEL_BYTES 0x200u
#define LP_LABEL_BYTES 0x400u

/* Verified Sony ILCE-7C FW 2.00 EventManager::push key IDs (qemu-a7c + viewUnified2.so). */
#define KEY_ENTER_PRESS 0x15010042u
#define KEY_ENTER_REL   0x15010041u
#define KEY_UP_PRESS    0x15010052u
#define KEY_UP_REL      0x15010051u
#define KEY_DOWN_PRESS  0x15010062u
#define KEY_DOWN_REL    0x15010061u
#define KEY_RIGHT_PRESS 0x15010072u
#define KEY_RIGHT_REL   0x15010071u
#define KEY_LEFT_PRESS  0x15010082u
#define KEY_LEFT_REL    0x15010081u
#define KEY_MENU_PRESS  0x150100f2u
#define KEY_MENU_REL    0x150100f1u
#define KEY_MENU_POLL   0x150100f0u
#define KEY_MENU_SYNTH  0x15010102u

#define ZVC_FD_LOAD        0x7E5Cu
#define ZVC_FD_APPLY       0x7E5Du
#define ZVC_FD_CATALOG     0x7E5Eu
#define ZVC_CATALOG_DIGEST 0x5c6715ffu
#define ZVC_CATALOG_COMMIT 0x100u

#define LP_HOLD_MS 2000u

/* Label horizontal align IDs */
#define HALIGN_LEFT   0x02066025u
#define HALIGN_CENTER 0x02066026u
#define HALIGN_RIGHT  0x02066027u

/* Font IDs */
#define FONT_SONY_ENGLISH 0x02066005u
#define FONT_SONY_DEFAULT 0x02076000u

/* Hit-test target IDs */
#define HIT_NONE       -1
#define HIT_LIVEVIEW   -2
#define HIT_ROW_BASE   0   /* 0..4 */
#define HIT_TAB_BASE   10  /* 10..12: ZV / FILM / GR */
#define HIT_STR_MINUS  20
#define HIT_STR_PLUS   21
#define HIT_ACT_AB     30
#define HIT_ACT_DONE   31

/* Panel index map (25 panels total) */
enum {
    PNL_BADGE = 0,
    PNL_BADGE_ACCENT = 1,
    PNL_RAIL = 2,
    PNL_RAIL_ACCENT = 3,
    PNL_DIV_TOP = 4,
    PNL_DIV_BOT = 5,
    PNL_TAB0 = 6,
    PNL_TAB1 = 7,
    PNL_TAB2 = 8,
    PNL_ROW0 = 9,
    PNL_ROW4 = 13,
    PNL_RACC0 = 14,
    PNL_RACC4 = 18,
    PNL_STR_TRACK = 19,
    PNL_STR_FILL = 20,
    PNL_STR_MINUS = 21,
    PNL_STR_PLUS = 22,
    PNL_ACT_AB = 23,
    PNL_ACT_DONE = 24
};

/* Label index map (16 labels total) */
enum {
    LBL_BADGE = 0,
    LBL_HDR_TITLE = 1,
    LBL_HDR_COUNT = 2,
    LBL_TAB0 = 3,
    LBL_TAB1 = 4,
    LBL_TAB2 = 5,
    LBL_ROW0 = 6,
    LBL_ROW4 = 10,
    LBL_STR_VAL = 11,
    LBL_STR_MINUS = 12,
    LBL_STR_PLUS = 13,
    LBL_ACT_AB = 14,
    LBL_ACT_DONE = 15
};

/* Verified Sony ILCE-7C FW 2.00 libObj.so symbols (ref base 0x05d00000). */
#define LIBOBJ_REF_BASE     0x05d00000u
#define FN_WIDGET_CTOR      (LIBOBJ_REF_BASE + 0x006192edu)
#define FN_PANEL_CTOR       (LIBOBJ_REF_BASE + 0x00435ff9u)
#define FN_LABEL_CTOR       (LIBOBJ_REF_BASE + 0x003e8aa9u)
#define FN_WIDGET_SET_LAYER (LIBOBJ_REF_BASE + 0x0061924du)
#define FN_WIDGET_SET_POS   (LIBOBJ_REF_BASE + 0x0061919du)
#define FN_WIDGET_SET_COLOR (LIBOBJ_REF_BASE + 0x006191d5u)
#define FN_WIDGET_SET_SCALE (LIBOBJ_REF_BASE + 0x006191f1u)
#define FN_PANEL_SET_SIZE   (LIBOBJ_REF_BASE + 0x0043643bu)
#define FN_PANEL_SET_COLOR  (LIBOBJ_REF_BASE + 0x00435f31u)
#define FN_PANEL_SET_ESIZE  (LIBOBJ_REF_BASE + 0x0043641fu)
#define FN_PANEL_SET_ECOLOR (LIBOBJ_REF_BASE + 0x00435efbu)
#define FN_LABEL_SET_SIZE   (LIBOBJ_REF_BASE + 0x003e90e9u)
#define FN_LABEL_SET_TEXT   (LIBOBJ_REF_BASE + 0x003e8637u)
#define FN_LABEL_SET_HALIGN (LIBOBJ_REF_BASE + 0x003e86a5u)
#define FN_LABEL_SET_VALIGN (LIBOBJ_REF_BASE + 0x003e87f3u)
#define FN_LABEL_SET_FONT   (LIBOBJ_REF_BASE + 0x003e8717u)
#define FN_LAYER_SET_ACTIVE (LIBOBJ_REF_BASE + 0x0061ae6fu)
#define FN_LAYER_SET_CLEAR  (LIBOBJ_REF_BASE + 0x0061ae99u)
#define FN_WGT_SET_ANIMATE  (LIBOBJ_REF_BASE + 0x00632691u)
#define FN_WGT_ON_ANIMATE   (LIBOBJ_REF_BASE + 0x00632333u)
#define FN_LAYER_MOVE_LAST  (LIBOBJ_REF_BASE + 0x0062d071u)
#define FN_ID_GEN           (LIBOBJ_REF_BASE + 0x0066d49du)
#define FN_WS_GET_INSTANCE  (LIBOBJ_REF_BASE + 0x0061ca71u)
#define FN_WS_CREATE_LAYER  (LIBOBJ_REF_BASE + 0x0061cc89u)
#define FN_WS_GET_LAYER     (LIBOBJ_REF_BASE + 0x0061e791u)
#define FN_WS_DESTROY_LAYER (LIBOBJ_REF_BASE + 0x0061e7afu)
#define FN_LABEL_DTOR       (LIBOBJ_REF_BASE + 0x003e94d9u)
#define FN_PANEL_DTOR       (LIBOBJ_REF_BASE + 0x00435f69u)
#define FN_WIDGET_DTOR      (LIBOBJ_REF_BASE + 0x006192a9u)
#define FN_WS_MOUSE_POS     (LIBOBJ_REF_BASE + 0x0061cd59u)
#define FN_WS_MOUSE_STATE   (LIBOBJ_REF_BASE + 0x0061cd85u)
#define FN_INFRA_GET_INST   (LIBOBJ_REF_BASE + 0x008b8afdu)
#define FN_INFRA_EVENT_STAT (LIBOBJ_REF_BASE + 0x008b925du)

typedef void (*ctor_fn)(void *);
typedef void (*unary_fn)(void *);
typedef void (*bool_fn)(void *, int);
typedef void (*layer_id_fn)(void *, const uint32_t *);
typedef void (*vec2_fn)(void *, const float *);
typedef void (*size_fn)(void *, float, float);
typedef void (*text_fn)(void *, const char *);
typedef void (*u32_fn)(void *, uint32_t);
typedef void (*color_fn)(void *, const unsigned char *);
typedef uint32_t (*id_fn)(const char *);
typedef void *(*ws_inst_fn)(void);
typedef void *(*create_layer_fn)(void *, const uint32_t *);
typedef void (*mouse_pos_fn)(const void *, unsigned char, short *, short *);
typedef int (*mouse_state_fn)(const void *, unsigned char, unsigned char);
typedef int (*event_stat_fn)(void *, int, int, void *);

struct lp_timespec {
    long tv_sec;
    long tv_nsec;
};

struct lp_state {
    uint32_t status_magic;   /* 0x46534c31u ("FSL1"): mlv2 Mods menu live status label */
    char     status_text[16]; /* e.g. "Off", "Velvia 70%" (NUL-terminated, <= 15 chars) */
    uint32_t magic;
    int32_t  attached;
    int32_t  visible;
    int32_t  cursor;      /* 0 = Stock, 1..18 = LUT slots */
    int32_t  scroll_top;  /* 0..14 */
    int32_t  sel;         /* effective applied slot: 0..18 */
    int32_t  last_sel;    /* remembered non-zero LUT slot: 1..18 */
    int32_t  strength10;  /* 1..10 (10%..100%) */
    int32_t  ab_orig;     /* 1 = A/B comparing original Stock */
    int32_t  pressed_hit; /* active touch press hit id or HIT_NONE */
    int32_t  catalog_ready;
    int32_t  last_apply_rc;
    uint32_t dirty;
    int32_t  pending_slot_delta; /* written by input thread, drained by UI thread */
    int32_t  pending_str_delta;  /* written by input thread, drained by UI thread */
    uint32_t pending_close;      /* written by input thread, drained by UI thread */
    uint32_t ticks;
    uint32_t last_tick_ms;
    uint32_t tid;
    uint32_t skip_first_menu;
    uint32_t swallow_enter_rel;
    uint32_t swallow_menu_rel;
    uint32_t need_top_raise;
    uint32_t hold_have_sample;
    uint32_t hold_released;
    uint32_t hold_pending;
    uint32_t hold_fired;
    uint32_t hold_last_sample;
    uint32_t hold_started;
    uint32_t touch_ready;
    uint32_t touching;
    int32_t  touch_hit;
    uint32_t touch_cancelled;
    uint32_t last_touch_state;
    void    *system;
    void    *keys;
    void    *layer;
    void    *ticker_layer;
    uint32_t layer_id;
    uint32_t ticker_layer_id;
    uintptr_t orig_ticker_vptr;
    uintptr_t vtable[42];
    uint8_t  panels[LP_NUM_PANELS][LP_PANEL_BYTES];
    uint8_t  ticker_buf[LP_PANEL_BYTES];
    uint8_t  labels[LP_NUM_LABELS][LP_LABEL_BYTES];
    char     texts[LP_NUM_LABELS][48];
};

_Static_assert(sizeof(struct lp_state) <= 32768u, "lp_state fits --bss 32768");

/* Concise display labels for the 19 rolling slots (0 = Stock, 1..18 = LUTs). */
static const char lp_short_names[LP_TOTAL_ITEMS][20] = {
    "Stock (Off)",
    "Standard ST",
    "Portrait PT",
    "Neutral NT",
    "Film FL",
    "Sony FL2",
    "Sony FL3",
    "Instant IN",
    "Soft Highkey",
    "Classic Chrome",
    "Classic Neg",
    "Nostalgic Neg",
    "Astia",
    "Velvia",
    "Pro Neg Hi",
    "Pro Neg Std",
    "Provia",
    "GR Positive",
    "GR Negative"
};

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define LP_STATE ((volatile struct lp_state *)__smod_bss)

extern uint32_t lp_orig_event_push(void *mgr, void *ev, uint32_t notify)
    __attribute__((visibility("hidden")));

static long sc3(long n, long a, long b, long c) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static uint32_t current_tid(void) {
    register long r0 __asm__("r0") = 0;
    register long r7 __asm__("r7") = 224; /* __NR_gettid */
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7) : "memory");
    return (uint32_t)r0;
}

static uint32_t now_ms(void) {
    struct lp_timespec ts;
    if (sc3(263, 1 /* CLOCK_MONOTONIC */, (long)&ts, 0) != 0) return 0u;
    return (uint32_t)((uint64_t)(uint32_t)ts.tv_sec * 1000u + (uint32_t)ts.tv_nsec / 1000000u);
}

static void lp_log(const char *tag, uint32_t val) {
    char buf[48];
    int n = 0;
    while (tag[n] && n < 24) { buf[n] = tag[n]; n++; }
    buf[n++] = ' ';
    for (int s = 28; s >= 0; s -= 4) {
        unsigned d = (val >> s) & 0xfu;
        buf[n++] = (char)(d < 10u ? '0' + d : 'a' + d - 10u);
    }
    buf[n++] = '\n';
    int fd = (int)sc3(5, (long)"/tmp_bt/mods/look_picker.log", 0x441, 0644);
    if (fd >= 0) {
        (void)sc3(4, fd, (long)buf, n);
        (void)sc3(6, fd, 0, 0);
    }
}

static void lp_memcpy(void *dst, const void *src, uint32_t n) {
    if ((((uintptr_t)dst | (uintptr_t)src | n) & 3u) == 0u) {
        uint32_t *d = (uint32_t *)dst;
        const uint32_t *s = (const uint32_t *)src;
        for (uint32_t i = 0; i < (n >> 2); i++) d[i] = s[i];
        return;
    }
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (uint32_t i = 0; i < n; i++) d[i] = s[i];
}

static void lp_memset(void *dst, uint8_t val, uint32_t n) {
    if ((((uintptr_t)dst | n) & 3u) == 0u) {
        uint32_t w = (uint32_t)val | ((uint32_t)val << 8) |
                     ((uint32_t)val << 16) | ((uint32_t)val << 24);
        uint32_t *d = (uint32_t *)dst;
        for (uint32_t i = 0; i < (n >> 2); i++) d[i] = w;
        return;
    }
    uint8_t *d = (uint8_t *)dst;
    for (uint32_t i = 0; i < n; i++) d[i] = val;
}

static int str_append(char *dst, int pos, int cap, const char *s) {
    while (*s && pos < cap - 1) dst[pos++] = *s++;
    dst[pos] = '\0';
    return pos;
}

static int uint_append(char *dst, int pos, int cap, uint32_t v, int pad2) {
    char tmp[12];
    int n = 0;
    if (v == 0u) {
        tmp[n++] = '0';
    } else {
        while (v > 0u && n < 10) {
            uint32_t q = 0u;
            while (v >= 10u) { v -= 10u; q++; }
            tmp[n++] = (char)('0' + v);
            v = q;
        }
    }
    if (pad2 && n == 1 && pos < cap - 1) dst[pos++] = '0';
    while (n > 0 && pos < cap - 1) dst[pos++] = tmp[--n];
    dst[pos] = '\0';
    return pos;
}

static uint32_t zvc_pack_strength(int32_t strength10) {
    uint32_t st = (strength10 < 1) ? 1u : (strength10 > 10 ? 10u : (uint32_t)strength10);
    /* Neutral 7-axis adjust word with strength10 in bits [27:24], packed >> 28 == 0. */
    return 9u | (9u << 5) | (9u << 10) | (9u << 15) | (0u << 20) | (st << 24);
}

static int32_t zvc_write_reg(uint32_t fd, uint32_t arg1, uint32_t arg2) {
    return (int32_t)sc3(4 /* __NR_write */, (long)fd, (long)arg1, (long)arg2);
}

static int32_t zvc_ensure_catalog(volatile struct lp_state *s) {
    uint32_t word = zvc_pack_strength(s->strength10);
    int32_t rc = zvc_write_reg(ZVC_FD_APPLY, word, 1u);
    if (rc == 0) {
        rc = zvc_write_reg(ZVC_FD_APPLY, word, (uint32_t)s->sel);
        s->catalog_ready = 1;
        s->last_apply_rc = rc;
        return rc;
    }
    if (rc == -22) {
        int32_t brc = zvc_write_reg(ZVC_FD_CATALOG, 0u, ZVC_LOOK_COUNT);
        if (brc != 0) {
            s->catalog_ready = 0;
            s->last_apply_rc = brc;
            lp_log("fd_beg_err", (uint32_t)brc);
            return brc;
        }
        for (uint32_t i = 0; i < ZVC_LOOK_COUNT; i++) {
            int32_t lrc = zvc_write_reg(ZVC_FD_LOAD, (uint32_t)(uintptr_t)zvc_look_packets[i], ZVC_PKT_BYTES);
            if (lrc != 0) {
                s->catalog_ready = 0;
                s->last_apply_rc = lrc;
                lp_log("fd_load_err", (uint32_t)lrc);
                return lrc;
            }
        }
        int32_t crc = zvc_write_reg(ZVC_FD_CATALOG, ZVC_CATALOG_DIGEST, ZVC_CATALOG_COMMIT);
        if (crc != 0) {
            s->catalog_ready = 0;
            s->last_apply_rc = crc;
            lp_log("fd_cat_err", (uint32_t)crc);
            return crc;
        }
        rc = zvc_write_reg(ZVC_FD_APPLY, word, (uint32_t)s->sel);
        lp_log("cat_loaded", (uint32_t)rc);
    } else {
        lp_log("no_kmod", (uint32_t)rc);
    }
    s->catalog_ready = (rc == 0) ? 1 : 0;
    s->last_apply_rc = rc;
    return rc;
}

static int32_t zvc_apply_slot(volatile struct lp_state *s, int32_t slot) {
    int32_t target = slot < 0 ? 0 : (slot > (int32_t)ZVC_LOOK_COUNT ? (int32_t)ZVC_LOOK_COUNT : slot);
    uint32_t word = zvc_pack_strength(s->strength10);
    int32_t rc = zvc_write_reg(ZVC_FD_APPLY, word, (uint32_t)target);
    if (rc == -22 && !s->catalog_ready) {
        rc = zvc_ensure_catalog(s);
        if (rc == 0) rc = zvc_write_reg(ZVC_FD_APPLY, word, (uint32_t)target);
    }
    s->last_apply_rc = rc;
    lp_log("apply_slot", ((uint32_t)target << 16) | ((uint32_t)s->strength10 << 8) | ((uint32_t)rc & 0xffu));
    return rc;
}

/* Family classification: 0 = ZV (1..8), 1 = FILM (9..16), 2 = GR (17..18), 3 = Stock (0). */
static int lp_slot_family(int32_t slot) {
    if (slot >= 1 && slot <= 8) return 0;
    if (slot >= 9 && slot <= 16) return 1;
    if (slot >= 17 && slot <= 18) return 2;
    return 3;
}

static const unsigned char *lp_family_accent(int fam) {
    static const unsigned char C_FAM_ZV[4]    = {240, 124,  40, 255}; /* Sony Alpha Orange */
    static const unsigned char C_FAM_FILM[4]  = { 45, 212, 191, 255}; /* Fuji Film Emerald */
    static const unsigned char C_FAM_GR[4]    = { 96, 165, 250, 255}; /* Ricoh GR Cobalt */
    static const unsigned char C_FAM_STOCK[4] = {148, 163, 184, 255}; /* Cool Silver */
    if (fam == 0) return C_FAM_ZV;
    if (fam == 1) return C_FAM_FILM;
    if (fam == 2) return C_FAM_GR;
    return C_FAM_STOCK;
}

static void place_panel(void *w, int x, int y, int width, int height) {
    const float xy[2] = {(float)x, (float)y};
    ((vec2_fn)FN_WIDGET_SET_POS)(w, xy);
    ((size_fn)FN_PANEL_SET_SIZE)(w, (float)width, (float)height);
}

static void style_panel(void *w, const unsigned char *fill, const unsigned char *edge, float ew) {
    ((color_fn)FN_PANEL_SET_COLOR)(w, fill);
    ((size_fn)FN_PANEL_SET_ESIZE)(w, ew, ew);
    if (edge) ((color_fn)FN_PANEL_SET_ECOLOR)(w, edge);
}

/* Place label with GPU-native scaling (inv_scale = 1 / scale avoids softfp fdiv). */
static void place_label_scaled(void *w, int x, int y, int width, int height,
                               float scale, float inv_scale, const unsigned char *tint) {
    const float xy[2] = {(float)x, (float)y};
    const float sc[2] = {scale, scale};
    ((vec2_fn)FN_WIDGET_SET_POS)(w, xy);
    ((size_fn)FN_LABEL_SET_SIZE)(w, (float)width * inv_scale, (float)height * inv_scale);
    ((vec2_fn)FN_WIDGET_SET_SCALE)(w, sc);
    if (tint) ((color_fn)FN_WIDGET_SET_COLOR)(w, tint);
}

static int init_panel(void *buf, uint32_t layer_id) {
    lp_memset(buf, 0, LP_PANEL_BYTES);
    ((ctor_fn)FN_PANEL_CTOR)(buf);
    ((layer_id_fn)FN_WIDGET_SET_LAYER)(buf, &layer_id);
    return 0;
}

static int init_label(void *buf, uint32_t layer_id, uint32_t halign) {
    lp_memset(buf, 0, LP_LABEL_BYTES);
    ((ctor_fn)FN_LABEL_CTOR)(buf);
    uint32_t attrs[6] = {
        FONT_SONY_ENGLISH, 0x0207a00fu, 0x0207a000u, halign, 0x02076002u, 0xffffffffu
    };
    lp_memcpy((uint8_t *)buf + 0x2b4u, attrs, sizeof(attrs));
    ((u32_fn)FN_LABEL_SET_FONT)(buf, FONT_SONY_ENGLISH);
    if (!*(void *const *)((const uint8_t *)buf + 0x1f4u)) {
        attrs[0] = FONT_SONY_DEFAULT;
        lp_memcpy((uint8_t *)buf + 0x2b4u, attrs, sizeof(attrs));
        ((u32_fn)FN_LABEL_SET_FONT)(buf, FONT_SONY_DEFAULT);
    }
    ((u32_fn)FN_LABEL_SET_HALIGN)(buf, halign);
    ((u32_fn)FN_LABEL_SET_VALIGN)(buf, 1u /* middle */);
    if (!*(void *const *)((const uint8_t *)buf + 0x1f4u)) return -1;
    ((layer_id_fn)FN_WIDGET_SET_LAYER)(buf, &layer_id);
    return 0;
}

static void lp_update_status_text(volatile struct lp_state *s) {
    char buf[16];
    int p = 0;
    if (s->sel == 0) {
        p = str_append(buf, p, 16, "Off");
    } else {
        const char *nm = zvc_look_names[s->sel - 1];
        int pct = s->strength10 * 10;
        int max_nm = (pct >= 100) ? 10 : 11;
        int i = 0;
        while (nm[i] && i < max_nm) buf[p++] = nm[i++];
        while (p > 0 && buf[p - 1] == ' ') p--;
        p = str_append(buf, p, 16, " ");
        p = uint_append(buf, p, 16, (uint32_t)pct, 0);
        p = str_append(buf, p, 16, "%");
    }
    buf[p] = '\0';
    lp_memcpy((void *)s->status_text, buf, 16u);
    s->status_magic = 0x46534c31u;
}

static void lp_sync_scroll(volatile struct lp_state *s) {
    int32_t top = s->cursor - 2;
    if (top < 0) top = 0;
    if (top > LP_TOTAL_ITEMS - LP_ROWS) top = LP_TOTAL_ITEMS - LP_ROWS;
    s->scroll_top = top;
}

static void lp_draw(volatile struct lp_state *s) {
    lp_update_status_text(s);
    /* Refined dark-glass palette (Sony FX3 / Leica Q translucent HUD aesthetic) */
    static const unsigned char C_TRANSPARENT[4] = {  0,   0,   0,   0};
    static const unsigned char C_RAIL_BG[4]     = { 14,  17,  24, 214};
    static const unsigned char C_RAIL_EDGE[4]   = {120, 138, 166,  92};
    static const unsigned char C_BADGE_BG[4]    = { 12,  15,  21, 188};
    static const unsigned char C_BADGE_EDGE[4]  = {140, 158, 184,  88};
    static const unsigned char C_DIV[4]         = { 72,  84, 104, 110};

    static const unsigned char C_TAB_IDLE[4]    = { 24,  30,  42, 195};
    static const unsigned char C_TAB_ACTIVE[4]  = { 44,  58,  82, 238};
    static const unsigned char C_TAB_PRESS[4]   = {234, 114,  36, 245};
    static const unsigned char C_TAB_EDGE[4]    = { 76,  90, 114, 110};

    static const unsigned char C_ROW_IDLE[4]    = { 22,  27,  37, 178};
    static const unsigned char C_ROW_FOCUS[4]   = { 38,  54,  80, 236};
    static const unsigned char C_ROW_ACTIVE[4]  = { 48,  38,  26, 212};
    static const unsigned char C_ROW_PRESS[4]   = {234, 114,  36, 245};
    static const unsigned char C_ROW_EDGE[4]    = { 54,  64,  82,  80};

    static const unsigned char C_TRACK[4]       = { 34,  42,  56, 210};
    static const unsigned char C_PILL_BG[4]     = { 30,  37,  50, 220};
    static const unsigned char C_PILL_AB_ON[4]  = { 92,  52,  22, 238};
    static const unsigned char C_PILL_EDGE[4]   = { 92, 108, 134, 130};
    static const unsigned char C_PILL_PRESS[4]  = {234, 114,  36, 248};
    static const unsigned char C_MUTED_BAR[4]   = { 58,  68,  84, 160};

    /* Text tints (GPU-native Widget::setFilterColor) */
    static const unsigned char T_WHITE[4]       = {248, 250, 252, 255};
    static const unsigned char T_SOFT[4]        = {198, 208, 224, 255};
    static const unsigned char T_MUTED[4]       = {136, 150, 172, 255};
    static const unsigned char T_AMBER[4]       = {248, 174,  76, 255};

    /* Precomputed fill bar widths for strength10 = 0..10 (track width = 128px) */
    static const uint16_t STR_W[11] = {0, 13, 26, 38, 51, 64, 77, 90, 102, 115, 128};

    if (!s->attached || !s->layer) return;
    s->dirty = 0u;

    int32_t eff_slot = s->ab_orig ? 0 : s->sel;
    int eff_fam = lp_slot_family(eff_slot);
    int cur_fam = lp_slot_family(s->cursor);
    const unsigned char *accent = lp_family_accent(cur_fam);
    const unsigned char *badge_acc = lp_family_accent(eff_fam);

    /* ---- 1. Top-Left Compact Live Badge (unobstructed liveview zone) ---- */
    place_panel((void *)s->panels[PNL_BADGE], 16, 16, 224, 38);
    style_panel((void *)s->panels[PNL_BADGE], C_BADGE_BG, C_BADGE_EDGE, 1.0f);
    place_panel((void *)s->panels[PNL_BADGE_ACCENT], 17, 17, 4, 36);
    style_panel((void *)s->panels[PNL_BADGE_ACCENT], badge_acc, C_TRANSPARENT, 0.0f);

    static const char fam_tags[4][8] = {"ZV", "FILM", "GR", "STOCK"};
    char *btxt = (char *)s->texts[LBL_BADGE];
    int bp = 0;
    if (s->ab_orig) {
        bp = str_append(btxt, bp, 48, "ORIG | A/B Compare");
    } else if (eff_slot > 0) {
        bp = str_append(btxt, bp, 48, fam_tags[eff_fam]);
        bp = str_append(btxt, bp, 48, " | ");
        bp = str_append(btxt, bp, 48, lp_short_names[eff_slot]);
        bp = str_append(btxt, bp, 48, " ");
        bp = uint_append(btxt, bp, 48, (uint32_t)(s->strength10 * 10), 0);
        bp = str_append(btxt, bp, 48, "%");
    } else {
        bp = str_append(btxt, bp, 48, "STOCK | Off");
    }
    if (s->last_apply_rc != 0) str_append(btxt, bp, 48, " !");
    place_label_scaled((void *)s->labels[LBL_BADGE], 28, 20, 206, 28,
                       0.80f, 1.250f, eff_slot > 0 ? T_WHITE : (s->ab_orig ? T_AMBER : T_SOFT));
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_BADGE], btxt);

    /* ---- 2. Right Floating Glass Rail ---- */
    place_panel((void *)s->panels[PNL_RAIL], 396, 14, 232, 452);
    style_panel((void *)s->panels[PNL_RAIL], C_RAIL_BG, C_RAIL_EDGE, 1.0f);
    place_panel((void *)s->panels[PNL_RAIL_ACCENT], 397, 15, 230, 3);
    style_panel((void *)s->panels[PNL_RAIL_ACCENT], accent, C_TRANSPARENT, 0.0f);

    /* Header row: small uppercase kicker + right slot counter */
    char *ht = (char *)s->texts[LBL_HDR_TITLE];
    str_append(ht, 0, 48, "CREATIVE LOOK");
    place_label_scaled((void *)s->labels[LBL_HDR_TITLE], 408, 26, 138, 24, 0.72f, 1.389f, T_MUTED);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_HDR_TITLE], ht);

    char *hc = (char *)s->texts[LBL_HDR_COUNT];
    int cp = 0;
    if (s->cursor == 0) {
        str_append(hc, 0, 48, "STOCK");
    } else {
        cp = uint_append(hc, cp, 48, (uint32_t)s->cursor, 1);
        cp = str_append(hc, cp, 48, "/18");
    }
    place_label_scaled((void *)s->labels[LBL_HDR_COUNT], 548, 26, 68, 24, 0.76f, 1.316f, accent);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_HDR_COUNT], hc);

    /* ---- 3. 3 Family Quick-Tabs (ZV / FILM / GR) ---- */
    static const char tab_names[3][8] = {"ZV", "FILM", "GR"};
    const int tx[3] = {408, 479, 550};
    for (int t = 0; t < 3; t++) {
        int hit = HIT_TAB_BASE + t;
        int active = (cur_fam == t);
        const unsigned char *bg = (s->pressed_hit == hit) ? C_TAB_PRESS
                                                          : (active ? C_TAB_ACTIVE : C_TAB_IDLE);
        const unsigned char *eg = active ? lp_family_accent(t) : C_TAB_EDGE;
        place_panel((void *)s->panels[PNL_TAB0 + t], tx[t], 56, 66, 28);
        style_panel((void *)s->panels[PNL_TAB0 + t], bg, eg, 1.0f);

        char *tt = (char *)s->texts[LBL_TAB0 + t];
        str_append(tt, 0, 48, tab_names[t]);
        place_label_scaled((void *)s->labels[LBL_TAB0 + t], tx[t], 57, 66, 22,
                           0.74f, 1.351f, active ? T_WHITE : T_MUTED);
        ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_TAB0 + t], tt);
    }

    place_panel((void *)s->panels[PNL_DIV_TOP], 408, 92, 208, 1);
    style_panel((void *)s->panels[PNL_DIV_TOP], C_DIV, C_TRANSPARENT, 0.0f);

    /* ---- 4. 5-Row Rolling LUT Viewport ---- */
    for (int r = 0; r < LP_ROWS; r++) {
        int item = s->scroll_top + r;
        int y = 100 + r * 47;
        int is_focus = (item == s->cursor);
        int is_applied = (!s->ab_orig && item == s->sel && item > 0);
        int item_fam = lp_slot_family(item);
        const unsigned char *fam_col = lp_family_accent(item_fam);

        const unsigned char *rbg = C_ROW_IDLE;
        const unsigned char *redge = C_ROW_EDGE;
        if (s->pressed_hit == HIT_ROW_BASE + r) {
            rbg = C_ROW_PRESS;
            redge = T_AMBER;
        } else if (is_focus) {
            rbg = C_ROW_FOCUS;
            redge = fam_col;
        } else if (is_applied) {
            rbg = C_ROW_ACTIVE;
            redge = fam_col;
        }

        place_panel((void *)s->panels[PNL_ROW0 + r], 408, y, 208, 42);
        style_panel((void *)s->panels[PNL_ROW0 + r], rbg, redge, 1.0f);
        place_panel((void *)s->panels[PNL_RACC0 + r], 409, y + 1, 4, 40);
        style_panel((void *)s->panels[PNL_RACC0 + r],
                    (is_focus || is_applied) ? fam_col : C_MUTED_BAR, C_TRANSPARENT, 0.0f);

        char *rt = (char *)s->texts[LBL_ROW0 + r];
        int rp = 0;
        if (item >= 0 && item < LP_TOTAL_ITEMS) {
            rp = uint_append(rt, rp, 48, (uint32_t)item, 1);
            rp = str_append(rt, rp, 48, "  ");
            rp = str_append(rt, rp, 48, lp_short_names[item]);
        } else {
            rt[0] = '\0';
        }
        place_label_scaled((void *)s->labels[LBL_ROW0 + r], 420, y + 6, 190, 28,
                           0.86f, 1.163f, is_focus ? T_WHITE : (is_applied ? T_AMBER : T_SOFT));
        ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_ROW0 + r], rt);
    }

    place_panel((void *)s->panels[PNL_DIV_BOT], 408, 340, 208, 1);
    style_panel((void *)s->panels[PNL_DIV_BOT], C_DIV, C_TRANSPARENT, 0.0f);

    /* ---- 5. Real-Time Strength Control Bar (10%..100%) ---- */
    char *sv = (char *)s->texts[LBL_STR_VAL];
    int sp = str_append(sv, 0, 48, "STRENGTH  ");
    sp = uint_append(sv, sp, 48, (uint32_t)(s->strength10 * 10), 0);
    str_append(sv, sp, 48, "%");
    place_label_scaled((void *)s->labels[LBL_STR_VAL], 448, 348, 128, 22,
                       0.72f, 1.389f, eff_slot > 0 ? T_WHITE : T_MUTED);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_STR_VAL], sv);

    place_panel((void *)s->panels[PNL_STR_TRACK], 448, 376, 128, 6);
    style_panel((void *)s->panels[PNL_STR_TRACK], C_TRACK, C_TRANSPARENT, 0.0f);
    int fw = (eff_slot > 0) ? (int)STR_W[s->strength10] : 0;
    place_panel((void *)s->panels[PNL_STR_FILL], 448, 376, fw > 0 ? fw : 1, 6);
    style_panel((void *)s->panels[PNL_STR_FILL], fw > 0 ? accent : C_TRACK, C_TRANSPARENT, 0.0f);

    /* [-] and [+] compact touch pills */
    place_panel((void *)s->panels[PNL_STR_MINUS], 408, 352, 32, 34);
    style_panel((void *)s->panels[PNL_STR_MINUS],
                s->pressed_hit == HIT_STR_MINUS ? C_PILL_PRESS : C_PILL_BG, C_PILL_EDGE, 1.0f);
    str_append((char *)s->texts[LBL_STR_MINUS], 0, 48, "-");
    place_label_scaled((void *)s->labels[LBL_STR_MINUS], 408, 354, 32, 26, 0.90f, 1.111f, T_WHITE);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_STR_MINUS], (char *)s->texts[LBL_STR_MINUS]);

    place_panel((void *)s->panels[PNL_STR_PLUS], 584, 352, 32, 34);
    style_panel((void *)s->panels[PNL_STR_PLUS],
                s->pressed_hit == HIT_STR_PLUS ? C_PILL_PRESS : C_PILL_BG, C_PILL_EDGE, 1.0f);
    str_append((char *)s->texts[LBL_STR_PLUS], 0, 48, "+");
    place_label_scaled((void *)s->labels[LBL_STR_PLUS], 584, 354, 32, 26, 0.90f, 1.111f, T_WHITE);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_STR_PLUS], (char *)s->texts[LBL_STR_PLUS]);

    /* ---- 6. Bottom Action Dock: [A/B] & [Done] ---- */
    const unsigned char *ab_bg = (s->pressed_hit == HIT_ACT_AB)
                                     ? C_PILL_PRESS
                                     : (s->ab_orig ? C_PILL_AB_ON : C_PILL_BG);
    const unsigned char *ab_ed = s->ab_orig ? T_AMBER : C_PILL_EDGE;
    place_panel((void *)s->panels[PNL_ACT_AB], 408, 404, 100, 40);
    style_panel((void *)s->panels[PNL_ACT_AB], ab_bg, ab_ed, 1.0f);
    str_append((char *)s->texts[LBL_ACT_AB], 0, 48, s->ab_orig ? "A/B: Orig" : "A/B: Look");
    place_label_scaled((void *)s->labels[LBL_ACT_AB], 408, 409, 100, 26,
                       0.78f, 1.282f, s->ab_orig ? T_AMBER : T_WHITE);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_ACT_AB], (char *)s->texts[LBL_ACT_AB]);

    place_panel((void *)s->panels[PNL_ACT_DONE], 516, 404, 100, 40);
    style_panel((void *)s->panels[PNL_ACT_DONE],
                s->pressed_hit == HIT_ACT_DONE ? C_PILL_PRESS : C_PILL_BG, accent, 1.0f);
    str_append((char *)s->texts[LBL_ACT_DONE], 0, 48, "Done");
    place_label_scaled((void *)s->labels[LBL_ACT_DONE], 516, 409, 100, 26, 0.80f, 1.250f, T_WHITE);
    ((text_fn)FN_LABEL_SET_TEXT)((void *)s->labels[LBL_ACT_DONE], (char *)s->texts[LBL_ACT_DONE]);
}

static void lp_show(volatile struct lp_state *s, int active) {
    if (!s->attached || !s->layer) return;
    if (active) {
        s->visible = 1;
        s->pressed_hit = HIT_NONE;
        s->touch_ready = 0;
        s->last_touch_state = 0u;
        s->touching = 0;
        s->touch_hit = HIT_NONE;
        s->touch_cancelled = 0;
        s->hold_released = 0u;
        lp_sync_scroll(s);
        lp_draw(s);
        ((unary_fn)FN_LAYER_MOVE_LAST)(s->layer);
        ((bool_fn)FN_LAYER_SET_ACTIVE)(s->layer, 1);
    } else {
        if (s->ab_orig) {
            s->ab_orig = 0;
            (void)zvc_apply_slot(s, s->sel);
        }
        lp_update_status_text(s);
        s->visible = 0;
        s->pressed_hit = HIT_NONE;
        s->touching = 0;
        ((bool_fn)FN_LAYER_SET_ACTIVE)(s->layer, 0);
    }
}

static void lp_select_slot_live(volatile struct lp_state *s, int32_t slot) {
    if (slot < 0) slot = LP_TOTAL_ITEMS - 1;
    if (slot >= LP_TOTAL_ITEMS) slot = 0;
    s->cursor = slot;
    s->ab_orig = 0;
    s->sel = slot;
    if (slot > 0) s->last_sel = slot;
    lp_sync_scroll(s);
    (void)zvc_apply_slot(s, s->sel);
    lp_draw(s);
}

static void lp_adjust_strength(volatile struct lp_state *s, int delta) {
    if (s->ab_orig) {
        s->ab_orig = 0;
        if (s->sel == 0 && s->last_sel > 0) s->sel = s->cursor = s->last_sel;
    } else if (s->sel == 0 && delta > 0 && s->last_sel > 0) {
        /* Pressing RIGHT while on Stock wakes up the remembered LUT. */
        s->sel = s->cursor = s->last_sel;
        lp_sync_scroll(s);
    }
    int32_t ns = s->strength10 + delta;
    if (ns < 1) ns = 1;
    if (ns > 10) ns = 10;
    s->strength10 = ns;
    (void)zvc_apply_slot(s, s->sel);
    lp_draw(s);
}

static void lp_toggle_ab(volatile struct lp_state *s) {
    if (s->ab_orig) {
        s->ab_orig = 0;
        if (s->sel == 0 && s->last_sel > 0) s->sel = s->last_sel;
        (void)zvc_apply_slot(s, s->sel);
    } else {
        if (s->sel > 0) s->last_sel = s->sel;
        s->ab_orig = 1;
        (void)zvc_apply_slot(s, 0);
    }
    lp_draw(s);
}

static int lp_hit_test(int x, int y) {
    if (x < 396) return HIT_LIVEVIEW;
    if (x > 628 || y < 14 || y > 466) return HIT_NONE;
    if (y >= 54 && y < 88) {
        if (x >= 404 && x < 476) return HIT_TAB_BASE + 0;
        if (x >= 477 && x < 548) return HIT_TAB_BASE + 1;
        if (x >= 549 && x < 622) return HIT_TAB_BASE + 2;
    }
    if (x >= 404 && x < 620) {
        for (int r = 0; r < LP_ROWS; r++) {
            int ry = 100 + r * 47;
            if (y >= ry && y < ry + 44) return HIT_ROW_BASE + r;
        }
    }
    if (y >= 348 && y < 392) {
        if (x >= 404 && x < 448) return HIT_STR_MINUS;
        if (x >= 576 && x < 622) return HIT_STR_PLUS;
    }
    if (y >= 400 && y < 448) {
        if (x >= 404 && x < 512) return HIT_ACT_AB;
        if (x >= 514 && x < 622) return HIT_ACT_DONE;
    }
    return HIT_NONE;
}

static void lp_activate_hit(volatile struct lp_state *s, int hit) {
    if (hit == HIT_LIVEVIEW || hit == HIT_ACT_DONE) {
        lp_show(s, 0);
        return;
    }
    if (hit >= HIT_ROW_BASE && hit < HIT_ROW_BASE + LP_ROWS) {
        int32_t item = s->scroll_top + (hit - HIT_ROW_BASE);
        if (item >= 0 && item < LP_TOTAL_ITEMS) lp_select_slot_live(s, item);
        return;
    }
    if (hit == HIT_TAB_BASE + 0) { lp_select_slot_live(s, 1); return; }  /* ZV */
    if (hit == HIT_TAB_BASE + 1) { lp_select_slot_live(s, 9); return; }  /* FILM */
    if (hit == HIT_TAB_BASE + 2) { lp_select_slot_live(s, 17); return; } /* GR */
    if (hit == HIT_STR_MINUS) { lp_adjust_strength(s, -1); return; }
    if (hit == HIT_STR_PLUS) { lp_adjust_strength(s, 1); return; }
    if (hit == HIT_ACT_AB) { lp_toggle_ab(s); return; }
}

static void lp_handle_hold(volatile struct lp_state *s, uint32_t now, int pressed) {
    if (s->hold_have_sample && (now - s->hold_last_sample) > 250u) {
        s->hold_pending = 0u;
    }
    s->hold_last_sample = now;
    s->hold_have_sample = 1u;
    if (!pressed) {
        s->hold_released = 1u;
        s->hold_pending = 0u;
        s->hold_fired = 0u;
        return;
    }
    if (!s->hold_released || s->hold_fired) return;
    if (!s->hold_pending) {
        s->hold_pending = 1u;
        s->hold_started = now;
        return;
    }
    if ((now - s->hold_started) < LP_HOLD_MS) return;
    s->hold_fired = 1u;
    lp_show(s, s->visible ? 0 : 1);
}

static void lp_tick(void *self) {
    volatile struct lp_state *s = LP_STATE;
    if (s->magic != LP_MAGIC || !s->attached) return;
    if (self != (void *)s->ticker_buf || current_tid() != s->tid) return;

    uint32_t now = now_ms();
    s->ticks++;

    /* Drain thread-safe input queue strictly on the UI thread (zero off-thread wgtsys calls). */
    if (s->visible) {
        if (s->pending_close) {
            s->pending_close = 0u;
            s->pending_slot_delta = 0;
            s->pending_str_delta = 0;
            lp_show(s, 0);
            return;
        }
        int32_t sd = s->pending_slot_delta;
        if (sd != 0) {
            s->pending_slot_delta = 0;
            int32_t next = s->cursor + sd;
            while (next < 0) next += LP_TOTAL_ITEMS;
            while (next >= LP_TOTAL_ITEMS) next -= LP_TOTAL_ITEMS;
            lp_select_slot_live(s, next);
        }
        int32_t st = s->pending_str_delta;
        if (st != 0) {
            s->pending_str_delta = 0;
            lp_adjust_strength(s, st);
        }
    }

    if ((now - s->last_tick_ms) < 15u) return;
    s->last_tick_ms = now;

    if (s->visible && s->need_top_raise && s->layer) {
        s->need_top_raise = 0u;
        ((unary_fn)FN_LAYER_MOVE_LAST)(s->layer);
        ((bool_fn)FN_LAYER_SET_ACTIVE)(s->layer, 1);
    }

    if (s->keys) {
        int menu_down = ((event_stat_fn)FN_INFRA_EVENT_STAT)(s->keys, 2, (int)KEY_MENU_POLL, 0);
        if (menu_down >= 0 && menu_down <= 5) {
            lp_handle_hold(s, now, menu_down == 1 ? 1 : 0);
        }
    }

    if (!s->visible || !s->system) return;

    short x = 32767, y = 32767;
    ((mouse_pos_fn)FN_WS_MOUSE_POS)(s->system, 0u, &x, &y);
    int state = ((mouse_state_fn)FN_WS_MOUSE_STATE)(s->system, 0u, 0u);
    if ((uint32_t)state != s->last_touch_state) {
        s->last_touch_state = (uint32_t)state;
        if (state == 5) {
            if (s->touch_ready) {
                int hit = (x >= 0 && x < 640 && y >= 0 && y < 480) ? lp_hit_test(x, y) : HIT_NONE;
                if (!s->touching) {
                    s->touching = 1u;
                    s->touch_hit = hit;
                    s->touch_cancelled = (hit == HIT_NONE) ? 1u : 0u;
                } else if (hit != s->touch_hit) {
                    s->touch_cancelled = 1u;
                }
                int new_press = (s->touch_cancelled || hit == HIT_LIVEVIEW) ? HIT_NONE : hit;
                if (new_press != s->pressed_hit) {
                    s->pressed_hit = new_press;
                    lp_draw(s);
                }
            }
        } else if (state == 6) {
            s->touch_ready = 1u;
            if (s->touching) {
                int hit = s->touch_hit;
                uint32_t cancelled = s->touch_cancelled;
                s->touching = 0u;
                s->touch_hit = HIT_NONE;
                int had_press = (s->pressed_hit != HIT_NONE);
                s->pressed_hit = HIT_NONE;
                if (!cancelled && hit != HIT_NONE) {
                    lp_activate_hit(s, hit);
                } else if (had_press) {
                    lp_draw(s);
                }
            }
        }
    }
}

static void lp_destroy_layer_if_present(void *sys, uint32_t id) {
    if (!sys || !id) return;
    if (((create_layer_fn)FN_WS_GET_LAYER)(sys, (const uint32_t *)&id)) {
        ((create_layer_fn)FN_WS_DESTROY_LAYER)(sys, (const uint32_t *)&id);
    }
}

static void lp_teardown_ui(volatile struct lp_state *s) {
    if (!s->attached) return;
    if (s->layer) ((bool_fn)FN_LAYER_SET_ACTIVE)(s->layer, 0);
    if (s->ticker_layer) ((bool_fn)FN_LAYER_SET_ACTIVE)(s->ticker_layer, 0);
    ((bool_fn)FN_WGT_SET_ANIMATE)((void *)s->ticker_buf, 0);
    for (int i = LP_NUM_LABELS - 1; i >= 0; i--) {
        ((unary_fn)FN_LABEL_DTOR)((void *)s->labels[i]);
    }
    for (int i = LP_NUM_PANELS - 1; i >= 0; i--) {
        ((unary_fn)FN_PANEL_DTOR)((void *)s->panels[i]);
    }
    if (s->orig_ticker_vptr) *(uintptr_t **)s->ticker_buf = (uintptr_t *)s->orig_ticker_vptr;
    ((unary_fn)FN_WIDGET_DTOR)((void *)s->ticker_buf);
    lp_destroy_layer_if_present(s->system, s->layer_id);
    lp_destroy_layer_if_present(s->system, s->ticker_layer_id);
    s->attached = 0;
    s->layer = 0;
    s->ticker_layer = 0;
}

static int lp_ensure_ui(volatile struct lp_state *s) {
    if (s->attached) return 0;

    void *sys = ((ws_inst_fn)FN_WS_GET_INSTANCE)();
    if ((uintptr_t)sys < 0x10000u) return -1;
    void *keys = ((ws_inst_fn)FN_INFRA_GET_INST)();
    if ((uintptr_t)keys < 0x10000u) return -2;

    s->system = sys;
    s->keys = keys;
    s->tid = current_tid();

    s->layer_id = ((id_fn)FN_ID_GEN)("A7C_LOOK_PICK_V2");
    lp_destroy_layer_if_present(sys, s->layer_id);
    s->layer = ((create_layer_fn)FN_WS_CREATE_LAYER)(sys, (const uint32_t *)&s->layer_id);
    if (!s->layer) return -3;
    ((bool_fn)FN_LAYER_SET_ACTIVE)(s->layer, 0);
    ((bool_fn)FN_LAYER_SET_CLEAR)(s->layer, 1);

    for (int i = 0; i < LP_NUM_PANELS; i++) {
        init_panel((void *)s->panels[i], s->layer_id);
    }

    static const uint32_t label_aligns[LP_NUM_LABELS] = {
        HALIGN_LEFT,   /* LBL_BADGE */
        HALIGN_LEFT,   /* LBL_HDR_TITLE */
        HALIGN_RIGHT,  /* LBL_HDR_COUNT */
        HALIGN_CENTER, /* LBL_TAB0 */
        HALIGN_CENTER, /* LBL_TAB1 */
        HALIGN_CENTER, /* LBL_TAB2 */
        HALIGN_LEFT,   /* LBL_ROW0 */
        HALIGN_LEFT,   /* LBL_ROW1 */
        HALIGN_LEFT,   /* LBL_ROW2 */
        HALIGN_LEFT,   /* LBL_ROW3 */
        HALIGN_LEFT,   /* LBL_ROW4 */
        HALIGN_CENTER, /* LBL_STR_VAL */
        HALIGN_CENTER, /* LBL_STR_MINUS */
        HALIGN_CENTER, /* LBL_STR_PLUS */
        HALIGN_CENTER, /* LBL_ACT_AB */
        HALIGN_CENTER  /* LBL_ACT_DONE */
    };
    for (int i = 0; i < LP_NUM_LABELS; i++) {
        if (init_label((void *)s->labels[i], s->layer_id, label_aligns[i])) return -4;
    }

    lp_memset((void *)s->ticker_buf, 0, LP_PANEL_BYTES);
    ((ctor_fn)FN_WIDGET_CTOR)((void *)s->ticker_buf);
    uintptr_t *orig_vt = *(uintptr_t *const *)s->ticker_buf;
    if (!orig_vt || orig_vt[32] != (uintptr_t)FN_WGT_ON_ANIMATE) return -5;
    s->orig_ticker_vptr = (uintptr_t)orig_vt;
    lp_memcpy((void *)s->vtable, orig_vt - 2, sizeof(s->vtable));
    s->vtable[34] = (uintptr_t)lp_tick;
    *(uintptr_t **)s->ticker_buf = (uintptr_t *)s->vtable + 2;

    s->ticker_layer_id = ((id_fn)FN_ID_GEN)("A7C_LOOK_PICK_TICK_V2");
    lp_destroy_layer_if_present(sys, s->ticker_layer_id);
    s->ticker_layer = ((create_layer_fn)FN_WS_CREATE_LAYER)(sys, (const uint32_t *)&s->ticker_layer_id);
    if (!s->ticker_layer) return -3;
    ((bool_fn)FN_LAYER_SET_CLEAR)(s->ticker_layer, 0);
    ((layer_id_fn)FN_WIDGET_SET_LAYER)((void *)s->ticker_buf, (const uint32_t *)&s->ticker_layer_id);
    ((bool_fn)FN_LAYER_SET_ACTIVE)(s->ticker_layer, 1);

    s->attached = 1;
    ((bool_fn)FN_WGT_SET_ANIMATE)((void *)s->ticker_buf, 1);
    return 0;
}

uint32_t lp_event_push_hook(void *mgr, void *ev, uint32_t notify) {
    volatile struct lp_state *s = LP_STATE;
    if (s->magic == LP_MAGIC && ev) {
        uint32_t id = *(const volatile uint32_t *)((uintptr_t)ev + 4u);
        if (!s->visible || s->pending_close) {
            if (s->swallow_enter_rel && id == KEY_ENTER_REL) {
                s->swallow_enter_rel = 0u;
                return 0u;
            }
            if (s->swallow_menu_rel && id == KEY_MENU_REL) {
                s->swallow_menu_rel = 0u;
                return 0u;
            }
            return lp_orig_event_push(mgr, ev, notify);
        }
        if (id == KEY_MENU_SYNTH || id == KEY_MENU_PRESS) {
            if (s->skip_first_menu) {
                s->skip_first_menu = 0u;
                s->need_top_raise = 1u;
                return lp_orig_event_push(mgr, ev, notify);
            }
            if (id == KEY_MENU_PRESS) s->swallow_menu_rel = 1u;
            s->pending_close = 1u;
            return 0u;
        }
        if (id == KEY_MENU_REL) return 0u;
        if (id == KEY_DOWN_PRESS) {
            s->skip_first_menu = 0u;
            s->pending_slot_delta++;
            return 0u;
        }
        if (id == KEY_UP_PRESS) {
            s->skip_first_menu = 0u;
            s->pending_slot_delta--;
            return 0u;
        }
        if (id == KEY_RIGHT_PRESS) {
            s->skip_first_menu = 0u;
            s->pending_str_delta++;
            return 0u;
        }
        if (id == KEY_LEFT_PRESS) {
            s->skip_first_menu = 0u;
            s->pending_str_delta--;
            return 0u;
        }
        if (id == KEY_ENTER_PRESS) {
            s->skip_first_menu = 0u;
            s->swallow_enter_rel = 1u;
            s->pending_close = 1u;
            return 0u;
        }
        if (id == KEY_UP_REL || id == KEY_DOWN_REL ||
            id == KEY_LEFT_REL || id == KEY_RIGHT_REL || id == KEY_ENTER_REL) {
            return 0u;
        }
    }
    return lp_orig_event_push(mgr, ev, notify);
}

int lp_life(int on) {
    volatile struct lp_state *s = LP_STATE;
    if (!on) {
        if (s->magic == LP_MAGIC) {
            s->visible = 0;
            lp_teardown_ui(s);
            s->strength10 = 10;
            (void)zvc_apply_slot(s, 0);
            s->sel = 0;
            s->status_magic = 0u;
            s->magic = 0u;
            lp_log("lp_off", 0u);
        }
        return 0;
    }

    if (s->magic == LP_MAGIC && s->attached && s->layer) {
        /* Fast 1-click reopen from Mods: preserve active LUT/strength and reuse existing widgets. */
        s->pending_close = 0u;
        s->pending_slot_delta = 0;
        s->pending_str_delta = 0;
        s->ab_orig = 0;
        s->touching = 0u;
        s->touch_hit = HIT_NONE;
        s->pressed_hit = HIT_NONE;
        s->swallow_enter_rel = 0u;
        s->swallow_menu_rel = 0u;
        s->skip_first_menu = 1u;
        s->need_top_raise = 1u;
        s->cursor = s->sel;
        (void)zvc_ensure_catalog(s);
        lp_show(s, 1);
        lp_log("lp_reopen",
               (uint32_t)(((uint32_t)s->strength10 << 16) | ((uint32_t)s->sel << 8) |
                          (s->catalog_ready ? 1u : 0u)));
        return 0;
    }

    int32_t prev_sel = (s->magic == LP_MAGIC && s->sel >= 0 && s->sel <= (int32_t)ZVC_LOOK_COUNT)
                           ? s->sel : 0;
    int32_t prev_last = (s->magic == LP_MAGIC && s->last_sel >= 1 && s->last_sel <= (int32_t)ZVC_LOOK_COUNT)
                            ? s->last_sel : 1;
    int32_t prev_str = (s->magic == LP_MAGIC && s->strength10 >= 1 && s->strength10 <= 10)
                           ? s->strength10 : 10;
    s->magic = 0u;
    lp_memset((void *)s, 0, sizeof(*s));
    s->cursor = prev_sel;
    s->sel = prev_sel;
    s->last_sel = prev_last;
    s->strength10 = prev_str;
    s->pressed_hit = HIT_NONE;
    s->touch_hit = HIT_NONE;
    s->skip_first_menu = 1u;
    s->need_top_raise = 1u;

    (void)zvc_ensure_catalog(s);
    int ui_rc = lp_ensure_ui(s);
    if (ui_rc != 0) {
        lp_log("ui_err", (uint32_t)ui_rc);
        return ui_rc;
    }
    s->magic = LP_MAGIC;
    lp_show(s, 1);
    lp_log("lp_on", (uint32_t)((s->catalog_ready ? 1u : 0u) | ((uint32_t)s->sel << 8)));
    return 0;
}
