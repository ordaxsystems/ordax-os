#define _GNU_SOURCE

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/statvfs.h>
#include <sys/types.h>
#include <sys/syscall.h>
#include <unistd.h>

/* Pinned Linux UAPI layouts/constants used by the static musl initramfs. */
#define LOOP_SET_CAPACITY 0x4C07
#define LO_FLAGS_READ_ONLY 0x0001U
struct ordax_loop_info64 {
    uint64_t lo_device, lo_inode, lo_rdevice, lo_offset, lo_sizelimit;
    uint32_t lo_number, lo_encrypt_type, lo_encrypt_key_size, lo_flags;
    uint8_t lo_file_name[64], lo_crypt_name[64], lo_encrypt_key[32];
    uint64_t lo_init[2];
};
#define LOOP_GET_STATUS64 0x4C05
#define RESOLVE_NO_MAGICLINKS 0x02ULL
#define RESOLVE_NO_SYMLINKS 0x04ULL
#define RESOLVE_BENEATH 0x08ULL
struct ordax_open_how { uint64_t flags, mode, resolve; };
_Static_assert(sizeof(struct ordax_loop_info64) == 232, "loop_info64 UAPI layout drift");
_Static_assert(sizeof(struct ordax_open_how) == 24, "open_how UAPI layout drift");

#ifndef EXT4_SUPER_MAGIC
#define EXT4_SUPER_MAGIC 0xEF53
#endif

#define EXT4_DISK_SUPER_OFFSET 1024
#define EXT4_DISK_SUPER_BYTES 1024
#define EXT4_INCOMPAT_64BIT 0x80U
#define EXT4_RO_COMPAT_BIGALLOC 0x200U
#define EXT4_VALID_FS 0x0001U
#define EXFAT_SUPER_MAGIC 0x2011BAB0UL
#define STATE_GROW_RESERVE_BYTES (512ULL * 1024ULL * 1024ULL)
#define STATE_GROW_MIN_BYTES (64ULL * 1024ULL * 1024ULL)
#define STATE_GROW_MAX_BYTES (256ULL * 1024ULL * 1024ULL)
#define STATE_IMAGE_MIN_BYTES (4ULL * 1024ULL * 1024ULL)
#define STATE_IMAGE_SECTOR_BYTES 512ULL
#define EXT4_ERROR_FS 0x0002U

/* ext4 on-disk superblock offsets; see Documentation/filesystems/ext4/super.rst. */
#define EXT4_SB_BLOCKS_COUNT_LO 0x04
#define EXT4_SB_FIRST_DATA_BLOCK 0x14
#define EXT4_SB_LOG_BLOCK_SIZE 0x18
#define EXT4_SB_BLOCKS_PER_GROUP 0x20
#define EXT4_SB_MAGIC 0x38
#define EXT4_SB_STATE 0x3A
#define EXT4_SB_FEATURE_INCOMPAT 0x60
#define EXT4_SB_FEATURE_RO_COMPAT 0x64
#define EXT4_SB_BLOCKS_COUNT_HI 0x150

/*
 * Keep the fixed initramfs self-contained: musl-gcc does not ship Linux UAPI
 * headers on every builder. These are stable Linux UAPI request definitions:
 *   BLKGETSIZE64       _IOR(0x12, 114, size_t)
 *   EXT4_IOC_RESIZE_FS _IOW('f', 16, __u64)
 * The argument storage remains an explicit uint64_t in both cases.
 */
#ifndef BLKGETSIZE64
#define BLKGETSIZE64 _IOR(0x12, 114, size_t)
#endif

#ifndef EXT4_IOC_RESIZE_FS
#define EXT4_IOC_RESIZE_FS _IOW('f', 16, uint64_t)
#endif

_Static_assert(sizeof(uint64_t) == 8, "uint64_t must be 64-bit");

struct ext4_disk_info {
    uint64_t blocks_count;
    uint64_t block_size;
    uint32_t blocks_per_group;
    uint32_t first_data_block;
    uint16_t state;
};

static void fail_errno(const char *message) {
    fprintf(stderr, "ordax-grow-ext4: %s: %s\n", message, strerror(errno));
    exit(1);
}

static void fail(const char *message) {
    fprintf(stderr, "ordax-grow-ext4: %s\n", message);
    exit(1);
}

static uint16_t read_le16(const unsigned char *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t read_le32(const unsigned char *p) {
    return (uint32_t)p[0] |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

static struct stat require_block_device(const char *path) {
    struct stat st;
    if (lstat(path, &st) != 0) {
        fail_errno("cannot inspect ORDAX block device");
    }
    if (!S_ISBLK(st.st_mode)) {
        fail("source is not a block device");
    }
    return st;
}

static struct stat require_mountpoint_directory(const char *path) {
    struct stat st;
    if (stat(path, &st) != 0) {
        fail_errno("cannot inspect ORDAX mountpoint");
    }
    if (!S_ISDIR(st.st_mode)) {
        fail("mountpoint is not a directory");
    }
    return st;
}

static struct ext4_disk_info read_ext4_disk_info(int fd) {
    unsigned char raw[EXT4_DISK_SUPER_BYTES];
    ssize_t got = pread(fd, raw, sizeof(raw), EXT4_DISK_SUPER_OFFSET);
    if (got < 0) {
        fail_errno("cannot read ext4 superblock");
    }
    if ((size_t)got != sizeof(raw)) {
        fail("ext4 superblock read was truncated");
    }
    if (read_le16(raw + EXT4_SB_MAGIC) != EXT4_SUPER_MAGIC) {
        fail("block device does not contain an ext4 primary superblock");
    }

    uint32_t log_block_size = read_le32(raw + EXT4_SB_LOG_BLOCK_SIZE);
    if (log_block_size > 6) {
        fail("ext4 superblock declares an unsupported block size");
    }

    uint32_t incompat = read_le32(raw + EXT4_SB_FEATURE_INCOMPAT);
    uint32_t ro_compat = read_le32(raw + EXT4_SB_FEATURE_RO_COMPAT);
    if ((ro_compat & EXT4_RO_COMPAT_BIGALLOC) != 0) {
        fail("bigalloc ext4 is not supported by the fixed growth helper");
    }

    uint64_t blocks = read_le32(raw + EXT4_SB_BLOCKS_COUNT_LO);
    if ((incompat & EXT4_INCOMPAT_64BIT) != 0) {
        blocks |= (uint64_t)read_le32(raw + EXT4_SB_BLOCKS_COUNT_HI) << 32;
    }

    struct ext4_disk_info info = {
        .blocks_count = blocks,
        .block_size = 1024ULL << log_block_size,
        .blocks_per_group = read_le32(raw + EXT4_SB_BLOCKS_PER_GROUP),
        .first_data_block = read_le32(raw + EXT4_SB_FIRST_DATA_BLOCK),
        .state = read_le16(raw + EXT4_SB_STATE),
    };
    if (info.blocks_count == 0 || info.blocks_per_group == 0) {
        fail("ext4 superblock contains invalid sizing metadata");
    }
    return info;
}

static int check_ext4_device(const char *device) {
    (void)require_block_device(device);

    int fd = open(device, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        fail_errno("cannot open ORDAX block device for health check");
    }
    struct ext4_disk_info info = read_ext4_disk_info(fd);
    if (close(fd) != 0) {
        fail_errno("cannot close ORDAX block device after health check");
    }

    if ((info.state & EXT4_ERROR_FS) != 0) {
        fprintf(stderr,
                "ordax-grow-ext4: ext4 superblock is marked with filesystem errors (state=0x%04x)\n",
                info.state);
        printf("ORDAX_EXT4_HEALTH=ERRORS state=0x%04x\n", info.state);
        return 3;
    }

    if ((info.state & EXT4_VALID_FS) == 0) {
        printf("ORDAX_EXT4_HEALTH=UNCLEAN state=0x%04x journal_recovery=allowed\n", info.state);
        return 0;
    }

    printf("ORDAX_EXT4_HEALTH=PASS state=0x%04x\n", info.state);
    return 0;
}


static int rollback_state_image(int image_fd, int data_fd, off_t previous_size) {
    if (ftruncate(image_fd, previous_size) != 0) return -1;
    if (fsync(image_fd) != 0) return -1;
    if (syncfs(data_fd) != 0) return -1;
    return 0;
}

static int sync_state_image_growth(int image_fd, int data_fd, off_t previous_size) {
    if (fsync(image_fd) == 0 && syncfs(data_fd) == 0) return 0;
    int sync_error = errno;
    if (rollback_state_image(image_fd, data_fd, previous_size) != 0) return -1;
    errno = sync_error;
    return -1;
}

static int is_loop_device_path(const char *path) {
    const char prefix[] = "/dev/loop";
    if (strncmp(path, prefix, sizeof(prefix)-1) != 0) return 0;
    const char *digits = path + sizeof(prefix)-1;
    if (*digits == '\0') return 0;
    for (const char *p=digits; *p; p++) if (*p<'0'||*p>'9') return 0;
    return 1;
}

static int zero_fill_state_range(int fd, uint64_t offset, uint64_t length) {
    const size_t chunk_size = 1024U * 1024U;
    unsigned char *zeros = calloc(1, chunk_size);
    if (zeros == NULL) return -1;
    while (length != 0) {
        size_t wanted = length < chunk_size ? (size_t)length : chunk_size;
        ssize_t written = pwrite(fd, zeros, wanted, (off_t)offset);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) {
            if (written == 0) errno = EIO;
            free(zeros);
            return -1;
        }
        offset += (uint64_t)written;
        length -= (uint64_t)written;
    }
    free(zeros);
    return 0;
}

static void grow_state_image(const char *state_image, const char *data_mount,
                             const char *loop_device, const char *state_mount) {
    if (strcmp(data_mount,"/ordax-data") != 0 ||
        strcmp(state_image,"/ordax-data/.ordax/state/persistent-state.img") != 0 ||
        strcmp(state_mount,"/state") != 0 || !is_loop_device_path(loop_device))
        fail("portable state growth accepts only canonical fixed paths");

    int data_fd=open(data_mount,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
    if(data_fd<0) fail_errno("cannot open verified ORDAX-DATA mount");
    struct statfs data_fs;
    if(fstatfs(data_fd,&data_fs)!=0){close(data_fd);fail_errno("cannot inspect ORDAX-DATA filesystem");}
    if((unsigned long)data_fs.f_type!=EXFAT_SUPER_MAGIC){close(data_fd);fail("portable state backing store is not exFAT");}

    struct ordax_open_how how={.flags=O_RDWR|O_CLOEXEC|O_NOFOLLOW,
        .resolve=RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS};
    int image_fd=(int)syscall(SYS_openat2,data_fd,
        ".ordax/state/persistent-state.img",&how,sizeof(how));
    if(image_fd<0){close(data_fd);fail_errno("cannot safely open fixed persistent-state image");}
    struct stat image_stat;
    if(fstat(image_fd,&image_stat)!=0){close(image_fd);close(data_fd);fail_errno("cannot inspect persistent-state image");}
    if(!S_ISREG(image_stat.st_mode)||image_stat.st_nlink!=1||
       image_stat.st_size<(off_t)STATE_IMAGE_MIN_BYTES||
       ((uint64_t)image_stat.st_size%STATE_IMAGE_SECTOR_BYTES)!=0){
        close(image_fd);close(data_fd);fail("persistent-state image must be regular, single-link, minimum-sized and sector-aligned");
    }
    struct ext4_disk_info image_info=read_ext4_disk_info(image_fd);
    if(image_info.state&EXT4_ERROR_FS){close(image_fd);close(data_fd);fail("persistent-state ext4 has filesystem error flags");}

    struct stat loop_stat=require_block_device(loop_device);
    int loop_fd=open(loop_device,O_RDWR|O_CLOEXEC|O_NOFOLLOW);
    if(loop_fd<0){close(image_fd);close(data_fd);fail_errno("cannot open persistent-state loop device");}
    struct ordax_loop_info64 binding;memset(&binding,0,sizeof(binding));
    if(ioctl(loop_fd,LOOP_GET_STATUS64,&binding)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot inspect loop backing identity");}
    if(binding.lo_device!=(uint64_t)image_stat.st_dev||binding.lo_inode!=(uint64_t)image_stat.st_ino||
       binding.lo_offset!=0||binding.lo_sizelimit!=0||(binding.lo_flags&LO_FLAGS_READ_ONLY)){
        close(loop_fd);close(image_fd);close(data_fd);fail("loop is not the exact writable persistent-state image");
    }
    struct stat mount_stat;
    if(lstat(state_mount,&mount_stat)!=0||!S_ISDIR(mount_stat.st_mode)||S_ISLNK(mount_stat.st_mode)||
       mount_stat.st_dev!=loop_stat.st_rdev){
        close(loop_fd);close(image_fd);close(data_fd);fail("state mountpoint does not belong to verified loop device");
    }
    struct statfs mounted_fs;
    if(statfs(state_mount,&mounted_fs)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot inspect state mount");}
    if((unsigned long)mounted_fs.f_type!=(unsigned long)EXT4_SUPER_MAGIC){
        close(loop_fd);close(image_fd);close(data_fd);fail("persistent-state mount is not ext4");
    }
    struct statvfs mounted_flags;
    if(statvfs(state_mount,&mounted_flags)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot inspect state mount flags");}
    if(mounted_flags.f_flag&ST_RDONLY){close(loop_fd);close(image_fd);close(data_fd);fail("persistent-state ext4 mount is read-only");}

    struct statvfs space;
    if(fstatvfs(data_fd,&space)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot inspect ORDAX-DATA free space");}
    uint64_t unit=(uint64_t)space.f_frsize;
    if(!unit||(uint64_t)space.f_bavail>UINT64_MAX/unit){
        close(loop_fd);close(image_fd);close(data_fd);fail("ORDAX-DATA free-space values invalid or overflowed");
    }
    uint64_t available=(uint64_t)space.f_bavail*unit;
    uint64_t previous=(uint64_t)image_stat.st_size,growth=0;
    if(available>STATE_GROW_RESERVE_BYTES){
        uint64_t headroom=available-STATE_GROW_RESERVE_BYTES;
        growth=headroom<STATE_GROW_MAX_BYTES?headroom:STATE_GROW_MAX_BYTES;
        growth-=growth%unit;growth-=growth%STATE_IMAGE_SECTOR_BYTES;
        if(growth<STATE_GROW_MIN_BYTES)growth=0;
    }
    if(growth){
        if(previous>(uint64_t)INT64_MAX-growth){close(loop_fd);close(image_fd);close(data_fd);fail("growth exceeds signed off_t");}
        uint64_t new_size=previous+growth;
        int rc=posix_fallocate(image_fd,(off_t)previous,(off_t)growth);
        if(rc==EOPNOTSUPP||rc==ENOSYS||rc==EINVAL){
            /* exFAT may not implement fallocate: materialize every new byte. */
            if(ftruncate(image_fd,(off_t)new_size)!=0){
                int saved=errno;
                if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){
                    close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back unsupported preallocation");
                }
                close(loop_fd);close(image_fd);close(data_fd);errno=saved;
                fail_errno("cannot extend state image for explicit zero allocation");
            }
            if(zero_fill_state_range(image_fd,previous,growth)!=0){
                int saved=errno;
                if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){
                    close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back partial zero allocation");
                }
                close(loop_fd);close(image_fd);close(data_fd);errno=saved;
                fail_errno("cannot materialize state-image growth on exFAT");
            }
        }else if(rc){
            struct stat partial;
            if(fstat(image_fd,&partial)==0&&partial.st_size>(off_t)previous&&
               rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){
                close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back partial state-image allocation");
            }
            close(loop_fd);close(image_fd);close(data_fd);errno=rc;fail_errno("cannot preallocate state image growth");
        }
        if(fstat(image_fd,&image_stat)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot inspect allocated state image");}
        if((uint64_t)image_stat.st_size!=new_size){
            if(image_stat.st_size>(off_t)previous&&rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){
                close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back unexpected state-image allocation size");
            }
            close(loop_fd);close(image_fd);close(data_fd);fail("preallocation produced unexpected state-image length");
        }
        struct statvfs after_allocation;
        if(fstatvfs(data_fd,&after_allocation)!=0){
            if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back state image after free-space inspection failure");}
            close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot verify ORDAX-DATA reserve after allocation");
        }
        uint64_t after_unit=(uint64_t)after_allocation.f_frsize;
        if(!after_unit||(uint64_t)after_allocation.f_bavail>UINT64_MAX/after_unit){
            if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back state image after invalid free-space result");}
            close(loop_fd);close(image_fd);close(data_fd);fail("ORDAX-DATA post-allocation free-space values invalid");
        }
        uint64_t free_after=(uint64_t)after_allocation.f_bavail*after_unit;
        if(free_after<STATE_GROW_RESERVE_BYTES){
            if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back state image after reserve violation");}
            close(loop_fd);close(image_fd);close(data_fd);fail("bounded allocation would consume reserve; image size rolled back");
        }
        if(ftruncate(image_fd,(off_t)new_size)!=0){
            int saved=errno;
            if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back failed state-image extension");}
            close(loop_fd);close(image_fd);close(data_fd);errno=saved;fail_errno("cannot extend state image without replacement");
        }
        if(sync_state_image_growth(image_fd,data_fd,(off_t)previous)!=0){
            close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot sync state image growth; rollback attempted");
        }
        if(fstat(image_fd,&image_stat)!=0||(uint64_t)image_stat.st_size!=new_size){
            int saved=errno;
            if(rollback_state_image(image_fd,data_fd,(off_t)previous)!=0){
                close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot roll back state image after size verification failure");
            }
            close(loop_fd);close(image_fd);close(data_fd);errno=saved;fail("state image size mismatch after growth; rolled back");
        }
    }
    if(ioctl(loop_fd,LOOP_SET_CAPACITY,0)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot refresh loop capacity");}
    uint64_t capacity=0;
    if(ioctl(loop_fd,BLKGETSIZE64,&capacity)!=0){close(loop_fd);close(image_fd);close(data_fd);fail_errno("cannot read refreshed loop capacity");}
    if((uint64_t)capacity!=(uint64_t)image_stat.st_size){
        close(loop_fd);close(image_fd);close(data_fd);fail("loop capacity differs from exact image length");
    }
    uint64_t final_size=(uint64_t)image_stat.st_size;
    if(close(loop_fd)!=0||close(image_fd)!=0||syncfs(data_fd)!=0){close(data_fd);fail_errno("cannot close or sync state growth descriptors");}
    if(close(data_fd)!=0)fail_errno("cannot close ORDAX-DATA descriptor");
    printf("ORDAX_STATE_IMAGE_GROWTH=%s previous_bytes=%" PRIu64 " final_bytes=%" PRIu64
           " grew_bytes=%" PRIu64 " available_bytes=%" PRIu64 " reserve_bytes=%" PRIu64 "\n",
           growth?"PASS":"NOT_NEEDED",previous,final_size,growth,available,(uint64_t)STATE_GROW_RESERVE_BYTES);
    if(fflush(stdout)!=0)fail_errno("cannot flush state-image growth receipt");
    execl("/sbin/ordax-grow-ext4","ordax-grow-ext4",loop_device,state_mount,(char *)NULL);
    fail_errno("cannot execute canonical online ext4 growth helper");
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "--check") == 0) {
        return check_ext4_device(argv[2]);
    }
    if (argc == 6 && strcmp(argv[1], "--grow-state-image") == 0) {
        grow_state_image(argv[2], argv[3], argv[4], argv[5]);
        return 0;
    }
    if (argc != 3) {
        fprintf(stderr,
                "usage: ordax-grow-ext4 --check BLOCK_DEVICE | BLOCK_DEVICE MOUNTPOINT\n");
        return 2;
    }

    const char *device = argv[1];
    const char *mountpoint = argv[2];
    struct stat device_stat = require_block_device(device);
    struct stat mount_stat = require_mountpoint_directory(mountpoint);
    if (mount_stat.st_dev != device_stat.st_rdev) {
        fail("mountpoint does not belong to the supplied block device");
    }

    struct statvfs mount_flags;
    if (statvfs(mountpoint, &mount_flags) != 0) {
        fail_errno("cannot inspect ORDAX mount flags");
    }
    if ((mount_flags.f_flag & ST_RDONLY) != 0) {
        fail("mounted filesystem is read-only");
    }

    struct statfs mounted;
    if (statfs(mountpoint, &mounted) != 0) {
        fail_errno("cannot inspect mounted filesystem");
    }
    if ((unsigned long)mounted.f_type != (unsigned long)EXT4_SUPER_MAGIC) {
        fail("mounted filesystem is not ext4");
    }

    int device_fd = open(device, O_RDONLY | O_CLOEXEC);
    if (device_fd < 0) {
        fail_errno("cannot open ORDAX block device");
    }

    struct ext4_disk_info before = read_ext4_disk_info(device_fd);
    if ((uint64_t)mounted.f_bsize != before.block_size) {
        close(device_fd);
        fail("mounted ext4 block size disagrees with its primary superblock");
    }

    uint64_t device_bytes = 0;
    if (ioctl(device_fd, BLKGETSIZE64, &device_bytes) != 0) {
        int saved = errno;
        close(device_fd);
        errno = saved;
        fail_errno("cannot read ORDAX block-device size");
    }

    uint64_t target_blocks = device_bytes / before.block_size;
    uint64_t current_blocks = before.blocks_count;
    if (target_blocks == 0) {
        close(device_fd);
        fail("computed target filesystem size is zero");
    }
    if (target_blocks <= current_blocks) {
        if (close(device_fd) != 0) {
            fail_errno("cannot close ORDAX block device");
        }
        printf("ORDAX_EXT4_GROWTH=NOT_NEEDED current_blocks=%" PRIu64 " target_blocks=%" PRIu64 " block_size=%" PRIu64 " device_bytes=%" PRIu64 "\n",
               current_blocks, target_blocks, before.block_size, device_bytes);
        return 0;
    }

    int mount_fd = open(mountpoint, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (mount_fd < 0) {
        close(device_fd);
        fail_errno("cannot open ORDAX mountpoint");
    }
    if (ioctl(mount_fd, EXT4_IOC_RESIZE_FS, &target_blocks) != 0) {
        int saved = errno;
        close(mount_fd);
        close(device_fd);
        errno = saved;
        fail_errno("kernel rejected online ext4 resize");
    }
    if (syncfs(mount_fd) != 0) {
        int saved = errno;
        close(mount_fd);
        close(device_fd);
        errno = saved;
        fail_errno("cannot persist resized ext4 metadata");
    }
    if (close(mount_fd) != 0) {
        int saved = errno;
        close(device_fd);
        errno = saved;
        fail_errno("cannot close ORDAX mountpoint");
    }

    struct ext4_disk_info after = read_ext4_disk_info(device_fd);
    if (close(device_fd) != 0) {
        fail_errno("cannot close ORDAX block device");
    }
    if (after.block_size != before.block_size ||
        after.blocks_per_group != before.blocks_per_group ||
        after.first_data_block != before.first_data_block) {
        fail("ext4 geometry changed unexpectedly during online resize");
    }

    uint64_t final_blocks = after.blocks_count;
    if (final_blocks <= current_blocks || final_blocks > target_blocks) {
        fail("online ext4 resize returned success without a valid filesystem growth");
    }

    uint64_t unused_tail_blocks = target_blocks - final_blocks;
    if (unused_tail_blocks != 0) {
        /*
         * ext4_resize_fs intentionally drops an undersized final block group
         * when that group cannot hold its required metadata. Accept only that
         * documented shape: less than one group remains and the filesystem
         * ends exactly on the preceding group boundary.
         */
        if (unused_tail_blocks >= before.blocks_per_group ||
            final_blocks < before.first_data_block ||
            ((final_blocks - before.first_data_block) % before.blocks_per_group) != 0) {
            fail("online ext4 resize left an unexplained unused device tail");
        }
    }

    printf("ORDAX_EXT4_GROWTH=PASS previous_blocks=%" PRIu64 " final_blocks=%" PRIu64 " target_blocks=%" PRIu64 " unused_tail_blocks=%" PRIu64 " block_size=%" PRIu64 " device_bytes=%" PRIu64 "\n",
           current_blocks, final_blocks, target_blocks, unused_tail_blocks, before.block_size, device_bytes);
    return 0;
}

[executed on device: DESKTOP-4UFL03B (7d273a8b-fe66-4d07-b71a-a84b201fe555)]