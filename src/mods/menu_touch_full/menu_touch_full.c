/* Guarded full-menu + Fn-menu touch mod for Sony ILCE-7C (FW 2.00 = 39119_05.2021111501):
 * - Main menu (PAS_MenuListTab):
 *   * Tap top tabs (wide seamless hitbox) -> sync_refresh_full (updates top tab boxes/icons,
 *     page title, X/Y counter, page dots, AND all 6 rows cleanly).
 *   * Tap any row -> 1-tap select & immediate enter (MT_KEY_ENTER = 0x15010042 on a7C).
 *   * Tap page dots or swipe left/right (>= 36px) for prev/next page/tab.
 *   * Tap bottom-right MENU back hint -> close menu (MT_KEY_MENU = 0x150100f2).
 * - Level-2 inline popup (PAS_MenuListPopup: File Format, JPEG Quality, Drive Mode, etc.):
 *   * 1-tap row to apply+close, vertical swipe (>= 26px, 1..3 steps) to scroll,
 *     tap outside popup panel to cancel via MT_KEY_MENU (0x150100f2).
 * - Fn function menu (ViewFnMenu, detected via CmnForUseMultipleViewStatus + pViewManager,
 *   ZERO viewUnified4.so load-time relocation dependency):
 *   * Tap any of 12 PAS_BtnFnMenu grid cells -> jumps focus directly via native shortest path
 *     (tap already-focused cell -> ENTER into its dedicated sub-screen).
 *   * Swipe or tap left/right on bottom PAS_MenuSelectBeltFn -> live wheel step prev/next;
 *     tap center -> confirm/close; tap top liveview band -> close Fn menu.
 * SMOD v2 build (-DMT_SMOD_V2 -DTARGET_ILCE7C): position-independent; state lives in
 * loader-allocated bss after the code (__smod_bss, see src/mlv2/mod_v2.ld).
 */
#include <stdint.h>

#define MT_FULL_MAGIC 0x4d544632u /* "MTF2" */
#define MT_FULL_VERSION 3u
#ifndef MT_SMOD_V2
#define MT_SYSTEM_ADDR 0x956f0u
#define MT_STATE_ADDR 0x7143920u
#endif
#define MT_EVENT_CAP 16u

#define MT_ACT_NONE 0u
#define MT_ACT_TAB 1u
#define MT_ACT_PAGE 2u
#define MT_ACT_ROW_SELECT 3u
#define MT_ACT_ROW_ENTER 4u
#define MT_ACT_SWIPE_PAGE 5u
#define MT_ACT_POPUP_SELECT 6u
#define MT_ACT_POPUP_SCROLL 7u
#define MT_ACT_POPUP_CANCEL 8u
#define MT_ACT_FN_SLOT 9u
#define MT_ACT_FN_BELT_SCROLL 10u
#define MT_ACT_FN_CONFIRM 11u
#define MT_ACT_FN_CLOSE 12u
#define MT_ACT_MENU_BACK 13u

#ifndef MT_MAX_TABS
#define MT_MAX_TABS 6u /* Mod Loader build: -DMT_MAX_TABS=7u (injected Mods tab) */
#endif
#define MT_MAX_PAGES 15u
#define MT_MAX_ROWS 6u

/* Reference-layout addresses (relocated at load time via RLC1 /proc/self/maps). */
#ifdef TARGET_ILCE7C
/* Sony ILCE-7C FW 2.00 (39119_05.2021111501):
 * Ref bases: libObj.so @ 0x05d00000, viewUnified2.so @ 0x155e6000, CautionConfig.so @ 0x17000000. */
#define MT_SYS_GET_INST      0x0631ca71u /* libObj + 0x0061ca71: WidgetSystem::sys_getInstance */
#define MT_GET_POS           0x0631cd59u /* libObj + 0x0061cd59: WidgetSystem::getMousePosInFramebuffer */
#define MT_WGT_LOOKUP        0x062f7273u /* libObj + 0x005f7273: WidgetLayouter::getWidget */
#define MT_WGT_IS_HIT        0x06318dc1u /* libObj + 0x00618dc1: Widget::isHit */
#define MT_WGT_INH_MODE      0x06332555u /* libObj + 0x00632555: widget inherited mode */
#define MT_VIEW_GET_WGT      0x0610c705u /* libObj + 0x0040c705: ViewBase::getWidget(unsigned) */
#define MT_VIEW_MGR_SLOT     0x07188fdcu /* libObj + 0x01488fdc: pViewManager */
#define MT_EVMGR_SLOT        0x07188ea0u /* libObj + 0x01488ea0: g_pEvtMgr (direct ptr) */
#define MT_OP_NEW            0x05e084d1u /* libObj + 0x001084d1: _Znwj@plt (Thumb veneer) */
#define MT_EV_CTOR           0x06598b11u /* libObj + 0x00898b11: Event::Event */
#define MT_EVMGR_PUSH        0x0659a0bdu /* libObj + 0x0089a0bd: EventManager::push */
#define MT_VT_MENU_TAB       0x16156e50u /* vu2    + 0x00b70e50: _ZTV15PAS_MenuListTab + 8 */
#define MT_VT_VIEW_SETTING   0x160f92c0u /* vu2    + 0x00b132c0: _ZTV15ViewSettingMenu + 8 */
#define MT_MENU_BINDING      0x15de002du /* vu2    + 0x007fa02d: PAS_MenuListTab binding */
#define MT_MENU_REFRESH      0x15de0719u /* vu2    + 0x007fa719: PAS_MenuListTab refreshRows */
#define MT_MENU_REFRESH_TABS 0x15de0971u /* vu2    + 0x007fa971: PAS_MenuListTab refreshTabsAndHeader */
#define MT_MENU_MAIN_STATE   0x15ddf0f5u /* vu2    + 0x007f90f5: PAS_MenuListTab main_state */
#define MT_MENU_ENTER_SEL    0x15de0cddu /* vu2    + 0x007facdd: PAS_MenuListTab::openLevel2Popup */
#define MT_POPUP_OPEN        0x15dc86f1u /* vu2    + 0x007e26f1: PAS_MenuListPopup isOpen */
#define MT_POPUP_CANCEL      0x15de04d9u /* vu2    + 0x007fa4d9: PAS_MenuListTab cancelPopup */
#define MT_POPUP_UP          0x15ddff47u /* vu2    + 0x007f9f47: PAS_MenuListTab::setPopupPrev */
#define MT_POPUP_DOWN        0x15ddff71u /* vu2    + 0x007f9f71: PAS_MenuListTab::setPopupNext */
#define MT_POPUP_SET_ROW     0x15dc9aa1u /* vu2    + 0x007e3aa1: PAS_MenuListPopup setRow */
#define MT_POPUP_CONFIRM     0x15dc8f1bu /* vu2    + 0x007e2f1b: PAS_MenuListPopup confirm */
#define MT_POPUP_GET_COUNT   0x15dc8f75u /* vu2    + 0x007e2f75: PAS_MenuListPopup getItemCount (virtual!) */
#define MT_POPUP_APPLY       0x158befc5u /* vu2    + 0x002d8fc5: ViewSettingMenu popup apply */
#define MT_FN_EXISTS         0x15a875d1u /* vu2    + 0x004a15d1: CmnForUseMultipleViewStatus::getFnMenuExistenceStatus */
#define MT_CHECK_FN_BTN      0x15e06c01u /* vu2    + 0x00820c01: Check_PAS_BtnFnMenu */
#define MT_CHECK_FN_BELT     0x15e17f61u /* vu2    + 0x00831f61: Check_PAS_MenuSelectBeltFn */
#define MT_VT_SETTING_NODE   0x17ea7fd8u /* cc     + 0x00ea7fd8: _ZTV18CmnViewSettingNode + 8 */
#define MT_NODE_SEL_INDEX    0x17ac7065u /* cc     + 0x00ac7065: getSRNumSelectedItem */
#define MT_NODE_IDX_CHILD    0x17ac7001u /* cc     + 0x00ac7001: getSubItemBySRNum */
#define MT_NODE_SET_SEL_IDX  0x17ac7537u /* cc     + 0x00ac7537: setItemSelectedBySRNum */

/* Verified ILCE-7C FW 2.00 physical key & dial event IDs (shifted -0x10 vs A6400). */
#define MT_KEY_ENTER         0x15010042u
#define MT_KEY_UP            0x15010052u
#define MT_KEY_DOWN          0x15010062u
#define MT_KEY_RIGHT         0x15010072u
#define MT_KEY_LEFT          0x15010082u
#define MT_KEY_WHEEL_CW      0x15010092u
#define MT_KEY_WHEEL_CCW     0x150100a2u
#define MT_KEY_MENU          0x150100f2u
#define MT_FN_BELT_ID        0xe22901f2u
#define MT_FN_EMPTY_SLOT     0xffffff1fu /* -225 */
#elif defined(TARGET_ILCE6400A)
#define MT_SYS_GET_INST      0x06599e7du
#define MT_GET_POS           0x0659a165u
#define MT_WGT_LOOKUP        0x06574e1bu
#define MT_WGT_IS_HIT        0x065961cdu
#define MT_WGT_INH_MODE      0x06596a69u
#define MT_VIEW_MGR_SLOT     0x073c7a98u
#define MT_EVMGR_SLOT        0x07319874u
#define MT_OP_NEW            0x060bd48cu
#define MT_EV_CTOR           0x060bc938u
#define MT_EVMGR_PUSH        0x067f8c49u
#define MT_VT_MENU_TAB       0x138805b8u
#define MT_VT_VIEW_SETTING   0x13829860u
#define MT_MENU_BINDING      0x134f5681u
#define MT_MENU_REFRESH      0x134f6361u
#define MT_MENU_MAIN_STATE   0x134f4785u
#define MT_MENU_ENTER_SEL    0x134f6295u
#define MT_POPUP_OPEN        0x134f9db1u
#define MT_POPUP_CANCEL      0x134f5a9du
#define MT_POPUP_UP          0x134f559du
#define MT_POPUP_DOWN        0x134f55c7u
#define MT_POPUP_SET_ROW     0x134fb161u
#define MT_POPUP_CONFIRM     0x134fa5dbu
#define MT_POPUP_APPLY       0x1315b6adu
#define MT_VT_SETTING_NODE   0x14579428u
#define MT_NODE_SEL_INDEX    0x14286c03u
#define MT_NODE_IDX_CHILD    0x14286ba7u
#define MT_NODE_SET_SEL_IDX  0x142870c7u
#define MT_KEY_ENTER         0x15010052u
#define MT_KEY_MENU          0x15010102u
#elif defined(TARGET_ILCE6400_8257)
/* Official retail ILCE-6400 FW 2.00 (Sony CE Linux 8.2.5.7, libObj.so 20,860,436 B). */
#define MT_SYS_GET_INST      0x06308da9u
#define MT_GET_POS           0x06309091u
#define MT_WGT_LOOKUP        0x062e2857u
#define MT_WGT_IS_HIT        0x063050f9u
#define MT_WGT_INH_MODE      0x0631e88du
#define MT_VIEW_MGR_SLOT     0x0713ceacu
#define MT_EVMGR_SLOT        0x0713cd70u
#define MT_OP_NEW            0x05e15974u
#define MT_EV_CTOR           0x06558fedu
#define MT_EVMGR_PUSH        0x0655a599u
#define MT_VT_MENU_TAB       0x15f1f1d0u
#define MT_VT_VIEW_SETTING   0x15ec8270u
#define MT_MENU_BINDING      0x15b91431u
#define MT_MENU_REFRESH      0x15b92111u
#define MT_MENU_MAIN_STATE   0x15b90535u
#define MT_MENU_ENTER_SEL    0x15b92045u
#define MT_POPUP_OPEN        0x15b95b61u
#define MT_POPUP_CANCEL      0x15b9184du
#define MT_POPUP_UP          0x15b9134du
#define MT_POPUP_DOWN        0x15b91377u
#define MT_POPUP_SET_ROW     0x15b96f11u
#define MT_POPUP_CONFIRM     0x15b9638bu
#define MT_POPUP_APPLY       0x157f8ca5u
#define MT_VT_SETTING_NODE   0x16c18400u
#define MT_NODE_SEL_INDEX    0x16925c17u
#define MT_NODE_IDX_CHILD    0x16925bc7u
#define MT_NODE_SET_SEL_IDX  0x169260dbu
#define MT_KEY_ENTER         0x15010052u
#define MT_KEY_MENU          0x15010102u
#else
#define MT_SYS_GET_INST      0x06308d31u
#define MT_GET_POS           0x06309019u
#define MT_WGT_LOOKUP        0x062e27dfu
#define MT_WGT_IS_HIT        0x06305081u
#define MT_WGT_INH_MODE      0x0631e815u
#define MT_VIEW_MGR_SLOT     0x0713D7ECu
#define MT_EVMGR_SLOT        0x07089984u
#define MT_OP_NEW            0x05E15974u
#define MT_EV_CTOR           0x05E14E20u
#define MT_EVMGR_PUSH        0x05E18D5Du
#define MT_VT_MENU_TAB       0x15f1f1d0u
#define MT_VT_VIEW_SETTING   0x15EC8270u
#define MT_MENU_BINDING      0x15b91431u
#define MT_MENU_REFRESH      0x15b92111u
#define MT_MENU_MAIN_STATE   0x15b90535u
#define MT_MENU_ENTER_SEL    0x15b92045u
#define MT_POPUP_OPEN        0x15b95b61u
#define MT_POPUP_CANCEL      0x15b9184du
#define MT_POPUP_UP          0x15b9134du
#define MT_POPUP_DOWN        0x15b91377u
#define MT_POPUP_SET_ROW     0x15b96f11u
#define MT_POPUP_CONFIRM     0x15b9638bu
#define MT_POPUP_APPLY       0x157f8ca5u
#define MT_VT_SETTING_NODE   0x16c183e8u
#define MT_NODE_SEL_INDEX    0x16925c17u
#define MT_NODE_IDX_CHILD    0x16925bc7u
#define MT_NODE_SET_SEL_IDX  0x169260dbu
#define MT_KEY_ENTER         0x15010052u
#define MT_KEY_MENU          0x15010102u
#endif

struct mt_point {
    float x;
    float y;
};

struct mt_full_event {
    uint32_t seq;
    uint32_t tid;
    uint32_t action;
    uint32_t target;
    int32_t x;
    int32_t y;
    uint32_t tab;
    uint32_t page;
    uint32_t row;
};

#define MT_MODE_NONE  0u
#define MT_MODE_MAIN  1u
#define MT_MODE_POPUP 2u
#define MT_MODE_FN    3u
#define MT_COOLDOWN_MS 180u

struct mt_full_state {
    uint32_t magic;
    uint32_t version;
    uint32_t enabled;
    uint32_t count;
    uint32_t inflight;
    uint32_t capacity;
    uint32_t last_action;
    uint32_t last_target;
    int32_t last_x;
    int32_t last_y;
    uint32_t last_err;
    int32_t press_x;
    int32_t press_y;
    uint32_t press_valid;
    uint32_t press_mode;
    uint32_t cooldown_until_ms;
    struct mt_full_event events[MT_EVENT_CAP];
};

#ifdef MT_SMOD_V2
extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define MT_STATE ((volatile struct mt_full_state *)__smod_bss)
_Static_assert(sizeof(struct mt_full_state) == 640u, "MTF2 state layout");
#else
#define MT_STATE ((volatile struct mt_full_state *)MT_STATE_ADDR)
#endif

extern uint32_t mt_original_release(void *, void *) __attribute__((visibility("hidden")));
extern uint32_t mt_original_press(void *, void *) __attribute__((visibility("hidden")));

static uint32_t rd32(uint32_t addr, unsigned off) {
    return *(const volatile uint32_t *)(addr + off);
}

static unsigned rd8(uint32_t addr, unsigned off) {
    return *(const volatile uint8_t *)(addr + off);
}

static inline uint32_t primary_widget_system(void) {
#ifdef MT_SMOD_V2
    uint32_t (*get_instance)(void) = (void *)MT_SYS_GET_INST;
    return get_instance();
#else
    return MT_SYSTEM_ADDR;
#endif
}

static uint32_t get_tid(void) {
    register uint32_t r0 __asm__("r0") = 0;
    register uint32_t r7 __asm__("r7") = 224;
    __asm__ volatile("svc 0" : "+r"(r0) : "r"(r7) : "memory", "cc");
    return r0;
}

struct mt_timespec {
    int32_t tv_sec;
    int32_t tv_nsec;
};

static uint32_t get_mono_ms(void) {
    struct mt_timespec ts;
    ts.tv_sec = 0;
    ts.tv_nsec = 0;
    register long r0 __asm__("r0") = 1; /* CLOCK_MONOTONIC */
    register long r1 __asm__("r1") = (long)&ts;
    register long r7 __asm__("r7") = 263; /* __NR_clock_gettime */
    __asm__ volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r7) : "memory", "cc");
    if (r0 != 0) {
        return 0u;
    }
    uint32_t sec_ms = (uint32_t)ts.tv_sec * 1000u;
    uint32_t nsec_ms = (uint32_t)(((uint64_t)(uint32_t)ts.tv_nsec * 4295ull) >> 32);
    uint32_t ms = sec_ms + nsec_ms;
    return ms ? ms : 1u;
}

static int in_cooldown(volatile struct mt_full_state *s, uint32_t now_ms) {
    uint32_t until = s->cooldown_until_ms;
    if (!now_ms || !until) {
        return 0;
    }
    if ((int32_t)(now_ms - until) < 0) {
        return 1;
    }
    s->cooldown_until_ms = 0u;
    return 0;
}

static void arm_cooldown(volatile struct mt_full_state *s, uint32_t now_ms, uint32_t dur_ms) {
    if (now_ms) {
        uint32_t until = now_ms + dur_ms;
        s->cooldown_until_ms = until ? until : 1u;
    }
}

static int iabs(int v) {
    return v < 0 ? -v : v;
}

/* Division-free small unsigned quotient (avoids __aeabi_uidiv under -Os -nostdlib). */
static unsigned udiv_small(unsigned num, unsigned den) {
    unsigned q = 0u;
    while (num >= den) {
        num -= den;
        q++;
    }
    return q;
}

static void record_event(volatile struct mt_full_state *s, uint32_t action, uint32_t target,
                         int32_t x, int32_t y, uint32_t tab, uint32_t page, uint32_t row) {
    uint32_t idx = __sync_fetch_and_add(&s->count, 1u);
    s->last_action = action;
    s->last_target = target;
    s->last_x = x;
    s->last_y = y;
    if (idx < MT_EVENT_CAP) {
        volatile struct mt_full_event *e = &s->events[idx];
        e->tid = get_tid();
        e->action = action;
        e->target = target;
        e->x = x;
        e->y = y;
        e->tab = tab;
        e->page = page;
        e->row = row;
        __sync_synchronize();
        e->seq = idx + 1u;
    }
}

/* Row-only refresh: fast path (~2x lower latency when staying on same page). */
static void sync_refresh_rows(uint32_t menu) {
    void (*binding)(uint32_t) = (void *)MT_MENU_BINDING;
    void (*refresh)(uint32_t, uint32_t) = (void *)MT_MENU_REFRESH;
    binding(menu);
    refresh(menu, 0u);
}

/* Full header + top tab icons + page dots + rows refresh (fixes top tab icon desync!). */
static void sync_refresh_full(uint32_t menu) {
    void (*binding)(uint32_t) = (void *)MT_MENU_BINDING;
    void (*refresh)(uint32_t, uint32_t) = (void *)MT_MENU_REFRESH;
    binding(menu);
#ifdef MT_MENU_REFRESH_TABS
    void (*refresh_tabs)(uint32_t) = (void *)MT_MENU_REFRESH_TABS;
    refresh_tabs(menu);
#endif
    refresh(menu, 0u);
}

static uint32_t find_setting_menu_view(uint32_t menu) {
    uint32_t vid = rd32(menu, 0x14cu);
    uint32_t vm = rd32(MT_VIEW_MGR_SLOT, 0u);
    if (!vm) {
        return 0u;
    }
    int cnt = (int)rd32(vm, 0u);
    uint32_t entries = rd32(vm, 0x20u);
    if (!entries || cnt <= 0 || cnt > 128) {
        return 0u;
    }
    for (int i = 0; i < cnt; i++) {
        uint32_t ent = entries + (uint32_t)i * 16u;
        uint32_t vwrap = rd32(ent, 4u);
        if (!vwrap || rd32(ent, 8u) != vid) {
            continue;
        }
        if (rd32(vwrap, 0u) == MT_VT_VIEW_SETTING) {
            return vwrap;
        }
        uint32_t inner = rd32(vwrap, 0x18u);
        if (inner && rd32(inner, 0u) == MT_VT_VIEW_SETTING) {
            return inner;
        }
    }
    return 0u;
}

static void push_async_event(uint32_t event_id, uint8_t ev_type) {
#if defined(TARGET_ILCE6400_8257) || defined(TARGET_ILCE7C)
    uint32_t mgr = rd32(MT_EVMGR_SLOT, 0u);
#else
    uint32_t mgr = rd32(rd32(MT_EVMGR_SLOT, 0u), 0u);
#endif
    if (!mgr || !event_id) {
        return;
    }
    void *(*op_new)(uint32_t) = (void *)MT_OP_NEW;
    void (*ev_ctor)(void *, uint32_t, uint8_t, uint8_t) = (void *)MT_EV_CTOR;
    void (*evmgr_push)(uint32_t, void *, uint32_t) = (void *)MT_EVMGR_PUSH;
    void *ev = op_new(16u);
    if (!ev) {
        return;
    }
    ev_ctor(ev, event_id, ev_type, 1u);
    evmgr_push(mgr, ev, 1u);
}

#ifdef TARGET_ILCE7C
/* Verified ILCE-7C FW 2.00 ViewFnMenu 2x6 PAS_BtnFnMenu widget IDs (viewUnified4.so @ 0x2acd00). */
static const uint32_t fn_btn_ids[12] = {
    0xa50e7508u, 0x0267006du, 0x5fbf8bd2u, 0xbd181737u, 0x2fac4774u, 0x8d04d2d9u,
    0xea5d5e3eu, 0x47b5e9a3u, 0xba4a19e0u, 0x17a2a545u, 0xb8b7006du, 0x441c006du,
};

/* Locate the live ViewFnMenu instance via pViewManager without referencing viewUnified4.so! */
static uint32_t find_fn_menu_view(uint32_t *out_belt) {
    uint32_t vm = rd32(MT_VIEW_MGR_SLOT, 0u);
    if (!vm) return 0u;
    int cnt = (int)rd32(vm, 0u);
    uint32_t entries = rd32(vm, 0x20u);
    if (!entries || cnt <= 0 || cnt > 128) return 0u;

    uint32_t (*view_get_wgt)(uint32_t, uint32_t) = (void *)MT_VIEW_GET_WGT;
    uint32_t (*check_belt)(uint32_t) = (void *)MT_CHECK_FN_BELT;

    for (int i = cnt - 1; i >= 0; i--) {
        uint32_t ent = entries + (uint32_t)i * 16u;
        uint32_t vwrap = rd32(ent, 4u);
        if (!vwrap) continue;
        uint32_t cands[2] = {vwrap, rd32(vwrap, 0x18u)};
        for (int c = 0; c < 2; c++) {
            uint32_t v = cands[c];
            if (!v) continue;
            uint32_t w = view_get_wgt(v, MT_FN_BELT_ID);
            if (!w) continue;
            uint32_t b = check_belt(w);
            if (b && rd32(v, 0x178u) == b) {
                if (out_belt) *out_belt = b;
                return v;
            }
        }
    }
    return 0u;
}

static int fn_slot_enabled(uint32_t fn_view, unsigned slot) {
    return slot < 12u && rd32(fn_view, 0x2ccu + slot * 8u) != MT_FN_EMPTY_SLOT;
}

/* Exact ILCE-7C FW 2.00 ViewFnMenu key transitions (viewUnified4.so @ 0x225e68..0x2263be):
 * dir: 0=RIGHT (+1 mod 12), 1=LEFT (-1 mod 12), 2=DOWN (<=5:+6, 6..10:-5, 11:0), 3=UP (>5:-6, 1..5:+5, 0:11). */
static unsigned fn_next_slot(uint32_t fn_view, unsigned slot, unsigned dir) {
    for (unsigned guard = 0; guard < 12u; guard++) {
        if (dir == 0u) {
            slot = (slot == 11u) ? 0u : (slot + 1u);
        } else if (dir == 1u) {
            slot = (slot == 0u) ? 11u : (slot - 1u);
        } else if (dir == 2u) {
            if (slot == 11u) slot = 0u;
            else if (slot <= 5u) slot += 6u;
            else slot -= 5u;
        } else {
            if (slot == 0u) slot = 11u;
            else if (slot > 5u) slot -= 6u;
            else slot += 5u;
        }
        if (fn_slot_enabled(fn_view, slot)) {
            return slot;
        }
    }
    return slot;
}

static unsigned fn_bfs_push(uint32_t fn_view, unsigned src, unsigned dst) {
    static const uint32_t dir_ev[4] = {MT_KEY_RIGHT, MT_KEY_LEFT, MT_KEY_DOWN, MT_KEY_UP};
    uint8_t prev_node[12];
    uint8_t prev_dir[12];
    uint8_t queue[12];
    for (unsigned k = 0; k < 12u; k++) {
        prev_node[k] = 0xffu;
        prev_dir[k] = 0u;
    }
    unsigned qh = 0u, qt = 0u;
    prev_node[src] = (uint8_t)src;
    queue[qt++] = (uint8_t)src;
    while (qh < qt) {
        unsigned u = queue[qh++];
        if (u == dst) break;
        for (unsigned d = 0; d < 4u; d++) {
            unsigned v = fn_next_slot(fn_view, u, d);
            if (v < 12u && prev_node[v] == 0xffu) {
                prev_node[v] = (uint8_t)u;
                prev_dir[v] = (uint8_t)d;
                queue[qt++] = (uint8_t)v;
            }
        }
    }
    if (prev_node[dst] == 0xffu) return 0u;
    uint8_t path[12];
    unsigned len = 0u;
    unsigned cur = dst;
    while (cur != src && len < 12u) {
        path[len++] = prev_dir[cur];
        cur = prev_node[cur];
    }
    for (unsigned k = len; k > 0u; k--) {
        push_async_event(dir_ev[path[k - 1u]], 4u);
    }
    return len;
}

static void handle_fn_touch(volatile struct mt_full_state *s, int16_t x, int16_t y,
                            int dx, int dy, int has_press, uint32_t now_ms) {
    int (*fn_exists)(void) = (void *)MT_FN_EXISTS;
    if (!fn_exists()) return;

    uint32_t belt = 0u;
    uint32_t fn_view = find_fn_menu_view(&belt);
    if (!fn_view || !belt) return;

    unsigned cur_slot = rd32(fn_view, 0x17cu);
    if (cur_slot >= 12u) return;

    uint32_t (*view_get_wgt)(uint32_t, uint32_t) = (void *)MT_VIEW_GET_WGT;
    uint32_t (*check_btn)(uint32_t) = (void *)MT_CHECK_FN_BTN;
    int (*is_hit)(uint32_t, const struct mt_point *) = (void *)MT_WGT_IS_HIT;
    struct mt_point pt = {(float)x, (float)y};

    /* 1. Horizontal swipe on bottom select belt -> live wheel scroll (1..3 steps). */
    if (has_press && iabs(dx) >= 28 && iabs(dx) > iabs(dy) && (s->press_y >= 320 || y >= 320)) {
        int adx = iabs(dx);
        int steps = (adx >= 168) ? 3 : ((adx >= 112) ? 2 : 1);
        uint32_t ev = (dx < 0) ? MT_KEY_WHEEL_CW : MT_KEY_WHEEL_CCW;
        for (int k = 0; k < steps; k++) push_async_event(ev, 4u);
        record_event(s, MT_ACT_FN_BELT_SCROLL, (dx < 0) ? 1u : 2u, x, y, cur_slot, (uint32_t)steps, 0u);
        return;
    }

    /* 2. Tap any of the 12 PAS_BtnFnMenu grid cells: exact hit first, then +/-14px seamless gap probe. */
    static const int8_t probe_dx[5] = {0, -14, 14, 0, 0};
    static const int8_t probe_dy[5] = {0, 0, 0, -14, 14};
    int hit_slot = -1;
    for (unsigned p = 0; p < 5u && hit_slot < 0; p++) {
        struct mt_point q = {(float)(x + probe_dx[p]), (float)(y + probe_dy[p])};
        for (unsigned i = 0; i < 12u; i++) {
            if (!fn_slot_enabled(fn_view, i)) continue;
            uint32_t w = view_get_wgt(fn_view, fn_btn_ids[i]);
            if (!w || !check_btn(w)) continue;
            if (is_hit(w, &q)) {
                hit_slot = (int)i;
                break;
            }
        }
    }
    if (hit_slot >= 0) {
        unsigned i = (unsigned)hit_slot;
        if (i == cur_slot) {
            /* Already-selected Fn slot tapped -> enter its dedicated setting view. */
            push_async_event(MT_KEY_ENTER, 4u);
            arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
            record_event(s, MT_ACT_FN_CONFIRM, i, x, y, cur_slot, 0u, 0u);
            return;
        }
        unsigned steps = fn_bfs_push(fn_view, cur_slot, i);
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_FN_SLOT, i, x, y, cur_slot, steps, i >= 6u ? (i - 6u) : i);
        return;
    }

    /* 3. Tap on bottom select belt: left third = prev, right third = next, center = confirm. */
    if (is_hit(belt, &pt) || y >= 355) {
        if (x < 235) {
            push_async_event(MT_KEY_WHEEL_CCW, 4u);
            record_event(s, MT_ACT_FN_BELT_SCROLL, 2u, x, y, cur_slot, 1u, 0u);
        } else if (x > 405) {
            push_async_event(MT_KEY_WHEEL_CW, 4u);
            record_event(s, MT_ACT_FN_BELT_SCROLL, 1u, x, y, cur_slot, 1u, 0u);
        } else {
            push_async_event(MT_KEY_ENTER, 4u);
            arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
            record_event(s, MT_ACT_FN_CONFIRM, cur_slot, x, y, cur_slot, 1u, 0u);
        }
        return;
    }

    /* 4. Tap top liveview area above the Fn grid -> close Fn menu cleanly. */
    if (y < 140) {
        push_async_event(MT_KEY_MENU, 4u);
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_FN_CLOSE, cur_slot, x, y, cur_slot, 0u, 0u);
    }
}
#endif

static void handle_popup_touch(volatile struct mt_full_state *s, uint32_t menu,
                               int16_t x, int16_t y, int dx, int dy, int has_press, uint32_t now_ms) {
    uint32_t popup = menu + 0xfb20u;
    uint32_t pnode = rd32(popup, 0x6490u);
    /* IMPORTANT: CmnViewSettingNode has 1,500+ subclasses in CautionConfig.so (AspectRatio,
     * ImageSize, HighISONR, WhiteBalance, DriveMode, etc.). NEVER require rd32(pnode,0) == base
     * MT_VT_SETTING_NODE; use Sony's virtual PAS_MenuListPopup::getItemCount instead! */
    if (!pnode || !rd32(pnode, 0u)) {
        return;
    }

    int (*is_hit)(uint32_t, const struct mt_point *) = (void *)MT_WGT_IS_HIT;
    void (*cancel_popup)(uint32_t) = (void *)MT_POPUP_CANCEL;
    void (*popup_up)(uint32_t) = (void *)MT_POPUP_UP;
    void (*popup_down)(uint32_t) = (void *)MT_POPUP_DOWN;
    void (*set_popup_row)(uint32_t, uint32_t) = (void *)MT_POPUP_SET_ROW;
    void (*confirm_popup)(uint32_t) = (void *)MT_POPUP_CONFIRM;
    uint32_t view = find_setting_menu_view(menu);

#ifdef MT_POPUP_GET_COUNT
    int (*popup_get_count)(uint32_t) = (void *)MT_POPUP_GET_COUNT;
    int total_i = popup_get_count(popup);
    unsigned total = (total_i > 0) ? (unsigned)total_i : 0u;
#else
    unsigned total = rd32(pnode, 8u);
#endif
    unsigned vis_cnt = rd8(popup, 0x6480u);
    if (total < 1u || total > 128u || vis_cnt < 1u || vis_cnt > MT_MAX_ROWS) {
        return;
    }

    /* 1. Responsive vertical swipe scroll (26px threshold, 1..3 steps). */
    if (has_press && iabs(dy) >= 26 && iabs(dy) > iabs(dx)) {
        uint32_t dir = dy < 0 ? 1u : 0u;
        int ady = iabs(dy);
        int steps = (ady >= 156) ? 3 : ((ady >= 104) ? 2 : 1);
        for (int k = 0; k < steps; k++) {
            if (dir) {
                popup_down(menu);
            } else {
                popup_up(menu);
            }
        }
        if (view) {
            *(volatile uint32_t *)(view + 0x16cu) = rd32(menu, 0x1fcu);
        }
        record_event(s, MT_ACT_POPUP_SCROLL, dir, x, y, (uint32_t)steps, 0u, rd8(popup, 0x648du));
        return;
    }

    unsigned top = rd8(popup, 0x648cu);
    struct mt_point pt = {(float)x, (float)y};

    /* 2. Direct full-row touch selection inside popup:
     * Exact widget hit first, plus seamless full-width row band fallback verified on a7C FW 2.00
     * (mtf3_02_popup.png: popup box x=68..572 y=26..454, row r at x=74..566 y=92+r*48, height 48px). */
    int hit_row = -1;
    for (unsigned r = 0; r < vis_cnt; r++) {
        if (top + r + 1u > total) {
            break;
        }
        if (is_hit(popup + 0x1070u + r * 0x398u, &pt) ||
            is_hit(popup + 0x36a8u + r * 0x220u, &pt)) {
            hit_row = (int)r;
            break;
        }
    }
    if (hit_row < 0 && x >= 74 && x <= 566 && y >= 92 && y < 386) {
        unsigned r = udiv_small((unsigned)(y - 92), 48u);
        if (r < vis_cnt && top + r + 1u <= total) {
            hit_row = (int)r;
        }
    }

    if (hit_row >= 0) {
        unsigned r = (unsigned)hit_row;
        unsigned tgt_item = top + r;
        unsigned opt = tgt_item + 1u;
        set_popup_row(popup, r);
        *(volatile uint32_t *)(menu + 0x1fcu) = tgt_item;
        if (view) {
            *(volatile uint32_t *)(view + 0x16cu) = tgt_item;
            /* Sony's native ViewSettingMenu ENTER (0x2d9374) reads [menu+0x1fc] -> [view+0x16c],
             * validates enabled status via vtable[+0xa0], applies, refreshes main menu, and closes! */
            push_async_event(MT_KEY_ENTER, 4u);
        } else {
            confirm_popup(popup);
        }
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_POPUP_SELECT, opt, x, y, view, top, r + 1u);
        return;
    }

    /* 3. Cancel popup via bottom-right MENU back icon inside popup OR tap outside popup frame. */
    int in_popup_back = (x >= 488 && x <= 574 && y >= 404 && y <= 458);
    int outside_box = (x < 68 || x > 572 || y < 26 || y > 454);
    if (in_popup_back || outside_box ||
        (!is_hit(popup + 0x64cu, &pt) && !is_hit(popup + 0x510u, &pt) &&
         !is_hit(popup + 0x60d8u, &pt) && !is_hit(popup + 0x5c04u, &pt) &&
         !is_hit(popup + 0x2780u, &pt))) {
        if (view) {
            push_async_event(MT_KEY_MENU, 4u);
        } else {
            cancel_popup(menu);
        }
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_POPUP_CANCEL, in_popup_back ? 1u : 0u, x, y, view, 0u, rd8(popup, 0x648du));
    }
}

static uint32_t detect_touch_mode(uint32_t *out_menu) {
    uint32_t err = ~0u;
    uint32_t (*lookup)(uint32_t, uint32_t, uint32_t, uint32_t *) = (void *)MT_WGT_LOOKUP;
    uint32_t menu = lookup(0xaadca2c7u, 0xdfdc8dddu, 0xa056f604u, &err);
    int menu_active = (!err && menu && rd32(menu, 0u) == MT_VT_MENU_TAB && rd32(menu, 0x1cu) == menu);
    if (menu_active) {
        int (*inherited_mode)(uint32_t) = (void *)MT_WGT_INH_MODE;
        if (rd8(menu, 0x21u) != 2u || inherited_mode(menu) > 2) {
            menu_active = 0;
        }
    }
    if (out_menu) {
        *out_menu = menu_active ? menu : 0u;
    }
    if (menu_active) {
        int (*popup_open)(uint32_t) = (void *)MT_POPUP_OPEN;
        if (popup_open(menu + 0xfb20u)) {
            return MT_MODE_POPUP;
        }
        int (*main_state)(uint32_t) = (void *)MT_MENU_MAIN_STATE;
        if (main_state(menu)) {
            return MT_MODE_MAIN;
        }
        return MT_MODE_NONE;
    }
#ifdef TARGET_ILCE7C
    int (*fn_exists)(void) = (void *)MT_FN_EXISTS;
    if (fn_exists()) {
        return MT_MODE_FN;
    }
#endif
    return MT_MODE_NONE;
}

static void handle_menu_touch(volatile struct mt_full_state *s, uint32_t system, uint32_t mouse) {
    int16_t x = 0, y = 0;
    void (*get_pos)(uint32_t, unsigned, int16_t *, int16_t *) = (void *)MT_GET_POS;
    get_pos(system, mouse, &x, &y);

    int has_press = (s->press_valid != 0u);
    uint32_t press_mode = s->press_mode;
    int dx = (int)x - s->press_x;
    int dy = (int)y - s->press_y;
    s->press_valid = 0u;
    s->press_mode = MT_MODE_NONE;

    if (x == 32767 || y == 32767) {
        return;
    }

    uint32_t now_ms = get_mono_ms();
    if (in_cooldown(s, now_ms)) {
        return;
    }

    uint32_t menu = 0u;
    uint32_t cur_mode = detect_touch_mode(&menu);
    if (cur_mode == MT_MODE_NONE) {
        return;
    }
    /* Prevent cross-state bleed (e.g., pressing Main Row 0 and releasing into Popup Row 0). */
    if (has_press && press_mode != MT_MODE_NONE && press_mode != cur_mode) {
        return;
    }

    if (cur_mode == MT_MODE_FN) {
#ifdef TARGET_ILCE7C
        if (s->enabled >= 2u) {
            handle_fn_touch(s, x, y, dx, dy, has_press, now_ms);
        }
#endif
        return;
    }

    if (cur_mode == MT_MODE_POPUP) {
        if (s->enabled >= 2u) {
            handle_popup_touch(s, menu, x, y, dx, dy, has_press, now_ms);
        }
        return;
    }

    if (s->enabled < 2u) {
        record_event(s, MT_ACT_NONE, 0u, x, y, menu, 0u, 0u);
        return;
    }

    uint32_t root = rd32(menu, 0x186acu);
    if (!root || rd32(root, 0u) != MT_VT_SETTING_NODE) {
        return;
    }

    int (*selected_index)(uint32_t, unsigned *) = (void *)MT_NODE_SEL_INDEX;
    int (*indexed_child)(uint32_t, unsigned, uint32_t *) = (void *)MT_NODE_IDX_CHILD;
    int (*set_selected_index)(uint32_t, unsigned) = (void *)MT_NODE_SET_SEL_IDX;
    int (*is_hit)(uint32_t, const struct mt_point *) = (void *)MT_WGT_IS_HIT;
    int (*enter_selected)(uint32_t, uint32_t) = (void *)MT_MENU_ENTER_SEL;

    unsigned tabs = rd32(root, 8u), tab_sel = 0;
    if (tabs < 1u || tabs > MT_MAX_TABS ||
        selected_index(root, &tab_sel) != 1 || tab_sel < 1u || tab_sel > tabs) {
        return;
    }

    struct mt_point pt = {(float)x, (float)y};
    int is_swipe = has_press && iabs(dx) >= 36 && iabs(dx) > iabs(dy);

    /* 1. Top tab bar: exact widget hit first, plus seamless full-width column fallback (y < 74). */
    if (!is_swipe) {
        int hit_tab = -1;
        for (unsigned i = 0; i < tabs; i++) {
            if (is_hit(menu + 0x0b9cu + i * 0x220u, &pt)) {
                hit_tab = (int)i;
                break;
            }
        }
        if (hit_tab < 0 && y >= 0 && y < 74 && x >= 10 && x < 630) {
            unsigned col = udiv_small((unsigned)(x - 10) * tabs, 620u);
            if (col >= tabs) col = tabs - 1u;
            hit_tab = (int)col;
        }
        if (hit_tab >= 0) {
            unsigned tgt = (unsigned)hit_tab + 1u;
            if (tgt != tab_sel || rd8(menu, 0x1d8u)) {
                *(volatile uint8_t *)(menu + 0x1d8u) = 0u;
                if (tgt == tab_sel || set_selected_index(root, tgt) == 1) {
                    sync_refresh_full(menu);
                } else {
                    s->last_err = 1u;
                }
            }
            record_event(s, MT_ACT_TAB, tgt, x, y, tab_sel, 0u, 0u);
            return;
        }
    }

    if (rd8(menu, 0x1d8u)) {
        return; /* tab-bar focus: only tab taps are handled */
    }

    uint32_t tab_node = 0;
    if (indexed_child(root, tab_sel, &tab_node) != 1 || !tab_node ||
        !rd32(tab_node, 0u)) {
        return;
    }

    unsigned pages = rd32(tab_node, 8u), page_sel = 0;
    uint32_t page_node = 0;
    if (pages < 1u || pages > MT_MAX_PAGES ||
        selected_index(tab_node, &page_sel) != 1 || page_sel < 1u || page_sel > pages ||
        indexed_child(tab_node, page_sel, &page_node) != 1 || !page_node ||
        !rd32(page_node, 0u)) {
        return;
    }

    unsigned rows = rd32(page_node, 8u), row_sel = 0;
    if (rows < 1u || rows > MT_MAX_ROWS ||
        selected_index(page_node, &row_sel) != 1 || row_sel < 1u || row_sel > rows ||
        rd32(menu, 0x1f8u) != row_sel - 1u) {
        return;
    }

    /* 2. Horizontal swipe (>= 36px): left = next page/tab, right = prev page/tab. */
    if (is_swipe) {
        if (dx < 0) {
            if (page_sel < pages) {
                set_selected_index(tab_node, page_sel + 1u);
            } else {
                set_selected_index(root, tab_sel < tabs ? tab_sel + 1u : 1u);
            }
        } else {
            if (page_sel > 1u) {
                set_selected_index(tab_node, page_sel - 1u);
            } else {
                set_selected_index(root, tab_sel > 1u ? tab_sel - 1u : tabs);
            }
        }
        sync_refresh_full(menu);
        record_event(s, MT_ACT_SWIPE_PAGE, dx < 0 ? 1u : 2u, x, y, tab_sel, page_sel, row_sel);
        return;
    }

    /* 3. Bottom-right MENU back icon (x >= 530, y >= 426) -> close menu immediately. */
    if (x >= 530 && y >= 426) {
        push_async_event(MT_KEY_MENU, 4u);
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_MENU_BACK, 0u, x, y, tab_sel, page_sel, row_sel);
        return;
    }

    /* 4. Bottom page dots: exact hit + full header/dots refresh. */
    for (unsigned p = 0; p < pages; p++) {
        if (is_hit(menu + 0x166b4u + p * 0x220u, &pt)) {
            if (p + 1u != page_sel) {
                if (set_selected_index(tab_node, p + 1u) == 1) {
                    sync_refresh_full(menu);
                } else {
                    s->last_err = 2u;
                }
            }
            record_event(s, MT_ACT_PAGE, p + 1u, x, y, tab_sel, page_sel, row_sel);
            return;
        }
    }

    /* 5. Main menu rows: seamless band hitbox + 1-TAP DIRECT SELECT & ENTER ("一步到位"). */
    int hit_row = -1;
    for (unsigned r = 0; r < rows; r++) {
        if (is_hit(menu + 0x9350u + r * 0x1118u, &pt)) {
            hit_row = (int)r;
            break;
        }
    }
    if (hit_row < 0 && x >= 12 && x <= 628 && y >= 122 && y < 418) {
        unsigned r = udiv_small((unsigned)(y - 122), 49u);
        if (r < rows) hit_row = (int)r;
    }

    if (hit_row >= 0) {
        unsigned r = (unsigned)hit_row;
        if (r + 1u != row_sel) {
            if (set_selected_index(page_node, r + 1u) == 1) {
                sync_refresh_rows(menu);
            } else {
                s->last_err = 3u;
                record_event(s, MT_ACT_ROW_SELECT, r + 1u, x, y, tab_sel, page_sel, row_sel);
                return;
            }
        }
        uint32_t view = find_setting_menu_view(menu);
        if (view) {
            push_async_event(MT_KEY_ENTER, 4u);
        } else {
            uint32_t leaf = 0;
            if (indexed_child(page_node, r + 1u, &leaf) == 1 && leaf) {
                enter_selected(menu, leaf);
            } else {
                s->last_err = 4u;
            }
        }
        arm_cooldown(s, now_ms, MT_COOLDOWN_MS);
        record_event(s, MT_ACT_ROW_ENTER, r + 1u, x, y, view, page_sel, r + 1u);
    }
}

uint32_t mt_full_press(void *system, void *message) {
    volatile struct mt_full_state *s = MT_STATE;
    if (s->magic != MT_FULL_MAGIC || s->version != MT_FULL_VERSION) {
        return mt_original_press(system, message);
    }
    __sync_fetch_and_add(&s->inflight, 1u);
    uint32_t result = mt_original_press(system, message);
    if (s->enabled && system && message && (uint32_t)system == primary_widget_system()) {
        unsigned mouse = ((const uint8_t *)message)[0x14];
        if (mouse < 4u) {
            int16_t px = 0, py = 0;
            void (*get_pos)(uint32_t, unsigned, int16_t *, int16_t *) = (void *)MT_GET_POS;
            get_pos((uint32_t)system, mouse, &px, &py);
            if (px != 32767 && py != 32767) {
                s->press_x = px;
                s->press_y = py;
                s->press_mode = detect_touch_mode(0);
                s->press_valid = 1u;
            }
        }
    }
    __sync_fetch_and_sub(&s->inflight, 1u);
    return result;
}

uint32_t mt_full_release(void *system, void *message) {
    volatile struct mt_full_state *s = MT_STATE;
    if (s->magic != MT_FULL_MAGIC || s->version != MT_FULL_VERSION) {
        return mt_original_release(system, message);
    }
    __sync_fetch_and_add(&s->inflight, 1u);
    uint32_t result = mt_original_release(system, message);
    if (s->enabled && system && message && (uint32_t)system == primary_widget_system()) {
        unsigned mouse = ((const uint8_t *)message)[0x14];
        if (mouse < 4u) {
            handle_menu_touch(s, (uint32_t)system, mouse);
        } else {
            s->last_err = 99u;
        }
    }
    __sync_fetch_and_sub(&s->inflight, 1u);
    return result;
}

#ifdef MT_SMOD_V2
void mt_life(int on) {
    volatile struct mt_full_state *s = MT_STATE;
    if (on) {
        s->magic = 0u;
        __sync_synchronize();
        s->version = MT_FULL_VERSION;
        s->capacity = MT_EVENT_CAP;
        s->press_valid = 0u;
        s->press_mode = MT_MODE_NONE;
        s->cooldown_until_ms = 0u;
        s->enabled = 2u;
        __sync_synchronize();
        s->magic = MT_FULL_MAGIC;
    } else {
        s->enabled = 0u;
        __sync_synchronize();
        s->magic = 0u;
    }
    __sync_synchronize();
}
#endif
