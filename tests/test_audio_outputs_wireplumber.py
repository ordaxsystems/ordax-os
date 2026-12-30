"""Volume control on a runtime that has PipeWire but no pactl."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "system/surface/runtime/audio_outputs.py"
_spec = importlib.util.spec_from_file_location("audio_outputs_wp", SOURCE)
audio = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audio)
SINK = "alsa_output.pci-0000_00_0e.0.analog-stereo"
MIC = "alsa_input.pci-0000_00_0e.0.analog-stereo"


class Graph:
    """pw-dump and wpctl over the graph read from the LOG-A143."""

    def __init__(self):
        self.state = {48: [1.0, False], 49: [1.0, False]}
        self.environment = None

    def node(self, ident, kind, name):
        gain, mute = self.state[ident]
        return {"id": ident, "type": "PipeWire:Interface:Node", "info": {
            "props": {"media.class": kind, "node.name": name, "node.description": "Built-in Audio Analog Stereo",
                      "device.class": "sound", "device.api": "alsa"},
            "params": {"Props": [{"mute": mute, "channelVolumes": [gain, gain]}, {"params": []}]}}}

    def __call__(self, command, **options):
        self.environment = options["env"]
        tool, arguments = Path(command[0]).name, command[1:]
        output = ""
        if tool == "pw-dump":
            output = json.dumps([
                self.node(48, "Audio/Sink", SINK), self.node(49, "Audio/Source", MIC),
                {"id": 39, "type": "PipeWire:Interface:Metadata", "metadata": [
                    {"key": "default.audio.sink", "value": {"name": SINK}},
                    {"key": "default.audio.source", "value": {"name": MIC}}]}])
        elif arguments[0] == "set-volume":
            self.state[int(arguments[1])][0] = (int(arguments[2].rstrip("%")) / 100) ** 3
        elif arguments[0] == "set-mute":
            self.state[int(arguments[1])][1] = arguments[2] == "1"
        return subprocess.CompletedProcess(command, 0, output, "")


class WirePlumberProviderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for name in ("pw-dump", "wpctl"):
            tool = Path(temporary.name) / name
            tool.write_text("#!/bin/sh\n")
            tool.chmod(0o755)
        self.graph = Graph()
        self.provider = audio.PipeWirePulseOutputProvider(runner=self.graph, environ={"PATH": temporary.name})

    def test_reads_the_real_output_and_microphone(self):
        snapshot = self.provider.read()
        self.assertTrue(snapshot["available"], snapshot)
        self.assertEqual(snapshot["defaultOutputId"], SINK)
        self.assertEqual(snapshot["outputs"][0]["volumePercent"], 100)
        self.assertEqual(snapshot["defaultInputId"], MIC)
        self.assertEqual(self.graph.environment["PIPEWIRE_RUNTIME_DIR"], "/run/ordax-surface/audio")

    def test_every_level_is_confirmed_exactly(self):
        for level in range(0, 101):
            self.assertEqual(self.provider.set_volume(SINK, level)["outputs"][0]["volumePercent"], level)

    def test_mute_default_and_microphone(self):
        self.assertTrue(self.provider.set_muted(SINK, True)["outputs"][0]["muted"])
        self.assertFalse(self.provider.set_volume(SINK, 40)["outputs"][0]["muted"])
        self.assertEqual(self.provider.set_default_output(SINK)["defaultOutputId"], SINK)
        self.assertEqual(self.provider.set_input_volume(MIC, 55)["inputs"][0]["volumePercent"], 55)
        self.assertTrue(self.provider.set_input_muted(MIC, True)["inputs"][0]["muted"])
        self.assertEqual(self.provider.set_default_input(MIC)["defaultInputId"], MIC)

    def test_pactl_reaches_the_audio_session_from_outside_it(self):
        with tempfile.TemporaryDirectory() as directory:
            tool = Path(directory) / "pactl"
            tool.write_text("#!/bin/sh\n")
            tool.chmod(0o755)
            provider = audio.PipeWirePulseOutputProvider(environ={"PATH": directory})
            self.assertEqual(provider.environ["PULSE_SERVER"], "unix:/run/ordax-surface/audio/pulse/native")
            provider = audio.PipeWirePulseOutputProvider(environ={"PATH": directory, "PULSE_SERVER": "unix:/x"})
            self.assertEqual(provider.environ["PULSE_SERVER"], "unix:/x")

    def test_without_tools_it_says_so(self):
        provider = audio.PipeWirePulseOutputProvider(runner=self.graph, environ={"PATH": "/nao/existe"})
        self.assertEqual(provider.read()["reason"], "provider-missing")


if __name__ == "__main__":
    unittest.main()
