# Powerwave Switch controllers on Steam Deck

Makes Powerwave Switch wireless controllers work over Bluetooth on a Steam Deck.
Tested with two Powerwave Core Wireless Controllers on a Steam Deck OLED running
SteamOS 3.9 (BlueZ 5.87).

It fixes two problems:

- **They pair but never work.** The controller shows up as `Pro Controller` and
  pairs, then disconnects. The Bluetooth log says
  `sdp_extract_seqtype: Unknown sequence type, aborting`.
- **The lights keep searching** after the controller has connected, or start again
  when another controller joins.

This is an unofficial project, not affiliated with Powerwave, Nintendo or Valve.

## Install

In a terminal on the Deck (Desktop Mode, or over SSH):

```sh
git clone https://github.com/HowManyOliversAreThere/steamdeck-powerwave-controllers.git
cd steamdeck-powerwave-controllers
./install.sh
```

This starts the player lights service. It runs as your normal user and needs no
password.

## Pair

Pairing needs sudo. If you have never set a password on the Deck, run `passwd` first.

1. Put the controllers in pairing mode, close to the Deck.
2. Run:

   ```sh
   sudo python3 -I ~/.local/share/powerwave-controllers/pair.py
   ```

3. Wait for `working` next to each controller.

Bluetooth restarts during this, so other devices will drop briefly.

After that, press **Home** to reconnect. Don't use pairing mode again unless you
have to: it makes the controller forget the Deck, and you'll need to repeat these
steps. To pair only one controller, add its Bluetooth address to the command.

The script first copies `/var/lib/bluetooth` to `/var/lib/bluetooth-backup-<time>`.
The copy contains pairing keys and is readable only by root. Delete it once you're happy.

## Test the buttons

```sh
python3 ~/.local/share/powerwave-controllers/controller_test.py
```

This is a live checklist of every button and stick direction. Steam also receives
your presses while it runs.

## How it works

**Pairing.** Bluetooth devices describe their services over SDP. The reply should be
a list of records, but these controllers send a bare record without the outer list.
BlueZ rejects it and never learns that the device is a gamepad. `pair.py` reads the
record from the controller, saves it in BlueZ's cache, then pairs and connects.
Controllers that reply correctly are left alone.

**Lights.** The kernel's `hid-nintendo` driver sets the player lights during
connection, but the controllers don't act on it. The same command works a few seconds
later, so `player_lights.py` sends it again whenever any controller joins or leaves.

## Good to know

- Rumble when you press a trigger comes from Steam's default controller layouts,
  which enable haptics on the triggers. You can change it in the controller settings.

## Tests

```sh
python3 tests/test_tools.py
```

## Uninstall

```sh
./uninstall.sh
```

Bluetooth pairings are left in place.

## License

MIT
