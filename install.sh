#!/usr/bin/env bash
# install.sh
# Sets up the YouTube TV kiosk with gamepad support on Raspberry Pi OS Bookworm.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DIR="$HOME/scripts"

echo "=== YouTube TV Kiosk — Installer ==="
echo "Project dir : $PROJECT_DIR"
echo "Install dir : $SCRIPTS_DIR"
echo ""

# ---------------------------------------------------------------------------
# 1. Dependencies
# ---------------------------------------------------------------------------
echo "[1/5] Installing dependencies..."
sudo apt-get update -qq
sudo apt-get install -y \
    python3-pygame \
    python3-evdev \
    chromium

echo "      Done."

# ---------------------------------------------------------------------------
# 2. udev rule — allow members of 'input' group to write to /dev/uinput
# ---------------------------------------------------------------------------
echo "[2/5] Creating udev rule for /dev/uinput..."
sudo tee /etc/udev/rules.d/99-uinput.rules > /dev/null <<'EOF'
# Allow members of 'input' group to create uinput devices
KERNEL=="uinput", GROUP="input", MODE="0660"

# Classify the virtual keyboard created by gamepad_mapper.py as a keyboard
# so libinput (and Cage/Wayland) routes its events to the focused window
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="youtube-tv-gamepad", ENV{ID_INPUT}="1", ENV{ID_INPUT_KEYBOARD}="1"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
echo "      Done."

# ---------------------------------------------------------------------------
# 3. Add current user to 'input' group
# ---------------------------------------------------------------------------
echo "[3/5] Adding $USER to group 'input'..."
sudo usermod -aG input "$USER"
echo "      Done. (takes effect on next login)"

# ---------------------------------------------------------------------------
# 4. Copy scripts
# ---------------------------------------------------------------------------
echo "[4/5] Copying scripts to $SCRIPTS_DIR..."
mkdir -p "$SCRIPTS_DIR"
cp "$PROJECT_DIR/gamepad_mapper.py"   "$SCRIPTS_DIR/"
cp "$PROJECT_DIR/gamecontrollerdb.txt" "$SCRIPTS_DIR/"
cp "$PROJECT_DIR/youtube.sh"           "$SCRIPTS_DIR/"
chmod +x "$SCRIPTS_DIR/youtube.sh"
chmod +x "$SCRIPTS_DIR/gamepad_mapper.py"

echo "      Cloning enhanced-h264ify extension..."
if [[ -d "$SCRIPTS_DIR/h264ify" ]]; then
    git -C "$SCRIPTS_DIR/h264ify" pull --ff-only -q
else
    git clone -q https://github.com/alextrv/enhanced-h264ify "$SCRIPTS_DIR/h264ify"
fi
echo "      Done."

# ---------------------------------------------------------------------------
# 5. Smoke test — detect controllers via pygame
# ---------------------------------------------------------------------------
echo "[5/5] Testing gamepad detection..."
python3 - <<'PYEOF'
import os, sys
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pygame._sdl2.controller as ctrl

pygame.init()
ctrl.init()

n = ctrl.get_count()
if n > 0:
    for i in range(n):
        c = ctrl.Controller(i)
        print(f"  Found controller {i}: {c.name}")
        c.quit()
    print(f"  OK — {n} controller(s) detected")
else:
    print("  WARNING: no controllers detected.")
    print("  Connect a controller and run: python3 ~/scripts/gamepad_mapper.py")

pygame.quit()
PYEOF

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo "=== Installation complete ==="
echo ""
echo "NEXT STEPS:"
echo "  1. Log out and back in so the 'input' group takes effect."
echo "  2. Connect your gamepad."
echo "  3. Run:  bash ~/scripts/youtube.sh"
echo ""
echo "To test the mapper standalone (no Chromium):"
echo "  python3 ~/scripts/gamepad_mapper.py"
