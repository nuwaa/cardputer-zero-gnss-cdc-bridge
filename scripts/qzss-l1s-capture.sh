#!/bin/sh
set -eu

# Passive only: this wrapper never powers the Cap, writes the UART, or touches
# the SX1262.  Power the GNSS and stop other /dev/ttyS0 users before starting.

DEVICE=${DEVICE:-/dev/ttyS0}
BAUD=${BAUD:-115200}
DURATION=${1:-0}
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUTPUT_DIR=${OUTPUT_DIR:-"$PWD/qzss-l1s-$STAMP"}

exec python3 "$ROOT_DIR/tools/qzss_l1s_capture.py" \
    "$DEVICE" \
    --baud "$BAUD" \
    --duration "$DURATION" \
    --output-dir "$OUTPUT_DIR"
