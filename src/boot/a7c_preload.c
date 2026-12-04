/* MIT License - See NOTICE in src/boot/
 * Ultra-minimal /etc/ld.so.preload constructor for Sony ILCE-7C FW 2.00.
 * Zero libc/libgcc imports, zero mutable globals, zero persistent writes.
 */
#include "a7c_boot_proto.h"

#define NR_EXIT     1
#define NR_FORK     2
#define NR_READ     3
#define NR_OPEN     5
#define NR_CLOSE    6
#define NR_EXECVE   11
#define NR_ACCESS   33
#define NR_DUP2     63
#define NR_SETSID   66
#define NR_READLINK 85
#define NR_WAIT4             114
#define NR_GETUID32          199
#define NR_SCHED_SETAFFINITY 241

static long sc0(long n) {
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = 0;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7) : "memory", "cc");
    return r0;
}

static long sc1(long n, long a) {
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7) : "memory", "cc");
    return r0;
}

static long sc2(long n, long a, long b) {
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7), "r"(r1) : "memory", "cc");
    return r0;
}

static long sc3(long n, long a, long b, long c) {
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2) : "memory", "cc");
    return r0;
}

static long sc4(long n, long a, long b, long c, long d) {
    register long r7 __asm__("r7") = n;
    register long r0 __asm__("r0") = a;
    register long r1 __asm__("r1") = b;
    register long r2 __asm__("r2") = c;
    register long r3 __asm__("r3") = d;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2), "r"(r3) : "memory", "cc");
    return r0;
}

static int eq_bytes(const char *a, const char *b, long n) {
    for (long i = 0; i < n; i++) {
        if (a[i] != b[i]) return 0;
    }
    return 1;
}

static int verify_a7c_version(void) {
    char buf[32];
    long fd = sc3(NR_OPEN, (long)"/version.txt", 0 /* O_RDONLY */, 0);
    if (fd < 0) return 0;
    long n = sc3(NR_READ, fd, (long)buf, (long)sizeof(buf));
    (void)sc1(NR_CLOSE, fd);
    if (n < (long)A7C_FW_VERSION_LEN) return 0;
    while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r' || buf[n - 1] == ' ' || buf[n - 1] == '\0')) {
        n--;
    }
    return (n == (long)A7C_FW_VERSION_LEN) && eq_bytes(buf, A7C_FW_VERSION, n);
}

static void pin_to_cpu0(void) {
    /* Pin only the forked boot child to CPU 0: hwtimer2/3 freeze on Linux 3.0.27 / qemu-a7c */
    uint32_t mask[4];
    mask[0] = 1u;
    mask[1] = 0u;
    mask[2] = 0u;
    mask[3] = 0u;
    (void)sc3(NR_SCHED_SETAFFINITY, 0, (long)sizeof(mask), (long)mask);
}

__attribute__((constructor))
static void a7c_preload_init(void) {
    char exe[64];
    long n = sc3(NR_READLINK, (long)"/proc/self/exe", (long)exe, (long)sizeof(exe));
    if (n != (long)(sizeof(A7C_TARGET_IM) - 1u) ||
        !eq_bytes(exe, A7C_TARGET_IM, n)) {
        return;
    }
    if (sc0(NR_GETUID32) != 0) return;
    if (sc2(NR_ACCESS, (long)A7C_LOCAL_OFF_TMP, 0 /* F_OK */) == 0) return;
    if (sc2(NR_ACCESS, (long)A7C_LOCAL_OFF_SET, 0 /* F_OK */) == 0) return;
    if (!verify_a7c_version()) return;
    if (sc2(NR_ACCESS, (long)A7C_BOOTD_PATH, 4 /* R_OK */) != 0) return;

    long child = sc0(NR_FORK);
    if (child < 0) return;
    if (child > 0) {
        while (sc4(NR_WAIT4, child, 0, 0, 0) == -4 /* -EINTR */) {}
        return;
    }

    pin_to_cpu0();
    long grand = sc0(NR_FORK);
    if (grand != 0) (void)sc1(NR_EXIT, 0);
    if (sc0(NR_SETSID) < 0) (void)sc1(NR_EXIT, 1);

    for (long fd = 0; fd < 256; fd++) (void)sc1(NR_CLOSE, fd);
    if (sc3(NR_OPEN, (long)"/dev/null", 0 /* O_RDONLY */, 0) != 0 ||
        sc3(NR_OPEN, (long)"/dev/null", 1 /* O_WRONLY */, 0) != 1 ||
        sc2(NR_DUP2, 1, 2) != 2) {
        (void)sc1(NR_EXIT, 1);
    }

    const char *argv[2];
    argv[0] = A7C_BOOTD_PATH;
    argv[1] = 0;
    const char *envp[2];
    envp[0] = "PATH=/usr/bin:/bin:/sbin:/usr/sbin";
    envp[1] = 0;
    (void)sc3(NR_EXECVE, (long)A7C_BOOTD_PATH, (long)argv, (long)envp);
    (void)sc1(NR_EXIT, 127);
}
