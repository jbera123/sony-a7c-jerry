/* MIT License - See NOTICE in src/boot/
 * Shared constants and boot.guard layout for Stage 2.3 minimal a7C boot shell.
 */
#ifndef A7C_BOOT_PROTO_H
#define A7C_BOOT_PROTO_H

#include <stdint.h>

#define A7C_FW_VERSION         "39119_05.2021111501"
#define A7C_FW_VERSION_LEN     19u

#define A7C_TARGET_IM          "/usr/bin/im.elf"
#define A7C_BOOT_DIR           "/setting/a7c_boot"
#define A7C_PRELOAD_SO         "/setting/a7c_boot/a7c_preload.so"
#define A7C_BOOTD_PATH         "/setting/a7c_boot/a7c_bootd.elf"
#define A7C_GUARD_PATH         "/setting/a7c_boot/boot.guard"
#define A7C_LOCAL_OFF_TMP      "/tmp/A7C_OFF"
#define A7C_LOCAL_OFF_SET      "/setting/a7c_boot/disable"

#define A7C_TMP_STAGE          "/tmp_bt/mlv2"
#define A7C_TMP_MODS           "/tmp_bt/mods"
#define A7C_TMP_LOCK           "/tmp_bt/mlv2/.boot.lock"
#define A7C_TMP_LOG            "/tmp_bt/mlv2/a7c_boot.log"
#define A7C_QEMU_MARKER        "/tmp_bt/mlv2/qemu-flush-cpu01"
#define A7C_QEMU_PERSIST_FLAG  "/setting/a7c_boot/.qemu_sd_test"
#define A7C_QEMU_SD_IMG        "/tmp/qemu_sd.img"

#define A7C_MAX_GUARD_BYTES    (64u * 1024u)
#define A7C_MAX_REQ_BYTES      (4u * 1024u)
#define A7C_MAX_CORE_BYTES     (64u * 1024u)
#define A7C_MAX_ICON_BYTES     (32u * 1024u)
#define A7C_MAX_KMOD_BYTES     (128u * 1024u)
#define A7C_MAX_MOD_BYTES      (256u * 1024u)
#define A7C_MAX_TOTAL_STAGE    (700u * 1024u)
#define A7C_SCRATCH_CAP        (256u * 1024u)
#define A7C_MAX_MODS           16

#define A7C_GUARD_MAGIC        0x47433741u /* "A7CG" */
#define A7C_GUARD_MAX_STRIKES  2u

#define A7C_GUARD_STAGE_IDLE       0u
#define A7C_GUARD_STAGE_INSTALLING 1u
#define A7C_GUARD_STAGE_OK         2u
#define A7C_GUARD_STAGE_TRIPPED    3u

#define A7C_SMOD_MAGIC         0x444F4D53u /* "SMOD" */

struct a7c_boot_guard {
    uint32_t magic;
    uint32_t strikes;
    uint32_t stage;
    uint32_t crc32;
};

static inline uint32_t a7c_crc32(const void *data, uint32_t len) {
    const uint8_t *p = (const uint8_t *)data;
    uint32_t crc = 0xffffffffu;
    for (uint32_t i = 0u; i < len; i++) {
        crc ^= (uint32_t)p[i];
        for (int b = 0; b < 8; b++) {
            uint32_t mask = (uint32_t)(-(int32_t)(crc & 1u));
            crc = (crc >> 1) ^ (0xedb88320u & mask);
        }
    }
    return ~crc;
}

#endif /* A7C_BOOT_PROTO_H */
