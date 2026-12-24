#!/usr/bin/env python3
"""Pair Powerwave Switch controllers with a Steam Deck.

These controllers answer Bluetooth service queries (SDP) with a bare record
instead of a list of records. BlueZ rejects that, so it never learns they are
gamepads. This reads the record from the controller, stores it in BlueZ's cache,
then pairs and opens the gamepad connection in one go.

Usage: sudo python3 -I pair.py [ADDRESS ...]
"""
import configparser
import glob
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

ROOT = "/var/lib/bluetooth"
NAME = "Pro Controller"
HID_UUID = "00001124-0000-1000-8000-00805f9b34fb"
HID, PNP = 0x1124, 0x1200
SCAN_SECONDS = 12


# --- SDP -------------------------------------------------------------------

def element(data, pos=0):
    """Return (type, body start, end) of the SDP data element at pos."""
    kind, size = data[pos] >> 3, data[pos] & 7
    pos += 1
    if kind == 0:
        length = 0
    elif size < 5:
        length = 1 << size
    else:
        width = 1 << (size - 5)
        length = int.from_bytes(data[pos:pos + width], "big")
        pos += width
    if pos + length > len(data):
        raise ValueError("truncated SDP data")
    return kind, pos, pos + length


def children(data):
    """Return the raw bytes of each element inside a sequence."""
    kind, pos, end = element(data)
    if kind != 6:
        raise ValueError("not an SDP sequence")
    out = []
    while pos < end:
        stop = element(data, pos)[2]
        out.append(data[pos:stop])
        pos = stop
    return out


def is_hid(record):
    parts = children(record)
    attrs = dict(zip(parts[::2], parts[1::2]))
    classes = attrs.get(b"\x09\x00\x01")
    return bool(classes) and b"\x19" + struct.pack(">H", HID) in children(classes)


def broken_hid_record(reply):
    """Return the HID record if the reply lacks its outer list, else None."""
    parts = children(reply)
    if parts and element(parts[0])[0] == 1 and is_hid(reply):
        return reply
    return None


def sdp_query(address, uuid):
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as s:
        s.settimeout(8)
        s.connect((address, 1))
        data, more = b"", b"\0"
        for tid in range(1, 40):
            body = (b"\x35\x03\x19" + struct.pack(">H", uuid) + b"\x03\xf0"
                    + b"\x35\x05\x0a\x00\x00\xff\xff" + more)
            s.send(struct.pack(">BHH", 6, tid, len(body)) + body)
            reply = s.recv(4096)
            if reply[0] != 7:
                raise ValueError("controller returned an SDP error")
            count = struct.unpack(">H", reply[5:7])[0]
            data += reply[7:7 + count]
            more = reply[7 + count:]
            if more[:1] in (b"", b"\0"):
                return data
    raise ValueError("SDP reply never finished")


def read_record(address):
    # The answers can be swapped: a PnP query may return the HID record.
    for uuid in (PNP, HID):
        record = broken_hid_record(sdp_query(address, uuid))
        if record:
            return record
    return None


# --- BlueZ storage -----------------------------------------------------------

def load(path):
    c = configparser.ConfigParser(interpolation=None, delimiters=("=",), strict=False)
    c.optionxform = str
    c.read(path)
    return c


def save(config, path):
    tmp = path + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        config.write(f, space_around_delimiters=False)
    os.replace(tmp, path)


def section(config, name):
    if not config.has_section(name):
        config.add_section(name)
    return config[name]


def store(base, address, record):
    """Tell BlueZ, under adapter directory base, that address is a gamepad."""
    device = os.path.join(base, address)
    cache = os.path.join(base, "cache")
    os.makedirs(device, mode=0o700, exist_ok=True)
    os.makedirs(cache, mode=0o700, exist_ok=True)

    info = load(os.path.join(device, "info"))
    # Pairing mode makes the controller forget its key, so ours is stale too.
    info.remove_section("LinkKey")
    general = section(info, "General")
    for key, value in (("Name", NAME), ("Class", "0x002508"),
                       ("SupportedTechnologies", "BR/EDR;"), ("Blocked", "false")):
        general.setdefault(key, value)
    general["Trusted"] = "true"
    services = [u for u in general.get("Services", "").split(";") if u]
    general["Services"] = ";".join(dict.fromkeys(services + [HID_UUID])) + ";"
    ids = section(info, "DeviceID")
    ids["Source"], ids["Vendor"], ids["Product"], ids["Version"] = "2", str(0x057E), str(0x2009), "1"

    cached = load(os.path.join(cache, address))
    handle = int.from_bytes(children(record)[1][1:], "big")
    section(cached, "ServiceRecords")["0x%08X" % handle] = record.hex().upper()
    save(cached, os.path.join(cache, address))
    save(info, os.path.join(device, "info"))


# --- Bluetooth control ---------------------------------------------------------

def ctl(*args):
    return subprocess.run(["bluetoothctl", *args], capture_output=True, text=True).stdout


def wait(test, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.3)
    return False


class Session:
    """An open bluetoothctl, which keeps scanning and pairing alive."""

    def __enter__(self):
        self.proc = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE, text=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.say("agent NoInputNoOutput")
        self.say("default-agent")
        return self

    def say(self, command):
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def __exit__(self, *_):
        try:
            self.say("scan off")
            self.say("quit")
            self.proc.wait(5)
        except (subprocess.TimeoutExpired, BrokenPipeError):
            self.proc.kill()


def nearby(address):
    return "RSSI:" in ctl("info", address)


def discover():
    def visible():
        listed = re.findall(r"^Device (\S+) (.+)$", ctl("devices"), re.M)
        return {a for a, name in listed if name.strip() == NAME and nearby(a)}
    found = set()
    with Session() as s:
        s.say("scan bredr")
        end = time.monotonic() + SCAN_SECONDS
        while time.monotonic() < end:
            found |= visible()
            time.sleep(1)
    return sorted(found)


def is_gamepad(address):
    """True once the kernel has created an input device for the controller."""
    for d in glob.glob("/sys/bus/hid/devices/0005:*"):
        try:
            with open(d + "/uevent") as f:
                if address.lower() in f.read().lower() and glob.glob(d + "/input/input*"):
                    return True
        except OSError:
            pass
    return False


def pair(session, address):
    print(f"{address}: waiting for pairing mode...", flush=True)
    session.say("scan bredr")
    if not wait(lambda: nearby(address), 30):
        print("  not found; put it back in pairing mode and run this again")
        return False
    session.say("pair " + address)
    if not wait(lambda: "Paired: yes" in ctl("info", address), 15):
        print("  pairing failed")
        return False
    for _ in range(4):
        session.say("connect " + address)
        if wait(lambda: is_gamepad(address), 4):
            print("  working")
            return True
    print("  paired, but no gamepad appeared")
    return False


def main():
    if os.geteuid():
        sys.exit("Run this with sudo.")
    wanted = [a.upper() for a in sys.argv[1:]]
    if any(not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", a) for a in wanted):
        sys.exit(__doc__)
    adapter = re.search(r"^Controller (\S+)", ctl("show"), re.M)
    if not adapter:
        sys.exit("No Bluetooth adapter found. Is Bluetooth turned on?")

    if not wanted:
        print("Looking for controllers in pairing mode...", flush=True)
    records = {}
    for address in wanted or discover():
        try:
            record = read_record(address)
        except (OSError, ValueError) as e:
            print(f"{address}: could not read its services ({e})")
            continue
        if record:
            records[address] = record
        else:
            print(f"{address}: its services are fine, so it doesn't need this fix")
    if not records:
        sys.exit("Nothing to fix. Check the controllers are flashing, then try again.")

    backup = f"{ROOT}-backup-{time.strftime('%Y%m%d-%H%M%S')}"
    subprocess.run(["systemctl", "stop", "bluetooth"], check=True)
    try:
        shutil.copytree(ROOT, backup)
        os.chmod(backup, 0o700)
        print("Bluetooth settings backed up to", backup)
        for address, record in records.items():
            store(os.path.join(ROOT, adapter[1]), address, record)
    finally:
        subprocess.run(["systemctl", "start", "bluetooth"], check=True)
    wait(lambda: "Powered: yes" in ctl("show"), 10)

    print("If a controller stops flashing before its turn, put it back in pairing mode.")
    with Session() as s:
        working = sum([pair(s, address) for address in records])
    print(f"{working} of {len(records)} working")
    sys.exit(working != len(records))


if __name__ == "__main__":
    main()
