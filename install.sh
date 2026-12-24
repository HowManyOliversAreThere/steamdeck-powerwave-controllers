#!/bin/sh
# Install the tools and the player lights service for the current user.
set -eu
[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, without sudo." >&2; exit 1; }
src=$(cd "$(dirname "$0")" && pwd)
app="$HOME/.local/share/powerwave-controllers"
units="$HOME/.config/systemd/user"
mkdir -p "$app" "$units"
install -m 755 "$src/pair.py" "$src/player_lights.py" "$src/controller_test.py" "$app/"
install -m 644 "$src/powerwave-player-lights.service" "$units/"
systemctl --user daemon-reload
systemctl --user enable powerwave-player-lights.service
systemctl --user restart powerwave-player-lights.service
echo "Installed to $app"
