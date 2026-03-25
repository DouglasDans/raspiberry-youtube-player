#!/usr/bin/env python3
"""
gamepad_mapper.py
Reads gamepad input via pygame/SDL2 and emits keyboard events via uinput.
Works on Wayland (Cage) without X11. Designed for youtube.com/tv kiosk.

Button mapping:
  DPAD / Left stick → Arrow keys (with hold-repeat)
  A (Cross)         → Enter
  B (Circle)        → Backspace
  X (Square)        → Space  (play/pause)
  Y (Triangle)      → F      (fullscreen)
  LB / L1           → J      (seek -10s)
  RB / R1           → L      (seek +10s)
  L3 (left stick)   → M      (mute)
  R3 (right stick)  → S      (search)
  SELECT + START    → kill Chromium + exit daemon
"""

import os
import sys
import signal
import subprocess
import time
import logging

# Must be set before pygame is imported so SDL2 doesn't look for a display
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pygame._sdl2.controller as sdl2_ctrl
from evdev import UInput, InputDevice, list_devices, ecodes as e

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [gamepad] %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("gamepad_mapper")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GAMECONTROLLERDB = os.path.join(SCRIPT_DIR, "gamecontrollerdb.txt")

# ---------------------------------------------------------------------------
# SDL2 standard gamepad constants (SDL_GameControllerButton / Axis)
# pygame._sdl2.controller does not expose these as module attributes in all
# versions, so we define them explicitly. These values are fixed in the SDL2
# spec and will never change.
# ---------------------------------------------------------------------------
BUTTON_A             = 0
BUTTON_B             = 1
BUTTON_X             = 2
BUTTON_Y             = 3
BUTTON_BACK          = 4   # Select / Share / View
BUTTON_GUIDE         = 5   # PS / Xbox / Home button
BUTTON_START         = 6
BUTTON_LEFTSTICK     = 7   # L3
BUTTON_RIGHTSTICK    = 8   # R3
BUTTON_LEFTSHOULDER  = 9   # LB / L1
BUTTON_RIGHTSHOULDER = 10  # RB / R1
BUTTON_DPAD_UP       = 11
BUTTON_DPAD_DOWN     = 12
BUTTON_DPAD_LEFT     = 13
BUTTON_DPAD_RIGHT    = 14

AXIS_LEFTX           = 0
AXIS_LEFTY           = 1   # negative = up, positive = down (SDL convention)
AXIS_RIGHTX          = 2
AXIS_RIGHTY          = 3
AXIS_TRIGGERLEFT     = 4
AXIS_TRIGGERRIGHT    = 5

# ---------------------------------------------------------------------------
# Tuning
# ---------------------------------------------------------------------------
AXIS_THRESHOLD = 0.5   # normalised axis value to trigger a direction
REPEAT_DELAY   = 0.40  # seconds before hold-repeat kicks in
REPEAT_RATE    = 0.08  # seconds between repeated taps while held

# ---------------------------------------------------------------------------
# Button → key mapping
# ---------------------------------------------------------------------------
BUTTON_TO_KEY = {
    BUTTON_A:             e.KEY_ENTER,
    BUTTON_B:             e.KEY_BACKSPACE,
    BUTTON_X:             e.KEY_SPACE,
    BUTTON_Y:             e.KEY_F,
    BUTTON_LEFTSHOULDER:  e.KEY_J,
    BUTTON_RIGHTSHOULDER: e.KEY_L,
    BUTTON_LEFTSTICK:     e.KEY_M,
    BUTTON_RIGHTSTICK:    e.KEY_S,
    BUTTON_DPAD_UP:       e.KEY_UP,
    BUTTON_DPAD_DOWN:     e.KEY_DOWN,
    BUTTON_DPAD_LEFT:     e.KEY_LEFT,
    BUTTON_DPAD_RIGHT:    e.KEY_RIGHT,
}

# Only direction keys get hold-repeat
REPEATABLE = {e.KEY_UP, e.KEY_DOWN, e.KEY_LEFT, e.KEY_RIGHT}

# Left stick axes → (negative_key, positive_key)
AXIS_TO_KEYS = {
    AXIS_LEFTX: (e.KEY_LEFT, e.KEY_RIGHT),
    AXIS_LEFTY: (e.KEY_UP,   e.KEY_DOWN),
}

ALL_KEYS = sorted(set(BUTTON_TO_KEY.values()))

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
_running = True
_ui: UInput = None
_grabbed_devices: dict = {}   # evdev path → InputDevice


def _signal_handler(signum, frame):
    global _running
    log.info(f"Signal {signum} received — shutting down")
    _running = False


signal.signal(signal.SIGTERM, _signal_handler)
signal.signal(signal.SIGINT,  _signal_handler)


# ---------------------------------------------------------------------------
# uinput helpers
# ---------------------------------------------------------------------------
def tap(key: int) -> None:
    """Emit a single key press + release."""
    _ui.write(e.EV_KEY, key, 1)
    _ui.syn()
    _ui.write(e.EV_KEY, key, 0)
    _ui.syn()


def kill_chromium() -> None:
    try:
        subprocess.run(["pkill", "-f", "chromium"], check=False)
        log.info("Chromium killed via SELECT+START combo")
    except Exception as ex:
        log.error(f"Failed to kill chromium: {ex}")


# ---------------------------------------------------------------------------
# Evdev grab helpers
# ---------------------------------------------------------------------------
def _is_gamepad(dev: InputDevice) -> bool:
    """Return True if the evdev device looks like a gamepad/joystick."""
    caps = dev.capabilities()
    return (
        e.EV_ABS in caps or
        e.BTN_SOUTH in caps.get(e.EV_KEY, [])
    )


def grab_gamepads() -> None:
    """Exclusively grab all physical gamepad evdev devices.

    Prevents raw gamepad events from reaching Cage/Wayland while the mapper
    is translating them to keyboard events. Skips the virtual uinput device
    created by this daemon.
    """
    for path in list_devices():
        if path in _grabbed_devices:
            continue
        try:
            dev = InputDevice(path)
            if dev.name == "youtube-tv-gamepad":
                dev.close()
                continue
            if _is_gamepad(dev):
                dev.grab()
                _grabbed_devices[path] = dev
                log.info(f"Grabbed physical gamepad: {dev.name} ({path})")
            else:
                dev.close()
        except Exception as ex:
            log.debug(f"Could not grab {path}: {ex}")


def ungrab_all() -> None:
    """Release all exclusively grabbed evdev devices."""
    for dev in _grabbed_devices.values():
        try:
            dev.ungrab()
            dev.close()
        except Exception:
            pass
    _grabbed_devices.clear()


# ---------------------------------------------------------------------------
# Controller management
# ---------------------------------------------------------------------------
def open_all_controllers(controllers: list) -> None:
    for c in controllers:
        try:
            c.quit()
        except Exception:
            pass
    controllers.clear()
    for i in range(sdl2_ctrl.get_count()):
        try:
            c = sdl2_ctrl.Controller(i)
            controllers.append(c)
            log.info(f"Controller {i}: {c.name}")
        except Exception as ex:
            log.warning(f"Cannot open controller {i}: {ex}")


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def main() -> None:
    global _running, _ui

    pygame.init()

    # Set env var before sdl2_ctrl.init() so SDL2 loads the file during init.
    # add_mappings() (called after init) is the preferred API but is missing
    # in some pygame builds (e.g. pygame 2.6 on Raspberry Pi OS Bookworm).
    if os.path.exists(GAMECONTROLLERDB):
        os.environ["SDL_GAMECONTROLLERCONFIG_FILE"] = GAMECONTROLLERDB

    sdl2_ctrl.init()

    if os.path.exists(GAMECONTROLLERDB):
        try:
            count = sdl2_ctrl.add_mappings(GAMECONTROLLERDB)
            log.info(f"Loaded gamecontrollerdb ({count} mappings added)")
        except AttributeError:
            log.info("Loaded gamecontrollerdb via SDL_GAMECONTROLLERCONFIG_FILE (add_mappings unavailable in this pygame build)")
    else:
        log.warning(f"gamecontrollerdb.txt not found at {GAMECONTROLLERDB} — using SDL2 built-in only")

    _ui = UInput({e.EV_KEY: ALL_KEYS}, name="youtube-tv-gamepad", version=0x1)
    log.info("uinput device ready: youtube-tv-gamepad")

    controllers: list = []
    open_all_controllers(controllers)
    grab_gamepads()

    if not controllers:
        log.warning("No controllers detected at startup — waiting for hotplug")

    # --- per-key state ---
    held_since:  dict[int, float] = {}   # key → monotonic time of first press
    last_repeat: dict[int, float] = {}   # key → monotonic time of last repeat tap
    axis_active: dict[int, bool]  = {}   # key → True when driven by axis

    # --- combo state ---
    back_held  = False
    start_held = False

    def _press(key: int) -> None:
        """Register a key as held and emit its first tap."""
        if key not in held_since:
            held_since[key] = time.monotonic()
            tap(key)

    def _release(key: int) -> None:
        """Unregister a held key."""
        held_since.pop(key, None)
        last_repeat.pop(key, None)

    clock = pygame.time.Clock()

    while _running:
        now = time.monotonic()

        for event in pygame.event.get():

            # --- hotplug ---
            if event.type == pygame.CONTROLLERDEVICEADDED:
                try:
                    c = sdl2_ctrl.Controller(event.device_index)
                    controllers.append(c)
                    log.info(f"Controller connected: {c.name}")
                    grab_gamepads()
                except Exception as ex:
                    log.warning(f"Failed to open new controller: {ex}")

            elif event.type == pygame.CONTROLLERDEVICEREMOVED:
                open_all_controllers(controllers)
                log.info(f"Controller disconnected. Active: {len(controllers)}")

            # --- button down ---
            elif event.type == pygame.CONTROLLERBUTTONDOWN:
                btn = event.button

                if btn == BUTTON_BACK:
                    back_held = True
                if btn == BUTTON_START:
                    start_held = True

                if back_held and start_held:
                    log.info("SELECT+START: killing Chromium and exiting")
                    kill_chromium()
                    _running = False
                    break

                key = BUTTON_TO_KEY.get(btn)
                if key is not None:
                    _press(key)

            # --- button up ---
            elif event.type == pygame.CONTROLLERBUTTONUP:
                btn = event.button

                if btn == BUTTON_BACK:
                    back_held = False
                if btn == BUTTON_START:
                    start_held = False

                key = BUTTON_TO_KEY.get(btn)
                if key is not None and not axis_active.get(key):
                    _release(key)

            # --- axis motion (left stick → DPAD) ---
            elif event.type == pygame.CONTROLLERAXISMOTION:
                axis = event.axis
                if axis not in AXIS_TO_KEYS:
                    continue

                value = event.value / 32768.0
                neg_key, pos_key = AXIS_TO_KEYS[axis]

                if value < -AXIS_THRESHOLD:
                    if not axis_active.get(neg_key):
                        axis_active[neg_key] = True
                        axis_active.pop(pos_key, None)
                        _release(pos_key)
                        _press(neg_key)

                elif value > AXIS_THRESHOLD:
                    if not axis_active.get(pos_key):
                        axis_active[pos_key] = True
                        axis_active.pop(neg_key, None)
                        _release(neg_key)
                        _press(pos_key)

                else:
                    # back to centre
                    for k in (neg_key, pos_key):
                        if axis_active.pop(k, False):
                            _release(k)

        # --- hold-repeat for direction keys ---
        for key, press_t in list(held_since.items()):
            if key not in REPEATABLE:
                continue
            if now - press_t < REPEAT_DELAY:
                continue
            prev = last_repeat.get(key, press_t + REPEAT_DELAY - REPEAT_RATE)
            if now - prev >= REPEAT_RATE:
                tap(key)
                last_repeat[key] = now

        clock.tick(120)  # 120 Hz polling — low CPU, ~8 ms latency

    # --- cleanup ---
    log.info("Gamepad mapper stopped")
    for c in controllers:
        try:
            c.quit()
        except Exception:
            pass
    if _ui:
        _ui.close()
    ungrab_all()
    pygame.quit()


if __name__ == "__main__":
    main()
