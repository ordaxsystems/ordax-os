#define _GNU_SOURCE
#define main ordax_grow_ext4_entrypoint
#include "../bootstrap/initramfs/grow_ext4.c"
#undef main

#include <assert.h>
#include <string.h>

int main(void) {
    char path[] = "/tmp/ordax-growth-rollback.XXXXXX";
    int fd = mkstemp(path);
    if (fd < 0) return 10;

    const unsigned char original[] = "ordax-state-rollback-original-bytes";
    if (write(fd, original, sizeof(original)) != (ssize_t)sizeof(original)) return 11;
    if (fsync(fd) != 0) return 12;
    off_t original_size = (off_t)sizeof(original);

    if (ftruncate(fd, original_size + 8192) != 0) return 13;
    const unsigned char changed[] = "partial-growth-data";
    if (pwrite(fd, changed, sizeof(changed), original_size + 1024) != (ssize_t)sizeof(changed)) return 14;
    if (fsync(fd) != 0) return 15;

    if (rollback_state_image(fd, fd, original_size) != 0) return 16;
    struct stat st;
    if (fstat(fd, &st) != 0 || st.st_size != original_size) return 17;

    unsigned char actual[sizeof(original)];
    if (pread(fd, actual, sizeof(actual), 0) != (ssize_t)sizeof(actual)) return 18;
    if (memcmp(actual, original, sizeof(original)) != 0) return 19;
    if (close(fd) != 0) return 20;
    if (unlink(path) != 0) return 21;

    puts("ORDAX_STATE_IMAGE_ROLLBACK_UNIT=PASS size_and_original_bytes_restored");
    return 0;
}
