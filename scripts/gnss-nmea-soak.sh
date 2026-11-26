#!/bin/sh
set -eu

DURATION=${1:-600}
UART=${UART_DEVICE:-/dev/ttyS0}
VERIFY=${GNSS_VERIFY:-/tmp/gnss_verify.py}
POWER=/sys/class/leds/ext_5v_out/brightness

case "$DURATION" in
    ''|*[!0-9]*)
        echo "使い方: sudo sh $0 [秒数]" >&2
        exit 2
        ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    echo "sudoで実行してください" >&2
    exit 2
fi

if [ ! -c "$UART" ]; then
    echo "UARTがありません: $UART" >&2
    exit 2
fi

if [ ! -f "$VERIFY" ]; then
    echo "検証ツールがありません: $VERIFY" >&2
    exit 2
fi

if [ ! -w "$POWER" ]; then
    echo "Cap電源制御へ書き込めません: $POWER" >&2
    exit 2
fi

if command -v fuser >/dev/null 2>&1 && fuser "$UART" >/dev/null 2>&1; then
    echo "UARTが使用中です: $UART" >&2
    fuser -v "$UART" >&2 || true
    exit 2
fi

ORIGINAL_POWER=$(cat "$POWER")
restore_power() {
    printf '%s\n' "$ORIGINAL_POWER" > "$POWER"
}
trap restore_power EXIT INT TERM HUP

printf '1\n' > "$POWER"
sleep 3
python3 "$VERIFY" "$UART" --nmea-seconds "$DURATION" --nmea-only

