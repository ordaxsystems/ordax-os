#!/usr/bin/env python3
"""Regressions for the owner-development physical network/maintenance path."""

from __future__ import annotations

from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "bootstrap/dev-base/ordax-network"
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"


class DevelopmentNetworkContractTest(unittest.TestCase):
    def test_shell_scripts_are_syntactically_valid(self) -> None:
        for script in (NETWORK, DEV_INIT):
            subprocess.run(["/bin/sh", "-n", str(script)], check=True)

    def test_first_run_saves_wifi_credentials_atomically_in_persistent_state(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn("STATE_DIR=/state/network", text)
        self.assertIn("CANDIDATE_CONF=$STATE_DIR/wpa.conf.candidate.$$", text)
        self.assertIn("WPA_CONF=$STATE_DIR/wpa.conf", text)
        self.assertIn('chmod 700 "$STATE_DIR"', text)
        self.assertIn('umask 077', text)
        self.assertIn('mv -f "$CANDIDATE_CONF" "$WPA_CONF"', text)
        self.assertIn('/bin/busybox sync', text)
        self.assertNotIn('CANDIDATE_CONF=/run/ordax-wpa-candidate.conf', text)
        self.assertLess(
            text.index('mv -f "$CANDIDATE_CONF" "$WPA_CONF"'),
            text.index('        finish_network "$wifi"', text.index('mv -f "$CANDIDATE_CONF" "$WPA_CONF"')),
        )

    def test_module_loads_are_bounded_and_timeout_is_named(self) -> None:
        # load_network_modules runs synchronously in the boot path:
        # ordax-dev-init and the recovery entrypoint both wait on this
        # script's --init-hardware call, so an unbounded modprobe whose
        # probe wedges would hang the boot forever with no diagnosis.
        # Every load must go through the bounded helper (the bb-timeout
        # pattern ordax-dev-init uses for its own modules), and a
        # timeout must be named as a timeout, not lumped in with a
        # missing module/firmware.
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn(
            "MODULE_LOAD_TIMEOUT=${ORDAX_MODULE_LOAD_TIMEOUT_SECONDS:-10}",
            text,
        )
        self.assertIn(
            'MODULE_LOAD_TIMEOUT=$(normalize_timeout "$MODULE_LOAD_TIMEOUT" 10 3)',
            text,
        )
        self.assertIn("MODPROBE_BIN=${ORDAX_MODPROBE:-modprobe}", text)
        helper = text.index("\nload_module_bounded() {")
        loader = text.index("\nload_network_modules() {")
        self.assertLess(helper, loader)
        self.assertIn('bb timeout -k 1 "$MODULE_LOAD_TIMEOUT"', text)
        self.assertIn('"$MODPROBE_BIN" "$bounded_module"', text)
        self.assertIn(
            "modprobe de $bounded_module nao terminou em "
            "${MODULE_LOAD_TIMEOUT}s (timeout); seguindo sem o modulo",
            text,
        )
        body = text.split("\nload_network_modules() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('load_module_bounded "$modalias" "driver para $modalias"', body)
        self.assertIn('load_module_bounded "$module"', body)
        self.assertNotIn('modprobe "$modalias"', body)
        self.assertNotIn('modprobe "$module"', body)

    def test_network_status_writer_is_defined_before_startup_use(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        writer = text.index("\nwrite_network_status() {")
        status = text.index("\nwrite_network_status no-ip startup || true")
        hardware_exit = text.index('[ "$hardware_only" -eq 1 ] && exit 0')
        self.assertLess(writer, status)
        self.assertLess(hardware_exit, status)
        self.assertEqual(text.count("\nwrite_network_status() {"), 1)

    def test_wired_dhcp_skips_kernel_tunnel_interfaces(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('net_type=$(cat "$netpath/type" 2>/dev/null || true)', text)
        self.assertIn('[ "$net_type" = 1 ] || continue', text)
        self.assertIn('echo "ordax-network: tentando DHCP em $iface"', text)
        self.assertIn("DHCP_SCRIPT=/ordax/bootstrap/network/udhcpc.script", text)
        self.assertIn('-i "$iface" -s "$DHCP_SCRIPT"', text)
        self.assertIn('ip -4 -o addr show dev "$iface" scope global', text)
        self.assertLess(
            text.index('[ "$net_type" = 1 ] || continue'),
            text.index('echo "ordax-network: tentando DHCP em $iface"'),
        )

    def test_wired_dhcp_raises_link_before_reading_carrier(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        wired = text.split("# Only Ethernet-like non-wireless interfaces", 1)[1].split("\n"+'wifi=""', 1)[0]
        type_gate = wired.index('[ "$net_type" = 1 ] || continue')
        link_up = wired.index('ip link set "$iface" up >/dev/null 2>&1 || continue')
        carrier = wired.index('wait_for_carrier "$netpath" || continue')
        dhcp = wired.index('if try_dhcp "$iface"; then')
        self.assertLess(type_gate, link_up)
        self.assertLess(link_up, carrier)
        self.assertLess(carrier, dhcp)
        self.assertIn('[ -d "$netpath/wireless" ] && continue', wired)

    def test_wifi_waits_for_completed_wpa_handshake_before_dhcp(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('wpa_state_completed()', text)
        self.assertIn('wait_for_wifi_authentication()', text)
        self.assertIn('wpa_cli -p "$WPA_CTRL_DIR" -i "$wifi" status', text)
        self.assertIn("grep -q '^wpa_state=COMPLETED$'", text)
        self.assertIn('if ! wait_for_wifi_authentication; then', text)
        wait = text.index('if ! wait_for_wifi_authentication; then')
        dhcp = text.index('if try_dhcp "$wifi"; then', text.index('connect_wifi_conf()'))
        self.assertLess(wait, dhcp)
        self.assertNotIn("grep -q '^Connected to '", text)
        self.assertNotIn('sleep 2\n    try_dhcp "$wifi"', text)

    def test_wifi_supplicant_lifecycle_is_single_owner_and_fail_closed(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('WPA_CTRL_DIR=/run/ordax-wpa-supplicant', text)
        self.assertIn('WPA_PID_FILE=/run/ordax-wpa-supplicant.pid', text)
        self.assertIn('stop_wifi_client()', text)
        self.assertIn('-P"$WPA_PID_FILE" -O"$WPA_CTRL_DIR"', text)
        self.assertIn('wpa_cli -p "$WPA_CTRL_DIR" -i "$wifi" terminate', text)
        self.assertIn("wifi_connect_result=owner-unavailable", text)
        self.assertNotIn("killall wpa_supplicant", text)
        self.assertNotIn('kill -9 "$pid"', text)
        self.assertIn('iw dev "$wifi" disconnect', text)
        connect = text.index('connect_wifi_conf()')
        stop_before_start = text.index('stop_wifi_client', connect)
        start = text.index('wpa_supplicant -B', connect)
        self.assertLess(stop_before_start, start)
        auth_failure = text.index('wifi_connect_result=authentication', start)
        stop_after_auth_failure = text.index('stop_wifi_client', auth_failure)
        self.assertLess(auth_failure, stop_after_auth_failure)

    def test_wifi_base_requires_control_client_and_psk_tools(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('require_wifi_tools()', text)
        self.assertIn('for tool in iw wpa_supplicant wpa_cli wpa_passphrase; do', text)
        self.assertIn('Base incompleta; ferramenta Wi-Fi ausente', text)
        self.assertIn('require_wifi_tools || exit 1', text)

    def test_wifi_defaults_to_strongest_secure_network_but_allows_override(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('scan_secure_networks()', text)
        self.assertIn('signals[j] > signals[max]', text)
        self.assertIn('/^[[:space:]]*(RSN:|WPA:)/', text)
        self.assertIn('[melhor sinal]', text)
        self.assertIn('Melhor rede sera usada em 2s.', text)
        self.assertIn('read -r -n 1 -t 2 choice', text)
        self.assertIn('selected_ssid=$(sed -n "${choice}p" "$SSID_FILE")', text)
        self.assertNotIn("printf 'SSID", text)
        self.assertNotIn('read -r ssid', text)

    def test_wifi_can_force_network_change_without_destroying_saved_config_first(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('--choose) force_choose=1', text)
        self.assertIn('uso: ordax-network [--choose|--init-hardware|--saved-only]', text)
        self.assertIn('if [ "$force_choose" -eq 0 ] && [ -s "$WPA_CONF" ]; then', text)
        self.assertIn('if connect_saved_wifi; then', text)
        self.assertIn('CANDIDATE_CONF=$STATE_DIR/wpa.conf.candidate.$$', text)
        candidate_write = text.index('> "$CANDIDATE_CONF"')
        candidate_connect = text.index('connect_wifi_conf "$CANDIDATE_CONF"')
        promote = text.index('mv -f "$CANDIDATE_CONF" "$WPA_CONF"')
        self.assertLess(candidate_write, candidate_connect)
        self.assertLess(candidate_connect, promote)
        self.assertIn('a rede salva anteriormente foi preservada', text)
        self.assertIn('WIFI_SETUP_ATTEMPTS=${ORDAX_WIFI_SETUP_ATTEMPTS:-3}', text)
        self.assertIn('autenticacao WPA nao foi concluida; confira a senha ou escolha outra rede', text)
        self.assertIn('setup_attempt=$((setup_attempt + 1))', text)

    def test_first_boot_wifi_retries_only_authentication_failures(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('WIFI_SETUP_ATTEMPTS=${ORDAX_WIFI_SETUP_ATTEMPTS:-3}', text)
        self.assertIn('while [ "$setup_attempt" -le "$WIFI_SETUP_ATTEMPTS" ]; do', text)
        self.assertIn('a senha WPA/WPA2 deve ter entre 8 e 63 caracteres (ou PSK de 64 hexadecimais); tente novamente', text)
        self.assertIn('authentication)', text)
        self.assertIn('autenticacao WPA nao foi concluida; confira a senha ou escolha outra rede', text)
        self.assertIn('force_choose=1', text)
        self.assertIn('dhcp)', text)
        self.assertIn('Wi-Fi autenticado, mas DHCP nao respondeu; a senha nao sera solicitada novamente', text)
        self.assertLess(
            text.index('if connect_wifi_conf "$CANDIDATE_CONF"; then'),
            text.index('setup_attempt=$((setup_attempt + 1))', text.index('if connect_wifi_conf "$CANDIDATE_CONF"; then')),
        )

    def test_dhcp_failure_is_not_mislabeled_as_bad_password(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('wifi_connect_result=dhcp', text)
        self.assertIn('Wi-Fi salvo autenticou, mas DHCP nao respondeu; credencial preservada', text)
        self.assertIn('Wi-Fi autenticado, mas DHCP nao respondeu; a senha nao sera solicitada novamente', text)
        self.assertLess(
            text.index('if try_dhcp "$wifi"; then'),
            text.index('wifi_connect_result=dhcp'),
        )

    def test_password_has_brief_character_feedback_then_mask(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('read_password_with_feedback()', text)
        self.assertIn('stty -echo -icanon min 1 time 0', text)
        self.assertIn('IFS= read -r -n 1 ch', text)
        reveal = text.index("printf '%s' \"$ch\"")
        mask = text.index("printf '\\b*'", reveal)
        self.assertLess(reveal, mask)
        self.assertIn("printf 'Senha WPA/WPA2: '", text)
        self.assertNotIn('read -r password\nstty echo', text)

    def test_network_synchronizes_clock_before_returning_success(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('sync_clock()', text)
        self.assertIn('/bin/busybox timeout -k 1 "$CLOCK_SYNC_TIMEOUT"', text)
        self.assertIn('/bin/busybox ntpd -q -n', text)
        self.assertIn('-p time.cloudflare.com', text)
        self.assertIn('-p time.google.com', text)
        self.assertIn('-p pool.ntp.org', text)
        finish = text.index('finish_network()')
        sync = text.index('sync_clock', finish)
        self.assertLess(finish, sync)
        self.assertIn('finish_network "$wifi"', text)
        self.assertIn('finish_network "$iface"', text)

    def test_network_readiness_is_ip_clock_dns_https_then_git(self) -> None:
        text = NETWORK.read_text(encoding="utf-8")
        self.assertIn('NETWORK_STATUS_FILE=${ORDAX_NETWORK_STATUS_FILE:-/run/ordax-network-status}', text)
        self.assertIn('/bin/busybox nslookup github.com', text)
        self.assertIn('/bin/busybox wget -q -T "$HTTPS_PROBE_TIMEOUT" -O /dev/null https://github.com/', text)
        self.assertIn('git -c http.lowSpeedLimit=1', text)
        finish = text[text.index('finish_network()'):text.index('try_dhcp()')]
        self.assertLess(finish.index('sync_clock'), finish.index('probe_dns'))
        self.assertLess(finish.index('probe_dns'), finish.index('probe_https'))
        self.assertLess(finish.index('probe_https'), finish.index('probe_git_remote'))
        for state in ("no-ip", "ip-ready", "dns-failed", "https-failed", "github-git-failed", "ready"):
            self.assertIn(state, text)
        self.assertIn('HTTPS disponivel, mas GitHub/Git nao respondeu', text)

    def test_maintenance_shell_reestablishes_controlling_tty(self) -> None:
        text = DEV_INIT.read_text(encoding="utf-8")
        self.assertIn('if /bin/busybox setsid --help >/dev/null 2>&1; then', text)
        self.assertIn('/bin/busybox setsid -c /bin/sh </dev/console >/dev/console 2>&1', text)
        self.assertIn("say 'Rede:         ordax-network", text)

    def test_mt76x2u_firmware_is_covered_by_mediatek_mt76x2e_option(self) -> None:
        # Kernel 6.6 mt76x2u (usb_mcu.c, usb.c MODULE_FIRMWARE) requests
        # mt7662.bin / mt7662_rom_patch.bin, the same two files the
        # Buildroot MT76X2E option installs. No separate USB firmware
        # option exists in Buildroot and none is needed; mt7662u.bin is
        # never requested by the in-kernel driver.
        fragment = (
            ROOT / "bootstrap/independent-base/configs/wifi-hardware.fragment"
        ).read_text(encoding="utf-8")
        kernel = (
            ROOT / "bootstrap/kernel/config/ordax.fragment"
        ).read_text(encoding="utf-8")
        text = NETWORK.read_text(encoding="utf-8")
        self.assertEqual(
            fragment.splitlines().count(
                "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT76X2E=y"
            ),
            1,
        )
        self.assertNotIn(
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT76X2U", fragment
        )
        self.assertIn("CONFIG_MT76x2U=m", kernel)
        self.assertIn("mt76x2u", text)

    def test_dhcp_client_stays_alive_to_renew_lease(self) -> None:
        # udhcpc -q quits after the first lease, so a long-lived dev
        # session would never renew it. The client must stay as a
        # background daemon (tracked by pidfile) and a second run must
        # reuse it instead of starting a duplicate client.
        text = NETWORK.read_text(encoding="utf-8")
        dhcp = text.split("\ntry_dhcp() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn(
            'udhcpc -n -t 2 -T 2 -i "$iface" -s "$DHCP_SCRIPT" -p "$pidfile"',
            dhcp,
        )
        self.assertNotIn("udhcpc -n -q", dhcp)
        self.assertIn('live_udhcpc_pid "$iface"', dhcp)
        self.assertIn('live_udhcpc_pid() {', text)
        self.assertIn('pidfile=/run/ordax-udhcpc-"$iface".pid', text)
        self.assertIn('stop_udhcpc_client() {', text)
        wifi_client = text.split("\nstop_wifi_client() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("stop_udhcpc_client", wifi_client)
        self.assertLess(
            wifi_client.index("stop_udhcpc_client"),
            wifi_client.index('ip addr flush dev "$wifi"'),
        )

    def test_mt76x2u_firmware_runtime_proof_script_is_pinned(self) -> None:
        # The runtime proof (modinfo -F firmware + firmware file
        # resolution on the built rootfs, live load check on the booted
        # base) is a verifiable-by-reading artifact: pin its exact
        # expectations so a future edit cannot silently widen them.
        script = (
            ROOT / "bootstrap/independent-base/prove_mt76x2u_firmware.sh"
        ).read_text(encoding="utf-8")
        self.assertIn("set -eu", script)
        self.assertIn("modinfo -F firmware", script)
        self.assertIn("mt7662.bin", script)
        self.assertIn("mt7662_rom_patch.bin", script)
        self.assertNotIn("mt7662u.bin", script)
        self.assertIn("exit 2", script)
        self.assertIn("mt7662.*failed", script)
        self.assertIn("modprobe mt76x2u", script)
        checklist = (
            ROOT / "bootstrap/independent-base/prove-mt76x2u-firmware-checklist.md"
        ).read_text(encoding="utf-8")
        self.assertIn("prove_mt76x2u_firmware.sh", checklist)
        self.assertIn("mt7662.bin", checklist)
        self.assertIn("mt7662_rom_patch.bin", checklist)

    def test_firmware_runtime_proof_script_is_syntactically_valid(self) -> None:
        script = ROOT / "bootstrap/independent-base/prove_mt76x2u_firmware.sh"
        subprocess.run(["/bin/sh", "-n", str(script)], check=True)

    def test_early_return_adopts_orphan_lease_instead_of_exiting_without_a_renewing_client(self) -> None:
        # have_ipv4 alone does not prove the lease is owned: the renewing
        # daemon may have died (or the address may predate ordax-network),
        # leaving an address that is never renewed. A re-run must attach
        # a daemon to the addressed interface instead of exiting early,
        # and must keep the working address (with a warning) when
        # adoption fails instead of breaking connectivity.
        text = NETWORK.read_text(encoding="utf-8")
        helper = text.split("\nhave_live_dhcp_client() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('live_udhcpc_pid "$iface"', helper)
        self.assertIn('ip -4 -o addr show dev "$iface" scope global', helper)
        self.assertLess(
            text.index("\nhave_live_dhcp_client() {"),
            text.index('if [ "$force_choose" -eq 0 ] && have_ipv4; then'),
        )
        early = text.split(
            'if [ "$force_choose" -eq 0 ] && have_ipv4; then', 1
        )[1].split("finish_network existing", 1)[0]
        self.assertIn("have_live_dhcp_client", early)
        self.assertIn('try_dhcp "$iface"', early)
        self.assertLess(
            early.index("have_live_dhcp_client"),
            early.index('try_dhcp "$iface"'),
        )
        self.assertIn("nenhum cliente DHCP vivo foi encontrado", early)
        self.assertIn("rede ja disponivel", text)


if __name__ == "__main__":
    unittest.main()
