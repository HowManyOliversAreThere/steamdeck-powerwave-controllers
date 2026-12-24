#!/usr/bin/env python3
"""Re-send player lights to Switch Pro-style Bluetooth controllers.

The kernel sets the lights as a controller connects, but Powerwave controllers
don't act on it and keep flashing. This repeats the same pattern shortly after.
"""
import glob
import os
import select
import time

HID_ID = "0005:0000057E:00002009"
SETTLE = 3     # seconds to let a new connection finish starting up
INTERVAL = 2   # seconds between checks
NEUTRAL_RUMBLE = bytes.fromhex("0001404000014040")
SET_LIGHTS = 0x30


def packet(counter, pattern):
    return bytes([0x01, counter & 15]) + NEUTRAL_RUMBLE + bytes([SET_LIGHTS, pattern])


def acknowledged(report):
    return len(report) > 14 and report[0] == 0x21 and report[13] & 0x80 and report[14] == SET_LIGHTS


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


def set_lights(node, pattern):
    fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
    try:
        for counter in range(4):
            os.write(fd, packet(counter, pattern))
            end = time.monotonic() + 0.6
            while time.monotonic() < end:
                if select.select([fd], [], [], 0.1)[0] and acknowledged(os.read(fd, 512)):
                    return True
    finally:
        os.close(fd)
    return False


def main():
    first_seen, done = {}, {}
    while True:
        now, current = time.monotonic(), controllers()
        first_seen = {d: first_seen.get(d, now) for d in current}
        done = {d: p for d, p in done.items() if d in current}
        for device, (node, pattern) in current.items():
            if done.get(device) == pattern or now - first_seen[device] < SETTLE:
                continue
            try:
                ok = set_lights(node, pattern)
            except OSError as e:
                print(f"{device}: {e}", flush=True)
                continue
            if ok:
                done[device] = pattern
            print(f"{device}: lights {pattern:04b} {'set' if ok else 'not acknowledged'}", flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
