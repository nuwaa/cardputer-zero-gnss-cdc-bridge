#!/bin/sh
set -u

STATE_DIR=/run/gnss-cdc-bridge
INTERNAL=0
[ "${1:-}" = --internal ] && INTERNAL=1

if [ "$(id -u)" -ne 0 ]; then
    printf 'Run this script with sudo/root.\n' >&2
    exit 1
fi
if [ ! -d "$STATE_DIR" ]; then
    [ "$INTERNAL" -eq 1 ] || printf 'GNSS CDC bridge is not running.\n'
    exit 0
fi

read_state() {
    [ -r "$STATE_DIR/$1" ] && sed -n '1p' "$STATE_DIR/$1" || true
}

PID=$(read_state bridge_pid)
if [ -n "$PID" ] && [ -d "/proc/$PID" ]; then
    case "$PID" in
        *[!0-9]*) printf 'Ignoring invalid bridge PID: %s\n' "$PID" >&2 ;;
        *)
            CMD=$(tr '\000' ' ' < "/proc/$PID/cmdline" 2>/dev/null || true)
            case "$CMD" in
                *gnss_bridge.py*|*socat*)
                    kill "$PID" 2>/dev/null || true
                    count=0
                    while kill -0 "$PID" 2>/dev/null && [ "$count" -lt 50 ]; do
                        sleep 0.1
                        count=$((count + 1))
                    done
                    kill -KILL "$PID" 2>/dev/null || true
                    ;;
                *) printf 'PID %s no longer belongs to the GNSS bridge; not killing it.\n' "$PID" >&2 ;;
            esac
            ;;
    esac
fi

MODE=$(read_state mode)
GADGET=$(read_state gadget)
CONFIG=$(read_state config)
FUNCTION_NAME=$(read_state function_name)
FUNCTION_LINK=$(read_state function_link)
UDC=$(read_state udc)
FFS_LINK=$(read_state ffs_link)
FFS_TARGET=$(read_state ffs_target)

case "$GADGET" in
    /sys/kernel/config/usb_gadget/*) ;;
    '') ;;
    *) printf 'Refusing unsafe gadget path from state: %s\n' "$GADGET" >&2; GADGET="" ;;
esac

if [ -n "$GADGET" ] && [ -d "$GADGET" ]; then
    printf '\n' > "$GADGET/UDC" 2>/dev/null || true
    if [ -n "$FUNCTION_LINK" ]; then
        case "$FUNCTION_LINK" in
            "$GADGET"/configs/*/acm.gnss0) rm -f -- "$FUNCTION_LINK" ;;
            *) printf 'Refusing unsafe function link: %s\n' "$FUNCTION_LINK" >&2 ;;
        esac
    fi
    if [ -n "$FUNCTION_NAME" ] && [ -d "$GADGET/functions/$FUNCTION_NAME" ]; then
        rmdir "$GADGET/functions/$FUNCTION_NAME" 2>/dev/null || true
    fi

    if [ -n "$FFS_LINK" ] && [ -n "$FFS_TARGET" ] && [ ! -L "$FFS_LINK" ]; then
        case "$FFS_LINK" in
            "$GADGET"/configs/*/ffs.adb) ln -s "$FFS_TARGET" "$FFS_LINK" 2>/dev/null || true ;;
            *) printf 'Refusing unsafe FunctionFS link: %s\n' "$FFS_LINK" >&2 ;;
        esac
    fi

    if [ "$MODE" = dedicated ] && [ "$GADGET" = /sys/kernel/config/usb_gadget/gnss_bridge ]; then
        rmdir "$GADGET/configs/c.1/strings/0x409" 2>/dev/null || true
        rmdir "$GADGET/configs/c.1" 2>/dev/null || true
        rmdir "$GADGET/strings/0x409" 2>/dev/null || true
        rmdir "$GADGET" 2>/dev/null || true
    elif [ "$MODE" = augment ] && [ -n "$UDC" ] && [ -d "$GADGET" ]; then
        printf '%s\n' "$UDC" > "$GADGET/UDC" 2>/dev/null || {
            printf 'Warning: failed to rebind the original gadget to %s\n' "$UDC" >&2
        }
    fi
fi

POWER_CHANGED=$(read_state power_changed)
POWER_PATH=$(read_state power_path)
POWER_PREV=$(read_state power_prev)
if [ "$POWER_CHANGED" = 1 ]; then
    case "$POWER_PATH" in
        /sys/class/leds/ext_5v_out/brightness)
            if [ -w "$POWER_PATH" ]; then
                printf '%s\n' "$POWER_PREV" > "$POWER_PATH" || true
            fi
            ;;
        *) printf 'Refusing unsafe power path from state: %s\n' "$POWER_PATH" >&2 ;;
    esac
fi

MOUNTED=$(read_state mounted_configfs)
rm -f -- "$STATE_DIR"/mode "$STATE_DIR"/uart "$STATE_DIR"/baud \
    "$STATE_DIR"/mounted_configfs "$STATE_DIR"/udc "$STATE_DIR"/power_path \
    "$STATE_DIR"/power_prev "$STATE_DIR"/power_changed "$STATE_DIR"/gadget \
    "$STATE_DIR"/config "$STATE_DIR"/function_name "$STATE_DIR"/function_link \
    "$STATE_DIR"/ffs_link "$STATE_DIR"/ffs_target "$STATE_DIR"/usb_tty \
    "$STATE_DIR"/gate_file "$STATE_DIR"/forward-enabled "$STATE_DIR"/bridge_pid \
    "$STATE_DIR"/bridge.log 2>/dev/null || true
rmdir "$STATE_DIR" 2>/dev/null || true

if [ "$MOUNTED" = 1 ]; then
    umount /sys/kernel/config 2>/dev/null || true
fi

[ "$INTERNAL" -eq 1 ] || printf 'GNSS CDC bridge stopped; USB gadget and Cap power state restored.\n'
