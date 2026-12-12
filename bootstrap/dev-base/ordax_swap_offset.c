/* ordax-swap-offset: print the hibernation resume offset of a swapfile.
 *
 * Usage: ordax-swap-offset <swapfile>
 * Prints one integer: the physical offset of the file's first extent in
 * PAGE_SIZE units, which is exactly what /sys/power/resume_offset (and
 * the resume_offset= kernel parameter) expects for swap files
 * (Documentation/power/swsusp-and-swap-files.rst). The offset comes
 * from the FIEMAP ioctl; no filesystem parsing happens here.
 *
 * Fail-closed: any doubt (no extents, first extent not at logical 0,
 * unaligned physical address, hole before the first extent) exits
 * nonzero and prints nothing to stdout, so callers never persist a
 * guessed resume target.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fiemap.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: ordax-swap-offset <swapfile>\n");
        return 2;
    }
    int fd = open(argv[1], O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        fprintf(stderr, "ordax-swap-offset: cannot open %s: %s\n",
                argv[1], strerror(errno));
        return 1;
    }

    /* One extent is enough: resume only needs where the swap header
     * (logical offset 0) physically lives. */
    struct {
        struct fiemap map;
        struct fiemap_extent extent;
    } request;
    memset(&request, 0, sizeof(request));
    request.map.fm_start = 0;
    request.map.fm_length = FIEMAP_MAX_OFFSET;
    request.map.fm_extent_count = 1;
    if (ioctl(fd, FS_IOC_FIEMAP, &request.map) < 0) {
        fprintf(stderr, "ordax-swap-offset: FIEMAP failed: %s\n",
                strerror(errno));
        close(fd);
        return 1;
    }
    close(fd);

    if (request.map.fm_mapped_extents < 1) {
        fprintf(stderr, "ordax-swap-offset: file has no extents\n");
        return 1;
    }
    const struct fiemap_extent *extent = &request.extent;
    if (extent->fe_logical != 0) {
        fprintf(stderr,
                "ordax-swap-offset: first extent starts at logical %llu, not 0\n",
                (unsigned long long)extent->fe_logical);
        return 1;
    }
    if (extent->fe_flags & FIEMAP_EXTENT_UNKNOWN) {
        fprintf(stderr, "ordax-swap-offset: extent location unknown\n");
        return 1;
    }
    long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0 || (page_size & (page_size - 1)) != 0) {
        fprintf(stderr, "ordax-swap-offset: invalid page size %ld\n",
                page_size);
        return 1;
    }
    if (extent->fe_physical % (uint64_t)page_size != 0) {
        fprintf(stderr,
                "ordax-swap-offset: physical offset %llu not page aligned\n",
                (unsigned long long)extent->fe_physical);
        return 1;
    }
    printf("%llu\n",
           (unsigned long long)(extent->fe_physical / (uint64_t)page_size));
    return 0;
}
