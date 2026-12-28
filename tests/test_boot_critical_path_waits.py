"""What the first screen must not wait for, run with the real shell functions."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def function(path: str, name: str) -> str:
    text = (ROOT / path).read_text(encoding="utf-8")
    start = text.index(f"{name}() {{")
    return text[start:text.index("\n}\n", start) + 3]


def sh(script: str) -> str:
    return subprocess.run(["/bin/sh", "-euc", script], capture_output=True, text=True, check=True, timeout=20).stdout


class CriticalPathWaits(unittest.TestCase):
    def delivery(self, base: Path, sha: str = SHA, count: str = "321") -> str:
        return sh(f'''
            WORKTREE={base}/tree; STATE_DIR={base}; DELIVERY_EPOCH_NUMBER=220
            DELIVERY_NUMBER_FILE={base}/delivery-number
            bb() {{ command "$@"; }}
            delivery_number_for_sha() {{ echo x >>{base}/counted; printf '%s' {count}; }}
            {function("system/supervisor", "is_sha")}
            {function("system/supervisor", "write_state_value")}
            {function("system/supervisor", "read_state_value")}
            {function("system/supervisor", "cached_delivery_number")}
            cached_delivery_number {sha}''')

    def test_delivery_number_is_counted_once_per_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            self.assertEqual(self.delivery(base), "321")
            self.assertEqual(self.delivery(base, count="0"), "321")
            self.assertEqual((base / "counted").read_text(), "x\n")
            self.assertEqual(self.delivery(base, "b" * 40, "322"), "322")
            (base / "delivery-number").write_text("garbage\n")
            self.assertEqual(self.delivery(base), "321")

    def test_failed_or_shallow_counts_are_not_kept(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            self.assertEqual(self.delivery(base, count="0"), "0")
            self.assertFalse((base / "delivery-number").exists())
            (base / "tree/.git").mkdir(parents=True)
            (base / "tree/.git/shallow").touch()
            self.assertEqual(self.delivery(base), "321")
            self.assertFalse((base / "delivery-number").exists())

    def test_acpid_proof_runs_beside_the_supervisor(self):
        guardian = (ROOT / "system/entrypoint").read_text(encoding="utf-8")
        startup = guardian[guardian.index("\nprepare_host_power_channel ||"):]
        self.assertLess(startup.index("start_supervisor ||"), startup.index("ensure_acpi_button_listener"))

    def test_server_readiness_reads_the_kernel_table(self):
        body = function("system/surface/bin/ordax-surface", "native_server_listening")
        listening = "   0: 0100007F:223D 00000000:0000 0A 00000000:00000000"
        self.assertIn(": 0100007F:223D 00000000:0000 0A ", body)
        self.assertEqual(int("223D", 16), 8765)
        subprocess.run(["grep", "-q", ": 0100007F:223D 00000000:0000 0A "], input=listening, text=True, check=True)

    def owns_the_disk(self, pending: int, manual: int, elapsed: int) -> bool:
        return sh(f'''
            OWNER_INITIAL_HEALTH_PENDING={pending}; OWNER_MANUAL_CHECK={manual}; OWNER_INITIAL_HEALTH_SINCE=100
            owner_monotonic_seconds() {{ echo {100 + elapsed}; }}
            {function("system/supervisor", "first_screen_owns_the_disk")}
            if first_screen_owns_the_disk; then echo yes; else echo no; fi''') == "yes\n"

    def test_update_search_waits_for_the_first_screen_but_never_for_long(self):
        self.assertTrue(self.owns_the_disk(1, 0, 5))
        self.assertFalse(self.owns_the_disk(0, 0, 5))
        self.assertFalse(self.owns_the_disk(1, 1, 5))
        self.assertFalse(self.owns_the_disk(1, 0, 120))

    def test_agents_let_the_first_screen_go_first(self):
        for agent in ("system/rescue/agent.sh", "system/services/base-update/agent.sh",
                      "system/services/telemetry/base-agent.sh"):
            text = (ROOT / agent).read_text(encoding="utf-8")
            wait = text[text.index("\nfirst_screen_wait="):text.index("\nwhile :; do\n")]
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as temporary:
                base = Path(temporary)
                (base / "run/ordax-surface").mkdir(parents=True)
                (base / "run/ordax-update").mkdir()
                run = (wait.replace("/run/", f"{base}/run/").replace("/bin/busybox sleep 1", "slept")
                       + "\necho left=$first_screen_wait")
                tools = f'''DISTRIBUTION_PROFILE=owner-development
                    slept() {{ [ "$first_screen_wait" -ne 80 ] || echo sha >{base}/run/ordax-update/healthy-sha; }}'''
                self.assertEqual(sh(tools + run), "left=79\n")
                (base / "run/ordax-update/healthy-sha").unlink()
                self.assertEqual(sh("DISTRIBUTION_PROFILE=owner-development; slept() { :; }" + run), "left=0\n")

    def test_local_model_is_read_after_the_first_screen(self):
        run = (ROOT / "bootstrap/dev-base/ordax-run").read_text(encoding="utf-8")
        spawn = run.index('    "$ENTRYPOINT" &')
        self.assertLess(run.index('[ ! -s "$UPDATE_RUN_DIR/healthy-sha" ]', spawn),
                        run.index("local_ai_lifecycle start", spawn))


if __name__ == "__main__":
    unittest.main()
