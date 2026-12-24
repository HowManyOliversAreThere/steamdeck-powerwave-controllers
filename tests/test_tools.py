import contextlib
import io
import os
import socket
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import controller_test
import pair
import player_lights

ADDRESS = "00:11:22:33:44:55"
# Minimal HID record: handle 0x00010000, class list [0x1124].
RECORD = bytes.fromhex("3510" "0900000a00010000" "0900013503191124")


class Sdp(unittest.TestCase):
    def test_bare_record_is_recognised(self):
        self.assertEqual(pair.broken_hid_record(RECORD), RECORD)

    def test_correct_reply_needs_no_fix(self):
        self.assertIsNone(pair.broken_hid_record(bytes([0x35, len(RECORD)]) + RECORD))

    def test_empty_and_non_hid_replies(self):
        self.assertIsNone(pair.broken_hid_record(b"\x35\x00"))
        self.assertIsNone(pair.broken_hid_record(RECORD[:-2] + b"\x12\x00"))

    def test_truncated_reply(self):
        with self.assertRaises(ValueError):
            pair.broken_hid_record(RECORD[:-1])


class Storage(unittest.TestCase):
    def check(self, base):
        info = pair.load(f"{base}/{ADDRESS}/info")
        self.assertFalse(info.has_section("LinkKey"))
        self.assertEqual(info["General"]["Services"], pair.HID_UUID + ";")
        self.assertEqual(info["DeviceID"]["Product"], "8201")
        cache = pair.load(f"{base}/cache/{ADDRESS}")
        self.assertEqual(cache["ServiceRecords"]["0x00010000"], RECORD.hex().upper())
        self.assertEqual(os.stat(f"{base}/{ADDRESS}/info").st_mode & 0o777, 0o600)
        return info

    def test_new_and_repeated(self):
        with tempfile.TemporaryDirectory() as base:
            pair.store(base, ADDRESS, RECORD)
            pair.store(base, ADDRESS, RECORD)
            self.check(base)

    def test_existing_device_keeps_other_settings(self):
        with tempfile.TemporaryDirectory() as base:
            os.makedirs(f"{base}/{ADDRESS}")
            with open(f"{base}/{ADDRESS}/info", "w") as f:
                f.write("[General]\nName=Pro Controller\nAlias=100% mine\n\n[LinkKey]\nKey=00\n")
            pair.store(base, ADDRESS, RECORD)
            self.assertEqual(self.check(base)["General"]["Alias"], "100% mine")


class Lights(unittest.TestCase):
    def test_reads_pattern(self):
        with tempfile.TemporaryDirectory() as sysfs:
            for node, hid in (("hidraw0", player_lights.HID_ID), ("hidraw1", "0003:000028DE:00001205")):
                device = f"{sysfs}/class/hidraw/{node}/device"
                for n in range(1, 5):
                    os.makedirs(f"{device}/leds/x:green:player-{n}")
                    with open(f"{device}/leds/x:green:player-{n}/brightness", "w") as f:
                        f.write(f"{int(n <= 2)}\n")
                with open(device + "/uevent", "w") as f:
                    f.write(f"DRIVER=nintendo\nHID_ID={hid}\n")
            self.assertEqual(list(player_lights.controllers(sysfs).values()), [("/dev/hidraw0", 3)])

    def test_packet_and_reply(self):
        self.assertEqual(player_lights.packet(17, 3).hex(), "0101" "0001404000014040" "3003")
        self.assertEqual(player_lights.replied_to(b"\x21" + bytes(12) + b"\x80\x30"), 0x30)
        self.assertIsNone(player_lights.replied_to(b"\x30" + bytes(12) + b"\x80\x30"))


class Resending(unittest.TestCase):
    def setUp(self):
        ours, self.pad = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.pad.setblocking(False)
        with mock.patch("os.open", return_value=ours.detach()):
            self.c = player_lights.Controller("pad", "/dev/hidraw4", 1, 0)
        os.set_blocking(self.c.fd, False)

    def tearDown(self):
        self.c.close()
        self.pad.close()

    def step(self, now, *replies):
        """Deliver replies, run one step, and return how many times lights were sent."""
        for command in replies:
            self.pad.send(b"\x21" + bytes(12) + b"\x80" + bytes([command]))
        with contextlib.redirect_stdout(io.StringIO()):
            self.c.step(now)
        sent = 0
        while True:
            try:
                self.assertEqual(self.pad.recv(64)[10:], b"\x30\x01")
                sent += 1
            except BlockingIOError:
                return sent

    def test_sends_once_then_stays_quiet(self):
        self.assertEqual([self.step(0.5), self.step(1), self.step(1.25, 0x30)], [0, 1, 0])
        self.assertEqual([self.step(t) for t in (3, 10, 100)], [0, 0, 0])

    def test_resends_after_other_commands_stop(self):
        self.step(1)
        self.step(1.25, 0x30)
        self.assertEqual(self.step(20, 0x38), 0)
        self.assertEqual(self.step(20.75, 0x30), 0)  # still busy, so wait longer
        self.assertEqual(self.step(21.25), 0)
        self.assertEqual(self.step(21.75), 1)
        self.assertEqual([self.step(22, 0x30), self.step(30)], [0, 0])

    def test_retries_without_a_reply(self):
        self.assertEqual([self.step(1), self.step(1.5), self.step(2)], [1, 0, 1])


class Decode(unittest.TestCase):
    IDLE = bytes.fromhex("30866000800001187f01187f")

    def test_buttons(self):
        self.assertEqual(controller_test.decode(self.IDLE)[0], set())
        for name, index, bit in controller_test.BUTTONS:
            report = bytearray(self.IDLE)
            report[index] |= bit
            self.assertEqual(controller_test.decode(report)[0], {name})

    def test_sticks(self):
        pushes = {"left": "000080", "right": "ff0f80", "down": "000800", "up": "0008ff"}
        for offset, side in ((6, "L"), (9, "R")):
            for direction, value in pushes.items():
                report = bytearray(self.IDLE)
                report[offset:offset + 3] = bytes.fromhex(value)
                self.assertEqual(controller_test.decode(report)[0], {f"{side}-stick {direction}"})


if __name__ == "__main__":
    unittest.main()
