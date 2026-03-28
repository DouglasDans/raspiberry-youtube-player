#!/usr/bin/env bash
# youtube.sh
# Starts the gamepad mapper daemon, then opens youtube.com/tv in Chromium
# via Cage (Wayland compositor). Cleans up the daemon on exit regardless
# of how Chromium/Cage terminates.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAPPER="$SCRIPT_DIR/gamepad_mapper.py"
MAPPER_PID=""

# ---------------------------------------------------------------------------
# Cleanup — always runs on EXIT, SIGTERM, SIGINT
# ---------------------------------------------------------------------------
cleanup() {
    echo "[youtube.sh] Cleaning up..."
    if [[ -n "$MAPPER_PID" ]] && kill -0 "$MAPPER_PID" 2>/dev/null; then
        kill "$MAPPER_PID"
        wait "$MAPPER_PID" 2>/dev/null || true
        echo "[youtube.sh] Gamepad mapper stopped (PID $MAPPER_PID)"
    fi
}

trap cleanup EXIT SIGTERM SIGINT

# ---------------------------------------------------------------------------
# Start gamepad mapper
# ---------------------------------------------------------------------------
if [[ ! -f "$MAPPER" ]]; then
    echo "[youtube.sh] ERROR: $MAPPER not found" >&2
    exit 1
fi

python3 "$MAPPER" &
MAPPER_PID=$!
echo "[youtube.sh] Gamepad mapper started (PID $MAPPER_PID)"

# Give uinput device a moment to register before Chromium opens
sleep 0.5

# ---------------------------------------------------------------------------
# Launch Chromium inside Cage
# User agent: Samsung Tizen 8.0 (2023 TV) — AppleWebKit/537.36 + Chrome/108
# matches a real device so YouTube delivers the full Leanback interface.
# ---------------------------------------------------------------------------
env XDG_RUNTIME_DIR=/run/user/1000 \
    XCURSOR_SIZE=1 \
    XCURSOR_THEME=invisible \
    WLR_NO_HARDWARE_CURSORS=1 \
    cage -- chromium \
    --ozone-platform=wayland \
    --kiosk \
    --cursor-visible=false  \
    --noerrdialogs \
    --disable-infobars \
    --disable-session-crashed-bubble \
    --disable-restore-session-state \
    --no-first-run \
    --disable-sync \
    --load-extension="$SCRIPT_DIR/h264ify" \
    --disable-background-networking \
    --disable-features=TranslateUI \
    --ignore-gpu-blocklist \
    --use-gl=egl \
    --enable-gpu-rasterization \
    --enable-zero-copy \
    --enable-features=CanvasOopRasterization,VaapiVideoDecoder \
    --autoplay-policy=no-user-gesture-required \
    --disable-dev-shm-usage \
    --user-agent="Mozilla/5.0 (SMART-TV; Linux; Tizen 8.0) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/7.0 Chrome/108.0.5359.1 TV Safari/537.36" \
    "https://www.youtube.com/tv"

# trap cleanup fires here automatically
