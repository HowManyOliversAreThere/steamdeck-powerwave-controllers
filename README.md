# Powerwave Switch controllers on Steam Deck

Makes Powerwave Switch wireless controllers work over Bluetooth on a Steam Deck.
Tested with two Powerwave Core Wireless Controllers on a Steam Deck OLED running
SteamOS 3.9 (BlueZ 5.87).

It fixes two problems:

- **They pair but never work.** The controller shows up as `Pro Controller` and
  pairs, then disconnects. The Bluetooth log says
  `sdp_extract_seqtype: Unknown sequence type, aborting`.
- **The lights keep searching** after the controller has connected, or start again
  when you press Home or another controller joins.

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

## Stop the triggers buzzing

Steam sends these controllers a short rumble each time you press or release L2 or R2.
To stop it, open Settings > Controller on the Deck, go to the controller's settings and
turn off **Steam haptics**. Leave Rumble on, so games can still use it.

## How it works

**Pairing.** Bluetooth devices describe their services over SDP. The reply should be
a list of records, but these controllers send a bare record without the outer list.
BlueZ rejects it and never learns that the device is a gamepad. `pair.py` reads the
record from the controller, saves it in BlueZ's cache, then pairs and connects.
Controllers that reply correctly are left alone.

**Lights.** These controllers go back to flashing when Steam or the kernel sends them
commands. They reply to every command, so `player_lights.py` listens for replies and
sends the lights again once things have been quiet for a second.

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
