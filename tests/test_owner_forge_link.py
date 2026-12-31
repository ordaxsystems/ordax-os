"""Pairing and link of the Owner Development USB with the owner's Forge."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
KEY = "fd_test_only_key"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


link = load("ordax_forge_link", "system/services/mcp-agent/forge_link.py")
pairing = load("ordax_owner_remote_access", "system/surface/runtime/owner_remote_access.py")


class Plain:
    """Stands for TLS: the frame protocol is what is under test."""
    def wrap_socket(self, raw, server_hostname):
        return raw


class Relay:
    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]

    def accept(self, status="101 Switching Protocols"):
        self.sock, _ = self.listener.accept()
        self.sock.settimeout(20)
        self.stream = self.sock.makefile("rb")
        self.request = b""
        while not self.request.endswith(b"\r\n\r\n"):
            self.request += self.stream.readline()
        nonce = self.request.split(b"Sec-WebSocket-Key: ")[1].split(b"\r\n")[0].decode()
        accept = base64.b64encode(hashlib.sha1(
            (nonce + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.sock.sendall(f"HTTP/1.1 {status}\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())

    def send(self, payload, opcode=1, final=True):
        size = len(payload)
        head = bytes([(0x80 if final else 0) | opcode])
        head += bytes([size]) if size < 126 else b"\x7e" + struct.pack("!H", size)
        self.sock.sendall(head + payload)

    def call(self, **message):
        self.send(json.dumps(message).encode())

    def receive(self):
        first, second = self.stream.read(2)
        assert second & 0x80, "client frames must be masked"
        size = second & 0x7F
        if size == 126:
            size = struct.unpack("!H", self.stream.read(2))[0]
        elif size == 127:
            size = struct.unpack("!Q", self.stream.read(8))[0]
        mask = self.stream.read(4)
        data = bytes(byte ^ mask[index % 4] for index, byte in enumerate(self.stream.read(size)))
        return first & 0x0F, data

    def result(self):
        while True:
            _, data = self.receive()
            message = json.loads(data)
            if message["type"] == "result":
                return message


class ForgeLinkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state/ordax/forge"
        for name, value in (("STATE", self.state), ("DEVICE_FILE", self.state / "device.json"),
                            ("FROZEN_FILE", self.state / "frozen"), ("SCREEN_FILE", self.state / "screen"), ("HOST_ROOT", self.root),
                            ("STATUS_FILE", self.root / "status.json")):
            patch = mock.patch.object(link, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def connect(self):
        relay = Relay()
        self.addCleanup(relay.listener.close)
        device = {"relayUrl": f"https://127.0.0.1:{relay.port}", "name": "OrdaX USB", "key": KEY}
        pairing.store(device, self.state)
        machine = link.Machine(KEY)
        # The host shell needs root and a chroot; the protocol does not.
        machine.spawn = lambda command, cwd=None: link.subprocess.Popen(
            ["/bin/sh", "-c", command], stdout=-1, stderr=-1, start_new_session=True)
        codes = []
        thread = threading.Thread(target=lambda: codes.append(link.serve(device, machine, Plain())))
        thread.start()
        relay.accept()
        self.addCleanup(thread.join, 10)
        self.addCleanup(relay.send, struct.pack("!H", 1000), 8)
        return relay

    def test_calls_run_and_the_key_never_leaves(self):
        relay = self.connect()
        self.assertIn(f"Authorization: Bearer {KEY}".encode(), relay.request)
        state = json.loads(relay.receive()[1])
        self.assertTrue(state["state"]["access"]["allowed"])
        text = json.dumps({"type": "call", "id": "1", "tool": "shell.run",
                           "args": {"command": f"echo olá {KEY}; exit 3"}}).encode()
        relay.send(text[:20], final=False)
        relay.send(b"", opcode=9)
        relay.send(text[20:], opcode=0)
        self.assertEqual(relay.receive()[0], 10)
        answer = relay.result()
        self.assertEqual((answer["id"], answer["result"]["code"], answer["result"]["stdout"]),
                         ("1", 3, "olá [segredo]\n"))
        relay.call(type="call", id="2", tool="fs.read", args={"path": "/state/ordax/forge/device.json"})
        self.assertEqual(relay.result()["error"]["code"], "path_sensitive")
        (self.root / "alias").symlink_to(self.state)
        relay.call(type="call", id="3", tool="fs.read", args={"path": "/alias/device.json"})
        self.assertEqual(relay.result()["error"]["code"], "path_sensitive")
        relay.call(type="call", id="4", tool="fs.delete", args={"path": "/x"})
        self.assertFalse(relay.result()["ok"])

    def test_the_screen_is_the_owners_and_only_after_a_yes_here(self):
        relay = self.connect()
        self.assertEqual(json.loads(relay.receive()[1])["state"]["tela"], 0)
        for caller in ({}, {"role": "client"}, {"role": "manager"}):
            for tool in ("tela.ver", "tela.mexer"):
                relay.call(type="call", id="1", tool=tool, args={}, caller=caller)
                self.assertEqual(relay.result()["error"]["code"], "forbidden")
        relay.call(type="call", id="2", tool="tela.ver", args={}, caller={"role": "owner"})
        self.assertIn("Libere primeiro", relay.result()["error"]["message"])
        pairing.allow_screen(True, self.state)
        relay.call(type="call", id="3", tool="tela.mexer", args={"acao": "tecla", "tecla": "f4"}, caller={"role": "owner"})
        self.assertIn("Tecla inválida", relay.result()["error"]["message"])
        pairing.forget(self.state)
        self.assertFalse((self.state / "screen").exists())

    def test_remote_stop_kills_work_and_only_the_owner_releases(self):
        relay = self.connect()
        relay.call(type="call", id="1", tool="shell.run", args={"command": "sleep 60"})
        time.sleep(0.5)
        relay.call(type="control", action="freeze", by="dono")
        self.assertEqual(relay.result()["result"]["signal"], "SIGKILL")
        self.assertTrue((self.state / "frozen").exists())
        relay.call(type="control", action="unfreeze")
        relay.call(type="call", id="2", tool="shell.run", args={"command": "true"})
        self.assertEqual(relay.result()["error"]["code"], "agent_frozen")

    def test_the_owners_order_from_another_device_runs_once_and_no_ai_may_send_it(self):
        relay = self.connect()
        self.assertEqual(json.loads(relay.receive()[1])["state"]["pedido"], 1)
        remote = link.owner_ask_remote
        room = self.root / "room"
        order = {"id": "pap_1", "texto": "abre o youtube", "de": "Celular", "aqui": "no Notebook"}
        real = remote.deliver
        with mock.patch.object(remote, "deliver", lambda args: real(args, room=room, take_seconds=2, total_seconds=4)):
            for caller in (None, {"role": "client"}, {"role": "manager"}):
                relay.call(type="call", id="0", tool="pedido.local", args=order, caller=caller)
                self.assertEqual(relay.result()["error"]["code"], "forbidden")
            owner = {"role": "owner"}
            relay.call(type="call", id="1", tool="pedido.local", args=order, caller=owner)
            got = remote.take(room=room, wait_seconds=5)
            self.assertEqual(got, {"id": "pap_1", "text": "abre o youtube", "from": "Celular", "at": "no Notebook"})
            self.assertTrue(remote.answer("pap_1", True, True, "Abri youtube no Notebook.", room=room))
            self.assertEqual(relay.result()["result"], {"entendeu": True, "feito": True, "texto": "Abri youtube no Notebook."})
            relay.call(type="call", id="2", tool="pedido.local", args=order, caller=owner)
            self.assertIn("não é repetido", relay.result()["error"]["message"])
            relay.call(type="control", action="freeze", by="dono")
            relay.receive()
            relay.call(type="call", id="3", tool="pedido.local", args={**order, "id": "pap_2"}, caller=owner)
            self.assertEqual(relay.result()["error"]["code"], "agent_frozen")
            self.assertIsNone(remote.take(room=room, wait_seconds=0))

    def test_a_revoked_key_is_told_apart_from_a_network_failure(self):
        for status, error in (("401 Unauthorized", link.Refused), ("503 Busy", ConnectionError)):
            relay = Relay()
            thread = threading.Thread(target=relay.accept, args=(status,))
            thread.start()
            with self.assertRaises(error):
                link.WebSocket(f"https://127.0.0.1:{relay.port}/v1/agent", KEY, Plain())
            thread.join()
            relay.listener.close()

    def test_a_dropped_copy_gets_its_own_identity_and_the_old_key_survives_a_failure(self):
        device = {"relayUrl": "https://relay.example", "name": "OrdaX USB", "key": KEY}
        pairing.store(device, self.state)

        def full(_request, timeout):
            raise urllib.error.HTTPError("u", 403, "", {}, io.BytesIO(b"{}"))
        with self.assertRaises(OSError):
            link.split_identity(device, full)
        self.assertEqual(link.load_device(), device)

        def split(request, timeout):
            self.assertEqual(request.full_url, "https://relay.example/v1/devices/separar")
            self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
            self.assertEqual(json.loads(request.data), {"name": pairing.device_name()})
            return io.BytesIO(json.dumps({"device": {"id": "dev_2", "name": "OrdaX PC B75"},
                                          "key": {"secret": "nova"}}).encode())
        self.assertEqual(link.split_identity(device, split), "OrdaX PC B75")
        self.assertEqual(link.load_device()["key"], "nova")
        self.assertEqual((self.state / "device.json").stat().st_mode & 0o777, 0o600)

    def test_only_a_copy_on_another_computer_counts(self):
        proc = self.root / "proc"
        for pid, words in ((str(os.getpid()), b"python3\0/x/forge_link.py\0"), ("99998", b"cat\0notes\0")):
            (proc / pid).mkdir(parents=True)
            (proc / pid / "cmdline").write_bytes(words)
        self.assertFalse(link.another_copy_here(proc))
        (proc / "99999").mkdir()
        (proc / "99999/cmdline").write_bytes(b"/usr/bin/python3\0/srv/x/forge_link.py\0")
        self.assertTrue(link.another_copy_here(proc))

    def test_an_unpaired_stick_runs_nothing(self):
        self.assertEqual(link.main(), 0)
        self.assertEqual(json.loads((self.root / "status.json").read_text())["status"], "not-paired")


class PairingTests(unittest.TestCase):
    def answer(self, body):
        def opener(request, timeout):
            self.sent = json.loads(request.data)
            return io.BytesIO(json.dumps(body).encode())
        return opener

    def test_device_code_is_stored_privately(self):
        device = pairing.redeem(" abcd-1234 ", "https://relay.example", self.answer(
            {"kind": "device", "device": {"id": "dev_1", "name": "OrdaX USB"}, "key": {"secret": KEY}}))
        self.assertEqual(self.sent, {"code": "ABCD-1234", "deviceName": pairing.device_name(), "nomeado": False,
                                     "tipo": "notebook" if pairing.portable() else "computador", "marca": pairing.machine_mark()})
        pairing.redeem("ABCD1234", opener=self.answer(
            {"kind": "device", "device": {"name": "Computador Casa", "id": "d"}, "key": {"secret": "k"}}), name=" Computador Casa ")
        self.assertEqual((self.sent["deviceName"], self.sent["nomeado"]), ("Computador Casa", True))
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "forge"
            pairing.store(device, state)
            self.assertEqual((state / "device.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(state.stat().st_mode & 0o777, 0o700)
            self.assertTrue(pairing.describe(state, state / "none")[0])
            pairing.forget(state)
            self.assertFalse(pairing.describe(state, state / "none")[0])

    def test_the_mark_is_of_the_hardware_and_says_nothing_about_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            machine, net = Path(temporary) / "id", Path(temporary) / "net"
            machine.mkdir(); net.mkdir()
            mark = lambda: pairing.machine_mark(machine, net)
            (machine / "board_serial").write_text("To be filled by O.E.M.\n")
            (machine / "product_uuid").write_text("00000000-0000-0000-0000-000000000000\n")
            self.assertEqual(mark(), "")  # nothing of its own: never confused with another
            (machine / "product_uuid").write_text("03000200-0400-0500-0006-000700080009\n")
            shared = mark()
            for name, bus, address in (("eth0", "pci0", "aa:bb:cc:dd:ee:01"), ("eth1", "usb1", "aa:bb:cc:dd:ee:02")):
                (Path(temporary) / bus / name).mkdir(parents=True); (net / name).mkdir()
                (net / name / "device").symlink_to(Path(temporary) / bus / name)
                (net / name / "address").write_text(address + "\n")
            wired = mark()
            self.assertRegex(wired, r"^[0-9a-f]{32}$"); self.assertNotEqual(wired, shared)
            (net / "eth1" / "address").write_text("aa:bb:cc:dd:ee:99\n")
            self.assertEqual(mark(), wired)  # an adapter that comes and goes is not the computer

    def test_two_computers_never_share_a_name(self):
        def machine(root, **items):
            for name, value in items.items():
                (Path(root) / name).write_text(value + "\n", encoding="utf-8")
            return pairing.device_name(Path(root))
        with tempfile.TemporaryDirectory() as notebook, tempfile.TemporaryDirectory() as desktop:
            names = (machine(notebook, chassis_type="10", product_name="LOG-A143"),
                     machine(desktop, chassis_type="3", product_name="To be filled by O.E.M.", board_name="B75"))
        self.assertEqual(names, ("OrdaX Notebook LOG-A143", "OrdaX PC B75"))
        self.assertEqual(pairing.device_name(Path("/nonexistent")), "OrdaX PC")

    def test_wrong_codes_explain_themselves(self):
        with self.assertRaisesRegex(ValueError, "8 letras"):
            pairing.redeem("123")
        with self.assertRaisesRegex(ValueError, "código é de IA"):
            pairing.redeem("ABCD1234", opener=self.answer({"kind": "client", "key": {"secret": "x"}}))

        def refused(_request, timeout):
            raise urllib.error.HTTPError("u", 400, "", {}, io.BytesIO(
                b'{"error":{"message":"C\\u00f3digo de pareamento vencido."}}'))
        with self.assertRaisesRegex(ValueError, "vencido"):
            pairing.redeem("ABCD1234", opener=refused)

    def test_no_file_no_process(self):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        body = launcher.split("\nsupervise_forge_link() {", 1)[1].split("\n}\n", 1)[0]
        self.assertLess(body.index('[ -s "$STATE_ROOT/forge/device.json" ] || return 0'), body.index("chroot"))


if __name__ == "__main__":
    unittest.main()
