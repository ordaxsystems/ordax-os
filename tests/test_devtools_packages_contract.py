#!/usr/bin/env python3
"""Owner devtools packages: only symbols verified in pinned sources.

Buildroot 2026.08 (sha256 in bootstrap/independent-base/source.json) and
Linux 6.6.158 (sha256 in bootstrap/kernel/source.json) were downloaded
and checked package/<name>/Config.in + <name>.mk / kernel Kconfig;
resolved Buildroot .config kept every symbol below. Absent/conflicting
tools (dropbear, libvirt/virsh, micro, target gcc) must stay documented
as unavailable instead of entering the defconfig by guesswork.

Lean profile (owner decision 2026-12-14): only the small tools below
ship in the boot-critical runtime. podman/crun, QEMU and the container
networking tools moved to the full profile as a future layer.
"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEFCONFIG = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
FRAGMENT = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text()
SOURCE = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
BUILD = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
DOC = (ROOT / "docs/OWNER-DIRECT-SYSTEM.md").read_text()

DEVTOOLS_SYMBOLS = """BR2_PACKAGE_BUSYBOX_SHOW_OTHERS BR2_PACKAGE_OPENSSH BR2_PACKAGE_OPENSSH_CLIENT BR2_PACKAGE_OPENSSH_SERVER BR2_PACKAGE_OPENSSH_KEY_UTILS BR2_PACKAGE_RSYNC BR2_PACKAGE_NANO BR2_PACKAGE_VIM BR2_PACKAGE_TMUX BR2_PACKAGE_LIBCURL_CURL BR2_PACKAGE_WGET BR2_PACKAGE_MAKE""".split()

# One container stack only (slim 2026-12-12): the duplicate Go stacks
# must stay out of the base image; usr/bin/docker is a podman alias.
REMOVED_SYMBOLS = """BR2_PACKAGE_DOCKER_ENGINE BR2_PACKAGE_DOCKER_CLI
BR2_PACKAGE_NERDCTL BR2_PACKAGE_CONTAINERD BR2_PACKAGE_RUNC
BR2_PACKAGE_IPTABLES BR2_PACKAGE_IPTABLES_NFTABLES""".split()

DEVTOOLS_PATHS = """usr/bin/ssh usr/sbin/sshd usr/bin/ssh-keygen usr/bin/rsync usr/bin/nano usr/bin/vim usr/bin/tmux usr/bin/curl usr/bin/wget usr/bin/make""".split()

KERNEL_SYMBOLS = """CONFIG_MULTIUSER CONFIG_NAMESPACES CONFIG_UTS_NS
CONFIG_IPC_NS CONFIG_USER_NS CONFIG_PID_NS CONFIG_NET_NS CONFIG_TIME_NS
CONFIG_SYSVIPC CONFIG_POSIX_MQUEUE CONFIG_CGROUPS CONFIG_MEMCG
CONFIG_BLK_CGROUP CONFIG_CGROUP_SCHED CONFIG_FAIR_GROUP_SCHED
CONFIG_CFS_BANDWIDTH CONFIG_CGROUP_PIDS CONFIG_CGROUP_FREEZER
CONFIG_CGROUP_DEVICE CONFIG_CGROUP_CPUACCT CONFIG_CPUSETS
CONFIG_CGROUP_BPF CONFIG_CGROUP_NET_PRIO CONFIG_CGROUP_NET_CLASSID
CONFIG_BPF CONFIG_BPF_SYSCALL CONFIG_BPF_JIT CONFIG_SECCOMP
CONFIG_SECCOMP_FILTER CONFIG_NETFILTER CONFIG_NETFILTER_ADVANCED
CONFIG_NF_CONNTRACK CONFIG_NF_NAT CONFIG_NETFILTER_XTABLES
CONFIG_IP_NF_IPTABLES CONFIG_IP_NF_FILTER CONFIG_IP_NF_NAT
CONFIG_IP_NF_MANGLE CONFIG_IP6_NF_IPTABLES CONFIG_IP6_NF_FILTER
CONFIG_IP6_NF_NAT CONFIG_IP6_NF_MANGLE CONFIG_IP6_NF_TARGET_MASQUERADE
CONFIG_NF_TABLES CONFIG_NF_TABLES_INET CONFIG_NFT_COMPAT CONFIG_NFT_CT
CONFIG_NFT_NAT CONFIG_NFT_MASQ CONFIG_NFT_REDIR CONFIG_NFT_FIB
CONFIG_NFT_FIB_IPV4 CONFIG_NFT_FIB_IPV6 CONFIG_NFT_FIB_INET
CONFIG_NFT_REJECT CONFIG_NFT_REJECT_INET
CONFIG_NETFILTER_XT_MATCH_ADDRTYPE CONFIG_NETFILTER_XT_MATCH_CONNTRACK
CONFIG_BRIDGE CONFIG_BRIDGE_NETFILTER CONFIG_VETH CONFIG_MACVLAN
CONFIG_IPVLAN CONFIG_VXLAN CONFIG_TUN CONFIG_IP_ADVANCED_ROUTER
CONFIG_IP_MULTIPLE_TABLES CONFIG_IPV6_MULTIPLE_TABLES CONFIG_FUSE_FS
CONFIG_KEYS CONFIG_CHECKPOINT_RESTORE CONFIG_FHANDLE
CONFIG_TMPFS_POSIX_ACL CONFIG_TMPFS_XATTR CONFIG_VIRTUALIZATION
CONFIG_KVM CONFIG_KVM_INTEL CONFIG_KVM_AMD CONFIG_VHOST
CONFIG_VHOST_NET CONFIG_OVERLAY_FS""".split()


class DevtoolsPackagesContract(unittest.TestCase):
    def test_defconfig_symbols_exact_lines(self):
        for symbol in DEVTOOLS_SYMBOLS:
            self.assertIn(symbol + "=y\n", DEFCONFIG, symbol)
        # Full nano, not the size-optimized tiny default.
        self.assertIn("# BR2_PACKAGE_NANO_TINY is not set\n", DEFCONFIG)

    def test_resolved_config_gate_covers_every_symbol(self):
        # build.py re-checks the resolved .config: a symbol dropped by
        # unmet depends must fail the build, not ship a missing tool.
        for symbol in DEVTOOLS_SYMBOLS:
            self.assertIn(f'"{symbol}=y"', BUILD, symbol)

    def test_required_runtime_paths_guaranteed_binaries(self):
        required = SOURCE["required_runtime_paths"]
        for path in DEVTOOLS_PATHS:
            self.assertIn(path, required, path)
            self.assertIn(f'"{path}"', BUILD, path)
        self.assertEqual(len(required), len(set(required)))

    def test_no_container_stack_in_lean_runtime(self):
        # Lean profile (2026-12-14): NO container/VM stack ships in the
        # boot-critical runtime -- neither the duplicate Go stacks nor
        # podman/crun/QEMU. They are preserved in the full profile
        # (ordax_surface_full_defconfig.txt) as a future layer; the
        # kernel support (namespaces/cgroups/KVM) stays in the kernel
        # fragment, ready for that layer.
        for symbol in REMOVED_SYMBOLS:
            self.assertNotIn(symbol + "=y", DEFCONFIG, symbol)
            self.assertNotIn(f'"{symbol}=y"', BUILD, symbol)
        for symbol in ("BR2_PACKAGE_PODMAN", "BR2_PACKAGE_CRUN",
                       "BR2_PACKAGE_QEMU", "BR2_PACKAGE_IPROUTE2",
                       "BR2_PACKAGE_NFTABLES", "BR2_PACKAGE_FUSE_OVERLAYFS"):
            self.assertNotIn(symbol + "=y\n", DEFCONFIG, symbol)
            self.assertNotIn(f'"{symbol}=y"', BUILD, symbol)
        for path in ("usr/bin/dockerd", "usr/bin/nerdctl",
                     "usr/bin/containerd", "usr/bin/runc",
                     "usr/bin/podman", "usr/bin/docker", "usr/bin/crun",
                     "usr/bin/qemu-system-x86_64", "usr/bin/qemu-img"):
            self.assertNotIn(path, SOURCE["required_runtime_paths"], path)
        # The lean trim is fail-closed: the giants are forbidden paths.
        self.assertIn("usr/bin/podman", SOURCE["forbidden_runtime_paths"])
        self.assertIn("usr/bin/qemu-system-x86_64", SOURCE["forbidden_runtime_paths"])
        # No docker->podman compat alias exists without podman.
        self.assertNotIn('"usr/bin/docker": "usr/bin/podman"', BUILD)
        self.assertNotIn('"usr/bin/docker": "podman"', BUILD)
        self.assertIn("camada posterior", DOC)

    def test_absent_or_conflicting_tools_not_selected(self):
        for symbol in ("BR2_PACKAGE_DROPBEAR", "BR2_PACKAGE_LIBVIRT",
                       "BR2_PACKAGE_MICRO", "BR2_PACKAGE_GCC_TARGET"):
            self.assertNotIn(symbol + "=y", DEFCONFIG, symbol)
        for path in ("usr/bin/dropbear", "usr/bin/virsh", "usr/bin/micro",
                      "usr/bin/gcc"):
            self.assertNotIn(path, SOURCE["required_runtime_paths"], path)
        # Honest unavailable documentation, with the verified reasons.
        for marker in ("dropbear", "libvirt/virsh", "micro", "gcc no target",
                       "BR2_PACKAGE_CGROUPFS_MOUNT", "usr/bin/ssh"):
            self.assertIn(marker, DOC, marker)

    def test_kernel_fragment_container_kvm_symbols(self):
        for symbol in KERNEL_SYMBOLS:
            self.assertIn(symbol + "=y\n", FRAGMENT, symbol)


if __name__ == "__main__":
    unittest.main()
