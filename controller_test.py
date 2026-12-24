#!/usr/bin/env python3
"""Live button checklist for Switch Pro-style Bluetooth controllers. Ctrl-C to finish."""
import glob, os, select, sys, time

BUTTONS = [("A",3,8),("B",3,4),("X",3,2),("Y",3,1),("Up",5,2),("Down",5,1),("Left",5,8),("Right",5,4),
           ("L",5,64),("R",3,64),("ZL",5,128),("ZR",3,128),("L-stick click",4,8),("R-stick click",4,4),
           ("Minus",4,1),("Plus",4,2),("Home",4,16),("Capture",4,32)]
STICKS = [f"{s}-stick {d}" for s in "LR" for d in ("left", "right", "down", "up")]
ALL = [b[0] for b in BUTTONS] + STICKS
REACH = 1000  # travel from centre (2048) that counts as a full push

def decode(r):
    held = {n for n, i, bit in BUTTONS if r[i] & bit}
    axes = []
    for o in (6, 9):
        axes += [r[o] | (r[o+1] & 15) << 8, r[o+1] >> 4 | r[o+2] << 4]
    for i, v in enumerate(axes):
        if v < 2048 - REACH: held.add(STICKS[i*2])
        if v > 2048 + REACH: held.add(STICKS[i*2+1])
    return held, axes

def find():
    pads = []
    for h in sorted(glob.glob("/sys/class/hidraw/*")):
        u = dict(l.strip().split("=", 1) for l in open(h + "/device/uevent") if "=" in l)
        if u.get("HID_ID", "").upper() == "0005:0000057E:00002009":
            fd = os.open("/dev/" + os.path.basename(h), os.O_RDONLY | os.O_NONBLOCK)
            pads.append({"fd": fd, "mac": u.get("HID_UNIQ", "?"), "seen": set(), "held": set(), "axes": [2048]*4, "gone": False})
    return pads

def draw(pads):
    out = ["\033[H\033[JPress every button and push each stick fully in all directions. Ctrl-C to finish.\n"]
    for n, p in enumerate(pads, 1):
        out.append(f"Controller {n}  ({p['mac']})  {len(p['seen'])}/{len(ALL)}" + ("  DISCONNECTED" if p["gone"] else ""))
        cells = []
        for b in ALL:
            mark = "\033[7m[x]" if b in p["held"] else "\033[32m[x]" if b in p["seen"] else "[ ]"
            cells.append(f"{mark} {b:<15}\033[0m")
        out += ["  " + "".join(cells[i:i+4]) for i in range(0, len(cells), 4)]
        out.append("  sticks (centre is about 2048):  L %4d,%4d   R %4d,%4d\n" % tuple(p["axes"]))
    print("\n".join(out), flush=True)

def main():
    pads = find()
    if not pads:
        sys.exit("No controllers connected. Press Home on each one, then try again.")
    limit = time.time() + float(sys.argv[1]) if len(sys.argv) > 1 else None
    last = 0
    try:
        while not limit or time.time() < limit:
            live = {p["fd"]: p for p in pads if not p["gone"]}
            if not live: break
            for fd in select.select(list(live), [], [], 0.1)[0]:
                p = live[fd]
                try:
                    r = os.read(fd, 512)
                except BlockingIOError:
                    continue
                except OSError:
                    p["gone"] = True
                    continue
                if len(r) >= 12 and r[0] in (0x21, 0x30):
                    p["held"], p["axes"] = decode(r)
                    p["seen"] |= p["held"]
            if time.time() - last > 0.05:
                draw(pads); last = time.time()
            if all(len(p["seen"]) == len(ALL) for p in pads): break
    except KeyboardInterrupt:
        pass
    draw(pads)
    for n, p in enumerate(pads, 1):
        missing = [b for b in ALL if b not in p["seen"]]
        print(f"Controller {n}:", "everything works" if not missing else "not seen: " + ", ".join(missing))

if __name__ == "__main__":
    main()
