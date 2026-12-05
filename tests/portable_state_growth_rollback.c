#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

static int fail_truncate;
static int fail_sync;
static int fail_syncfs;
static int fail_sync_once;
static int fail_syncfs_once;

static int wrapped_ftruncate(int fd, off_t length);
static int wrapped_fsync(int fd);
static int wrapped_syncfs(int fd);

#define ftruncate wrapped_ftruncate
#define fsync wrapped_fsync
#define syncfs wrapped_syncfs
#define main ordax_grow_ext4_entrypoint
#include "../bootstrap/initramfs/grow_ext4.c"
#undef main
#undef ftruncate
#undef fsync
#undef syncfs

static int wrapped_ftruncate(int fd, off_t length) {
    if (fail_truncate) {
        errno = EIO;
        return -1;
    }
    return (int)syscall(SYS_ftruncate, fd, length);
}

static int wrapped_fsync(int fd) {
    if (fail_sync_once) {
        fail_sync_once = 0;
        errno = EIO;
        return -1;
    }
    if (fail_sync) {
        errno = EIO;
        return -1;
    }
    return (int)syscall(SYS_fsync, fd);
}

static int wrapped_syncfs(int fd) {
    if (fail_syncfs_once) {
        fail_syncfs_once = 0;
        errno = EIO;
        return -1;
    }
    if (fail_syncfs) {
        errno = EIO;
        return -1;
    }
    return (int)syscall(SYS_syncfs, fd);
}

static const unsigned char original[] = "ordax-state-rollback-original-bytes";

static int setup_partial_growth(int fd) {
    if (ftruncate(fd, (off_t)sizeof(original) + 8192) != 0) return -1;
    const char partial[] = "partial-growth";
    if (pwrite(fd, partial, sizeof(partial), (off_t)sizeof(original) + 1024) !=
        (ssize_t)sizeof(partial)) return -1;
    return fsync(fd);
}

static int verify_original(int fd) {
    struct stat st;
    unsigned char actual[sizeof(original)];
    return fstat(fd, &st) == 0 &&
           st.st_size == (off_t)sizeof(original) &&
           pread(fd, actual, sizeof(actual), 0) == (ssize_t)sizeof(actual) &&
           memcmp(actual, original, sizeof(original)) == 0 ? 0 : -1;
}

int main(void) {
    char path[] = "/tmp/ordax-growth-rollback.XXXXXX";
    int fd = mkstemp(path);
    if (fd < 0) return 10;

    if (write(fd, original, sizeof(original)) != (ssize_t)sizeof(original) ||
        fsync(fd) != 0) return 11;

    /* Successful rollback restores both the original size and original bytes. */
    if (setup_partial_growth(fd) != 0 ||
        rollback_state_image(fd, fd, (off_t)sizeof(original)) != 0 ||
        verify_original(fd) != 0) return 12;

    /* A one-shot image fsync failure is reported only after rollback succeeds. */
    if (setup_partial_growth(fd) != 0) return 24;
    fail_sync_once = 1;
    if (sync_state_image_growth(fd, fd, (off_t)sizeof(original)) == 0 ||
        verify_original(fd) != 0) return 25;

    /* A one-shot outer-filesystem sync failure also rolls back the growth. */
    if (setup_partial_growth(fd) != 0) return 26;
    fail_syncfs_once = 1;
    if (sync_state_image_growth(fd, fd, (off_t)sizeof(original)) == 0 ||
        verify_original(fd) != 0) return 27;

    /* Failed truncate leaves the expanded file intact; a retry must recover. */
    if (setup_partial_growth(fd) != 0) return 13;
    fail_truncate = 1;
    if (rollback_state_image(fd, fd, (off_t)sizeof(original)) == 0) return 14;
    fail_truncate = 0;
    if (rollback_state_image(fd, fd, (off_t)sizeof(original)) != 0 ||
        verify_original(fd) != 0) return 15;

    /* Failed fsync reports failure after restoring size; retry is idempotent. */
    if (setup_partial_growth(fd) != 0) return 16;
    fail_sync = 1;
    if (rollback_state_image(fd, fd, (off_t)sizeof(original)) == 0) return 17;
    fail_sync = 0;
    if (verify_original(fd) != 0 ||
        rollback_state_image(fd, fd, (off_t)sizeof(original)) != 0) return 18;

    /* Failed outer-filesystem sync also reports failure and permits retry. */
    if (setup_partial_growth(fd) != 0) return 19;
    fail_syncfs = 1;
    if (rollback_state_image(fd, fd, (off_t)sizeof(original)) == 0) return 20;
    fail_syncfs = 0;
    if (verify_original(fd) != 0 ||
        rollback_state_image(fd, fd, (off_t)sizeof(original)) != 0) return 21;

    if (close(fd) != 0) return 22;
    if (unlink(path) != 0) return 23;
    puts("ORDAX_STATE_IMAGE_ROLLBACK_UNIT=PASS rollback_and_ftruncate_fsync_syncfs_failure_retries");
    return 0;
}


[executed on device: DESKTOP-4UFL03B (7d273a8b-fe66-4d07-b71a-a84b201fe555)]