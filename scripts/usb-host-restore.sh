#!/bin/sh
set -eu

# Restores the exact boot configuration saved by usb-peripheral-prepare.sh.
# It refuses to overwrite later edits. It does not reboot by itself.
STATE_DIR=/var/lib/gnss-cdc-bridge
BACKUP=$STATE_DIR/config.txt.before-peripheral
HASH_FILE=$STATE_DIR/config.txt.prepared.sha256
PATH_FILE=$STATE_DIR/config-path

if [ "$(id -u)" -ne 0 ]; then
    printf 'Run this script with sudo/root.\n' >&2
    exit 1
fi
if [ ! -r "$BACKUP" ] || [ ! -r "$HASH_FILE" ] || [ ! -r "$PATH_FILE" ]; then
    printf 'Saved peripheral-mode state is incomplete under %s.\n' "$STATE_DIR" >&2
    exit 1
fi

CONFIG=$(sed -n '1p' "$PATH_FILE")
case "$CONFIG" in
    /boot/config.txt|/boot/firmware/config.txt) ;;
    *) printf 'Refusing unsafe config path in state: %s\n' "$CONFIG" >&2; exit 1 ;;
esac
if [ ! -f "$CONFIG" ] || [ ! -w "$CONFIG" ]; then
    printf 'Boot configuration is not writable: %s\n' "$CONFIG" >&2
    exit 1
fi

EXPECTED=$(sed -n '1p' "$HASH_FILE")
CURRENT=$(sha256sum "$CONFIG" | awk '{print $1}')
if [ "$CURRENT" != "$EXPECTED" ]; then
    printf 'Boot configuration changed after peripheral preparation; refusing to overwrite it.\n' >&2
    printf 'Current:  %s\nExpected: %s\n' "$CURRENT" "$EXPECTED" >&2
    exit 1
fi

cp -p "$BACKUP" "$CONFIG"
rm -f "$BACKUP" "$HASH_FILE" "$PATH_FILE"
rmdir "$STATE_DIR" 2>/dev/null || true
sync
printf 'Restored the original USB host boot configuration in %s.\n' "$CONFIG"
printf 'No reboot was performed. Reboot is required for host mode to take effect.\n'

