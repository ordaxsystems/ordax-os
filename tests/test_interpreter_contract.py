"""Host interpreters invoked outside a chroot must exist in the rootfs.

Regression class: the stick MCP agent was launched as
``/usr/bin/python3 agent.py`` on the host rootfs, but python3 exists only
inside the verified graphical runtime chroot -- the static Owner rootfs
has no interpreter at all, so the agent died instantly and silently.

The guarantee is derived, never hardcoded here: the set of executables
the Owner rootfs is proven to contain comes from
``bootstrap/independent-base/build.py`` (the ``verify_*_target`` required
executables and BusyBox applet closure) and the profile fragments. To
ship a new host interpreter, add it to that verification first; this
contract then accepts invocations of it.

Companion guarantee: BusyBox applets the Surface uses in every profile
(ntpd for time-sync, wget for telemetry/presence, mv/rm for the DHCP
script's atomic resolv.conf publish) must be selected by the shared
fragment, not the Owner-only one, so stable-mvp cannot lose them to an
upstream-default accident. nslookup is Owner-only (ordax-network).
"""

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "bootstrap" / "independent-base"
BUILD = BASE / "build.py"

INTERPRETERS = (
    r"python[0-9.]*|node|deno|bun|perl|ruby|php|lua[0-9.]*|"
    r"bash|zsh|fish|tclsh|Rscript"
)
# Buildroot package -> interpreter binary it would install. Presence of
# the package alone is not a guarantee: the binary must also appear in
# build.py's verified executable set.
PACKAGE_INTERPRETERS = {
    "BR2_PACKAGE_PYTHON3": "/usr/bin/python3",
    "BR2_PACKAGE_NODEJS": "/usr/bin/node",
    "BR2_PACKAGE_PERL": "/usr/bin/perl",
    "BR2_PACKAGE_RUBY": "/usr/bin/ruby",
    "BR2_PACKAGE_PHP": "/usr/bin/php",
    "BR2_PACKAGE_LUA": "/usr/bin/lua",
    # Buildroot's bash package installs /bin/bash (wg-quick's shebang),
    # not /usr/bin/bash.
    "BR2_PACKAGE_BASH": "/bin/bash",
}


def guaranteed_host_paths() -> set[str]:
    """Executables build.py proves exist in the Owner rootfs."""
    tree = ast.parse(BUILD.read_text(encoding="utf-8"))
    paths = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name not in {
            "verify_owner_target",
            "verify_wifi_hardware_target",
            "verify_target",
        }:
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                if re.fullmatch(
                    r"(usr/local/bin|usr/bin|usr/sbin|sbin|bin)/[A-Za-z0-9_.-]+",
                    sub.value,
                ):
                    paths.add("/" + sub.value)
    return paths


def guaranteed_applets() -> tuple[set[str], set[str]]:
    """(all-profile, owner-only) BusyBox applets verified by build.py."""
    text = BUILD.read_text(encoding="utf-8")
    section = text.split("required_applets = {", 1)[1].split(
        "missing = required_applets - applets", 1
    )[0]
    base, _, owner = section.partition('if profile == "owner-development":')
    return (
        set(re.findall(r'"([a-z0-9_-]+)"', base)),
        set(re.findall(r'"([a-z0-9_-]+)"', owner)),
    )


def fragment_symbols(path: Path) -> set[str]:
    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def busybox_fragments(config_text: str) -> list[Path]:
    match = re.search(
        r'BR2_PACKAGE_BUSYBOX_CONFIG_FRAGMENT_FILES="([^"]+)"', config_text
    )
    if not match:
        return []
    return [
        BASE / "configs" / name
        for name in re.findall(r"configs/([A-Za-z0-9_.-]+\.fragment)", match.group(1))
    ]


def profile_busybox_symbols() -> dict[str, set[str]]:
    """BusyBox symbols each profile selects, derived from its inputs."""
    source = json.loads((BASE / "source.json").read_text(encoding="utf-8"))
    profiles = {}
    for name, spec in source["profiles"].items():
        defconfig = (ROOT / spec["defconfig"]).read_text(encoding="utf-8")
        fragments = busybox_fragments(defconfig)
        if spec.get("fragment"):
            fragment_text = (ROOT / spec["fragment"]).read_text(encoding="utf-8")
            override = busybox_fragments(fragment_text)
            if override:
                fragments = override
        symbols: set[str] = set()
        for fragment in fragments:
            symbols |= fragment_symbols(fragment)
        profiles[name] = symbols
    return profiles


def owner_profile_config_lines() -> set[str]:
    source = json.loads((BASE / "source.json").read_text(encoding="utf-8"))
    spec = source["profiles"]["owner-development"]
    lines: set[str] = set()
    for key in ("defconfig", "fragment", "shared_fragment"):
        if spec.get(key):
            lines |= fragment_symbols(ROOT / spec[key])
    return lines


def shell_scripts():
    for base in ("system", "bootstrap"):
        for path in sorted((ROOT / base).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            # prove_*.sh are build-host proof harnesses (sudo/mkfs on the
            # developer machine), never shipped to or run on the rootfs.
            if path.name.startswith("prove_"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            first = text.splitlines()[0] if text else ""
            if path.suffix == ".sh" or re.match(r"#!.*\b(?:sh|bash|ash)\b", first):
                yield path, text


def host_interpreter_invocations():
    """(interpreter, path, location) invoked outside any chroot."""
    found = []
    absolute = re.compile(
        r"(?<![\w$\"'/.-])/(?:usr/local/bin|usr/bin|bin)/(" + INTERPRETERS + r")\b"
    )
    env_form = re.compile(r"/usr/bin/env\s+(" + INTERPRETERS + r")\b")
    bare = re.compile(
        r"(?:^|[;&|]\s*|\b(?:then|do|else|exec|sudo)\s+)(" + INTERPRETERS + r")\s"
    )
    for path, text in shell_scripts():
        logical = text.replace("\\\n", " ")
        for line in logical.splitlines():
            code = line.strip()
            if not code or code.startswith("#"):
                continue
            for match in absolute.finditer(code):
                if "chroot" in code[: match.start()]:
                    continue  # interpreter of the chroot rootfs, not host
                found.append((match.group(1), match.group(0),
                              str(path.relative_to(ROOT))))
            for match in env_form.finditer(code):
                if "chroot" in code[: match.start()]:
                    continue
                found.append((match.group(1), "/usr/bin/" + match.group(1),
                              str(path.relative_to(ROOT))))
            for match in bare.finditer(code):
                found.append((match.group(1), match.group(1),
                              str(path.relative_to(ROOT))))
    return found


def guaranteed_chroot_paths() -> set[str]:
    """Executables the graphical runtime is proven to contain."""
    source = json.loads(
        (ROOT / "bootstrap/surface-runtime/source.json").read_text(
            encoding="utf-8"))
    return {"/" + path for path in source["required_runtime_paths"]}


# Absolute tools whose home rootfs is part of the contract. python3/node
# exist only in the graphical chroot (node nowhere on device); ip is
# host iproute2; git is owner-host + chroot; sh is both.
ABSOLUTE_TOOLS = r"python3|node|git|ip|sh"


def absolute_tool_invocations():
    """(path, in_chroot, location) for absolute tool paths in shell."""
    found = []
    pattern = re.compile(
        r"(?<![\w$\"'/.-])/(?:usr/local/bin|usr/bin|sbin|bin)/("
        + ABSOLUTE_TOOLS + r")\b")
    for path, text in shell_scripts():
        logical = text.replace("\\\n", " ")
        for line in logical.splitlines():
            code = line.strip()
            if not code or code.startswith("#"):
                continue
            for match in pattern.finditer(code):
                # "$ROOT/usr/bin/git" probes are host-side existence
                # checks of the chroot binary, not invocations.
                if code[match.start() - 1:match.start()] == '"':
                    continue
                found.append((match.group(0),
                              "chroot" in code[:match.start()],
                              str(path.relative_to(ROOT))))
    return found


class InterpreterContractTests(unittest.TestCase):
    def test_absolute_tools_live_in_the_rootfs_that_calls_them(self):
        host = guaranteed_host_paths() | {"/bin/sh", "/sbin/ip"}
        chroot = guaranteed_chroot_paths()
        # The guarantees themselves must stay explicit, never assumed
        # from a package name or a BusyBox applet list alone.
        self.assertIn("/bin/sh", chroot)
        self.assertIn("/usr/bin/python3", chroot)
        self.assertIn("/usr/bin/git", chroot)
        self.assertNotIn("/usr/bin/node", chroot)
        self.assertNotIn("/usr/bin/python3", host)
        self.assertNotIn("/usr/bin/node", host)
        violations = []
        for invoked, in_chroot, location in absolute_tool_invocations():
            allowed = chroot if in_chroot else host
            if invoked not in allowed:
                violations.append(
                    f"{invoked} ({'chroot' if in_chroot else 'host'}) "
                    f"in {location}")
        self.assertEqual(
            violations, [],
            "absolute tool invoked in a rootfs that does not guarantee "
            "it: " + ", ".join(sorted(set(violations))),
        )

    def test_mcp_agent_host_tools_go_through_host_root(self):
        # ip/wpa_cli are host binaries; the agent runs in the chroot.
        agent = (ROOT / "system/services/mcp-agent/agent.py").read_text(
            encoding="utf-8")
        self.assertIn('_host_tool_argv("/sbin/ip"', agent)
        self.assertIn('_host_tool_argv(\n                "/usr/sbin/wpa_cli"', agent)
        self.assertNotIn('os.access("/sbin/ip"', agent)

    def test_host_interpreters_are_guaranteed_in_owner_rootfs(self):
        paths = guaranteed_host_paths()
        base_applets, owner_applets = guaranteed_applets()
        applets = base_applets | owner_applets
        violations = []
        for interpreter, invoked, location in host_interpreter_invocations():
            if invoked in paths or interpreter in applets:
                continue
            if invoked == interpreter and f"/usr/bin/{interpreter}" in paths:
                continue
            violations.append(f"{invoked} in {location}")
        self.assertEqual(
            violations, [],
            "host interpreter invoked outside chroot without a rootfs "
            "guarantee in bootstrap/independent-base/build.py: "
            + ", ".join(sorted(set(violations))),
        )

    def test_interpreter_packages_require_explicit_binary_guarantee(self):
        lines = owner_profile_config_lines()
        paths = guaranteed_host_paths()
        for package, binary in PACKAGE_INTERPRETERS.items():
            if f"{package}=y" in lines:
                self.assertIn(
                    binary, paths,
                    f"{package} selected but {binary} is not in "
                    "build.py's verified Owner executable set",
                )

    def test_surface_applets_guaranteed_in_every_profile(self):
        # Where each applet is actually invoked decides its profile scope.
        consumers = {"ntpd": set(), "wget": set(), "nslookup": set()}
        for path, text in shell_scripts():
            for applet in consumers:
                if re.search(
                    r"(?:/bin/busybox|(?<![\w/-])bb) " + applet + r"\b", text
                ):
                    consumers[applet].add(str(path.relative_to(ROOT)))
        self.assertTrue(any(p.startswith("system/") for p in consumers["ntpd"]))
        self.assertTrue(any(p.startswith("system/") for p in consumers["wget"]))
        self.assertTrue(
            all(p.startswith("bootstrap/dev-base/") for p in consumers["nslookup"]),
            consumers["nslookup"],
        )

        profiles = profile_busybox_symbols()
        self.assertEqual(
            set(profiles), {"minimal", "owner-development", "stable-mvp"}
        )
        for name, symbols in profiles.items():
            for symbol in ("CONFIG_NTPD=y", "CONFIG_WGET=y",
                           "CONFIG_MV=y", "CONFIG_RM=y"):
                self.assertIn(symbol, symbols, f"{name} lacks {symbol}")
        self.assertIn("CONFIG_NSLOOKUP=y", profiles["owner-development"])
        self.assertNotIn("CONFIG_NSLOOKUP=y", profiles["stable-mvp"])

        base_applets, owner_applets = guaranteed_applets()
        for applet in ("ntpd", "wget", "mv", "rm"):
            self.assertIn(applet, base_applets)
        self.assertIn("nslookup", owner_applets)
        self.assertNotIn("nslookup", base_applets)


if __name__ == "__main__":
    unittest.main()
