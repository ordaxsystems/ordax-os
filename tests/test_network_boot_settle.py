"""After boot joins the saved network: name published, silent router nudged once."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BROKER = (ROOT / "system/surface/runtime/network_broker.sh").read_text(encoding="utf-8")


class NetworkBootSettleTests(unittest.TestCase):
    def run_cycles(self, cycles: int, ping: str) -> list[str]:
        body = BROKER.split("settle_joined_network() {", 1)[1].split("\n}\n", 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            link = Path(temporary) / "link"
            run = subprocess.run(["sh", "-c", f'''
LINK_RAW={link}; IP_BIN=ip
capture_link() {{ echo captured; echo x >"$LINK_RAW"; }}
capture_saved_ssid() {{ :; }}
log_broker() {{ echo "${{1%% *}}"; }}
nudge_wpa() {{ echo nudged; }}
bounded() {{ case "$*" in *route*) echo "default via 192.168.0.1 dev wlan0" ;; *ping*) {ping} ;; *) shift; "$@" ;; esac; }}
awk() {{ command awk "$@"; }}
settle_joined_network() {{{body.replace("/bin/busybox ", "")}
}}
i=0; while [ $i -lt {cycles} ]; do settle_joined_network wlan0; i=$((i + 1)); done'''],
                check=True, capture_output=True, text=True)
        return run.stdout.split()

    def test_answering_router_is_asked_only_once(self) -> None:
        self.assertEqual(self.run_cycles(5, "return 0"), ["captured", "router-answered"])

    def test_silent_router_gets_a_single_new_join_and_a_bounded_wait(self) -> None:
        output = self.run_cycles(40, "return 1")
        self.assertEqual(output.count("nudged"), 1)
        self.assertEqual(output.count("router-silent"), 20)
        self.assertEqual(output.count("captured"), 1)


if __name__ == "__main__":
    unittest.main()
