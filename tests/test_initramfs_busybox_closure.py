"""Every external command the fixed-initramfs scripts invoke must be an
applet the fixed initramfs BusyBox is configured to deliver.

The fixed initramfs BusyBox is built ``allnoconfig`` + REQUESTED_CONFIG
(bootstrap/initramfs/build.py), so an applet exists only if the config
names it; the build then proves REQUIRED_APPLETS against the built
binary's ``--list``. Scripts installed into that rootfs (PID 1, the
/sbin helpers) -- and the partition entrypoints PID 1 execs before any
switch_root -- resolve bare commands against that one BusyBox.

First real boot proved the class twice in one screen:

- PID 1 polls device discovery with ``sleep 0.2``; BusyBox sleep
  rejects fractional arguments without CONFIG_FEATURE_FANCY_SLEEP, and
  under ``set -e`` the failure exits PID 1 into its own rescue path
  ("initramfs init exited unexpectedly").
- rescue() respawns the maintenance shell with ``setsid -c sh``, but
  CONFIG_SETSID was never requested, so recovery itself printed
  ``setsid: not found`` (bootstrap/recovery/entrypoint carries the
  same unguarded line on the same rootfs). The embedded guided
  recovery also calls bare ``date`` for its audit log, which degraded
  to "unknown-time" for the same reason.

tests/test_busybox_applet_contract.py pins the same idea for the Base
rootfs, but only for explicit ``/bin/busybox <applet>`` / ``bb
<applet>`` forms; the initramfs scripts invoke bare commands, which is
the hole this test closes.

Second real boot (same day) proved the sibling hole: a shell FEATURE
is not an applet. root/init execs ordax-dev-init as PID 1 on this same
rootfs, and its prologue calls provision_swap_resume() before any
switch_root re-exec; that function sizes the hibernate swapfile with
``$((...))``, and BusyBox ash raises the fatal expansion error
"syntax error: support for $((arith)) is disabled" when the shared
shell math library is compiled out (CONFIG_FEATURE_SH_MATH). The
error is not a command exit status: the call site's ``|| true`` cannot
catch it, PID 1 exited with status 2 and the kernel panicked
("Attempted to kill init!"). build.py's check_contract already
forbids ``$((`` in root/init itself for exactly this reason; dev-init
was never held to the closure. test_shell_feature_gates below scans
the same script set (dev-init as a whole file: on the seed/fallback
path its entire prologue runs under this interpreter) for every
config-gated shell feature and for the features BusyBox ash does not
provide at any config.

Third pass (audit completion): the stage-1 function list below at
first omitted three functions the dev-init prologue calls before any
switch_root re-exec -- provision_swap_resume,
enable_crash_core_dumps and record_boot_handoff. The feature closure
scans dev-init whole-file, but the command closure audited only the
listed functions, so an unguarded call those three make to a command
this BusyBox lacks would have failed on the notebook, not in CI.
They are in the stage-1 set now; every command they invoke that is
not an applet sits in DEV_INIT_STAGE1_EXEMPTIONS with the guard that
makes its absence survivable, the audited missing set of each
function must equal its exemption set exactly (a stale or a missing
exemption fails), and test_dev_init_stage1_exemption_guards_hold
pins the cited guards so an exemption cannot outlive its guard.

Fourth pass (prologue completion): the prologue audit above sliced
the raw text from the EXIT trap to the select_development_rootfs
call, so the rest of the top-level code sat outside the command
closure -- the header (globals and the BOOT_SPLASH case, before the
trap) and everything after the selection call: the console rebind,
the banner, the rollback-pin check, the dirty-checkout probe and
the recovery tail, all of which still execute on this rootfs on the
seed/fallback paths (where select_development_rootfs returns
without switch_root). Both segments are audited now, sliced from
the function-stripped top-level text: the header must invoke no
absent command, and the post-selection segment's only absent
commands are git and rm, each in
DEV_INIT_PROLOGUE_REST_EXEMPTIONS with its guard, held to the same
exact-equality discipline and pinned by
test_dev_init_prologue_rest_guards_hold. With this, every top-level
statement of dev-init is inside the model; the remaining frontier
is the function axis (see DEV_INIT_PROLOGUE_REST_EXEMPTIONS'
companion note in the test): the prologue also calls functions that
are not stage-1 units -- local_checkout_bootable,
initialize_hardware and its callees, initialize_audio_hardware,
start_local_surface -- whose bodies resolve commands on this rootfs
on the same seed/fallback paths.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = (ROOT / "bootstrap/initramfs/build.py").read_text(encoding="utf-8")

# Scripts whose commands resolve against the fixed initramfs BusyBox:
# everything the builder installs as shell, plus the two ORDAX-partition
# entrypoints PID 1 execs while still on the initramfs root.
INITRAMFS_SCRIPTS = {
    "bootstrap/initramfs/root/init": set(),
    "bootstrap/initramfs/portable_init.sh": set(),
    "bootstrap/initramfs/portable_capsule_verify.sh": set(),
    "bootstrap/initramfs/portable_base_verify.sh": set(),
    "bootstrap/initramfs/boot_status.sh": set(),
    # Embedded in the fixed initramfs as /sbin/ordax-guided-recovery.
    "bootstrap/recovery/guided-recovery": set(),
    # exec'd by PID 1 (enter_recovery) on the initramfs root.
    "bootstrap/recovery/entrypoint": {
        # Guarded by [ -x /usr/local/bin/ordax-pull ] etc.: absent on
        # the initramfs root (never invoked there); on the Base root
        # they are Base tools, not BusyBox applets.
        "ordax-network", "ordax-pull", "ordax-run",
    },
    # exec'd by PID 1 for the canonical handoff, same rootfs.
    "bootstrap/entrypoint": set(),
}

DEV_INIT = "bootstrap/dev-base/ordax-dev-init"
# dev-init is installed in the fixed initramfs as /sbin/ordax-dev-init
# and its stage-1 functions run on the initramfs BusyBox before the
# versioned-Base switch_root re-exec. Only these functions (plus the
# top-level prologue that calls them) are audited here; the rest of
# dev-init runs on the Base rootfs, whose applet closure is pinned by
# the Base builder and tests/test_busybox_applet_contract.py.
DEV_INIT_STAGE1_FUNCTIONS = (
    "say", "say_err", "is_commit_sha", "write_state", "boot_timing_mark",
    "ensure_uefi_efivarfs", "cmdline_value", "rootfs_version_valid",
    "write_rootfs_slot_mapping", "activate_versioned_rootfs",
    "candidate_root_failure", "select_development_rootfs",
    "rebind_independent_console", "maintenance_shell",
    # Called by the prologue before any switch_root re-exec on the
    # seed/fallback path (provisioning and crash dumps under the
    # boot_pid == 1 gate, the handoff record on the Surface and
    # recovery paths), so they resolve commands against this BusyBox
    # too. The first version of this list stopped at
    # select_development_rootfs and missed all three.
    "provision_swap_resume", "enable_crash_core_dumps",
    "record_boot_handoff",
)
# bb forms used only by dev-init's post-selection main flow (hardware
# init), where /bin/busybox is the Base's; the Base pins CONFIG_TIMEOUT
# in its portable-handoff fragment.
DEV_INIT_BASE_CONTEXT_BB = {"timeout"}

# Per-function fail-soft exemptions for the stage-1 command audit:
# commands a stage-1 function invokes that are NOT applets of this
# BusyBox, each with the guard that makes its absence survivable on
# the initramfs root. The audit requires the missing set of each
# function to equal its exemption set exactly, and
# test_dev_init_stage1_exemption_guards_hold pins the guards cited
# here, so an exemption cannot silently outlive its guard. A call
# without such a guard is a defect: request the applet in build.py
# instead of extending this table.
DEV_INIT_STAGE1_EXEMPTIONS = {
    "provision_swap_resume": {
        # The function gates on `command -v` for exactly these tools
        # (plus blkid, an applet) before any use and returns 0 when
        # one is absent: on this rootfs the gate always trips, so the
        # uses below it are unreachable here; where the gate passes
        # (the Base rootfs) the tools exist. fallocate's two call
        # sites are additionally an `if !` condition and a `|| true`.
        "fallocate": "command -v gate; unreachable when absent",
        "mkswap": "command -v gate; call site is an `if !` condition",
        "swapon": "command -v gate; call site is an `if !` condition",
        # Also unreachable behind the same gate, and independently
        # fail-soft: df feeds a pipeline whose last stage is awk (an
        # applet), so the substitution's status is awk's, and an
        # absent df yields an empty value the next line normalizes
        # to 0 before the sizing case can act on it.
        "df": "behind the command -v gate; pipeline status is awk's, "
              "empty output normalized to 0",
        # Same gate: the PARTUUID extraction pipeline runs only
        # after the gate passed. Where the pipeline runs at all, a
        # failed extraction yields an empty PARTUUID, which the case
        # right below rejects with say_err + return 0.
        "sed": "behind the command -v gate; empty result rejected "
               "by the PARTUUID case",
        "head": "behind the command -v gate; empty result rejected "
                "by the PARTUUID case",
        # Every rm call site in this function is `|| true`: worst
        # case a stale swap .tmp file in the state partition.
        "rm": "every call site is `|| true` (stale .tmp at worst)",
    },
    # mkdir is an applet; printf and ulimit are builtins. Audited,
    # nothing to exempt.
    "enable_crash_core_dumps": {},
    "record_boot_handoff": {
        # Only a HEAD probe for a diagnostic record: the substitution
        # falls back with `|| printf 'unknown'`, and the function
        # returns 0 on every path by design (boot metrics must never
        # kill PID 1).
        "git": "`|| printf 'unknown'` fallback inside the substitution",
        # Cleanup after a failed mv, `|| true`: worst case a stale
        # metrics .tmp file in the state partition.
        "rm": "`|| true` cleanup after a failed mv (stale .tmp at worst)",
    },
}

# Fail-soft exemptions for the post-selection prologue segment (the
# top-level code after the select_development_rootfs call, audited as
# its own unit): same discipline as DEV_INIT_STAGE1_EXEMPTIONS --
# the segment's missing set must equal this set exactly, and
# test_dev_init_prologue_rest_guards_hold pins the cited guards.
# On the seed/fallback paths this segment runs on the initramfs
# rootfs; on the versioned path it runs after the switch_root
# re-exec, on the Base rootfs that provides both tools.
DEV_INIT_PROLOGUE_REST_EXEMPTIONS = {
    # git is a checkout/Base tool; the initramfs carries no git.
    # Its three call sites are all inside command substitutions in
    # non-fatal positions: the pin probe carries `|| true` inside
    # the substitution, and the two dirty-checkout probes are
    # non-final elements of the `&&` list that forms an `if`
    # condition, where set -e never fires. Absent git yields empty
    # values: the pin can never verify (it is treated as divergent,
    # cleared, and HEAD boots as-is) and the dirty probe reads as
    # clean -- feature loss on the seed path, never a PID 1 kill.
    "git": "`|| true` inside the pin-probe substitution; the "
           "dirty-probe substitutions sit in an `if` condition's "
           "`&&` chain (set -e inert there)",
    # The divergent-pin cleanup, `|| true`: worst case a stale pin
    # file survives in the state partition.
    "rm": "every call site is `|| true` (stale pin file at worst)",
}

KEYWORDS = {
    "if", "then", "else", "elif", "while", "until", "do", "done", "fi",
    "esac", "case", "in", "for", "select", "{", "}", "!", "time",
    "coproc", "function",
}
# BusyBox ash builtins need no applet (printf is the CONFIG_ASH_PRINTF
# builtin; test/[ are both builtin and applet).
BUILTINS = {
    ".", ":", "[", "alias", "bg", "break", "cd", "command", "continue",
    "echo", "eval", "exec", "exit", "export", "false", "fg", "getopts",
    "hash", "jobs", "kill", "let", "local", "printf", "pwd", "read",
    "readonly", "return", "set", "shift", "source", "test", "times",
    "trap", "true", "type", "ulimit", "umask", "unalias", "unset",
    "wait",
}


# Shell grammar features gated by a BusyBox config symbol, as
# (label, pattern, symbols that must all be "y" when the pattern is
# used). Patterns run over comment-stripped code (see _code_lines):
# prose in comments legitimately contains words like "let".
#
# The arithmetic row also demands CONFIG_FEATURE_SH_MATH_64: the one
# arithmetic user in this set (ordax-dev-init swap sizing) computes
# byte counts clamped to 16 GiB (2^34), far past the 32-bit arith_t;
# CONFIG_FEATURE_TEST_64 already gives the test builtin 64-bit, and
# the expansion must match or the sizing silently wraps.
GATED_FEATURES = (
    ("arithmetic expansion $((...))", re.compile(r"\$\(\("),
     ("CONFIG_FEATURE_SH_MATH", "CONFIG_FEATURE_SH_MATH_64")),
    ("arithmetic command ((...))", re.compile(r"(?<!\$)\(\("),
     ("CONFIG_FEATURE_SH_MATH",)),
    ("let builtin", re.compile(r"(?:^|[;|&]\s*)let\s+[A-Za-z_][A-Za-z0-9_]*=", re.M),
     ("CONFIG_FEATURE_SH_MATH",)),
    ("$RANDOM", re.compile(r"\$RANDOM\b|\$\{RANDOM\}"),
     ("CONFIG_ASH_RANDOM_SUPPORT",)),
    ("pattern substitution ${var/pat/rep}",
     re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*//?"),
     ("CONFIG_ASH_BASH_COMPAT",)),
    ("substring expansion ${var:off:len}",
     re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:(?:\s+-?[0-9]|[0-9])"),
     ("CONFIG_ASH_BASH_COMPAT",)),
)

# Features BusyBox ash does not provide at ANY config: using one is a
# defect in the script, not a missing selector.
FORBIDDEN_FEATURES = (
    ("[[ ... ]] tests", re.compile(r"\[\[")),
    ("process substitution <(...) / >(...)", re.compile(r"[<>]\(")),
    ("array assignment name=(...)",
     re.compile(r"(?<![\w$])[A-Za-z_][A-Za-z0-9_]*=\(")),
    ("ANSI-C quoting $'...'", re.compile(r"\$'")),
    ("select loops", re.compile(r"^\s*select\s+[A-Za-z_][A-Za-z0-9_]*\s+in\b", re.M)),
    ("function keyword", re.compile(r"^\s*function\s+[A-Za-z_]", re.M)),
    ("coproc", re.compile(r"^\s*coproc\b", re.M)),
    ("declare/typeset",
     re.compile(r"(?:^|[;|&]\s*)(?:declare|typeset)\s", re.M)),
)


def _code_lines(text: str) -> str:
    """Script text with full-line comments removed."""
    return "\n".join(
        line for line in text.splitlines()
        if not line.lstrip().startswith("#")
    )


def requested_config() -> dict[str, str]:
    section = BUILDER.split("REQUESTED_CONFIG = {", 1)[1].split("}", 1)[0]
    return dict(re.findall(r'"(CONFIG_[A-Z0-9_]+)":\s*"([yn])"', section))


def required_applets() -> set[str]:
    section = BUILDER.split("REQUIRED_APPLETS = {", 1)[1].split("}", 1)[0]
    return set(re.findall(r'"([^"]+)"', section))


def configured_applets() -> set[str]:
    """Applet names a REQUESTED_CONFIG symbol delivers."""
    applets = set()
    for symbol in requested_config():
        name = symbol.removeprefix("CONFIG_")
        if name.startswith("FEATURE_") or name in {
            "BUSYBOX", "STATIC", "SH_IS_ASH", "ASH_PRINTF",
        }:
            continue  # features / shell plumbing, not applets
        if name == "ASH":
            applets.add("sh")
        elif name == "TEST1":
            applets.add("[")
        else:
            applets.add(name.lower())
    return applets


def _strip_case_patterns(text: str) -> str:
    """Blank the pattern list of each case branch (patterns are not
    commands). A pattern ends at the first unquoted ')' and contains no
    unquoted whitespace; anything else on the line is branch body."""
    out = []
    depth = 0
    for line in text.splitlines():
        if depth > 0:
            stripped = line.lstrip()
            quote = None
            cut = None
            for index, char in enumerate(stripped):
                if quote:
                    if char == quote:
                        quote = None
                elif char in "'\"":
                    quote = char
                elif char in " \t":
                    break
                elif char == ")":
                    cut = index + 1
                    break
            if cut is not None:
                line = stripped[cut:]
        out.append(line)
        depth += len(re.findall(r"(?<![\w-])case(?![\w-])", line))
        depth -= len(re.findall(r"(?<![\w-])esac(?![\w-])", line))
    return "\n".join(out)


def _segments(line: str) -> list[str]:
    segments, current, quote, index = [], [], None, 0
    while index < len(line):
        char = line[index]
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            elif char == "\\" and index + 1 < len(line):
                current.append(line[index + 1])
                index += 1
        elif char in "'\"":
            quote = char
            current.append(char)
        elif char == "#" and (index == 0 or line[index - 1] in " \t;|&()"):
            break
        elif char in ";|&()`":
            if char in "|&" and index + 1 < len(line) and line[index + 1] == char:
                index += 1
            segments.append("".join(current))
            current = []
        elif char == "$" and index + 1 < len(line) and line[index + 1] == "(":
            segments.append("".join(current))
            current = []
            index += 1
        else:
            current.append(char)
        index += 1
    segments.append("".join(current))
    return segments


def _skip_value(segment: str, start: int) -> int:
    """Skip an assignment value starting at `start`, respecting quotes
    and $( ) nesting; returns the index just past the value."""
    quote, depth, index = None, 0, start
    while index < len(segment):
        char = segment[index]
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "$" and index + 1 < len(segment) and segment[index + 1] == "(":
            depth += 1
            index += 1
        elif char == "(" and depth:
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        elif char in " \t" and depth == 0:
            break
        index += 1
    return index


def _segment_command(segment: str) -> str | None:
    segment = segment.strip()
    while segment:
        match = re.match(r"\d*[<>]+&?[^\s]*\s*", segment)  # redirection
        if match and match.end() > 0:
            segment = segment[match.end():].lstrip()
            continue
        match = re.match(r"[A-Za-z_][A-Za-z0-9_]*=", segment)  # assignment
        if match:
            segment = segment[_skip_value(segment, match.end()):].lstrip()
            continue
        first = segment.split(None, 1)[0]
        if first in KEYWORDS:
            if first in {"for", "select"}:
                return None  # the iteration list is not a command
            segment = segment[len(first):].lstrip()
            continue
        break
    if not segment:
        return None
    word = segment.split(None, 1)[0].strip("'\"")
    if (
        not word
        or word[0] in "$*?\"'<>=!-0123456789\\"
        or ":" in word
        or "=" in word
        or any(char in word for char in "*?[]()")
        or (len(word) > 1 and word.isalpha() and word == word.upper())
    ):
        return None
    return word


def invoked_commands(text: str, known_functions: set[str] | None = None) -> set[str]:
    """Bare command-position words, minus builtins and local functions."""
    # Arithmetic expansions are expressions, not command positions:
    # blank them so a sizing variable ($((mem_kib * 512))) is not
    # mistaken for a command name. The feature closure audits
    # $((...)) itself, on the raw text, against CONFIG_FEATURE_SH_MATH.
    text = re.sub(r"\$\(\(.*?\)\)", "0", text, flags=re.S)
    text = _strip_case_patterns(text)
    functions = set(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{", text, re.M))
    if known_functions:
        functions |= known_functions
    found = set()
    for line in text.splitlines():
        for segment in _segments(line):
            word = _segment_command(segment)
            if word and word not in BUILTINS and word not in functions:
                found.add(word)
    return found


def busybox_forms(text: str) -> set[str]:
    """Applets invoked as `/bin/busybox <applet>` or `bb <applet>`."""
    code = "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )
    return set(re.findall(r"(?:/bin/busybox|(?<![\w/-])bb) ([a-z][a-z0-9_-]*)", code))


def function_body(text: str, name: str) -> str:
    match = re.search(rf"^{re.escape(name)}\(\) \{{\n(.*?)^\}}", text, re.M | re.S)
    if not match:
        raise AssertionError(f"function {name} not found")
    return match.group(1)


def top_level_text(text: str) -> str:
    """Script text with every function definition removed: only the
    top-level statements remain (header/globals and the prologue),
    in execution order. Uses the same body-boundary idiom as
    function_body (a definition ends at the first column-0 `}`)."""
    return re.sub(
        r"^[A-Za-z_][A-Za-z0-9_]*\(\) \{\n.*?^\}\n", "", text,
        flags=re.M | re.S,
    )


class InitramfsBusyboxClosureTests(unittest.TestCase):
    def test_bare_commands_have_applets(self):
        enabled = configured_applets()
        offenders = {}
        for relative, external in INITRAMFS_SCRIPTS.items():
            text = (ROOT / relative).read_text(encoding="utf-8")
            missing = invoked_commands(text) - external - enabled
            # Path-invoked helpers (/sbin/ordax-*) are installed files,
            # not applets.
            missing = {word for word in missing if "/" not in word}
            if missing:
                offenders[relative] = sorted(missing)
        dev_init = (ROOT / DEV_INIT).read_text(encoding="utf-8")
        all_functions = set(
            re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{", dev_init, re.M)
        )

        def audit(unit: str, text: str, exemptions: dict[str, str]) -> None:
            # The missing set must equal the exemption set exactly:
            # an unguarded absent command fails, and so does an
            # exemption reality no longer needs (it would otherwise
            # mask a future unguarded call of the same name).
            invoked_absent = {
                word
                for word in invoked_commands(text, all_functions)
                if "/" not in word
            } - enabled
            if invoked_absent != set(exemptions):
                offenders[unit] = {
                    "unguarded": sorted(invoked_absent - set(exemptions)),
                    "stale_exemptions": sorted(set(exemptions) - invoked_absent),
                }

        for name in DEV_INIT_STAGE1_FUNCTIONS:
            audit(
                f"{DEV_INIT} (stage-1 {name})",
                function_body(dev_init, name),
                DEV_INIT_STAGE1_EXEMPTIONS.get(name, {}),
            )
        prologue = "trap 'maintenance_shell" + dev_init.split(
            "\ntrap 'maintenance_shell", 1
        )[1].split("select_development_rootfs", 1)[0]
        audit(f"{DEV_INIT} (prologue)", prologue, {})
        # The remaining top-level code, sliced from the
        # function-stripped text so function bodies are not
        # double-audited here: the header before the trap (globals,
        # the BOOT_SPLASH case) and the post-selection segment after
        # the select_development_rootfs call, which still executes
        # on this rootfs on the seed/fallback paths.
        top_level = top_level_text(dev_init)
        header = top_level.split("trap 'maintenance_shell", 1)[0]
        audit(f"{DEV_INIT} (prologue header)", header, {})
        post_selection = top_level.split("\nselect_development_rootfs\n", 1)[1]
        audit(
            f"{DEV_INIT} (prologue post-selection)",
            post_selection,
            DEV_INIT_PROLOGUE_REST_EXEMPTIONS,
        )
        self.assertEqual(offenders, {})

    def test_dev_init_stage1_exemption_guards_hold(self):
        # The exemptions are only as true as the guards they cite; pin
        # those guards so an edit that removes one fails here instead
        # of silently voiding the exemption it justified.
        self.assertLessEqual(
            set(DEV_INIT_STAGE1_EXEMPTIONS), set(DEV_INIT_STAGE1_FUNCTIONS)
        )
        dev_init = (ROOT / DEV_INIT).read_text(encoding="utf-8")
        swap = function_body(dev_init, "provision_swap_resume")
        handoff = function_body(dev_init, "record_boot_handoff")
        # The command -v gate the swap exemptions rest on must keep
        # listing exactly the gated tools, ahead of the first use.
        self.assertIn("for tool in fallocate mkswap swapon blkid; do", swap)
        self.assertIn('command -v "$tool"', swap)
        self.assertLess(
            swap.index("for tool in fallocate"),
            swap.index("fallocate -l"),
            "the command -v gate must precede the first gated use",
        )
        # df's cited shape: a pipeline whose last stage is awk.
        self.assertIn('df -Pk "$STATE_DIR" 2>/dev/null | awk', swap)
        # Every bare rm call site in the exempting functions carries
        # its `|| true`; every bare git call site in the handoff
        # carries its `|| printf 'unknown'` fallback.
        for body in (swap, handoff):
            for line in body.splitlines():
                if re.search(r"(?<![\w/-])rm\s+-", line):
                    self.assertIn("|| true", line, line)
        for line in handoff.splitlines():
            if re.search(r"(?<![\w/-])git\s+-", line):
                self.assertIn("|| printf 'unknown'", line, line)

    def test_dev_init_prologue_rest_guards_hold(self):
        # The post-selection exemptions are only as true as the
        # guards they cite; pin those guards, the segment boundary
        # the audit slices on, and the header's one command the
        # extractor cannot see (see below), so none of them can
        # silently stop being true.
        dev_init = (ROOT / DEV_INIT).read_text(encoding="utf-8")
        top_level = top_level_text(dev_init)
        # The selection call stands alone on its line in the
        # top-level text exactly once: that line is the boundary
        # between the F229 prologue slice and the segment audited
        # here, and the segment runs to the final maintenance_shell.
        self.assertEqual(
            len(re.findall(r"^select_development_rootfs$", top_level, re.M)),
            1,
        )
        header, post_selection = (
            top_level.split("trap 'maintenance_shell", 1)[0],
            top_level.split("\nselect_development_rootfs\n", 1)[1],
        )
        self.assertIn(
            "record_boot_handoff recovery-no-checkout", post_selection
        )
        self.assertEqual(
            [line for line in post_selection.splitlines() if line.strip()][-1],
            "maintenance_shell",
        )
        # Every bare git call site in the segment carries one of the
        # two cited guards: `|| true` inside the substitution, or a
        # non-final slot in the `if` condition's `&&` chain (the
        # line ends with `&&`). Every bare rm call site is `|| true`.
        for line in post_selection.splitlines():
            if re.search(r"(?<![\w/-])git\s+-", line):
                self.assertTrue(
                    "|| true" in line or line.rstrip().endswith("&&"),
                    line,
                )
            if re.search(r"(?<![\w/-])rm\s+-", line):
                self.assertIn("|| true", line, line)
        # The header's BOOT_SPLASH case reads the cmdline with cat
        # inside a quoted command substitution in the case subject;
        # the extractor's segmenter cannot see through the nested
        # quotes, so pin the call's shape and its applet coverage
        # explicitly instead of trusting the empty extraction.
        self.assertIn('cat "$CMDLINE_FILE"', header)
        self.assertIn("cat", configured_applets())

    def test_invoked_applets_are_build_proven(self):
        # An applet the scripts invoke must also sit in REQUIRED_APPLETS,
        # or the build's --list proof never vouches for it.
        proven = required_applets()
        offenders = {}
        for relative in INITRAMFS_SCRIPTS:
            text = (ROOT / relative).read_text(encoding="utf-8")
            missing = busybox_forms(text) - proven
            if missing:
                offenders[relative] = sorted(missing)
        dev_init = (ROOT / DEV_INIT).read_text(encoding="utf-8")
        missing = busybox_forms(dev_init) - proven - DEV_INIT_BASE_CONTEXT_BB
        if missing:
            offenders[DEV_INIT] = sorted(missing)
        self.assertEqual(offenders, {})

    def test_guided_recovery_default_tools_have_applets(self):
        # The guided flow defaults to bare dd / sha256sum on this rootfs.
        text = (ROOT / "bootstrap/recovery/guided-recovery").read_text(encoding="utf-8")
        defaults = set(re.findall(r"ORDAX_GR_(?:DD|SHA256SUM):-([a-z0-9_-]+)\}", text))
        self.assertEqual(defaults, {"dd", "sha256sum"})
        self.assertLessEqual(defaults, configured_applets())
        self.assertLessEqual(defaults, required_applets())

    def test_fractional_sleep_requires_fancy_sleep(self):
        fractional = []
        for relative in INITRAMFS_SCRIPTS:
            text = (ROOT / relative).read_text(encoding="utf-8")
            if re.search(r"(?<![\w-])sleep\s+\d+\.\d+", text):
                fractional.append(relative)
        if fractional:
            self.assertEqual(
                requested_config().get("CONFIG_FEATURE_FANCY_SLEEP"),
                "y",
                f"fractional sleep invoked by {fractional} requires "
                "CONFIG_FEATURE_FANCY_SLEEP=y (BusyBox sleep rejects "
                "fractional arguments without it)",
            )

    def test_shell_feature_gates(self):
        config = requested_config()
        offenders = {}
        for relative in [*INITRAMFS_SCRIPTS, DEV_INIT]:
            text = _code_lines((ROOT / relative).read_text(encoding="utf-8"))
            for label, pattern, symbols in GATED_FEATURES:
                if pattern.search(text):
                    missing = [s for s in symbols if config.get(s) != "y"]
                    if missing:
                        offenders.setdefault(relative, []).append(
                            f"{label} requires {', '.join(missing)}=y")
            for label, pattern in FORBIDDEN_FEATURES:
                if pattern.search(text):
                    offenders.setdefault(relative, []).append(
                        f"{label}: BusyBox ash does not provide this "
                        "at any config")
        self.assertEqual(offenders, {})

    def test_config_and_required_applets_agree(self):
        # Drift either way breaks the guarantee: a configured applet the
        # build never proves, or a proven applet the config never sets.
        self.assertEqual(configured_applets(), required_applets())


if __name__ == "__main__":
    unittest.main()
