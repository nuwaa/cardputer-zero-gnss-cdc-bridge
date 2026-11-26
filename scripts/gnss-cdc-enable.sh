#!/bin/sh
set -eu

STATE_DIR=/run/gnss-cdc-bridge
if [ "$(id -u)" -ne 0 ]; then
    printf 'Run this script with sudo/root.\n' >&2
    exit 1
fi
if [ ! -r "$STATE_DIR/gate_file" ]; then
    printf 'The bridge is not running in gated mode.\n' >&2
    exit 1
fi
GATE_FILE=$(sed -n '1p' "$STATE_DIR/gate_file")
if [ "$GATE_FILE" != "$STATE_DIR/forward-enabled" ]; then
    printf 'Refusing unsafe gate path: %s\n' "$GATE_FILE" >&2
    exit 1
fi
: > "$GATE_FILE"
printf 'GNSS UART forwarding enabled.\n'
