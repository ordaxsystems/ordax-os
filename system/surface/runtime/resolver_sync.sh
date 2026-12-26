#!/bin/sh
# One DNS owner for both Native Surface startup and live Wi-Fi DHCP changes.
# Source is trusted host resolver; destination is the existing runtime chroot.
set -eu

runtime_root=${1:-}
log_path=${2:-}
host_resolver=${3:-/etc/resolv.conf}

case "$runtime_root" in /*) ;; *) exit 2 ;; esac
case "$host_resolver" in /*) ;; *) exit 2 ;; esac
[ -n "$log_path" ] || exit 2
[ -r "$host_resolver" ] || {
    printf 'ordax-resolver: host DNS unavailable\n' >>"$log_path"
    exit 1
}
[ -d "$runtime_root/etc" ] || {
    printf 'ordax-resolver: runtime /etc unavailable\n' >>"$log_path"
    exit 1
}

# Owner custom DNS wins over DHCP sync: a destination resolv.conf carrying
# the owner marker (owner_network_extras.DNS_MARKER) is never overwritten;
# restoring DHCP from the owner surface removes the marker and re-enables
# this sync. Exit 0: keeping custom DNS is success, not a sync failure.
if [ -f "$runtime_root/etc/resolv.conf" ] && grep -qxF \
    '# Managed by OrdaX owner DNS (custom). Restore DHCP to undo.' \
    "$runtime_root/etc/resolv.conf" 2>/dev/null; then
    printf 'ordax-resolver: owner custom DNS present, DHCP sync skipped\n' >>"$log_path"
    exit 0
fi

temporary=$(mktemp "$runtime_root/etc/.resolv.conf.ordax.XXXXXX") || exit 1
trap 'rm -f "$temporary"' EXIT HUP INT TERM

# Copy the host resolver through a nameserver filter instead of verbatim.
# A resolv.conf copied from the build host may point to 127.0.0.53
# (systemd-resolved), which is NOT running inside the Native chroot: a
# stub entry is dead weight there even when a real server follows it, so
# loopback and unspecified nameservers are dropped line by line. The old
# character-class check also waved through tokens that are not IP
# addresses at all ("deadbeef", "999.999.999.999") and let them replace
# the last known-good guest DNS; only a structurally valid IPv4/IPv6
# address survives now. Non-nameserver lines (search/domain/options)
# pass through unchanged. If no routable nameserver remains, fail and
# keep the last known-good guest DNS untouched.
if ! awk '
    function valid_ipv4(addr,    n, parts, i) {
        n = split(addr, parts, ".")
        if (n != 4) return 0
        for (i = 1; i <= 4; i++) {
            if (parts[i] !~ /^[0-9]+$/ || length(parts[i]) > 3) return 0
            if (parts[i] + 0 > 255) return 0
        }
        return 1
    }
    function hexval(text,    i, c, value) {
        value = 0
        for (i = 1; i <= length(text); i++) {
            c = index("0123456789abcdef", tolower(substr(text, i, 1)))
            if (c == 0) return -1
            value = value * 16 + c - 1
        }
        return value
    }
    function parse_side(text, out, dotted_ok,    n, parts, i, count, p) {
        # Parses one colon-separated side of an IPv6 address into
        # out[1..count] (numeric groups); a dotted-quad element yields
        # two groups and is only allowed as the final element of the
        # whole address (dotted_ok). Returns count, or -1 when invalid.
        count = 0
        if (text == "") return 0
        n = split(text, parts, ":")
        for (i = 1; i <= n; i++) {
            if (parts[i] ~ /\./) {
                if (!dotted_ok || i != n || !valid_ipv4(parts[i])) return -1
                split(parts[i], p, ".")
                out[++count] = p[1] * 256 + p[2]
                out[++count] = p[3] * 256 + p[4]
            } else {
                if (parts[i] !~ /^[0-9A-Fa-f]{1,4}$/) return -1
                out[++count] = hexval(parts[i])
            }
        }
        return count
    }
    function expand6(addr, out,    at, left, right, L, R, lh, rt, i) {
        # Fills out[1..8] with the numeric groups of a structurally
        # valid IPv6 address and returns 1; returns 0 when not valid.
        if (addr ~ /%/ || addr !~ /^[0-9A-Fa-f:.]+$/) return 0
        at = index(addr, "::")
        if (at > 0) {
            if (index(substr(addr, at + 2), "::") > 0) return 0
            left = substr(addr, 1, at - 1)
            right = substr(addr, at + 2)
            lh = parse_side(left, L, 0)
            rt = parse_side(right, R, 1)
            if (lh < 0 || rt < 0 || lh + rt > 7) return 0
            for (i = 1; i <= lh; i++) out[i] = L[i]
            for (i = lh + 1; i <= 8 - rt; i++) out[i] = 0
            for (i = 1; i <= rt; i++) out[8 - rt + i] = R[i]
            return 1
        }
        lh = parse_side(addr, L, 1)
        if (lh != 8) return 0
        for (i = 1; i <= 8; i++) out[i] = L[i]
        return 1
    }
    function routable(addr,    parts, g, i, nonzero) {
        if (index(addr, ":") > 0) {
            if (!expand6(addr, g)) return 0
            nonzero = 0
            for (i = 1; i <= 8; i++) if (g[i] != 0) nonzero++
            if (nonzero == 0) return 0
            if (nonzero == 1 && g[8] == 1) return 0
            return 1
        }
        if (!valid_ipv4(addr)) return 0
        if (addr == "0.0.0.0") return 0
        split(addr, parts, ".")
        if (parts[1] + 0 == 127) return 0
        return 1
    }
    $1 == "nameserver" {
        if (NF == 2 && routable($2)) {
            print
            found = 1
        }
        next
    }
    { print }
    END { exit !found }
' "$host_resolver" >"$temporary"; then
    printf 'ordax-resolver: no routable nameserver in host DNS\n' >>"$log_path"
    exit 1
fi
resolver_size=$(wc -c <"$temporary" | tr -d ' ')
case "$resolver_size" in ''|*[!0-9]*) resolver_size=0 ;; esac
if [ "$resolver_size" -eq 0 ] || [ "$resolver_size" -gt 16384 ]; then
    printf 'ordax-resolver: resolver size invalid\n' >>"$log_path"
    exit 1
fi

# Called on every healthy network cycle: an unchanged resolver is not news.
cmp -s "$temporary" "$runtime_root/etc/resolv.conf" && exit 0
chmod 644 "$temporary"
mv -f "$temporary" "$runtime_root/etc/resolv.conf"
trap - EXIT HUP INT TERM
printf 'ordax-resolver: synchronized guest DNS with current host DHCP\n' >>"$log_path"
