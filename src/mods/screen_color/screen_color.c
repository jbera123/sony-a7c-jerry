/* ScreenColor: RAM-only colour-temperature step for the rear LCD and the EVF.
 * Target: Sony ILCE-7C FW 2.00 only. SMOD v2 mod with a submenu (one "Color step" row).
 *
 * How the firmware does it (static analysis of the user's FW 2.00 dump, see docs/SCREEN_COLOR.md):
 *   libObj ObjDisplay builds OBJAVBBCBASECLASS::VdfCh(0x2a), fills a
 *   VDF::VDF_PRM_DISP_SET_PANEL_COLOR (byte +8 = select, byte +9 = step) and calls
 *   VdfCh::setPanelColor (libBizFw.so). av-cam (VdfDisplayCmdSetPanelColor) sends the step to the
 *   display processor ({0xB0, 0x40, step}) and keeps it in RAM per display:
 *     select 1 = rear LCD, 2 = EVF, 3 = both. Step 0..15 (16-entry table in av-cam).
 *   Finder Color Temp. -2..+2 sends EVF steps 4..8 (setting + 6); lower step = warmer.
 *   Nothing on this path calls Backup_write. This mod never touches the menu setting, so nothing
 *   is saved to /setting/Backup.bin; a cold start returns to stock.
 *
 * ON  : read the current LCD/EVF steps (VdfCh::getPanelColor; fail-closed if that fails),
 *       then send the chosen step to both displays (select 3).
 * edit: re-send the chosen step while ON.
 * OFF : send the saved LCD and EVF steps back.
 *
 * Every libBizFw function is looked up by name with dlsym (called through libObj's PLT entry,
 * whose address the core relocates with RLC1), so no libBizFw base address is hard-coded.
 *
 * qemu-a7c test passed 2026-12-06 (ON, all six steps, OFF, ON again: every get/set rc 0, menu
 * stayed responsive). Not yet run on a camera. Open risks are listed in docs/SCREEN_COLOR.md.
 */
#include <stdint.h>

#define LIBOBJ_REF_BASE      0x05d00000u
/* libObj.so .plt entry for dlsym (ARM mode, GOT slot 0x013d08d4). Bit 0 clear = ARM. */
#define LIBOBJ_PLT_DLSYM     (LIBOBJ_REF_BASE + 0x0010c60cu)

#define SC_VDFCH_CALLER_ID   0x2au   /* same id libObj ObjDisplay uses */
#define SC_SEL_LCD           1u
#define SC_SEL_EVF           2u
#define SC_SEL_BOTH          3u
#define SC_STEP_MAX          15u
#define SC_MAGIC             0x52434353u   /* "SCCR" */

/* Submenu option index -> panel colour step. Keep in sync with build_a7c.sh labels. */
static const uint8_t sc_steps[6] = { 0u, 3u, 6u, 9u, 12u, 15u };

typedef void *(*dlsym_fn)(void *handle, const char *name);
typedef void  (*vdfch_ctor_fn)(void *self, unsigned short caller);
typedef void  (*vdfch_dtor_fn)(void *self);
typedef void  (*prm_ctor_fn)(void *self);
typedef int   (*vdfch_call_fn)(void *self, void *prm);

/* bss layout: the core writes the submenu index at offset 0 (--submenu-bss-off 0). */
struct sc_state {
    uint8_t  cfg[8];
    uint32_t magic;
    uint32_t resolved;
    vdfch_ctor_fn ctor;
    vdfch_dtor_fn dtor;
    prm_ctor_fn   set_prm_ctor;
    prm_ctor_fn   get_prm_ctor;
    vdfch_call_fn set_color;
    vdfch_call_fn get_color;
    uint8_t  saved_valid, saved_lcd, saved_evf, active;
    int32_t  last_err;      /* 0 ok; <0 = which step failed (for debugging from the guest shell) */
    int32_t  last_ret;      /* raw return value of the last libBizFw call */
    /* Scratch objects. VdfCh is at most 0x50 bytes (libObj keeps it at fp+4, the parameter at
     * fp+0x54); the parameter blocks are 12 (set) and 16 (get) bytes. Sized with margin. */
    uint32_t vdfch[32];
    uint32_t prm[8];
};
_Static_assert(sizeof(struct sc_state) <= 512, "ScreenColor bss");

extern uint8_t __smod_bss[] __attribute__((visibility("hidden")));
#define SC ((struct sc_state *)__smod_bss)

/* ---- tiny log: /tmp_bt/mods/screen_color.log (RAM tmpfs), one "tag hex" line per event ---- */
#define NR_write  4
#define NR_open   5
#define NR_close  6
#define O_WRONLY_CREAT_APPEND 0x441
static long sc_sys3(long n, long a, long b, long c) {
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}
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
    long fd = sc_sys3(NR_open, (long)"/tmp_bt/mods/screen_color.log", O_WRONLY_CREAT_APPEND, 0644);
    if ((unsigned long)fd < 0xfffff001ul) {
        (void)sc_sys3(NR_write, fd, (long)b, n);
        (void)sc_sys3(NR_close, fd, 0, 0);
    }
}

static void sc_zero(void *p, uint32_t n) {
    volatile uint8_t *b = (volatile uint8_t *)p;
    while (n--) *b++ = 0u;
}

static int sc_resolve(struct sc_state *s) {
    if (s->magic == SC_MAGIC && s->resolved) return 1;
    dlsym_fn ds = (dlsym_fn)(uintptr_t)LIBOBJ_PLT_DLSYM;
    s->ctor         = (vdfch_ctor_fn)ds((void *)0, "_ZN17OBJAVBBCBASECLASS5VdfChC1Et");
    s->dtor         = (vdfch_dtor_fn)ds((void *)0, "_ZN17OBJAVBBCBASECLASS5VdfChD1Ev");
    s->set_prm_ctor = (prm_ctor_fn)ds((void *)0, "_ZN3VDF28VDF_PRM_DISP_SET_PANEL_COLORC1Ev");
    s->get_prm_ctor = (prm_ctor_fn)ds((void *)0, "_ZN3VDF33VDF_PRM_DISP_GET_PANEL_COLOR_COMPC1Ev");
    s->set_color    = (vdfch_call_fn)ds((void *)0,
        "_ZN17OBJAVBBCBASECLASS5VdfCh13setPanelColorERKN3VDF28VDF_PRM_DISP_SET_PANEL_COLORE");
    s->get_color    = (vdfch_call_fn)ds((void *)0,
        "_ZN17OBJAVBBCBASECLASS5VdfCh13getPanelColorERN3VDF33VDF_PRM_DISP_GET_PANEL_COLOR_COMPE");
    if (!s->ctor || !s->dtor || !s->set_prm_ctor || !s->get_prm_ctor || !s->set_color || !s->get_color) {
        s->last_err = -1;
        sc_log("resolve_fail", 0);
        return 0;
    }
    s->magic = SC_MAGIC;
    s->resolved = 1u;
    return 1;
}

/* Read the current steps. Returns 1 and fills lcd/evf on success. */
static int sc_get(struct sc_state *s, uint8_t *lcd, uint8_t *evf) {
    sc_zero(s->vdfch, sizeof(s->vdfch));
    sc_zero(s->prm, sizeof(s->prm));
    s->ctor(s->vdfch, SC_VDFCH_CALLER_ID);
    s->get_prm_ctor(s->prm);
    int r = s->get_color(s->vdfch, s->prm);
    s->dtor(s->vdfch);
    s->last_ret = r;
    const uint8_t *b = (const uint8_t *)s->prm;
    sc_log("get rc", (uint32_t)r);
    sc_log("get lcd_evf", ((uint32_t)b[8] << 8) | b[9]);
    if (r != 0) { s->last_err = -2; return 0; }
    if (b[8] > SC_STEP_MAX || b[9] > SC_STEP_MAX) { s->last_err = -3; return 0; }
    *lcd = b[8];   /* av-cam reply: byte 0 = LCD step, byte 1 = EVF step */
    *evf = b[9];
    return 1;
}

static int sc_set(struct sc_state *s, uint8_t sel, uint8_t step) {
    if (step > SC_STEP_MAX || sel < SC_SEL_LCD || sel > SC_SEL_BOTH) { s->last_err = -4; return 0; }
    sc_zero(s->vdfch, sizeof(s->vdfch));
    sc_zero(s->prm, sizeof(s->prm));
    s->ctor(s->vdfch, SC_VDFCH_CALLER_ID);
    s->set_prm_ctor(s->prm);
    uint8_t *b = (uint8_t *)s->prm;
    b[8] = sel;
    b[9] = step;
    int r = s->set_color(s->vdfch, s->prm);
    s->dtor(s->vdfch);
    s->last_ret = r;
    sc_log("set sel_step", ((uint32_t)sel << 8) | step);
    sc_log("set rc", (uint32_t)r);
    if (r != 0) { s->last_err = -5; return 0; }
    return 1;
}

static void sc_apply(struct sc_state *s) {
    if (!sc_resolve(s)) return;
    if (!s->saved_valid) {
        uint8_t lcd, evf;
        if (!sc_get(s, &lcd, &evf)) return;    /* fail-closed: change nothing we cannot undo */
        s->saved_lcd = lcd;
        s->saved_evf = evf;
        s->saved_valid = 1u;
    }
    uint8_t idx = s->cfg[0];
    if (idx >= sizeof(sc_steps)) idx = 2u;
    if (sc_set(s, SC_SEL_BOTH, sc_steps[idx])) {
        s->active = 1u;
        s->last_err = 0;
    }
}

static void sc_restore(struct sc_state *s) {
    if (!s->saved_valid || !sc_resolve(s)) return;
    if (s->saved_lcd == s->saved_evf) {
        sc_set(s, SC_SEL_BOTH, s->saved_lcd);
    } else {
        sc_set(s, SC_SEL_LCD, s->saved_lcd);
        sc_set(s, SC_SEL_EVF, s->saved_evf);
    }
    s->active = 0u;
    s->saved_valid = 0u;
}

/* on(1) after ON, on(0) before OFF. */
__attribute__((section(".text.arri_life"), used)) void sc_life(int on) {
    struct sc_state *s = SC;
    if (on) sc_apply(s);
    else sc_restore(s);
}

/* Called by the core with reason 2 when the submenu value changes while the mod is ON. */
__attribute__((used)) void sc_cfg(int reason) {
    struct sc_state *s = SC;
    if (reason == 2 && s->active) sc_apply(s);
}
