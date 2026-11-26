#!/bin/sh
set -eu

STATE_DIR=/run/gnss-cdc-bridge
GADGET_ROOT=/sys/kernel/config/usb_gadget
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
UART=/dev/ttyS0
BAUD=115200
MANAGE_POWER=1
FOLLOW_HOST_BAUD=0
GATED=0

usage() {
    cat <<'EOF'
Usage: sudo ./gnss-cdc-start.sh [--uart /dev/ttyS0] [--baud 115200] [--fixed-baud] [--follow-host-baud] [--gated] [--no-power]

Creates a temporary CDC ACM function and starts a transparent UART bridge.
It never sends GNSS commands and never touches SPI/SX1262.
The safe default is fixed baud. Linux f_acm does not expose the Windows
SET_LINE_CODING value through ttyGS termios.
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --uart) UART=$2; shift 2 ;;
        --baud) BAUD=$2; shift 2 ;;
        --fixed-baud) FOLLOW_HOST_BAUD=0; shift ;;
        --follow-host-baud) FOLLOW_HOST_BAUD=1; shift ;;
        --gated) GATED=1; shift ;;
        --no-power) MANAGE_POWER=0; shift ;;
        -h|--help) usage; exit 0 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
done

if [ "$FOLLOW_HOST_BAUD" -eq 1 ]; then
    printf 'Warning: host-baud following is experimental and is not supported by Linux f_acm.\n' >&2
fi

case "$UART" in
    /dev/*) ;;
    *) printf 'UART must be an absolute /dev path\n' >&2; exit 2 ;;
esac
case "$BAUD" in
    ''|*[!0-9]*) printf 'Baud must be numeric\n' >&2; exit 2 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    printf 'Run this script with sudo/root.\n' >&2
    exit 1
fi
if [ -e "$STATE_DIR/mode" ]; then
    printf 'Bridge state already exists at %s; stop it first.\n' "$STATE_DIR" >&2
    exit 1
fi
if [ ! -c "$UART" ]; then
    printf 'GNSS UART is not a character device: %s\n' "$UART" >&2
    exit 1
fi
if grep -Eq "(^| )console=$(basename "$UART")([, ]|$)|(^| )console=serial0([, ]|$)" /proc/cmdline 2>/dev/null; then
    printf '%s is configured as a kernel console; refusing to change it.\n' "$UART" >&2
    exit 1
fi
if command -v fuser >/dev/null 2>&1 && fuser "$UART" >/dev/null 2>&1; then
    printf '%s is in use. Close the GPS/LoRa application first. Holders:\n' "$UART" >&2
    fuser -v "$UART" >&2 || true
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    printf 'python3 is required for the binary bridge.\n' >&2
    exit 1
fi
if [ ! -r "$SCRIPT_DIR/gnss_bridge.py" ]; then
    printf 'Missing %s/gnss_bridge.py\n' "$SCRIPT_DIR" >&2
    exit 1
fi

mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR"
put_state() {
    key=$1
    value=$2
    case "$value" in *'
'*) printf 'Invalid newline in state value\n' >&2; exit 1 ;; esac
    printf '%s\n' "$value" > "$STATE_DIR/$key"
}
put_state mode preparing
put_state uart "$UART"
put_state baud "$BAUD"

failed() {
    code=$?
    trap - EXIT INT TERM HUP
    printf 'Start failed; restoring the previous USB/power state.\n' >&2
    sh "$SCRIPT_DIR/gnss-cdc-stop.sh" --internal >/dev/null 2>&1 || true
    exit "$code"
}
trap failed EXIT INT TERM HUP

if ! mountpoint -q /sys/kernel/config 2>/dev/null; then
    modprobe libcomposite 2>/dev/null || true
    mount -t configfs none /sys/kernel/config
    put_state mounted_configfs 1
else
    put_state mounted_configfs 0
fi

if [ ! -d "$GADGET_ROOT" ]; then
    printf 'USB gadget configfs is unavailable at %s\n' "$GADGET_ROOT" >&2
    exit 1
fi
UDC=$(find /sys/class/udc -mindepth 1 -maxdepth 1 -printf '%f\n' 2>/dev/null | sed -n '1p')
if [ -z "$UDC" ]; then
    printf 'No USB Device Controller found. Boot in USB peripheral mode first.\n' >&2
    exit 1
fi
put_state udc "$UDC"

# Some Cardputer Zero images expose a UDC even though the same DWC2 controller
# is actually running as a USB host. In that state configfs accepts a gadget,
# but Windows can never enumerate it. Detect the live host root hub instead of
# trusting only the existence of /sys/class/udc.
UDC_DEVICE=$(readlink -f "/sys/class/udc/$UDC/device" 2>/dev/null || true)
UDC_CONTROLLER=$UDC_DEVICE
for USB_ROOT in /sys/bus/usb/devices/usb*; do
    [ -e "$USB_ROOT" ] || continue
    case "$(readlink -f "$USB_ROOT" 2>/dev/null || true)" in
        "$UDC_CONTROLLER"/usb*)
            printf 'DWC2 is live in USB host mode (%s); CDC gadget cannot enumerate.\n' "$USB_ROOT" >&2
            printf 'Prepare peripheral boot mode and reboot before starting the bridge.\n' >&2
            exit 1
            ;;
    esac
done

POWER_PATH=/sys/class/leds/ext_5v_out/brightness
if [ "$MANAGE_POWER" -eq 1 ]; then
    if [ ! -r "$POWER_PATH" ] || [ ! -w "$POWER_PATH" ]; then
        printf 'Cap power interface is unavailable: %s (or use --no-power if already powered)\n' "$POWER_PATH" >&2
        exit 1
    fi
    POWER_PREV=$(cat "$POWER_PATH")
    put_state power_path "$POWER_PATH"
    put_state power_prev "$POWER_PREV"
    if [ "$POWER_PREV" -le 0 ]; then
        printf '1\n' > "$POWER_PATH"
        put_state power_changed 1
        sleep 1
    else
        put_state power_changed 0
    fi
else
    put_state power_changed 0
fi

ACTIVE_GADGET=""
for candidate in "$GADGET_ROOT"/*; do
    [ -d "$candidate" ] || continue
    [ -r "$candidate/UDC" ] || continue
    if [ -n "$(cat "$candidate/UDC" 2>/dev/null)" ]; then
        ACTIVE_GADGET=$candidate
        break
    fi
done

FUNCTION_NAME=acm.gnss0
if [ -n "$ACTIVE_GADGET" ]; then
    CONFIG=$(find "$ACTIVE_GADGET/configs" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sed -n '1p')
    if [ -z "$CONFIG" ]; then
        printf 'Active gadget has no configfs configuration; refusing to replace it.\n' >&2
        exit 1
    fi
    GADGET=$ACTIVE_GADGET
    put_state mode augment
    put_state gadget "$GADGET"
    put_state config "$CONFIG"
    put_state function_name "$FUNCTION_NAME"
    printf '\n' > "$GADGET/UDC"
    # Keep CDC first in the composite descriptor. This makes the Windows COM
    # interface number stable across restarts while preserving FunctionFS ADB.
    FFS_LINK="$CONFIG/ffs.adb"
    FFS_TARGET=""
    if [ -L "$FFS_LINK" ]; then
        FFS_TARGET=$(readlink -f "$FFS_LINK")
        put_state ffs_link "$FFS_LINK"
        put_state ffs_target "$FFS_TARGET"
        rm -f "$FFS_LINK"
    fi
    modprobe usb_f_acm 2>/dev/null || true
    mkdir "$GADGET/functions/$FUNCTION_NAME"
    ln -s "$GADGET/functions/$FUNCTION_NAME" "$CONFIG/$FUNCTION_NAME"
    if [ -n "$FFS_TARGET" ]; then
        ln -s "$FFS_TARGET" "$FFS_LINK"
    fi
    put_state function_link "$CONFIG/$FUNCTION_NAME"
    printf '%s\n' "$UDC" > "$GADGET/UDC"
    printf 'Temporarily augmented existing gadget (ADB functions preserved): %s\n' "$GADGET"
else
    GADGET="$GADGET_ROOT/gnss_bridge"
    if [ -e "$GADGET" ]; then
        printf 'Stale gadget path exists: %s\n' "$GADGET" >&2
        exit 1
    fi
    put_state mode dedicated
    put_state gadget "$GADGET"
    put_state function_name "$FUNCTION_NAME"
    mkdir "$GADGET"
    printf '0x1d6b\n' > "$GADGET/idVendor"
    printf '0x0104\n' > "$GADGET/idProduct"
    printf '0x0100\n' > "$GADGET/bcdDevice"
    printf '0x0200\n' > "$GADGET/bcdUSB"
    printf '0x02\n' > "$GADGET/bDeviceClass"
    mkdir "$GADGET/strings/0x409"
    SERIAL=$(sed -n 's/^Serial[[:space:]]*:[[:space:]]*//p' /proc/cpuinfo | tail -n 1)
    [ -n "$SERIAL" ] || SERIAL=$(hostname)
    printf '%s\n' "$SERIAL" > "$GADGET/strings/0x409/serialnumber"
    printf 'M5Stack\n' > "$GADGET/strings/0x409/manufacturer"
    printf 'CardputerZero GNSS Bridge\n' > "$GADGET/strings/0x409/product"
    CONFIG="$GADGET/configs/c.1"
    mkdir "$CONFIG"
    mkdir "$CONFIG/strings/0x409"
    printf 'GNSS CDC ACM\n' > "$CONFIG/strings/0x409/configuration"
    printf '250\n' > "$CONFIG/MaxPower"
    modprobe usb_f_acm 2>/dev/null || true
    mkdir "$GADGET/functions/$FUNCTION_NAME"
    ln -s "$GADGET/functions/$FUNCTION_NAME" "$CONFIG/$FUNCTION_NAME"
    put_state config "$CONFIG"
    put_state function_link "$CONFIG/$FUNCTION_NAME"
    printf '%s\n' "$UDC" > "$GADGET/UDC"
    printf 'Created temporary dedicated gadget: %s\n' "$GADGET"
fi

USB_TTY=/dev/ttyGS0
count=0
while [ ! -c "$USB_TTY" ] && [ "$count" -lt 50 ]; do
    sleep 0.1
    count=$((count + 1))
done
if [ ! -c "$USB_TTY" ]; then
    printf '%s did not appear after CDC ACM creation.\n' "$USB_TTY" >&2
    exit 1
fi
put_state usb_tty "$USB_TTY"

LOG="$STATE_DIR/bridge.log"
FOLLOW_ARG=--follow-host-baud
[ "$FOLLOW_HOST_BAUD" -eq 1 ] || FOLLOW_ARG=--no-follow-host-baud
set --
if [ "$GATED" -eq 1 ]; then
    GATE_FILE=$STATE_DIR/forward-enabled
    rm -f "$GATE_FILE"
    put_state gate_file "$GATE_FILE"
    set -- --gate-file "$GATE_FILE"
fi
if command -v setsid >/dev/null 2>&1; then
    setsid python3 "$SCRIPT_DIR/gnss_bridge.py" --uart "$UART" --usb "$USB_TTY" --baud "$BAUD" "$FOLLOW_ARG" "$@" >>"$LOG" 2>&1 &
else
    nohup python3 "$SCRIPT_DIR/gnss_bridge.py" --uart "$UART" --usb "$USB_TTY" --baud "$BAUD" "$FOLLOW_ARG" "$@" >>"$LOG" 2>&1 &
fi
BRIDGE_PID=$!
put_state bridge_pid "$BRIDGE_PID"
sleep 1
if ! kill -0 "$BRIDGE_PID" 2>/dev/null; then
    printf 'Bridge process exited during startup:\n' >&2
    cat "$LOG" >&2 || true
    exit 1
fi

trap - EXIT INT TERM HUP
printf '\nGNSS CDC bridge started. PID=%s, log=%s\n' "$BRIDGE_PID" "$LOG"
printf 'Set USB Switch to Slave and connect the PC to USB-C2. Stop with:\n'
printf '  sudo %s/gnss-cdc-stop.sh\n' "$SCRIPT_DIR"
