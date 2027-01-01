"""The Owner image's own way to a new Base: one trial, default only after it worked."""
import hashlib, importlib.util, struct, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dev_owner_boot", ROOT / "system/services/base-update/dev_owner_boot.py")
BOOT = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(BOOT)
SHA, OLD = "c" * 40, "title OrdaX\nlinux /ordax/vmlinuz\ninitrd /ordax/initrd.gz\noptions quiet ordax.root=internal noresume ordax.base_slot=a\n"


class OwnerBoot(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name); self.esp = self.root / "esp"; self.candidate = self.root / "candidate"
        (self.esp / "loader/entries").mkdir(parents=True); self.candidate.mkdir()
        (self.esp / BOOT.CURRENT).write_text(OLD)
        self.manifest = {}
        for key, name in (("kernel", "vmlinuz"), ("initramfs", "initrd.gz")):
            (self.candidate / name).write_bytes(key.encode())
            self.manifest[key] = {"name": name, "sha256": hashlib.sha256(key.encode()).hexdigest()}

    def test_the_trial_leaves_the_default_start_alone(self):
        self.assertEqual(BOOT.stage(self.esp, self.candidate, self.manifest, SHA), "b")
        self.assertEqual((self.esp / BOOT.CURRENT).read_text(), OLD)
        self.assertEqual((self.esp / "ordax/base/b/vmlinuz").read_bytes(), b"kernel")
        trial = BOOT.read_entry(self.esp / BOOT.NEXT)
        self.assertEqual(trial["linux"], "/ordax/base/b/vmlinuz")
        self.assertEqual(trial["options"], f"quiet ordax.root=internal noresume ordax.base_slot=b ordax.base_candidate={SHA}")

    def test_a_changed_kernel_is_never_written(self):
        (self.candidate / "vmlinuz").write_bytes(b"other")
        with self.assertRaises(BOOT.OwnerBootError):
            BOOT.stage(self.esp, self.candidate, self.manifest, SHA)
        self.assertFalse((self.esp / "ordax").exists()); self.assertFalse((self.esp / BOOT.NEXT).exists())

    def test_only_the_trial_that_started_becomes_the_default(self):
        BOOT.stage(self.esp, self.candidate, self.manifest, SHA)
        for cmdline in ("quiet ordax.base_slot=a", f"ordax.base_slot=a ordax.base_candidate={SHA}", f"ordax.base_slot=b ordax.base_candidate={'d' * 40}"):
            with self.assertRaises(BOOT.OwnerBootError):
                BOOT.promote(self.esp, cmdline, SHA)
            self.assertEqual((self.esp / BOOT.CURRENT).read_text(), OLD)
        BOOT.promote(self.esp, f"quiet ordax.base_slot=b ordax.base_candidate={SHA}\n", SHA)
        now = BOOT.read_entry(self.esp / BOOT.CURRENT)
        self.assertEqual((now["title"], now["linux"], now["options"]),
                         ("OrdaX", "/ordax/base/b/vmlinuz", "quiet ordax.root=internal noresume ordax.base_slot=b"))
        self.assertFalse((self.esp / BOOT.NEXT).exists())
        self.assertEqual(BOOT.stage(self.esp, self.candidate, self.manifest, SHA), "a")  # the next one uses the other slot

    def test_a_second_choice_before_the_start_is_written_too(self):
        # As the kernel leaves a variable that exists: nobody writes over it.
        BOOT.ask_once(self.root)
        flags, asked = [0x10 | 0x80000], []

        def ioctl(_descriptor, request, value):
            asked.append(request)
            if request == BOOT.FS_IOC_GETFLAGS:
                return struct.pack("i", flags[0])
            flags[0] = struct.unpack("i", value)[0]
        with mock.patch.object(BOOT.fcntl, "ioctl", ioctl):
            BOOT.ask_once(self.root)
            BOOT.ask_once(self.root)
        self.assertEqual(flags, [0x80000])
        self.assertEqual(asked.count(BOOT.FS_IOC_SETFLAGS), 1)

    def test_the_choice_is_for_one_start_only(self):
        BOOT.ask_once(self.root)
        raw = (self.root / BOOT.ONE_SHOT).read_bytes()
        self.assertEqual((struct.unpack("<I", raw[:4])[0], raw[4:].decode("utf-16-le")), (7, "ordax-dev-next.conf\0"))


if __name__ == "__main__":
    unittest.main()
