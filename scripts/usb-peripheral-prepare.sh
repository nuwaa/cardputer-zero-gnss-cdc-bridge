#!/bin/sh
set -eu

# This script intentionally changes the boot configuration. It must only be
# run after explicit human approval. It does not reboot by itself.
STATE_DIR=/var/lib/gnss-cdc-bridge
CONFIG=/boot/firmware/config.txt
[ -f "$CONFIG" ] || CONFIG=/boot/config.txt

if [ "$(id -u)" -ne 0 ]; then
    printf 'Run this script with sudo/root.\n' >&2
    exit 1
fi
if [ ! -f "$CONFIG" ] || [ ! -w "$CONFIG" ]; then
    printf 'Boot configuration is not writable: %s\n' "$CONFIG" >&2
    exit 1
fi
if [ -e "$STATE_DIR/config.txt.before-peripheral" ]; then
    printf 'A saved pre-change configuration already exists: %s\n' "$STATE_DIR/config.txt.before-peripheral" >&2
    printf 'Restore or inspect it before preparing again.\n' >&2
    exit 1
fi

mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR"
cp -p "$CONFIG" "$STATE_DIR/config.txt.before-peripheral"
printf '%s\n' "$CONFIG" > "$STATE_DIR/config-path"

sed -i \
    -e 's/^[[:space:]]*otg_mode=1[[:space:]]*$/# otg_mode=1  # disabled by gnss-cdc-bridge/' \
    -e 's/^[[:space:]]*dtoverlay=dwc2,dr_mode=host[[:space:]]*$/# dtoverlay=dwc2,dr_mode=host  # disabled by gnss-cdc-bridge/' \
    "$CONFIG"

if ! grep -qE '^[[:space:]]*dtoverlay=dwc2,dr_mode=peripheral[[:space:]]*$' "$CONFIG"; then
    printf '\n[all]\ndtoverlay=dwc2,dr_mode=peripheral\n' >> "$CONFIG"
fi

sha256sum "$CONFIG" | awk '{print $1}' > "$STATE_DIR/config.txt.prepared.sha256"
sync
printf 'Prepared USB peripheral boot mode in %s.\n' "$CONFIG"
printf 'No reboot was performed. Reboot only after confirming the saved backup at %s.\n' "$STATE_DIR/config.txt.before-peripheral"

