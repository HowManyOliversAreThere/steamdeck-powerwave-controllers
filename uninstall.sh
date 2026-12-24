#!/bin/sh
# Remove what install.sh added. Bluetooth pairings are left alone.
set -eu
app="$HOME/.local/share/powerwave-controllers"
systemctl --user disable --now powerwave-player-lights.service || true
rm -f "$HOME/.config/systemd/user/powerwave-player-lights.service"
rm -f "$app/pair.py" "$app/player_lights.py" "$app/controller_test.py"
rmdir "$app" 2>/dev/null || true
systemctl --user daemon-reload
