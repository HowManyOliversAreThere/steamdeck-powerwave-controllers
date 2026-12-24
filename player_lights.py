#!/usr/bin/env python3
"""Keep player lights right on Switch Pro-style Bluetooth controllers.

Powerwave controllers go back to flashing when Steam or the kernel sends them
commands, such as when Home is pressed or another controller joins. They reply to
each command, so this listens for replies and then sends the lights again.
"""
import glob
import os
import time

HID_ID = "0005:0000057E:00002009"
QUIET = 1.0    # seconds without other commands before sending the lights
POLL = 0.25    # seconds between reads; the kernel buffers about 0.5s of reports
SCAN = 1.0     # seconds between checks for new controllers
NEUTRAL_RUMBLE = bytes.fromhex("0001404000014040")
SET_LIGHTS = 0x30


def packet(counter, pattern):
    return bytes([0x01, counter & 15]) + NEUTRAL_RUMBLE + bytes([SET_LIGHTS, pattern])


def replied_to(report):
    """Return the command this report replies to, or None for ordinary input."""
    return report[14] if len(report) > 14 and report[0] == 0x21 else None


def controllers(sysfs="/sys"):
    """Return {kernel device name: (hidraw node, light pattern)}."""
    found = {}
    for raw in glob.glob(sysfs + "/class/hidraw/hidraw*"):
        try:
            with open(raw + "/device/uevent") as f:
                if f"HID_ID={HID_ID}" not in f.read().upper().splitlines():
                    continue
            pattern = 0
            for n in range(1, 5):
                for led in glob.glob(f"{raw}/device/leds/*:player-{n}/brightness"):
                    with open(led) as f:
                        pattern |= (int(f.read()) > 0) << (n - 1)
        except (OSError, ValueError):
            continue  # disconnected while we were looking
        if pattern:
            # hidraw numbers get reused; the kernel's device name does not.
            device = os.path.basename(os.path.realpath(raw + "/device"))
            found[device] = ("/dev/" + os.path.basename(raw), pattern)
    return found


def joysticks(sysfs="/sys"):
    """Return every connected joystick, including Steam's virtual ones."""
    # The real path has a unique input number; js numbers get reused.
    return {os.path.realpath(p) for p in glob.glob(sysfs + "/class/input/js*")}


class Controller:
    def __init__(self, name, node, pattern, now):
        self.name, self.pattern = name, pattern
        self.fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        self.counter = 0
        self.stale_since = now  # None once the lights are right
        self.waiting = False    # sent the lights, no reply yet
        self.reasons = {"connected"}

    def close(self):
        os.close(self.fd)

    def stale(self, now, reason):
        self.stale_since, self.waiting = now, False
        self.reasons.add(reason)

    def read(self):
        """Return the commands replied to since the last read."""
        replies = []
        while True:
            try:
                command = replied_to(os.read(self.fd, 512))
            except BlockingIOError:
                return replies
            if command is not None:
                replies.append(command)

    def step(self, now):
        for command in self.read():
            if self.waiting and command == SET_LIGHTS:
                self.waiting, self.stale_since = False, None
                print(f"{self.name}: lights {self.pattern:04b} set after: "
                      + ", ".join(sorted(self.reasons)), flush=True)
                self.reasons.clear()
            else:
                self.stale(now, f"command {command:#04x}")
        if self.stale_since is not None and now - self.stale_since >= QUIET:
            os.write(self.fd, packet(self.counter, self.pattern))
            self.counter += 1
            # No reply by the next QUIET period means send it again.
            self.waiting, self.stale_since = True, now


def rescan(known, now, joined_or_left):
    found = controllers()
    for name in set(known) - set(found):
        known.pop(name).close()
    for name, (node, pattern) in found.items():
        if name not in known:
            try:
                known[name] = Controller(name, node, pattern, now)
            except OSError as e:
                print(f"{name}: {e}", flush=True)
            continue
        if known[name].pattern != pattern:
            known[name].pattern = pattern
            known[name].stale(now, "player changed")
        if joined_or_left:
            known[name].stale(now, "controller joined or left")


def main():
    known, others, next_scan = {}, None, 0
    while True:
        now = time.monotonic()
        if now >= next_scan:
            current = joysticks()
            rescan(known, now, current != others)
            others, next_scan = current, now + SCAN
        for name, controller in list(known.items()):
            try:
                controller.step(now)
            except OSError:  # disconnected
                known.pop(name).close()
        time.sleep(POLL)


if __name__ == "__main__":
    main()
