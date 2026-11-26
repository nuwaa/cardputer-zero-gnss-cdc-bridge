#!/usr/bin/env python3
"""NMEA reception and read-only CASIC MON-VER verification.

Works with a POSIX TTY using only the standard library. On Windows/COM ports,
pyserial is required. It does not send configuration or firmware-update commands.
"""

from __future__ import annotations

import argparse
import os
import select
import struct
import sys
import time


MON_VER_CLASS = 0x0A
MON_VER_ID = 0x04
CFG_CLASS = 0x06
CFG_MSG_ID = 0x01


def casic_checksum(message_class: int, message_id: int, payload: bytes) -> int:
    if len(payload) % 4:
        raise ValueError("CASBIN payload length must be a multiple of four")
    checksum = (message_id << 24) + (message_class << 16) + len(payload)
    for offset in range(0, len(payload), 4):
        checksum = (checksum + struct.unpack_from("<I", payload, offset)[0]) & 0xFFFFFFFF
    return checksum


def build_casic(message_class: int, message_id: int, payload: bytes = b"") -> bytes:
    checksum = casic_checksum(message_class, message_id, payload)
    return b"\xBA\xCE" + struct.pack("<HBB", len(payload), message_class, message_id) + payload + struct.pack("<I", checksum)


# CASIC R6 section 3.6 says queries for non-CFG messages are issued through
# CFG-MSG.  A rate of 0xFFFF requests exactly one immediate output and does not
# change the periodic message rate or save configuration.
MON_VER_QUERY = build_casic(
    CFG_CLASS,
    CFG_MSG_ID,
    struct.pack("<BBH", MON_VER_CLASS, MON_VER_ID, 0xFFFF),
)


def extract_casic_frames(data: bytes):
    cursor = 0
    while True:
        start = data.find(b"\xBA\xCE", cursor)
        if start < 0 or start + 10 > len(data):
            return
        length, message_class, message_id = struct.unpack_from("<HBB", data, start + 2)
        if length > 2048 or length % 4:
            cursor = start + 1
            continue
        end = start + 2 + 2 + 1 + 1 + length + 4
        if end > len(data):
            return
        payload = data[start + 6 : start + 6 + length]
        received = struct.unpack_from("<I", data, start + 6 + length)[0]
        expected = casic_checksum(message_class, message_id, payload)
        yield start, end, message_class, message_id, payload, received == expected
        cursor = end


def nmea_checksum_ok(line: bytes) -> bool:
    line = line.strip()
    if not line.startswith(b"$") or b"*" not in line:
        return False
    body, supplied = line[1:].rsplit(b"*", 1)
    if len(supplied) < 2:
        return False
    checksum = 0
    for byte in body:
        checksum ^= byte
    try:
        return checksum == int(supplied[:2], 16)
    except ValueError:
        return False


class PosixPort:
    def __init__(self, path: str, baud: int):
        import fcntl
        import termios

        self.termios = termios
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.original = termios.tcgetattr(self.fd)
        speed = getattr(termios, f"B{baud}", None)
        if speed is None:
            raise ValueError(f"この環境では {baud} baudを設定できません")
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = attrs[1] = attrs[3] = 0
        attrs[2] |= termios.CLOCAL | termios.CREAD
        attrs[2] &= ~(termios.PARENB | termios.CSTOPB | termios.CSIZE)
        attrs[2] |= termios.CS8
        if hasattr(termios, "CRTSCTS"):
            attrs[2] &= ~termios.CRTSCTS
        attrs[4] = attrs[5] = speed
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)

    def read(self, timeout: float) -> bytes:
        readable, _, _ = select.select([self.fd], [], [], timeout)
        return os.read(self.fd, 65536) if readable else b""

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            _, writable, _ = select.select([], [self.fd], [], 2.0)
            if not writable:
                raise TimeoutError("UART write timeout")
            view = view[os.write(self.fd, view) :]

    def close(self) -> None:
        self.termios.tcsetattr(self.fd, self.termios.TCSANOW, self.original)
        os.close(self.fd)


class WindowsPort:
    def __init__(self, path: str, baud: int):
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError("WindowsのCOM検証には pyserial が必要です: py -m pip install pyserial") from exc
        self.port = serial.Serial(path, baudrate=baud, bytesize=8, parity="N", stopbits=1, timeout=0.2, write_timeout=2)

    def read(self, timeout: float) -> bytes:
        self.port.timeout = timeout
        return self.port.read(max(1, self.port.in_waiting or 1))

    def write(self, data: bytes) -> None:
        self.port.write(data)
        self.port.flush()

    def close(self) -> None:
        self.port.close()


def collect(port, seconds: float) -> bytes:
    deadline = time.monotonic() + seconds
    output = bytearray()
    while time.monotonic() < deadline:
        output.extend(port.read(min(0.2, max(0.0, deadline - time.monotonic()))))
    return bytes(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="例: /dev/ttyS0 または COM7")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--nmea-seconds", type=float, default=3.0)
    parser.add_argument("--response-seconds", type=float, default=3.0)
    parser.add_argument("--nmea-only", action="store_true", help="受信確認だけを行い、MON-VERを送信しない")
    parser.add_argument(
        "--wait-after-open",
        action="store_true",
        help="COMを開いた後、ゲート有効化とEnter入力を待ってから検証する",
    )
    args = parser.parse_args()

    port = None
    try:
        port = WindowsPort(args.device, args.baud) if os.name == "nt" else PosixPort(args.device, args.baud)
        if args.wait_after_open:
            input("ポートを開きました。別のSSH画面でgnss-cdc-enable.shを実行し、Enterを押してください: ")
        print(f"NMEAを {args.nmea_seconds:g} 秒受信します: {args.device} @ {args.baud} 8N1")
        received = collect(port, args.nmea_seconds)
        lines = [line for line in received.replace(b"\r", b"").split(b"\n") if line.startswith(b"$")]
        valid = [line for line in lines if nmea_checksum_ok(line)]
        print(f"NMEA: {len(lines)} 文、チェックサム正常 {len(valid)} 文")
        for line in valid[:5]:
            print("  " + line.decode("ascii", "replace"))
        if not valid:
            print("NMEA受信を確認できませんでした。電源・UART・ボーレートを確認してください。", file=sys.stderr)

        if args.nmea_only:
            return 0 if valid else 1

        print(f"CASIC MON-VER 1回照会（CFG-MSG rate=0xFFFF）を送信: {MON_VER_QUERY.hex(' ')}")
        port.write(MON_VER_QUERY)
        response = collect(port, args.response_seconds)
        for _, _, message_class, message_id, payload, checksum_ok in extract_casic_frames(response):
            if message_class == MON_VER_CLASS and message_id == MON_VER_ID and len(payload) >= 64:
                software = payload[:32].split(b"\0", 1)[0].decode("ascii", "replace").strip()
                hardware = payload[32:64].split(b"\0", 1)[0].decode("ascii", "replace").strip()
                print(f"MON-VER: checksum={'OK' if checksum_ok else 'NG'}")
                print(f"  software: {software or '(empty)'}")
                print(f"  hardware: {hardware or '(empty)'}")
                return 0 if valid and checksum_ok else 1
        print("MON-VER応答を確認できませんでした。双方向経路を確認してください。", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    finally:
        if port is not None:
            port.close()


if __name__ == "__main__":
    raise SystemExit(main())
