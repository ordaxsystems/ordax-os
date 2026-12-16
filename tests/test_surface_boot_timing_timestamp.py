#!/usr/bin/env python3
"""S1: Surface loading markers must carry a boot-timing timestamp.

The markers in ordax_browser_host.py (surface-page-load-*,
surface-first-run-welcome-rendered) used to be emitted with no stamp,
so the dev-init -> Surface -> first-paint stretch had no duration on
physical hardware. The host module imports GTK/WebKit, so the pure
helpers are executed straight from its AST (they depend only on re
and the fixed event vocabulary) and the wiring is checked as a source
contract, mirroring test_boot_timing_stage_contract.py's approach.

The load-finished stamp is also persisted: the host appends its
surface_page_load_finished stage to this boot's ordax.boot-timing/1
record (append_surface_boot_timing_stage), closing the post-handoff
stretch in the same file the initramfs started.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HOST = (ROOT / "system/surface/runtime/ordax_browser_host.py").read_text(
    encoding="utf-8")

_WANTED_ASSIGN = {"OWNER_GRAPHICS_PROBE_EVENTS", "SURFACE_BOOT_UPTIME_RE",
                  "SURFACE_PAGE_LOAD_FINISHED_TIMING_STAGE",
                  "BOOT_TIMING_PATH_IN_RUNTIME"}
_WANTED_FUNCS = {"surface_boot_uptime", "surface_boot_timing_line",
                 "append_surface_boot_timing_stage"}


def _load_helpers():
    tree = ast.parse(HOST)
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in _WANTED_ASSIGN
                for t in node.targets):
            nodes.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in _WANTED_FUNCS:
            nodes.append(node)
    found = {getattr(n, "name", None) for n in nodes}
    assert _WANTED_FUNCS <= found, f"helpers missing from host source: {found}"
    namespace = {"re": re, "os": os}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "host", "exec"),
         namespace)
    return namespace


H = _load_helpers()
TIMING_LINE_RE = re.compile(r"^([a-z][a-z0-9-]*)\t([0-9]+\.[0-9]+)$")
CITED_MARKERS = (
    "surface-page-load-started",
    "surface-page-load-committed",
    "surface-page-load-finished",
    "surface-page-load-failed",
    "surface-first-run-welcome-rendered",
)


class SurfaceBootTimingTimestampTests(unittest.TestCase):
    def test_uptime_reads_first_field_in_boot_timing_format(self):
        with tempfile.NamedTemporaryFile(
                "w", encoding="ascii", delete=False) as handle:
            handle.write("80.91 481.20\n")
            path = handle.name
        self.assertEqual(H["surface_boot_uptime"](path), "80.91")

    def test_uptime_is_fail_soft_on_missing_or_malformed_input(self):
        self.assertEqual(H["surface_boot_uptime"]("/nonexistent/uptime"), "")
        with tempfile.NamedTemporaryFile(
                "w", encoding="ascii", delete=False) as handle:
            handle.write("1.2.3 bogus\n")
            path = handle.name
        self.assertEqual(H["surface_boot_uptime"](path), "")

    def test_every_cited_marker_gets_a_record_shaped_stamp(self):
        for event in CITED_MARKERS:
            with self.subTest(event=event):
                self.assertIn(event, H["OWNER_GRAPHICS_PROBE_EVENTS"])
                line = H["surface_boot_timing_line"](event, "80.91")
                match = TIMING_LINE_RE.fullmatch(line)
                self.assertIsNotNone(match, line)
                self.assertEqual(match.group(1), event)
                self.assertEqual(float(match.group(2)), 80.91)

    def test_invalid_stamp_falls_back_to_bare_marker_never_fails(self):
        for bad in ("", "abc", "1.2.3", ".5", "5.", "-1.0"):
            with self.subTest(bad=bad):
                self.assertEqual(
                    H["surface_boot_timing_line"](
                        "surface-page-load-finished", bad),
                    "surface-page-load-finished")

    def test_unknown_event_is_rejected(self):
        with self.assertRaises(ValueError):
            H["surface_boot_timing_line"]("surface-page-content-leak", "1.00")

    def test_record_method_stamps_once_and_shares_it_with_serial_probe(self):
        match = re.search(
            r"def record_surface_loading_event\(self, event: str\) -> None:\n"
            r"(.*?)\n    def ", HOST, re.S)
        self.assertIsNotNone(match)
        body = match.group(1)
        self.assertEqual(body.count("surface_boot_timing_line(event)"), 1)
        self.assertIn('f"ordax-browser-host: {timing_line}"', body)
        self.assertIn("event, timing_line)", body)
        # The serial probe emits the same stamped line, not the bare event.
        self.assertIn('f"ORDAX_OWNER_WEBKIT_EVENT={line}"', HOST)

    def test_append_stage_persists_one_line_in_record_shape(self):
        stage = H["SURFACE_PAGE_LOAD_FINISHED_TIMING_STAGE"]
        self.assertEqual(stage, "surface_page_load_finished")
        self.assertTrue(
            H["BOOT_TIMING_PATH_IN_RUNTIME"].endswith("/boot-timing.tsv"))
        with tempfile.TemporaryDirectory() as folder:
            record = Path(folder) / "boot-timing.tsv"
            record.write_text(
                "ordax.boot-timing/1\nsurface_handoff\t4.30\n",
                encoding="ascii")
            self.assertTrue(
                H["append_surface_boot_timing_stage"](stage, str(record)))
            lines = record.read_text(encoding="ascii").splitlines()
            self.assertEqual(len(lines), 3)
            match = re.fullmatch(
                r"surface_page_load_finished\t([0-9]+\.[0-9]+)", lines[2])
            self.assertIsNotNone(match, lines[2])

    def test_append_stage_never_creates_a_missing_record(self):
        # The initramfs owns record creation (Owner Development only);
        # the host appends to an existing record or stays silent.
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "boot-timing.tsv"
            self.assertFalse(
                H["append_surface_boot_timing_stage"](
                    H["SURFACE_PAGE_LOAD_FINISHED_TIMING_STAGE"],
                    str(missing)))
            self.assertFalse(missing.exists())

    def test_boot_timing_wiring_is_owner_development_and_once(self):
        match = re.search(
            r"def record_surface_boot_timing\(self\) -> None:\n"
            r"(.*?)\n    def ", HOST, re.S)
        self.assertIsNotNone(match)
        body = match.group(1)
        self.assertIn("surface_boot_timing_recorded", body)
        self.assertIn('!= "owner-development"', body)
        self.assertIn("append_surface_boot_timing_stage", body)
        self.assertIn("self.record_surface_boot_timing()", HOST)


if __name__ == "__main__":
    unittest.main()
